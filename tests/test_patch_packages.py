import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
INSTALLER_DIR = REPO / 'installer'
sys.path.insert(0, str(INSTALLER_DIR))

from PatchPackages import discover_patch_options, discover_patches, validate_selection
import NvidiaPackages


SPEC = importlib.util.spec_from_file_location('installer', INSTALLER_DIR / 'Install-DeckPhysics.py')
INSTALLER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSTALLER)


class PatchPackagesTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.folder = self.root / 'patches'
        self.games = {'35140': {'exe': 'game.exe', 'prefix': 'game-prefix'},
                      '19680': {'exe': 'other.exe', 'prefix': 'other-prefix'}}

    def make_patch(self, folder, app_id, patch_id, files=None, **settings):
        path = self.folder / folder / f'{patch_id}.deckphysx.zip'
        path.parent.mkdir(parents=True, exist_ok=True)
        manifest = dict(format=1, app_id=app_id, id=patch_id, title=patch_id,
                        description='Test patch', **settings)
        with ZipFile(path, 'w') as archive:
            archive.writestr('patch.json', json.dumps(manifest))
            for name, content in (files or {}).items():
                archive.writestr(name, content)
        return path

    def test_local_copy_is_scoped_to_the_game_and_exact_content(self):
        cache = self.root / 'downloads'
        for app in self.games:
            local = self.make_patch(app, app, 'example')
            target = cache / app / 'current' / local.name
            target.parent.mkdir(parents=True)
            self.make_patch('incoming', app, 'example', details='cached').rename(target)
        chosen, others, issues = discover_patch_options(self.folder, self.games, cache)
        self.assertFalse(issues)
        self.assertEqual(len(others), 2)
        key = '35140:example'
        self.assertEqual(chosen[key].details, 'cached')
        preferred = {key: others[key].sha256}
        picked, alternatives, _ = discover_patch_options(self.folder, self.games, cache, preferred)
        self.assertEqual(picked[key], others[key])
        self.assertEqual(alternatives[key], chosen[key])
        self.assertEqual(picked['19680:example'], chosen['19680:example'])
        self.make_patch('35140', '35140', 'example', details='changed')
        picked, _, _ = discover_patch_options(self.folder, self.games, cache, preferred)
        self.assertEqual(picked[key], chosen[key])
        others[key].path.write_bytes(chosen[key].path.read_bytes())
        _, options, _ = discover_patch_options(self.folder, self.games, cache)
        self.assertNotIn(key, options)

    def test_only_selected_patches_are_installed_for_each_game(self):
        self.make_patch('alice', '19680', 'example', environment={'EXAMPLE': 'alice'},
                        details='First line.\nSecond line.')
        self.make_patch('renamed-batman-folder', '35140', 'example', {
            'files/prepare.py': 'from pathlib import Path\nimport sys\n'
                                'Path("generated").write_text(sys.argv[1])\n',
        }, prepare='prepare.py', file_environment={'EXAMPLE': 'generated'})
        patches, issues = discover_patches(self.folder, self.games)
        self.assertEqual(issues, [])
        self.assertEqual(set(patches), {'35140:example', '19680:example'})
        self.assertEqual(patches['19680:example'].details, 'First line.\nSecond line.')
        self.assertEqual(patches['35140:example'].details, '')

        state = self.root / 'state'
        state.mkdir()
        bundle = self.root / 'bundle'
        (bundle / 'runtime').mkdir(parents=True)
        (bundle / 'installer').mkdir()
        launcher = bundle / 'installer/run'
        launcher.write_bytes((INSTALLER_DIR / 'run').read_bytes())
        for selected in ([], [patches['35140:example']], []):
            layout = {'games': {app_id: dict(game) for app_id, game in self.games.items()}}
            launch = INSTALLER.install_release(bundle, state, layout, None, {}, selected)
            self.assertEqual(launch, state / 'current/run')
            self.assertEqual(launch.read_bytes(), launcher.read_bytes())
            runtime = state / 'current' / INSTALLER.RUNTIME_DIR
            installed = json.loads((runtime / 'steam-layout.json').read_text())['games']
            generated = runtime / 'patches/35140/example/generated'
            self.assertEqual(generated.is_file(), bool(selected))
            self.assertEqual(bool(installed['35140'].get('patches')), bool(selected))
            self.assertNotIn('patches', installed['19680'])
            if selected:
                self.assertEqual(generated.read_text(), 'game-prefix')

    def test_installing_one_game_preserves_the_other_game_and_its_files(self):
        self.make_patch('batman', '35140', 'generated', {
            'files/prepare.py': 'from pathlib import Path\n'
                                'assert not Path("prepared").exists()\n'
                                'Path("prepared").write_text("Batman payload")\n',
        }, prepare='prepare.py', file_environment={'EXAMPLE': 'prepared'})
        self.make_patch('alice', '19680', 'settings', environment={'EXAMPLE': 'alice'})
        patches, issues = discover_patches(self.folder, self.games)
        self.assertFalse(issues)
        state = self.root / 'state'
        state.mkdir()
        bundle = self.root / 'bundle'
        (bundle / 'runtime').mkdir(parents=True)
        (bundle / 'installer').mkdir()
        (bundle / 'installer/run').touch()
        dll = self.root / 'test.dll'
        dll.write_bytes(b'verified Alice runtime')

        def install(app_id, selected=(), alice=None, **options):
            layout = {'games': {app_id: dict(self.games[app_id], launch_options=options)}}
            INSTALLER.install_release(bundle, state, layout, alice, {}, selected)
            release = state / 'current'
            return INSTALLER.read_installed_layout(release)['games']

        first = install('35140', [patches['35140:generated']], show_fps=False)
        self.assertEqual(set(first), {'35140'})
        batman_payload = state / 'current' / INSTALLER.RUNTIME_DIR / 'patches/35140/generated/prepared'
        batman_payload.write_text('retained payload')
        second = install('19680', [patches['19680:settings']], {'test.dll': dll}, show_fps=True)
        self.assertEqual(second['35140'], first['35140'])
        self.assertEqual(batman_payload.read_text(), 'retained payload')
        self.assertEqual(second['19680']['patches'][0]['id'], 'settings')

        third = install('35140', show_fps=True)
        self.assertEqual(third['19680'], second['19680'])
        self.assertEqual((state / 'current/deck-runtime/input/test.dll').read_bytes(), dll.read_bytes())
        self.assertEqual(third['35140']['launch_options'], {'show_fps': True})
        self.assertFalse(batman_payload.exists())

    def test_update_preserves_release_when_an_existing_profile_needs_another_runtime(self):
        state = self.root / 'state'
        installed = state / 'old-release' / INSTALLER.RUNTIME_DIR
        installed.mkdir(parents=True)
        (state / 'current').symlink_to('old-release')
        (installed / 'steam-layout.json').write_text(json.dumps({'games': {
            '35140': dict(self.games['35140'], name='Batman', patches=[
                {'environment': {'DECK_PHYSICS_RRB_NATIVE': '1'}},
            ]),
        }}))
        layout = {'games': {'19680': self.games['19680']}}
        with self.assertRaisesRegex(ValueError, 'Batman needs runtime components'):
            INSTALLER.install_release(self.root / 'public-bundle', state, layout, None, {}, [])
        self.assertEqual((state / 'current').resolve(), state / 'old-release')

    def test_game_titles_use_the_steam_library_name_with_a_fallback(self):
        steam = self.root / 'Steam'
        library = steam / 'steamapps'
        runtime = library / 'common/SteamLinuxRuntime_4'
        runtime.mkdir(parents=True)
        (runtime / '_v2-entry-point').touch()
        (library / 'libraryfolders.vdf').write_text('"libraryfolders"\n{\n}\n')
        proton = library / 'common/Proton 11.0'
        proton.mkdir()
        (proton / 'proton').touch()
        (proton / 'version').write_text('updated build with a new Wine ABI')
        for app_id, (_, exe_path) in INSTALLER.GAMES.items():
            exe = library / 'common' / app_id / exe_path
            exe.parent.mkdir(parents=True)
            exe.touch()
            (library / f'appmanifest_{app_id}.acf').write_text(f'"installdir" "{app_id}"\n')
        with (library / 'appmanifest_35140.acf').open('a') as manifest:
            manifest.write('"name" "Batman: Arkham Asylum (Steam library title)"\n')

        apps, layout = INSTALLER.discover(steam)
        self.assertEqual(INSTALLER.discover_runtime(apps)['proton'], str(proton.resolve()))
        self.assertEqual(layout['games']['35140']['name'], 'Batman: Arkham Asylum (Steam library title)')
        self.assertEqual(layout['games']['19680']['name'], 'Alice: Madness Returns')
        self.assertTrue(all(game['source'] == 'steam' for game in layout['games'].values()))

    def test_replacements_reject_traversal_and_conflicting_targets(self):
        entry = {'root': 'game', 'target': 'test.dll', 'source': 'generated/test.dll',
                 'original_sha256': hashlib.sha256(b'original').hexdigest()}
        files = {'files/generated/test.dll': b'replacement'}
        self.make_patch('alice', '19680', 'first', files, replacements=[entry])
        self.make_patch('alice', '19680', 'second', files,
                        replacements=[{**entry, 'target': 'TEST.dll'}])
        self.make_patch('alice', '19680', 'unsafe', files,
                        replacements=[{**entry, 'target': '../test.dll'}])
        patches, issues = discover_patches(self.folder, self.games)
        self.assertEqual(len(issues), 1)
        self.assertIn('Invalid patch replacement', issues[0])
        with self.assertRaisesRegex(ValueError, 'replaces the same file'):
            validate_selection(patches, set(patches))

    def test_missing_dependency_and_conflicting_variables_are_rejected(self):
        self.make_patch('batman', '35140', 'base', environment={'SETTING': '1'})
        self.make_patch('batman', '35140', 'child', requires=['base'])
        self.make_patch('batman', '35140', 'conflict', environment={'SETTING': '2'})
        patches, issues = discover_patches(self.folder, self.games)
        self.assertEqual(issues, [])
        with self.assertRaisesRegex(ValueError, 'requires base'):
            validate_selection(patches, {'35140:child'})
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            validate_selection(patches, {'35140:base', '35140:conflict'})
        validate_selection(patches, {'35140:base', '35140:child'})

    def test_batman_package_check_only_applies_to_selected_patches_that_need_it(self):
        self.make_patch('batman', '35140', 'legacy', {'files/prepare.py': ''}, prepare='prepare.py')
        self.make_patch('batman', '35140', 'standalone', {'files/prepare.py': ''},
                        prepare='prepare.py', requires_nvidia_physx=False)
        layout = {'games': {'35140': self.games['35140']}}
        patches, issues = discover_patches(self.folder, layout['games'])
        self.assertFalse(issues)
        self.assertTrue(patches['35140:legacy'].requires_nvidia_physx)
        selected = [patches['35140:standalone']]
        with patch.object(INSTALLER, 'batman_has_physx') as check:
            self.assertEqual(INSTALLER.prepare_physx([], layout, self.root, self.root, selected),
                             (None, selected, False))
        check.assert_not_called()

    def test_skipping_shared_package_keeps_batman_and_its_independent_patches(self):
        self.make_patch('batman', '35140', 'base', requires_nvidia_physx=True)
        self.make_patch('batman', '35140', 'dependent', requires=['base'])
        self.make_patch('batman', '35140', 'indirect', requires=['dependent'])
        self.make_patch('batman', '35140', 'standalone')
        patches, issues = discover_patches(self.folder, self.games)
        self.assertFalse(issues)
        layout = {'games': self.games.copy()}
        with patch.object(INSTALLER, 'find_physx_package', return_value=None) as find:
            alice, selected, skipped = INSTALLER.prepare_physx(
                [], layout, self.root, self.root, list(patches.values()))
        find.assert_called_once_with(self.root)
        self.assertIsNone(alice)
        self.assertTrue(skipped)
        self.assertEqual(selected, [patches['35140:standalone']])
        self.assertEqual(set(layout['games']), {'35140'})

    def test_one_package_sets_up_both_games_when_needed(self):
        self.make_patch('batman', '35140', 'package', requires_nvidia_physx=True)
        patches, issues = discover_patches(self.folder, self.games)
        self.assertFalse(issues)
        selected = list(patches.values())
        layout = {'games': self.games.copy()}
        archive = self.root / 'nvidia.exe'
        alice = {'example.dll': self.root / 'example.dll'}
        with (patch.object(INSTALLER, 'find_physx_package', return_value=archive) as find,
              patch.object(INSTALLER, 'accept_nvidia_terms', return_value=True) as terms,
              patch.object(INSTALLER, 'extract_profile_files', return_value=alice) as extract,
              patch.object(INSTALLER, 'install_batman_physx') as install):
            self.assertEqual(INSTALLER.prepare_physx([], layout, self.root, self.root, selected),
                             (alice, selected, False))
        find.assert_called_once_with(self.root)
        terms.assert_called_once_with(archive, self.root)
        extract.assert_called_once_with(archive, self.root, INSTALLER.ALICE_FILES)
        install.assert_called_once_with(archive, layout, Path('game-prefix'), self.root)
        self.assertEqual(set(layout['games']), {'35140', '19680'})

    def test_arkham_city_installs_cached_package_into_its_prefix(self):
        game_id = '200260'
        self.make_patch('city', game_id, 'performance', requires_nvidia_physx=True)
        prefix = self.root / 'city-prefix'
        layout = {'games': {game_id: {'prefix': str(prefix)}}}
        patches, issues = discover_patches(self.folder, layout['games'])
        self.assertFalse(issues)
        selected = list(patches.values())
        archive = self.root / 'nvidia.exe'
        inputs = {'physx-runtime/arkham-city/PhysXCore.dll': self.root / 'verified-core.dll'}
        with (patch.object(INSTALLER, 'find_profile_files', return_value=inputs),
              patch.object(INSTALLER, 'city_has_physx', return_value=False),
              patch.object(INSTALLER, 'find_physx_package', return_value=archive),
              patch.object(INSTALLER, 'accept_nvidia_terms', return_value=True),
              patch.object(INSTALLER, 'install_city_physx') as install):
            self.assertEqual(INSTALLER.prepare_physx([], layout, self.root, self.root, selected),
                             (inputs, selected, False))
        install.assert_called_once_with(archive, layout, prefix, self.root)

    def test_package_step_downloads_once_and_reuses_verified_archive(self):
        cache = self.root / 'shared-cache'
        cache.mkdir()
        archive = cache / INSTALLER.PHYSX_NAME
        data = b'test NVIDIA package'
        archive.write_bytes(b'corrupt cached package')
        with (patch.object(INSTALLER, 'PHYSX_HASH', hashlib.sha256(data).hexdigest()),
              patch.object(INSTALLER, 'PHYSX_SIZE', len(data)),
              patch.object(INSTALLER, 'cache_directory', return_value=cache),
              patch.object(INSTALLER, 'USER_DIR', self.root),
              patch.object(INSTALLER, 'confirm_physx_download', return_value=True) as confirm,
              patch.object(INSTALLER, 'download_physx_with_progress',
                           side_effect=lambda file: file.write_bytes(data)) as download):
            self.assertIsNone(INSTALLER.find_physx_package(self.root))
            INSTALLER.prepare_physx_package(self.root)
            INSTALLER.prepare_physx_package(self.root)
            self.assertEqual(INSTALLER.find_physx_package(self.root), archive)
        confirm.assert_called_once_with(archive)
        download.assert_called_once_with(archive)

    def test_download_reaches_100_only_after_package_verification(self):
        archive = self.root / INSTALLER.PHYSX_NAME
        data = b'test NVIDIA package'
        with (patch.object(INSTALLER, 'PHYSX_SIZE', len(data)),
              patch.object(INSTALLER, 'PHYSX_HASH', hashlib.sha256(data).hexdigest()),
              patch.object(NvidiaPackages, 'urlopen') as open_url):
            for payload in (b'x' * len(data), data):
                response = io.BytesIO(payload)
                response.geturl = lambda: INSTALLER.PHYSX_URL
                response.status = 200
                response.headers = {}
                open_url.return_value = response
                updates = []

                def progress(percent, _message):
                    updates.append((percent, archive.is_file()))

                if payload != data:
                    with self.assertRaisesRegex(RuntimeError, 'does not match'):
                        INSTALLER.download_physx(archive, progress)
                    self.assertEqual(updates, [(95, False), (97, False)])
                    self.assertFalse(archive.exists())
                    self.assertFalse(archive.with_suffix('.exe.part').exists())
                else:
                    INSTALLER.download_physx(archive, progress)
                    self.assertEqual(updates, [(95, False), (97, False), (100, True)])
                    self.assertEqual(archive.read_bytes(), data)

    def test_imports_verified_existing_package_into_shared_cache(self):
        data = b'test NVIDIA package'
        previous = self.root / INSTALLER.PHYSX_NAME
        previous.write_bytes(data)
        destination = self.root / 'shared-cache' / INSTALLER.PHYSX_NAME
        with (patch.object(INSTALLER, 'PHYSX_HASH', hashlib.sha256(data).hexdigest()),
              patch.object(INSTALLER, 'PHYSX_SIZE', len(data)),
              patch.object(INSTALLER, 'cache_directory', return_value=destination.parent),
              patch.object(INSTALLER, 'confirm_physx_download') as confirm):
            INSTALLER.prepare_physx_package(self.root)
            self.assertEqual(INSTALLER.find_physx_package(self.root / 'other-game'), destination)
        confirm.assert_not_called()
        self.assertEqual(destination.read_bytes(), data)
        self.assertEqual(previous.read_bytes(), data)

    def test_unsafe_or_replaced_archives_cannot_be_extracted(self):
        self.make_patch('batman', '35140', 'invalid', {'files/../escape': 'payload'})
        self.make_patch('batman', '35140', 'valid')
        patches, issues = discover_patches(self.folder, self.games)
        self.assertEqual(set(patches), {'35140:valid'})
        self.assertEqual(len(issues), 1)
        self.make_patch('batman', '35140', 'valid', environment={'CHANGED': '1'})
        target = self.root / 'installed'
        with self.assertRaisesRegex(ValueError, 'changed after selection'):
            patches['35140:valid'].install(target, self.games['35140'])
        self.assertFalse(target.exists())
