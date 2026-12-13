#!/usr/bin/env python3
"""Install Steam Deck game profiles from a local bridge bundle."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from zipfile import BadZipFile

from GameActions import ARKHAM_CITY, GAME_EXECUTABLES, launch_game
from NvidiaPackages import cache_directory, download_archive, import_archive, progress_dialog, verified
from PatchDialog import choose_launch_options, manual_executable
from PatchPackages import checksum as digest
from PatchPackages import without_missing_dependencies
from SteamLaunch import configure_steam, processes, steam_running


BUNDLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUNDLE / 'runtime'))
from proton_compatibility import (RUNTIME, STEAM, STOCK_NTDLL, bridge_compatible, installed_protons,
                                  libraries, select_bridge_proton)
from arkham_city import PATCH_ID as CITY_PERFORMANCE_PATCH, has_system_physx as city_has_physx

USER_DIR = Path.home()
STATE = USER_DIR / '.local/share/amd-physx/deck-proton11'
RUNTIME_DIR = Path('deck-runtime/chkuendig-proton-ab')
GAMES = {
    '35140': ('Batman: Arkham Asylum GOTY Edition', GAME_EXECUTABLES['35140']),
    ARKHAM_CITY: ('Batman: Arkham City GOTY Edition', GAME_EXECUTABLES[ARKHAM_CITY]),
    '19680': ('Alice: Madness Returns', GAME_EXECUTABLES['19680']),
    '50130': ('Mafia II (Classic)', GAME_EXECUTABLES['50130']),
    '49520': ('Borderlands 2', GAME_EXECUTABLES['49520']),
}
LAUNCH_OPTIONS = {
    'skip_startup_movies': (True, 'Skip intro videos', 'Skip videos before the main menu.'),
    'show_fps': (True, 'Show FPS counter', 'Show FPS and frame time with MangoHud.'),
}
PHYSX_VERSION = '9.23.1019'
PHYSX_NAME = f'PhysX_{PHYSX_VERSION}_SystemSoftware.exe'
PHYSX_URL = f'https://us.download.nvidia.com/Windows/{PHYSX_VERSION}/{PHYSX_NAME}'
PHYSX_SIZE = 29_417_888
PHYSX_HASH = '9b42b84e881769d681e09f62a1b51532616b2e6a2d5d99d0ccae6eb5fbbc208c'
PHYSX_ROOT = Path('pfx/drive_c/Program Files (x86)/NVIDIA Corporation/PhysX')
ALICE_FILES = {
    'Engine/5182B3C9EFEC/PhysXCore.dll': (
        'physx-runtime/alice2/PhysXCore.dll',
        '3824e4825f75d0467043dd07451b5d1bfd9283f32be295af5c84b472c7ace6b5'),
    'Common/PhysXDevice.dll': (
        'PhysXDevice.dll',
        '163a6af59d0235a79b45c6ec9180211f8fa29cf47fc6d53cf9561b9f4f8d5600'),
    'Common/cudart32_65.dll': (
        'physx-runtime/common/cudart32_65.dll',
        'd24f627027c5881b43e43967a96ad2742e22f3a008e58bcde35bd228c4233d8a'),
}
BORDERLANDS_FILES = {
    'Common/PhysXDevice.dll': ALICE_FILES['Common/PhysXDevice.dll'],
    'Engine/6FE164B5308A/PhysXCore.dll': (
        'physx-runtime/borderlands2/PhysXCore.dll',
        '9dc9667fab7964dcf8716c49ed4292b77d4926b601f205a21d99824a6fcca5b4'),
    'Common/cudart32_65.dll': ALICE_FILES['Common/cudart32_65.dll'],
}
CITY_FILES = {
    'Engine/C22346819C37/PhysXCore.dll': (
        'physx-runtime/arkham-city/PhysXCore.dll',
        'b2a2aa816c48fb9b1eeb23db042171e2d1ffe02e2cee98bed80492d84ad1e641'),
}
PROFILE_FILES = {'19680': ALICE_FILES, '49520': BORDERLANDS_FILES, ARKHAM_CITY: CITY_FILES}
BATMAN_FILES = {
    'Engine/v2.8.1/PhysXCore.dll':
        'df8d6bf07d024b8dce846a4bfcc5fdf4c42afc5e67acd43afb66cf28bfffff88',
    'Engine/v2.8.1/PhysXCooking.dll':
        'c6fd154743ff39427a22aef0c41592ee2b555c046aa32121eeb5fc9e24bc2494',
    'Common/PhysXLoader.dll':
        'eb7dac7ba3520fc57ad34f9c7da893055e44bdb1753ad824525a0114b0e1c211',
}


def matches(path, expected):
    return path.is_file() and digest(path) == expected


def discover(steam):
    apps = libraries(steam)
    games = {app_id: {'name': name} for app_id, (name, _) in GAMES.items()}
    for app_id, (name, exe_path) in GAMES.items():
        for app_dir in apps:
            manifest = app_dir / f'appmanifest_{app_id}.acf'
            if not manifest.is_file():
                continue
            contents = manifest.read_text()
            match = re.search(r'^\s*"installdir"\s+"([^"]+)"', contents, re.M)
            if not match:
                continue
            exe = app_dir / 'common' / match[1] / exe_path
            if exe.is_file():
                title = re.search(r'^\s*"name"\s+"([^"\r\n]+)"', contents, re.M)
                games[app_id] = {'name': title[1] if title else name, 'exe': str(exe.resolve()),
                                 'prefix': str((app_dir / 'compatdata' / app_id).resolve()), 'source': 'steam'}
                break
    return apps, {'steam': str(steam.resolve()), 'games': games}


def discover_runtime(apps):
    # These paths are used by the redistributable installer. Steam selects the
    # compatibility tool for the game itself at launch.
    proton = next(installed_protons(apps), None)
    runtime = next((entry.resolve() for app_dir in apps
                    if (entry := app_dir / 'common' / RUNTIME).is_file()), None)
    return {'proton': str(proton) if proton else None, 'runtime': str(runtime) if runtime else None}


def configure_games(catalog, choices, state):
    games = {}
    executables = set()
    for app_id, choice in choices.items():
        game = dict(catalog[app_id])
        if path := choice.get('manual_exe'):
            exe = manual_executable(path, app_id)
            if str(exe) != game.get('exe'):
                identifier = hashlib.sha256(os.fsencode(exe)).hexdigest()[:16]
                game.update(exe=str(exe), source='manual',
                            prefix=str(state / 'manual-prefixes' / f'{app_id}-{identifier}'))
        if 'exe' not in game or not Path(game['exe']).is_file():
            raise ValueError(f'Choose an executable for {game["name"]}.')
        if game['exe'] in executables:
            raise ValueError('Choose a different executable for each configured game.')
        executables.add(game['exe'])
        game['launch_options'] = choice['launch_options']
        games[app_id] = game
    return games


def find_profile_files(apps, state, files):
    for library in apps:
        for root in (library / 'compatdata').glob(f'*/{PHYSX_ROOT}'):
            if all(matches(root / source, expected)
                   for source, (_, expected) in files.items()):
                return {target: root / source for source, (target, _) in files.items()}
    root = state / 'current/deck-runtime/input'
    if all(matches(root / target, expected) for target, expected in files.values()):
        return {target: root / target for target, _ in files.values()}
    return None


def batman_has_physx(prefix):
    registry = prefix / 'pfx/system.reg'
    if not registry.is_file():
        return False
    registered = (r'"PhysXCore Path"="C:\\Program Files (x86)\\NVIDIA Corporation\\PhysX\\Engine"'
                  in registry.read_text(errors='replace'))
    return registered and all(matches(prefix / PHYSX_ROOT / relative, expected)
                              for relative, expected in BATMAN_FILES.items())


def confirm_physx_download(destination):
    message = (f'Download the official NVIDIA PhysX {PHYSX_VERSION} package (about 29 MB). '
               'It provides the runtime files that games and their patches need to work correctly. '
               f'Setup reuses the download across games.\n\nDownload location\n{destination}')
    result = subprocess.run(['kdialog', '--title', f'NVIDIA PhysX {PHYSX_VERSION}',
                             '--yes-label', 'Download Package', '--no-label', 'Skip Package',
                             '--yesno', message], check=False)
    if result.returncode == 1:
        return False
    result.check_returncode()
    return True


def download_physx(destination, progress):
    download_archive(PHYSX_URL, destination, PHYSX_SIZE, PHYSX_HASH, progress)


def find_physx_package(state):
    candidates = (cache_directory() / PHYSX_NAME, state / PHYSX_NAME,
                  USER_DIR / '.cache/winetricks/physx' / PHYSX_NAME)
    return next((candidate for candidate in candidates if verified(candidate, PHYSX_SIZE, PHYSX_HASH)), None)


def download_physx_with_progress(destination):
    with progress_dialog(f'NVIDIA PhysX {PHYSX_VERSION}') as update:
        download_physx(destination, update)


def prepare_physx_package(state):
    destination = cache_directory() / PHYSX_NAME
    existing = find_physx_package(state)
    if existing is not None:
        if existing != destination:
            import_archive(existing, destination, PHYSX_SIZE, PHYSX_HASH)
    elif confirm_physx_download(destination):
        download_physx_with_progress(destination)


def accept_nvidia_terms(archive, state):
    receipt = state / 'accepted-nvidia-license'
    if receipt.is_file() and receipt.read_text().strip() == PHYSX_HASH:
        return True
    terms = subprocess.check_output(['7z', 'x', '-so', str(archive), 'EULA.txt'])
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=state) as document:
        document.write(terms.decode('cp1252', errors='replace'))
        document.flush()
        result = subprocess.run([
            'zenity', '--text-info', f'--title=NVIDIA PhysX {PHYSX_VERSION}',
            '--width=820', '--height=620', '--filename=' + document.name,
            '--checkbox=I have read and accept the NVIDIA license terms',
        ], check=False)
    if result.returncode == 1:
        return False
    result.check_returncode()
    receipt.write_text(PHYSX_HASH + '\n')
    return True


def extract_profile_files(archive, directory, files):
    members = {source: 'PhysX/files/' + source for source in files}
    subprocess.run(['7z', 'x', '-y', '-o' + str(directory), str(archive), *members.values()],
                   check=True, stdout=subprocess.DEVNULL)
    selected = {}
    for source, (target, expected) in files.items():
        file = directory / members[source]
        if not matches(file, expected):
            raise RuntimeError('Unexpected file in the NVIDIA package: ' + source)
        selected[target] = file
    return selected


def install_system_physx(archive, layout, app_id, prefix, state, verify, log_name):
    game = layout['games'][app_id]
    if not layout['proton'] or not layout['runtime']:
        raise RuntimeError('Install Valve Proton 11.0 and Steam Linux Runtime 4 in Steam before '
                           f'setting up the NVIDIA package for {game["name"]}.')
    proton = Path(layout['proton'])
    runtime = Path(layout['runtime'])
    prefix.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    steam_id = '0' if game.get('source') == 'manual' else app_id
    env.update(STEAM_COMPAT_CLIENT_INSTALL_PATH=layout['steam'], STEAM_COMPAT_DATA_PATH=str(prefix),
               STEAM_COMPAT_TOOL_PATHS=f'{proton}:{runtime.parent}', SteamAppId=steam_id,
               SteamGameId=steam_id, PROTON_USE_WOW64='1', WINEDEBUG='-all')
    command = [str(runtime), '--verb=waitforexitandrun', '--', str(proton / 'proton'),
               'waitforexitandrun', str(archive), '/s']
    log_path = state / log_name
    with log_path.open('w') as log:
        result = subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180)
    if result.returncode or not verify(prefix):
        raise RuntimeError(f'PhysX installation failed for {game["name"]}. See {log_path}')


def install_batman_physx(archive, layout, prefix, state):
    install_system_physx(archive, layout, '35140', prefix, state, batman_has_physx, 'batman-physx-install.log')


def install_city_physx(archive, layout, prefix, state):
    install_system_physx(archive, layout, ARKHAM_CITY, prefix, state,
                         city_has_physx, 'arkham-city-physx-install.log')


def prepare_physx(apps, layout, state, temporary, patches):
    games = layout['games']
    files = {}
    missing = {}
    city_needs_package = any(patch.app_id == ARKHAM_CITY and patch.requires_nvidia_physx for patch in patches)
    for app_id, required in PROFILE_FILES.items():
        if app_id in games and (app_id != ARKHAM_CITY or city_needs_package):
            found = find_profile_files(apps, state, required)
            if found:
                files.update(found)
            else:
                missing[app_id] = required
    batman = Path(games['35140']['prefix']) if '35140' in games else None
    need_batman = (batman is not None and any(patch.app_id == '35140' and patch.requires_nvidia_physx for patch in patches)
                   and not batman_has_physx(batman))
    city_prefix = Path(games[ARKHAM_CITY]['prefix']) if ARKHAM_CITY in games else None
    need_city = city_needs_package and city_prefix is not None and not city_has_physx(city_prefix)
    if missing or need_batman or need_city:
        archive = find_physx_package(state)
        if archive is not None and accept_nvidia_terms(archive, state):
            if missing:
                required = {name: pair for group in missing.values() for name, pair in group.items()}
                files.update(extract_profile_files(archive, temporary, required))
                missing.clear()
            if need_batman:
                install_batman_physx(archive, layout, batman, state)
                need_batman = False
            if need_city:
                install_city_physx(archive, layout, city_prefix, state)
                need_city = False
    if need_city:
        raise ValueError('Arkham City Physics Performance requires NVIDIA PhysX in the game’s Proton prefix. '
                         'Use Download package and accept the package terms in Deck Physics Setup.')
    for app_id in missing:
        games.pop(app_id)
    if need_batman:
        patches = without_missing_dependencies(patch for patch in patches
                                               if patch.app_id != '35140' or not patch.requires_nvidia_physx)
    return files or None, patches, need_batman


def check_payload(bundle):
    manifest = json.loads((bundle / 'installer/SHA256.json').read_text())
    for relative, expected in manifest.items():
        if not matches(bundle / relative, expected):
            raise RuntimeError('Installer file failed verification: ' + relative)
    return manifest


def read_installed_layout(release):
    try:
        return json.loads((release / RUNTIME_DIR / 'steam-layout.json').read_text())
    except FileNotFoundError:
        return {}


def install_release(bundle, state, layout, profile_files, manifest, patches):
    previous = (state / 'current').resolve()
    saved = read_installed_layout(previous)
    games = {app_id: dict(game) for app_id, game in layout['games'].items()}
    kept = {app_id: dict(game) for app_id, game in saved.get('games', {}).items() if app_id not in games}
    for game in kept.values():
        if 'launch_options' in saved:
            game.setdefault('launch_options', saved['launch_options'])
    merged = {**kept, **games}
    if len({game['exe'] for game in merged.values()}) != len(merged):
        raise ValueError('Choose a different executable for each configured game.')
    patches = [patch for patch in patches if patch.app_id in games]
    for patch in patches:
        games[patch.app_id].setdefault('patches', []).append(patch.launch_settings())
    if not (bundle / 'runtime/batman_rrb.py').is_file():
        for game in merged.values():
            if any(patch.get('environment', {}).get('DECK_PHYSICS_RRB_NATIVE') == '1'
                   for patch in game.get('patches', ())):
                raise ValueError(f'{game["name"]} needs runtime components absent from this installer. '
                                 'The existing installation is still active.')
    encoded = json.dumps({**layout, 'games': merged}, sort_keys=True)
    identifier = hashlib.sha256((encoded + json.dumps(manifest, sort_keys=True)).encode()).hexdigest()
    release = state / ('release-' + identifier[:16])
    if not release.exists():
        with tempfile.TemporaryDirectory(dir=state) as work:
            stage = Path(work) / 'release'
            shutil.copytree(bundle / 'runtime', stage / RUNTIME_DIR, symlinks=True)
            (stage / RUNTIME_DIR / 'steam-layout.json').write_text(encoded)
            shutil.copy2(bundle / 'installer/run', stage / 'run')
            for app_id in kept:
                relative = RUNTIME_DIR / 'patches' / app_id
                if (previous / relative).is_dir():
                    shutil.copytree(previous / relative, stage / relative, symlinks=True)
            if '35140' in kept:
                # Earlier local setups staged the bridge at runtime level.
                old_bridge = previous / RUNTIME_DIR / 'batman-rrb'
                full_patch = stage / RUNTIME_DIR / 'patches/35140/batman-physics-performance'
                new_bridge = full_patch / 'generated/runtime'
                if full_patch.is_dir() and old_bridge.is_dir() and not new_bridge.exists():
                    new_bridge.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(old_bridge, new_bridge)
            profile_input = Path('deck-runtime/input')
            if kept.keys() & PROFILE_FILES.keys() and (previous / profile_input).is_dir():
                shutil.copytree(previous / profile_input, stage / profile_input, symlinks=True)
            if profile_files:
                for relative, file in profile_files.items():
                    target = stage / profile_input / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(file, target)
            for patch in patches:
                root = stage / RUNTIME_DIR / 'patches' / patch.app_id
                root.mkdir(parents=True, exist_ok=True)
                patch.install(root / patch.id, games[patch.app_id])
            os.replace(stage, release)
    with tempfile.TemporaryDirectory(dir=state) as work:
        pointer = Path(work) / 'current'
        pointer.symlink_to(release.name)
        os.replace(pointer, state / 'current')
    return state / 'current/run'


def steam_tool(apps, steam, app_id, patches, runtime):
    tools = {
        'Proton 11.0': ('proton_11', 'Valve Proton 11.0', 'proton'),
        'Proton - Experimental': ('proton_experimental', 'Valve Proton Experimental', 'experimental'),
    }
    selected = {patch.id for patch in patches if patch.app_id == app_id}
    city = app_id == ARKHAM_CITY and CITY_PERFORMANCE_PATCH in selected
    stock = city or app_id == '49520' or (app_id == '19680' and 'pepper-grinder-smoke' in selected)
    found = False
    if runtime:
        protons = tuple(installed_protons(apps))
        for directory, (tool, label, version_prefix) in tools.items():
            for proton in protons:
                if proton.name != directory:
                    continue
                try:
                    version = (proton / 'version').read_text(encoding='ascii')
                except (OSError, UnicodeError):
                    continue
                if not re.search(rf'\b{version_prefix}-11\.', version):
                    continue
                found = True
                if stock and bridge_compatible(proton, STOCK_NTDLL):
                    return tool, label
                if not city and select_bridge_proton(proton, steam) is not None:
                    return tool, label
    if found:
        raise ValueError('The installed Valve Proton 11 builds do not match the Wine binaries '
                         'required by this profile.')
    raise ValueError('Valve Proton 11.0 and Steam Linux Runtime 4 are required. '
                     'Install them in Steam, then retry Enable in Steam.')


def set_steam_launch(steam, state, app_id, enable, tool=None):
    restart = steam_running()
    if restart:
        message = ('Deck Physics needs to close and reopen Steam to update this game’s settings. '
                   'Close any running games before continuing.')
        result = subprocess.run(['kdialog', '--title', 'Deck Physics', '--yes-label', 'Restart Steam',
                                 '--no-label', 'Cancel', '--yesno', message], check=False)
        if result.returncode == 1:
            return
        result.check_returncode()
    changed = configure_steam(steam, state, app_id, enable, allow_restart=restart,
                              proton_tool=tool[0] if tool else None)
    if enable:
        message = f'Deck Physics is enabled in Steam for this game with {tool[1]}.'
    elif changed:
        message = 'The previous Steam launch settings were restored.'
    else:
        message = 'This game has no Deck Physics launch options to restore.'
    subprocess.run(['kdialog', '--title', 'Deck Physics', '--msgbox', message], check=False)


def main():
    missing = [name for name in ('bwrap', '7z', 'kdialog', 'zenity') if not shutil.which(name)]
    if missing:
        raise RuntimeError('Missing SteamOS tools: ' + ', '.join(missing))
    apps, layout = discover(STEAM)
    manifest = check_payload(BUNDLE)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / 'install.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        catalog = layout['games']
        try:
            prepare_physx_package(STATE)
        except (OSError, RuntimeError) as error:
            subprocess.run(['kdialog', '--error', f'{error}\n\nUse Download package to try again.'], check=False)
        saved = read_installed_layout(STATE / 'current')
        choices = choose_launch_options(saved, catalog, BUNDLE / 'patches', LAUNCH_OPTIONS,
                                        PHYSX_VERSION, lambda: find_physx_package(STATE),
                                        lambda: prepare_physx_package(STATE), STATE / 'patch-downloads')
        if choices is None:
            return
        game_choices, selected_patches = choices
        app_id, = game_choices
        choice = game_choices[app_id]
        action = choice.get('action')
        games = configure_games(catalog, game_choices, STATE)
        if not games:
            return
        layout.update(discover_runtime(apps), games=games)
        game = games[app_id]
        game_processes = [Path(game['exe']).name[:15]]
        if app_id in ('35140', ARKHAM_CITY) and game['source'] == 'steam':
            game_processes.append('BmLauncher.exe')
            if app_id == '35140':
                game_processes.append('BmStartApp.exe')
        if any(next(processes(name), None) is not None for name in game_processes):
            name = next(iter(games.values()))['name']
            raise RuntimeError(f'Close {name} before running setup.')
        if action and action.startswith('steam-') and game['source'] != 'steam':
            raise ValueError('Steam launch options are available for the detected Steam game.')
        if action == 'steam-restore':
            set_steam_launch(Path(layout['steam']), STATE, app_id, False)
            return
        proton_tool = None
        if action == 'steam-enable':
            proton_tool = steam_tool(apps, STEAM, app_id, selected_patches, layout['runtime'])
        detected = {app_id: game['name'] for app_id, game in games.items()}
        with tempfile.TemporaryDirectory(dir=STATE) as temp:
            profile_files, selected_patches, skipped_batman_patches = prepare_physx(
                apps, layout, STATE, Path(temp), selected_patches)
            skipped = [f'Deck Physics cannot launch {name} until its PhysX setup is complete.'
                       for app_id, name in detected.items() if app_id not in games]
            if skipped_batman_patches:
                skipped.append(f'Patches for {detected["35140"]} that require the NVIDIA package were skipped.')
            if not games:
                subprocess.run(['kdialog', '--title', 'PhysX for Steam Deck', '--msgbox',
                                'No games were configured.\n\n' + '\n'.join(skipped)], check=False)
                return
            launch = install_release(BUNDLE, STATE, layout, profile_files, manifest, selected_patches)
        if action == 'steam-enable':
            set_steam_launch(Path(layout['steam']), STATE, app_id, True, proton_tool)
            return
    if action:
        launch_game(STATE, layout, app_id, action, choice.get('settings', {}))
        return

    option = shlex.quote(str(launch)) + ' %command%'
    game = next(iter(games.values()))
    patch_count = len(selected_patches)
    instructions = (f'Configured game\n{game["name"]}\n\nEnabled patches ({patch_count})\n\n'
                    'In Steam, select Valve Proton 11.0 and paste the command below into Launch Options.\n'
                    'Deck Physics checks the installed Wine build at launch.\n'
                    'Set PhysX to High in the game settings.')
    if game['source'] == 'manual':
        instructions += '\n\nUse the Non-Steam shortcut for the executable you selected.'
    if skipped:
        instructions += '\n\n' + '\n'.join(skipped)
    subprocess.run(['kdialog', '--title', 'Deck Physics Setup Complete', '--inputbox', instructions, option],
                   stdout=subprocess.DEVNULL, check=False)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, BadZipFile, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        if shutil.which('kdialog'):
            subprocess.run(['kdialog', '--error', str(error)], check=False)
        raise SystemExit(1)
