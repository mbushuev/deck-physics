"""Borderlands 2 profile settings for the Windows version of the game."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile


def engine_settings(contents):
    """Edit the two profile settings while preserving other UE3 keys, arrays and comments."""
    result = []
    section = b''
    for line in contents.splitlines(keepends=True):
        header = line.strip()
        if header.startswith(b'[') and header.endswith(b']'):
            section = header.lower()
        if section == b'[systemsettings]':
            line = re.sub(rb'(?i)^(\s*PhysXLevel\s*=\s*)[0-9]+', rb'\g<1>2', line)
        if section == b'[fullscreenmovie]' and re.fullmatch(
                rb'(?i)\+?ConfirmSkipMovies\s*=\s*MegaIntro(?:\s*;.*)?', header):
            continue
        result.append(line)
    return b''.join(result)


def configure_engine(executable, prefix, work, mount):
    config = executable.parents[2] / 'WillowGame/Config/DefaultEngine.ini'
    defaults = work / 'DefaultEngine.ini'
    defaults.write_bytes(engine_settings(config.read_bytes()))
    # UE3 uses the template timestamp as a version and resets user settings if it changes.
    shutil.copystat(config, defaults)
    mount.extend(('--ro-bind', str(defaults), str(config)))
    # An existing prefix already has a generated INI. Keep normal in-game settings writable.
    user = prefix / 'pfx/drive_c/users/steamuser/Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
    if user.is_file():
        source = user.read_bytes()
        updated = engine_settings(source)
        if updated != source:
            user = user.resolve()
            with tempfile.NamedTemporaryFile(dir=user.parent, delete=False) as out:
                replacement = Path(out.name)
                try:
                    out.write(updated)
                    out.flush()
                    os.fchmod(out.fileno(), user.stat().st_mode & 0o777)
                    os.replace(replacement, user)
                finally:
                    replacement.unlink(missing_ok=True)


def configure_graphics(env):
    if env.pop('DECK_PHYSICS_BORDERLANDS_FULL_GPU', '') == '1':
        for name in ('AMD_CU_MASK', 'HSA_CU_MASK', 'ROC_GLOBAL_CU_MASK'):
            env.pop(name, None)
    adapter = 'd3d9.customVendorId = 10de; d3d9.customDeviceId = 1c82; d3d9.hideNvidiaGpu = False'
    env['DXVK_CONFIG'] = ';'.join(filter(None, (env.get('DXVK_CONFIG'), adapter)))


def configure_movie(executable, runtime, overlay):
    decoder = executable.parent / 'bink2w32.dll'
    wrapper = runtime / 'borderlands-intro.dll'
    if not decoder.is_file() or not wrapper.is_file():
        return
    if hashlib.sha256(decoder.read_bytes()).hexdigest() != '140397399714b7b281cc76c1ea56e3f02f28d2b39fe00ea143b315a303997a17':
        print('Deck Physics: unrecognized Borderlands 2 video decoder. Using original movie controls.',
              file=sys.stderr)
        return
    shutil.copyfile(decoder, overlay / 'deck_bl2_video.dll')
    shutil.copyfile(wrapper, overlay / 'bink2w32.dll')
