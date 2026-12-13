"""Select one optional, matched Wine and ZLUDA bundle per game process."""

from dataclasses import dataclass
import json
from pathlib import Path

from patch_replacements import checksum


PROFILES = {
    '35140': ('batman-physics-performance', 'arkham-asylum'),
    '200260': ('arkham-city-physics-performance', 'arkham-city'),
}
DRIVER = 'libcuda.so.1'
BRIDGE = ('bridge/i386-windows/nvcuda.dll', 'bridge/x86_64-windows/nvcuda.dll',
          'bridge/x86_64-unix/nvcuda.so')
NATIVE = ('native/deck-physics-rrb-native.so', 'native/deck-physics-rrb-cpu-mappings.so')
SELECTOR = 'DECK_PHYSICS_PROFILE'
CLEANUP = 'ZLUDA_ASYNC_TEXTURE_CLEANUP'
CACHE = 'ZLUDA_RRB_TEXTURE_CACHE'
DIGEST = 'DECK_PHYSICS_RRB_BACKEND_SHA256'


@dataclass(frozen=True)
class Bundle:
    directory: Path
    profile: str
    digest: str
    cleanup: bool


def select(base, app_id, game):
    """Use only the matching full patch and runtime-owned, checked files."""
    if app_id not in PROFILES:
        return None
    patch_id, name = PROFILES[app_id]
    matches = [p for p in game.get('patches', ()) if p['id'] == patch_id]
    if len(matches) != 1:
        return None
    flags = matches[0].get('environment', {})
    if flags.get(SELECTOR) != name:
        return None
    asylum = name == 'arkham-asylum'
    if asylum and flags.get(CACHE) != '64':
        return None
    directory = base / 'backends' / 'deck-physics'
    manifest = directory / 'sha256.json'
    if any(p.is_symlink() for p in (directory.parent, directory, manifest)):
        return None
    try:
        if not manifest.is_file() or manifest.stat().st_size > 4096:
            return None
        hashes = json.loads(manifest.read_text(encoding='ascii'))
        if not isinstance(hashes, dict):
            return None
        for relative in (DRIVER, *BRIDGE, *(NATIVE if asylum else ())):
            path = directory
            for part in Path(relative).parts:
                path = path / part
                if path.is_symlink():
                    return None
            if not path.is_file() or checksum(path) != hashes.get(relative):
                return None
    except (OSError, ValueError, RecursionError):
        return None
    return Bundle(directory, name, hashes[DRIVER], flags.get(CLEANUP) == '1')


def configure(bundle, backend_dir, mount, env):
    """Reconstruct reserved switches after applying patch environments."""
    for key in (SELECTOR, CLEANUP, CACHE, DIGEST):
        env.pop(key, None)
    if bundle is None:
        return
    target = backend_dir / DRIVER
    mount.extend(('--ro-bind', str(bundle.directory / DRIVER), str(target)))
    env['ZLUDA_WINE_BACKEND_PATH'] = str(target)
    env[SELECTOR] = bundle.profile
    if bundle.cleanup:
        env[CLEANUP] = '1'
    if bundle.profile == 'arkham-asylum':
        env[CACHE] = '64'
        env[DIGEST] = bundle.digest
