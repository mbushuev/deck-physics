"""Backend isolation checks. No Steam installation or runtime libraries needed."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import arkham_city as city


class CityBackendTests(unittest.TestCase):
    key = 'ZLUDA_ASYNC_TEXTURE_CLEANUP'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.backend = self.base / 'lib64'
        self.stock = self.backend / 'libcuda.so.1'
        self.stock.parent.mkdir()
        self.stock.write_bytes(b'original')
        self.extra = self.base / 'backends' / 'arkham-city' / self.stock.name
        self.extra.parent.mkdir(parents=True)
        self.extra.write_bytes(b'city')
        self.digest = self.extra.with_name(self.extra.name + '.sha256')
        self.digest.write_text(hashlib.sha256(b'city').hexdigest() + '\n')
        self.request = {'id': city.PATCH_ID, 'environment': {self.key: '1'}}

    def launch(self, app_id, patches, active=False):
        game = {'patches': patches}
        env = {self.key: '1', 'ZLUDA_WINE_BACKEND_PATH': str(self.stock)}
        mount = []
        profile = city.select(self.base, app_id, game)
        city.configure_backend(app_id, profile, game, self.base, self.backend, mount, env)
        self.assertEqual(env.get(self.key), '1' if active else None)
        self.assertEqual(env['ZLUDA_WINE_BACKEND_PATH'], str(self.stock))
        self.assertEqual(mount, ['--ro-bind', str(self.extra), str(self.stock)] if active else [])
        self.assertEqual(self.stock.read_bytes(), b'original')

    def test_only_the_city_patch_owns_the_switch(self):
        self.launch(city.APP_ID, [self.request], active=True)
        foreign = {'id': 'other', 'environment': {self.key: '1'}}
        for app in ('35140', '19680', '50130', '49520', '200260', 'unknown'):
            with self.subTest(app=app):
                self.launch(app, [foreign])
        self.launch(city.APP_ID, [{'id': city.PATCH_ID}, foreign])
        for value in ('0', 'true', ' 1', ''):
            self.launch(city.APP_ID, [{'id': city.PATCH_ID, 'environment': {self.key: value}}])

    def test_missing_or_changed_assets_keep_the_default(self):
        self.extra.write_bytes(b'wrong')
        self.launch(city.APP_ID, [self.request])
        self.extra.write_bytes(b'city')
        self.digest.write_bytes(b'\xff')
        self.launch(city.APP_ID, [self.request])
        self.digest.unlink()
        self.launch(city.APP_ID, [self.request])
        self.extra.unlink()
        self.launch(city.APP_ID, [self.request])

    def test_misplaced_city_patch_is_rejected(self):
        for app in ('35140', '19680', '50130', '49520'):
            with self.assertRaises(ValueError):
                city.select(self.base, app, {'patches': [self.request]})
