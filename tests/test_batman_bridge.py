import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'installer'))
from BatmanBridge import FILES, prepare_runtime


def package(path, names):
    with tarfile.open(path, 'w:gz') as archive:
        for name in sorted(names):
            member = tarfile.TarInfo(name)
            member.size = 3
            archive.addfile(member, io.BytesIO(b'elf'))
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    pin = path.parent / 'pin.json'
    pin.write_text(json.dumps({'tag': 'batman-asylum-v1', 'size': len(data), 'sha256': digest}))
    return pin, digest


class BatmanBridgeTests(unittest.TestCase):
    def test_verified_cache_works_without_network(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            nvidia = root / 'nvidia'
            cache = root / 'bridges'
            cache.mkdir()
            archive = root / 'bridge.tar.gz'
            pin, digest = package(archive, FILES)
            archive.rename(cache / f'{digest}-BatmanAsylumBridge.tar.gz')
            target = root / 'runtime'
            with patch('BatmanBridge.cache_directory', return_value=nvidia), patch('BatmanBridge.urlopen') as fetch:
                prepare_runtime(target, pin)
                fetch.assert_not_called()
            self.assertEqual({file.relative_to(target).as_posix() for file in target.rglob('*') if file.is_file()},
                             FILES)

    def test_unexpected_tar_entry_does_not_activate_partial_runtime(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cache = root / 'bridges'
            cache.mkdir()
            archive = root / 'bridge.tar.gz'
            pin, digest = package(archive, FILES | {'../outside'})
            archive.rename(cache / f'{digest}-BatmanAsylumBridge.tar.gz')
            target = root / 'runtime'
            with patch('BatmanBridge.cache_directory', return_value=root / 'nvidia'):
                with self.assertRaisesRegex(ValueError, 'unexpected files'):
                    prepare_runtime(target, pin)
            self.assertFalse(target.exists())
            self.assertFalse((root / 'outside').exists())
