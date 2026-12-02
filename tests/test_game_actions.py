from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'installer'))
import GameActions as actions


class GameActionsTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.exe = self.root / 'Space in Game/Binaries/Win32/Alice.exe'
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        self.proton = self.root / 'Proton 11.0'
        self.proton.mkdir()
        (self.proton / 'proton').touch()
        self.runtime = self.root / '_v2-entry-point'
        self.runtime.touch()
        (self.root / 'current').mkdir()
        (self.root / 'current/run').touch()
        self.game = dict(exe=str(self.exe), prefix=str(self.root / 'manual-prefix'),
                         source='manual', name='Alice')
        self.layout = dict(steam=str(self.root), runtime=str(self.runtime), proton=str(self.proton),
                           games={'19680': self.game})

    def test_manual_play_uses_correct_executable_and_separate_prefix(self):
        with patch.object(actions.subprocess,'Popen') as launch:
            launch.return_value.wait.side_effect = subprocess.TimeoutExpired('run',2)
            actions.launch_game(self.root, self.layout, '19680', 'play', {})
        self.assertEqual(launch.call_args.args[0][-2:], ['run', str(self.exe)])
        self.assertEqual(launch.call_args.kwargs['cwd'], self.exe.parent)
        env = launch.call_args.kwargs['env']
        self.assertEqual(env['SteamAppId'], '0')
        self.assertEqual(env['STEAM_COMPAT_DATA_PATH'], self.game['prefix'])
        self.assertTrue(Path(self.game['prefix']).is_dir())

    def test_enabled_steam_game_routes_through_steam_client(self):
        self.game['source'] = 'steam'
        with (patch.object(actions.shutil, 'which', return_value='/usr/bin/steam'),
              patch.object(actions, 'enabled_in_steam', return_value=True),
              patch.object(actions.subprocess, 'Popen') as launch):
            actions.launch_game(self.root, self.layout, '19680', 'play', {})
        self.assertEqual(launch.call_args.args[0], ['/usr/bin/steam', '-applaunch', '19680'])

    def test_borderlands_benchmark_opens_the_game_map(self):
        self.assertEqual(actions.game_arguments('49520', 'benchmark', {}),
                         ['Benchmark', '-benchmark', '-nostartupmovies', '-forcelogflush'])

    def test_borderlands_benchmark_uses_steam_when_enabled(self):
        self.game['source'] = 'steam'
        self.layout['games']['49520'] = self.game
        with (patch.object(actions.shutil, 'which', return_value='/usr/bin/steam'),
              patch.object(actions, 'enabled_in_steam', return_value=True),
              patch.object(actions.subprocess, 'Popen') as launch):
            actions.launch_game(self.root, self.layout, '49520', 'benchmark', {})
        self.assertEqual(launch.call_args.args[0], [
            '/usr/bin/steam', '-applaunch', '49520',
            'Benchmark', '-benchmark', '-nostartupmovies', '-forcelogflush',
        ])

    def test_batman_settings_and_benchmark_args(self):
        self.assertEqual(actions.game_arguments('35140', 'play-settings',
                                               {'resolution':'1280x720','display':'windowed'}),
                         ['-ResX=1280','-ResY=720','-windowed'])
        args = actions.game_arguments('35140','benchmark',{})
        self.assertIn('Max_A1_PhysX',args[0])
        self.assertIn('?Causeevent=PlayCam',args[0])
        with self.assertRaisesRegex(ValueError,'Batman only'):
            actions.game_arguments('19680','benchmark',{})
