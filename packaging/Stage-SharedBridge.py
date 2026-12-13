#!/usr/bin/env python3
"""Validate and stage the shared Arkham runtime in a fresh directory."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from bridge_profiles import BRIDGE, DRIVER, NATIVE


def stage(driver, package, output):
    if output.exists() or output.is_symlink():
        raise ValueError('Choose a fresh output directory')
    inputs = {DRIVER: driver}
    inputs.update({name: package / name for name in BRIDGE + NATIVE})
    for name, path in inputs.items():
        if not path.is_file() or path.is_symlink():
            raise ValueError(f'Expected a regular file for {name}')
    data = driver.read_bytes()
    if b'LAB_ONLY: unexpected uncached GPU module' in data:
        raise ValueError('A cache-only driver cannot be packaged. Build ZLUDA with its compiler.')
    for key in (b'ZLUDA_RRB_TEXTURE_CACHE', b'ZLUDA_ASYNC_TEXTURE_CLEANUP'):
        if key not in data:
            raise ValueError('The driver lacks the shared profile switches')
    if b'deck_physics_rrb_owns_texture_v1' not in inputs[NATIVE[0]].read_bytes():
        raise ValueError('The Asylum helper lacks the ownership query')
    markers = {BRIDGE[0]: (b'CITY_EMITTER_POSE', b'DECK_PHYSICS_BATMAN_WORKERS'),
               BRIDGE[2]: (b'ZLUDA_WINE_CITY_UNUSED_REFERENCE', b'ZLUDA_WINE_RRB_PHASES')}
    for name, keys in markers.items():
        data = inputs[name].read_bytes()
        if any(key not in data for key in (b'DECK_PHYSICS_PROFILE', *keys)):
            raise ValueError(f'The shared profile selector is missing in {name}')
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        pending = Path(tmp) / 'bundle'
        hashes = {}
        for name, src in inputs.items():
            dest = pending / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(src, dest)
            hashes[name] = hashlib.sha256(dest.read_bytes()).hexdigest()
        (pending / 'sha256.json').write_text(json.dumps(hashes, sort_keys=True, indent=2) + '\n')
        pending.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--driver', type=Path, required=True)
    parser.add_argument('--package', type=Path, required=True, help='Extracted Wine bridge package')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        stage(args.driver, args.package, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
