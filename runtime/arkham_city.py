"""Configure the optional Arkham City performance patch for one launch."""

import json
from pathlib import Path

from patch_replacements import checksum


APP_ID = '200260'
PATCH_ID = 'arkham-city-physics-performance'
INPUT_CORE = Path('physx-runtime/arkham-city/PhysXCore.dll')
PHYSX_ROOT = Path('pfx/drive_c/Program Files (x86)/NVIDIA Corporation/PhysX')
PREFIX_CORE = PHYSX_ROOT / 'Engine/C22346819C37/PhysXCore.dll'
CORE_SHA256 = 'b2a2aa816c48fb9b1eeb23db042171e2d1ffe02e2cee98bed80492d84ad1e641'


def select(base, app_id, game):
    selected = {patch['id'] for patch in game.get('patches', ())}
    if PATCH_ID not in selected:
        return None
    if app_id != APP_ID or selected & {'gpu-mask', 'blocking-wait'}:
        raise ValueError('Arkham City Physics Performance requires the Arkham City profile and its own GPU settings.')
    return base / 'patches' / app_id / PATCH_ID


def bridge(profile):
    directory = profile / 'generated/bridge'
    manifest = json.loads((profile / 'bridge.json').read_text())
    for name in ('i386-windows/nvcuda.dll', 'x86_64-windows/nvcuda.dll', 'x86_64-unix/nvcuda.so'):
        path = directory / name
        if not path.is_file() or checksum(path) != manifest[name]['result']:
            raise ValueError('The Arkham City bridge is incomplete. Run Deck Physics Setup again.')
    return directory


def configure_backend(app_id, profile, game, base, backend_dir, mount, env):
    """Allow only the City performance patch to request the private backend."""
    key = 'ZLUDA_ASYNC_TEXTURE_CLEANUP'
    env.pop(key, None)
    if app_id != APP_ID or profile is None:
        return
    requested = any(patch['id'] == PATCH_ID and patch.get('environment', {}).get(key) == '1'
                    for patch in game.get('patches', ()))
    if not requested:
        return

    # Both files belong to the runtime, outside the downloaded patch tree.
    # An older installer or a damaged optional component keeps the stock driver.
    directory = base / 'backends' / 'arkham-city'
    library = directory / 'libcuda.so.1'
    digest = directory / 'libcuda.so.1.sha256'
    if any(path.is_symlink() for path in (directory.parent, directory, library, digest)):
        return
    try:
        if not library.is_file() or not digest.is_file() or digest.stat().st_size > 128:
            return
        if checksum(library) != digest.read_text(encoding='ascii').strip():
            return
    except (OSError, UnicodeError):
        return
    # The per-launch mount also covers indirect dlopen calls from the bridge.
    target = backend_dir / 'libcuda.so.1'
    mount.extend(('--ro-bind', str(library), str(target)))
    env['ZLUDA_WINE_BACKEND_PATH'] = str(target)
    env[key] = '1'


def has_system_physx(prefix):
    core = prefix / PREFIX_CORE
    common = prefix / PHYSX_ROOT / 'Common'
    if not core.is_file() or checksum(core) != CORE_SHA256:
        return False
    if not all((common / name).is_file() for name in ('PhysXDevice.dll', 'PhysXLoader.dll', 'cudart32_65.dll')):
        return False
    registry = prefix / 'pfx/system.reg'
    if not registry.is_file():
        return False
    with registry.open(encoding='utf-8', errors='replace') as source:
        return any('dll_path' in line and 'C22346819C37' in line and 'PhysXCore.dll' in line for line in source)


def configure(profile, base, prefix, mount, env):
    original = base.parent / 'input' / INPUT_CORE
    expected = json.loads((profile / 'modules.json').read_text())['PhysXCore.dll']['original']
    if not original.is_file() or checksum(original) != expected:
        raise ValueError('The Arkham City PhysX input changed. Run Deck Physics Setup again.')
    env['ZLUDA_WINE_CITY_UNUSED_REFERENCE'] = str(original)
    env.pop('AMD_CU_MASK', None)
    env.pop('HSA_CU_MASK', None)
    env.pop('ROC_GLOBAL_CU_MASK', None)
    if not has_system_physx(prefix):
        raise ValueError('Arkham City requires the NVIDIA PhysX runtime in its Proton prefix. '
                         'Run Deck Physics Setup for this game again.')
    mount.extend(('--ro-bind', str(profile / 'generated/PhysXCore.dll'), str(prefix / PREFIX_CORE)))
