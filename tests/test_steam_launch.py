import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'installer'))
import SteamLaunch as steam_launch


class SteamLaunchTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.steam = root / 'Steam'
        self.state = root / "Deck's Physics"
        self.config = self.steam / 'userdata/23/config/localconfig.vdf'
        self.config.parent.mkdir(parents=True)
        login = self.steam / 'config/loginusers.vdf'
        login.parent.mkdir()
        login.write_text(f'"users" {{ "{steam_launch.STEAM_ID_BASE + 23}" {{ "AutoLogin" "1" }} '
                         f'"{steam_launch.STEAM_ID_BASE + 24}" {{ "AutoLogin" "0" }} }}')
        self.original = 'VAR="quoted" \\local %command% -foo'
        self.sample = ('"UserLocalConfigStore"\n{\n\t"Software" { "valve" { "Steam" { "apps"\n'
                       '\t{\n\t\t"35140"\n\t\t{\n\t\t\t"LaunchOptions" '
                       + steam_launch.quote(self.original)
                       + '\n\t\t}\n\t\t"19680" { "LaunchOptions" "keep me" }\n'
                       '\t\t// leave the rest of the app data alone\n\t}\n} } }\n}\n')
        self.config.write_text(self.sample)
        stopped = patch.object(steam_launch, 'steam_running', return_value=False)
        stopped.start()
        self.addCleanup(stopped.stop)

    def change(self, enable):
        return steam_launch.change_option(self.steam, self.state, '23', '35140', enable)

    def test_exact_restore_of_previous_options(self):
        self.assertEqual(steam_launch.option(self.sample, '35140'), self.original)
        self.assertTrue(self.change(True))
        managed = self.config.read_text()
        self.assertEqual(steam_launch.option(managed, '35140'), steam_launch.wrapper_option(self.state))
        self.assertEqual(steam_launch.option(managed, '19680'), 'keep me')
        self.assertTrue(self.change(True))
        self.assertTrue(self.change(False))
        self.assertEqual(self.config.read_text(), self.sample)

    def test_restore_refuses_to_overwrite_a_manual_change(self):
        self.change(True)
        edited = steam_launch.option(self.config.read_text(), '35140', '-manual')
        self.config.write_text(edited)
        with self.assertRaisesRegex(ValueError, 'edited after setup'):
            self.change(False)
        self.assertEqual(self.config.read_text(), edited)

    def test_restore_preserves_original_keyvalues_escape_spelling(self):
        source = steam_launch.option(self.sample, '35140', r'"-flag\value"', raw=True)
        self.config.write_text(source)
        self.change(True)
        self.change(False)
        self.assertEqual(self.config.read_text(), source)

    def test_can_remove_a_manually_inherited_deck_physics_option(self):
        self.config.write_text(steam_launch.option(self.sample, '35140',
                                                   steam_launch.wrapper_option(self.state)))
        self.assertTrue(self.change(False))
        self.assertIsNone(steam_launch.option(self.config.read_text(), '35140'))
        self.assertEqual(steam_launch.option(self.config.read_text(), '19680'), 'keep me')

    def test_add_and_restore_missing_steam_game_section(self):
        self.config.write_text('"UserLocalConfigStore" { "friends" { "verify" "keep" } }\n')
        self.change(True)
        self.assertEqual(steam_launch.option(self.config.read_text(), '35140'),
                         steam_launch.wrapper_option(self.state))
        self.change(False)
        self.assertIsNone(steam_launch.option(self.config.read_text(), '35140'))
        self.assertIn('"friends" { "verify" "keep" }', self.config.read_text())

    def test_autologin_and_current_account(self):
        with patch.object(steam_launch, 'processes', return_value=[]):
            self.assertEqual(steam_launch.account(self.steam), '23')
        helper = self.state / 'helper'
        helper.mkdir(parents=True)
        (helper / 'cmdline').write_bytes(
            f'steamwebhelper\0--steamid={steam_launch.STEAM_ID_BASE + 24}\0'.encode())
        with patch.object(steam_launch, 'processes', return_value=[helper]):
            self.assertEqual(steam_launch.account(self.steam), '24')

    def test_incomplete_apply_keeps_original_for_next_attempt(self):
        backup = self.state / 'steam-launch-options/23-35140.json'
        backup.parent.mkdir(parents=True)
        backup.write_text(json.dumps({'previous': self.original, 'installed': steam_launch.wrapper_option(self.state)}))
        self.change(True)
        self.change(False)
        self.assertEqual(self.config.read_text(), self.sample)

    def test_running_steam_requires_approval_to_restart(self):
        with (patch.object(steam_launch, 'steam_running', return_value=True),
              patch.object(steam_launch.subprocess, 'Popen') as process):
            with self.assertRaisesRegex(RuntimeError,'Close Steam'):
                steam_launch.configure_steam(self.steam,self.state,'35140',True,False)
        process.assert_not_called()
        self.assertEqual(self.config.read_text(), self.sample)

    def test_approved_restart_uses_clean_shutdown_and_reopens_steam(self):
        with (patch.object(steam_launch, 'steam_running', side_effect=[True,False,False,False]),
              patch.object(steam_launch.shutil, 'which', return_value='/usr/bin/steam'),
              patch.object(steam_launch.subprocess, 'Popen') as process):
            self.assertTrue(steam_launch.configure_steam(self.steam,self.state,'35140',True,True))
        self.assertEqual([call.args[0] for call in process.call_args_list],
                         [['/usr/bin/steam','-shutdown'],['/usr/bin/steam']])


if __name__ == '__main__':
    unittest.main()
