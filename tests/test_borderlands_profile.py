from pathlib import Path
import os
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from borderlands import configure_engine, configure_graphics


class BorderlandsProfileTest(unittest.TestCase):
    def test_existing_settings_and_template_version_survive_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game, prefix, work = root/'game', root/'prefix', root/'work'
            exe = game/'Binaries/Win32/Borderlands2.exe'
            template = game/'WillowGame/Config/DefaultEngine.ini'
            template.parent.mkdir(parents=True)
            ini = (b'[SystemSettings]\r\nPhysXLevel=0 ; GPU effects\r\nOtherSetting=42\r\n'
                   b'[FullScreenMovie]\r\n+SkippableMovies=MegaIntro\r\n'
                   b'+ConfirmSkipMovies=MegaIntro\r\n+ConfirmSkipMovies=DifferentMovie\r\n'
                   b'[Other]\r\nPhysXLevel=1\r\n')
            template.write_bytes(ini)
            os.utime(template, (1010000000, 1010000000))
            user = prefix/'pfx/drive_c/users/steamuser/Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
            user.parent.mkdir(parents=True)
            user.write_bytes(ini.replace(b'+', b''))
            work.mkdir()
            mount = []
            configure_engine(exe, prefix, work, mount)
            modified = Path(mount[1])
            self.assertEqual(modified.stat().st_mtime_ns, template.stat().st_mtime_ns)
            self.assertEqual(template.read_bytes(), ini)
            self.assertIn(b'PhysXLevel=2 ; GPU effects', modified.read_bytes())
            self.assertIn(b'SkippableMovies=MegaIntro', user.read_bytes())
            self.assertNotIn(b'ConfirmSkipMovies=MegaIntro', user.read_bytes())
            self.assertIn(b'ConfirmSkipMovies=DifferentMovie', user.read_bytes())
            self.assertIn(b'[Other]\r\nPhysXLevel=1', user.read_bytes())

    def test_performance_patch_removes_inherited_masks_for_both_queues(self):
        env = {
            'DECK_PHYSICS_BORDERLANDS_FULL_GPU': '1',
            'AMD_CU_MASK': '0x3f',
            'HSA_CU_MASK': '0:0-5',
            'ROC_GLOBAL_CU_MASK': '0x3f',
            'DXVK_CONFIG': 'd3d9.maxFrameRate = 60',
        }
        configure_graphics(env)
        self.assertEqual(set(env), {'DXVK_CONFIG'})
        self.assertTrue(env['DXVK_CONFIG'].startswith('d3d9.maxFrameRate = 60;d3d9.customVendorId = 10de'))

    def test_profile_preserves_user_mask_without_performance_patch(self):
        env = {'AMD_CU_MASK': '0x3f'}
        configure_graphics(env)
        self.assertEqual(env['AMD_CU_MASK'], '0x3f')
        self.assertIn('d3d9.customVendorId = 10de', env['DXVK_CONFIG'])
