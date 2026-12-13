import hashlib
import io
from pathlib import Path
import runpy
import tarfile
import tempfile
import unittest
from unittest.mock import patch


builder = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'packaging/Build-DeckPhysics.py'))


class RuntimeArchiveTest(unittest.TestCase):
    def unpack(self, names, digest=None):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w:gz') as archive:
            for name in names:
                member = tarfile.TarInfo(name)
                member.size = 3
                if name == 'link':
                    member.type = tarfile.SYMTYPE
                    member.linkname = 'target'
                archive.addfile(member, io.BytesIO(b'abc'))
        payload = data.getvalue()
        record = {'url': 'https://example.org/runtime.tar.gz',
                  'sha256': digest or hashlib.sha256(payload).hexdigest()}
        extract = builder['verified_members']
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                extract.__globals__, urlopen=lambda *a, **k: io.BytesIO(payload)):
            extract(record, Path(tmp), ('bridge/module',))
            return (Path(tmp) / 'bridge/module').read_bytes()

    def test_pinned_file(self):
        self.assertEqual(self.unpack(['bridge/module']), b'abc')

    def test_reject_modified_download(self):
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.unpack(['bridge/module'], '0' * 64)

    def test_reject_missing_duplicate_or_untrusted_files(self):
        for names in ([], ['bridge/module'] * 2, ['link'], ['../unexpected'], ['bridge/module', 'extra']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                self.unpack(names)
