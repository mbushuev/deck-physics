"""Exercise the two game selectors without Steam, Wine or a GPU."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import bridge_profiles as profiles


class SharedProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / 'backends' / 'deck-physics'
        self.hashes = {}
        for rel in (profiles.DRIVER, *profiles.BRIDGE, *profiles.NATIVE):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(rel.encode())
            self.hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.manifest = self.root / 'sha256.json'
        self.manifest.write_text(json.dumps(self.hashes))
        self.aa = {'id': 'batman-physics-performance', 'environment': {
            profiles.SELECTOR: 'arkham-asylum', profiles.CACHE: '64', profiles.CLEANUP: '1'}}
        self.ac = {'id': 'arkham-city-physics-performance', 'environment': {
            profiles.SELECTOR: 'arkham-city', profiles.CLEANUP: '1'}}

    def launch(self, app, *patches):
        bundle = profiles.select(self.base, app, {'patches': patches})
        mount = []
        env = dict.fromkeys((profiles.SELECTOR, profiles.CLEANUP, profiles.CACHE, profiles.DIGEST), 'stale')
        profiles.configure(bundle, self.base / 'lib64', mount, env)
        if bundle:
            self.assertEqual(mount, ['--ro-bind', str(self.root / profiles.DRIVER),
                                     str(self.base / 'lib64' / profiles.DRIVER)])
        else:
            self.assertEqual((env, mount), ({}, []))
        return env

    def test_isolated_per_game(self):
        aa = self.launch('35140', self.aa)
        ac = self.launch('200260', self.ac)
        self.assertEqual(aa[profiles.SELECTOR], 'arkham-asylum')
        self.assertEqual(aa[profiles.DIGEST], self.hashes[profiles.DRIVER])
        self.assertEqual(aa[profiles.CACHE], '64')
        self.assertEqual(ac[profiles.SELECTOR], 'arkham-city')
        self.assertNotIn(profiles.DIGEST, ac)
        self.assertNotIn(profiles.CACHE, ac)
        self.assertEqual(aa[profiles.CLEANUP], ac[profiles.CLEANUP])
        self.assertEqual(self.launch('35140', self.aa), aa)

    def test_no_enable_by_inheritance_or_unrelated_patch(self):
        for app in ('35140', '200260', '19680', '50130', '49520', 'other'):
            self.assertFalse(self.launch(app, dict(self.aa, id='unrelated')))
        self.assertFalse(self.launch('35140', self.ac))
        self.assertFalse(self.launch('200260', self.aa))
        self.assertFalse(self.launch('35140', self.aa, self.aa))
        self.assertFalse(self.launch('35140', {'id': self.aa['id']}))
        self.aa['environment'][profiles.CACHE] = '8'
        self.assertFalse(self.launch('35140', self.aa))

    def test_cleanup_is_independent(self):
        for mode in ('0', 'true', ' 1', ''):
            self.aa['environment'][profiles.CLEANUP] = mode
            env = self.launch('35140', self.aa, dict(self.ac, id='other'))
            self.assertNotIn(profiles.CLEANUP, env)
            self.assertEqual(env[profiles.CACHE], '64')

    def test_incomplete_or_mixed_bundle_falls_back_atomically(self):
        (self.root / profiles.NATIVE[0]).unlink()
        self.assertFalse(self.launch('35140', self.aa))
        self.assertIn(profiles.CLEANUP, self.launch('200260', self.ac))
        (self.root / profiles.BRIDGE[0]).write_bytes(b'wrong')
        self.assertFalse(self.launch('200260', self.ac))
        self.manifest.write_text('[]')
        self.assertFalse(self.launch('200260', self.ac))
        self.manifest.write_bytes(b'\xff')
        self.assertFalse(self.launch('200260', self.ac))

    def test_reject_symlink_even_for_matching_hash(self):
        pe = self.root / profiles.BRIDGE[0]
        dest = self.base / 'outside'
        pe.rename(dest)
        pe.symlink_to(dest)
        self.assertFalse(self.launch('35140', self.aa))
        self.assertFalse(self.launch('200260', self.ac))

    def test_stage_rejects_the_lab_driver_and_checks_all_components(self):
        from runpy import run_path
        stage = run_path(str(Path(__file__).resolve().parents[1] / 'packaging/Stage-SharedBridge.py'))['stage']
        driver = self.root / profiles.DRIVER
        output = self.base / 'second/backends/deck-physics'
        switches = b'ZLUDA_RRB_TEXTURE_CACHE ZLUDA_ASYNC_TEXTURE_CLEANUP'
        driver.write_bytes(switches + b' LAB_ONLY: unexpected uncached GPU module')
        with self.assertRaisesRegex(ValueError, 'cache-only'):
            stage(driver, self.root, output)
        self.assertFalse(output.exists())
        driver.write_bytes(switches)
        with self.assertRaisesRegex(ValueError, 'ownership'):
            stage(driver, self.root, output)
        (self.root / profiles.NATIVE[0]).write_bytes(b'deck_physics_rrb_owns_texture_v1')
        (self.root / profiles.BRIDGE[0]).write_bytes(
            b'DECK_PHYSICS_PROFILE CITY_EMITTER_POSE DECK_PHYSICS_BATMAN_WORKERS')
        (self.root / profiles.BRIDGE[2]).write_bytes(
            b'DECK_PHYSICS_PROFILE ZLUDA_WINE_CITY_UNUSED_REFERENCE ZLUDA_WINE_RRB_PHASES')
        stage(driver, self.root, output)
        self.assertEqual(profiles.select(self.base / 'second', '35140', {'patches': [self.aa]}).profile,
                         'arkham-asylum')
        with self.assertRaisesRegex(ValueError, 'fresh'):
            stage(driver, self.root, output)
