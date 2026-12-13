"""Activate the optional Batman rigid-body profile for one launch."""

from hashlib import file_digest
from pathlib import Path
import re
from runpy import run_path
import shutil


PATCH_ID = 'batman-physics-performance'
HIP_NAME = 'libamdhip64.so.7.2.70204'
HIP_DIGEST = 'f1043337461c8e54ee135e95fa979a7d0e4344676ad5b0554652f844f8f098ac'
CUDA_RUNTIME = 'cudart32_30_9.dll'
CUDA_DIGESTS = {
    'b35f4df507041d38984c796627a93ed378bd7be5631ac9a7046fdeb84ab689d6',
    '08c137f66758b6c342c0dd32fa45e8fc8c9f0c287997e46e515610c2aa84d0ed',
}
INCOMPATIBLE = {'apex-profiling-guard', 'blocking-wait'}


def digest(path):
    with path.open('rb') as source:
        return file_digest(source, 'sha256').hexdigest()


def select(base, app_id, game):
    selected = {patch['id'] for patch in game.get('patches', ())}
    if PATCH_ID not in selected:
        return None
    if app_id != '35140' or selected & INCOMPATIBLE:
        raise ValueError('Batman Physics Performance requires the Batman GOTY profile and its native GPU waits.')
    return base / 'patches' / app_id / PATCH_ID


def runtime_directory(profile, base):
    path = profile / "generated/runtime"
    return path if path.is_dir() else base / "batman-rrb"


def configure(profile, base, executable, prefix, work, mount, env, preloads, *, runtime=None):
    hip = base / 'valve11-addon/lib' / HIP_NAME
    if digest(hip) != HIP_DIGEST:
        raise ValueError('Batman Physics Performance requires the verified HIP runtime.')
    cuda = profile / 'generated' / CUDA_RUNTIME
    if digest(cuda) not in CUDA_DIGESTS:
        raise ValueError('The Batman CUDA runtime changed. Run Deck Physics Setup again.')
    override = work / 'batman-cuda'
    override.mkdir()
    shutil.copyfile(cuda, override / CUDA_RUNTIME)
    binary_dir = str(executable.parent)
    mount.extend(('--overlay-src', binary_dir, '--overlay-src', str(override), '--ro-overlay', binary_dir))

    documents = prefix / 'pfx/drive_c/users/steamuser/Documents'
    for directory in documents.glob('Square Enix/*/BmGame/Config'):
        for name in ('BmEngine.ini', 'UserEngine.ini'):
            game_file = directory / name
            if not game_file.is_file():
                continue
            raw = game_file.read_bytes()
            encoding = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'latin-1'
            text = raw.decode(encoding)
            changed = re.sub(r'(?mi)^(bPhysXuseGRB\s*=\s*)false(?=[ \t]*\r?$)', r'\g<1>True', text)
            if changed != text:
                config = work / name
                config.write_bytes(changed.encode(encoding))
                mount.extend(('--ro-bind', str(config), str(game_file)))

    for name in ('deck-physics-rrb-native.so', 'deck-physics-rrb-cpu-mappings.so'):
        path = (runtime or runtime_directory(profile, base)) / 'native' / name
        if not path.is_file():
            raise ValueError('The Batman native profile is incomplete. Run Deck Physics Setup again.')
        preloads.append(str(path))
    env.update(RRB_PRIVATE_TEST=PATCH_ID, RRB_LINEAR_VIEWS='1', RRB_MESH_TRIANGLE_BOXES='1',
               RRB_GAME_CONVEX_HIERARCHY='1',
               RRB_PINNED_UPLOAD='1', RRB_PHASE_ASYNC_CLEAR='1', HSA_CU_MASK='0:0xff',
               DECK_PHYSICS_RRB_VERIFIED_LINEAR_VIEWS='1', RRB_APEX_POSE_CACHE_MAP='1',
               RRB_APEX_CHUNK_CENTER_MAP='1')


def launch(profile, command, env, log, prefix):
    directory = profile / 'cpu'
    startup = run_path(str(directory / 'cpu_launch.py'))
    return startup['launch_cpu_variant'](command, env, log, prefix, directory)
