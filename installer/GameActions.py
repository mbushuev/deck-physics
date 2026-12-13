"""Start an installed Deck Physics profile from the setup application."""

import os
from pathlib import Path
import re
import shutil
import subprocess
from time import monotonic, sleep

from SteamLaunch import enabled_in_steam, steam_running

BATMAN = '35140'
ARKHAM_CITY = '200260'
BORDERLANDS = '49520'
GAME_EXECUTABLES = {
    BATMAN: 'Binaries/ShippingPC-BmGame.exe',
    ARKHAM_CITY: 'Binaries/Win32/BatmanAC.exe',
    BORDERLANDS: 'Binaries/Win32/Borderlands2.exe',
    '19680': 'Binaries/Win32/AliceMadnessReturns.exe',
    '50130': 'pc/mafia2.exe',
}
BATMAN_BENCHMARK = (
    'batentry?Area=benchmark,Max_A1,Max_A1_Static,Max_A1_PhysX,Max_A1_Lights,'
    'Max_A1_Fx,Max_A1_CH1,Max_A1_Audio,Max_A1_CLights?DisableFrameSmoothing?Causeevent=PlayCam'
)

CITY_BENCHMARK = (
    'batentry?Area=benchmark_01,Steel,Steel_A1,Museum,Court,OW'
    '?DisableFrameSmoothing?Benchmark?NoFadeIn?Causeevent=PlayCam?Flags=Challenge'
)


def game_arguments(app_id, action, settings):
    if action == 'play':
        return []
    if app_id == ARKHAM_CITY and action == 'benchmark':
        return [CITY_BENCHMARK, '-nolauncher', '-nostartupmovies']
    if app_id == BORDERLANDS and action == 'benchmark':
        return ['Benchmark', '-benchmark', '-nostartupmovies', '-forcelogflush']
    if app_id != BATMAN:
        raise ValueError('This launch mode is available for Batman only.')
    if action == 'benchmark':
        return [BATMAN_BENCHMARK, '-nostartupmovies']
    if action != 'play-settings':
        raise ValueError('Unknown launch mode.')
    arguments = []
    if resolution := settings.get('resolution'):
        match = re.fullmatch(r'(\d{3,4})x(\d{3,4})', resolution)
        if not match:
            raise ValueError('Invalid Batman launch resolution.')
        width, height = match.groups()
        arguments.extend((f'-ResX={width}', f'-ResY={height}'))
    display = settings.get('display')
    if display in ('windowed', 'fullscreen'):
        arguments.append('-' + display)
    return arguments


def direct_launch(state, layout, app_id, action, settings):
    game = layout['games'][app_id]
    exe = Path(game['exe'])
    runner = state / 'current/run'
    runtime = Path(layout['runtime']) if layout.get('runtime') else None
    proton = Path(layout['proton']) if layout.get('proton') else None
    if not runner.is_file() or runtime is None or proton is None:
        raise ValueError('Set up the profile and install Valve Proton 11.0 and Steam Linux Runtime 4.')
    if not runtime.is_file() or not (proton / 'proton').is_file():
        raise ValueError('Steam is missing the Proton tool or its Linux Runtime. Install them in Steam.')
    prefix = Path(game['prefix'])
    prefix.mkdir(mode=0o700, parents=True, exist_ok=True)
    manual = game.get('source') == 'manual'
    steam_id = '0' if manual else app_id
    install = exe.parent if manual else exe.parents[len(Path(GAME_EXECUTABLES[app_id]).parts) - 1]
    env = os.environ.copy()
    env.update(STEAM_COMPAT_CLIENT_INSTALL_PATH=layout['steam'], STEAM_COMPAT_DATA_PATH=str(prefix),
               STEAM_COMPAT_INSTALL_PATH=str(install), STEAM_COMPAT_TOOL_PATHS=f'{proton}:{runtime.parent}',
               SteamAppId=steam_id, SteamGameId=steam_id)
    arguments = game_arguments(app_id, action, settings)
    command = [str(runner), str(runtime), '--verb=run', '--', str(proton / 'proton'),
               'run', str(exe), *arguments]
    with (state / f'direct-{app_id}.log').open('w') as log:
        launched = subprocess.Popen(command, cwd=exe.parent, env=env, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        result = launched.wait(timeout=2)
    except subprocess.TimeoutExpired:
        return
    if result:
        raise RuntimeError(f'{game["name"]} could not start. See the launch log in the setup folder.')


def launch_game(state, layout, app_id, action, settings):
    game = layout['games'][app_id]
    if game.get('source') == 'steam' and (steam := shutil.which('steam')):
        via_steam = action == 'play' or (app_id == BORDERLANDS and action == 'benchmark')
        if via_steam and enabled_in_steam(Path(layout['steam']), state, app_id):
            arguments = game_arguments(app_id, action, settings)
            subprocess.Popen([steam, '-applaunch', app_id, *arguments], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return
        if not steam_running():
            subprocess.Popen([steam, '-silent'], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            deadline = monotonic() + 20
            while not steam_running() and monotonic() < deadline:
                sleep(0.25)
            if not steam_running():
                raise RuntimeError('Steam did not start. Open Steam and sign in before playing.')
    direct_launch(state, layout, app_id, action, settings)
