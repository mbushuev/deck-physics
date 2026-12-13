#!/usr/bin/env python3
"""Check real PTX compilation and cache reuse on a Deck with a staged Linux driver."""

import argparse
import ctypes as c
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile


KERNEL = b"""
.version 6.4
.target sm_50
.address_size 64
.visible .entry squares(.param .u64 dst) {
    .reg .u32 %id,%value;
    .reg .u64 %base,%address;
    ld.param.u64 %base, [dst];
    mov.u32 %id, %tid.x;
    mul.lo.u32 %value, %id, %id;
    mul.wide.u32 %address, %id, 4;
    add.u64 %address, %base, %address;
    st.global.u32 [%address], %value;
    ret;
}
"""


def run_kernel(driver):
    cuda = c.CDLL(str(driver))

    def call(name, *args):
        result = getattr(cuda, name)(*args)
        if result:
            raise RuntimeError(f'{name} returned CUDA error {result}')

    ctx, module, kernel = c.c_void_p(), c.c_void_p(), c.c_void_p()
    device, address = c.c_int(), c.c_uint64()
    output = (c.c_uint32 * 128)()
    size = c.c_size_t(c.sizeof(output))
    call('cuInit', 0)
    call('cuDeviceGet', c.byref(device), 0)
    call('cuCtxCreate_v2', c.byref(ctx), 4, device)
    try:
        call('cuModuleLoadData', c.byref(module), KERNEL)
        call('cuModuleGetFunction', c.byref(kernel), module, b'squares')
        call('cuMemAlloc_v2', c.byref(address), size)
        params = (c.c_void_p * 1)(c.addressof(address))
        call('cuLaunchKernel', kernel, 1, 1, 1, len(output), 1, 1, 0, None, params, None)
        call('cuCtxSynchronize')
        call('cuMemcpyDtoH_v2', output, address, size)
        if list(output) != [i * i for i in range(len(output))]:
            raise RuntimeError('GPU output differs from the CPU reference')
    finally:
        if address.value:
            call('cuMemFree_v2', address)
        if module.value:
            call('cuModuleUnload', module)
        call('cuCtxDestroy_v2', ctx)


def read_cache(path, revision):
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as db:
        rows = db.execute('SELECT id, device, binary, last_access FROM modules '
                          'WHERE zluda_version = ? AND compiler_version = ?', (revision, 'builtin')).fetchall()
    if len(rows) != 1 or not rows[0][2]:
        raise RuntimeError('Expected one compiled module for the supplied ZLUDA revision')
    key, device, binary, accessed = rows[0]
    return (key, device, sha256(binary).hexdigest()), accessed


def check(driver, hip, revision):
    if not re.fullmatch('[a-f0-9]{40}', revision):
        raise ValueError('Specify a full ZLUDA commit ID')
    driver = driver.resolve(strict=True)
    if not (hip / 'libamdhip64.so.7').is_file():
        raise ValueError('Pass the directory containing libamdhip64.so.7')
    with tempfile.TemporaryDirectory() as work:
        cache = Path(work).resolve()
        env = dict(os.environ, XDG_CACHE_HOME=str(cache), HSA_OVERRIDE_GFX_VERSION='10.3.0',
                   LD_LIBRARY_PATH=str(hip.resolve()))
        for key in ('LD_PRELOAD', 'DECK_PHYSICS_PROFILE', 'ZLUDA_RRB_TEXTURE_CACHE',
                    'ZLUDA_ASYNC_TEXTURE_CLEANUP'):
            env.pop(key, None)
        db = cache / 'zluda/ComputeCache/zluda2.db'
        cmd = [sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--probe', str(driver)]
        subprocess.run(cmd, check=True, env=env, timeout=60)
        first, created = read_cache(db, revision)
        subprocess.run(cmd, check=True, env=env, timeout=60)
        second, accessed = read_cache(db, revision)
        if first != second or accessed <= created:
            raise RuntimeError('Second process did not reuse the compiled module')
        print(json.dumps(dict(driver=sha256(driver.read_bytes()).hexdigest(), revision=revision,
                              device=first[1], module=first[2], values_per_run=128, cache_reused=True)))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--probe':
        run_kernel(Path(sys.argv[2]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--driver', required=True, type=Path)
        parser.add_argument('--hip', required=True, type=Path)
        parser.add_argument('--revision', required=True)
        args = parser.parse_args()
        check(args.driver, args.hip, args.revision)
