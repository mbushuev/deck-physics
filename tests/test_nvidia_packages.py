import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'installer'))
import NvidiaPackages as packages


URL = 'https://us.download.nvidia.com/test-package.exe'
DATA = b'verified NVIDIA test package'
HASH = hashlib.sha256(DATA).hexdigest()


class Response(io.BytesIO):
    def __init__(self, data, status=200, start=0, url=URL):
        super().__init__(data)
        self.status = status
        self.headers = {}
        self.url = url
        if status == 206:
            self.headers['Content-Range'] = f'bytes {start}-{len(DATA) - 1}/{len(DATA)}'

    def geturl(self):
        return self.url


class NvidiaPackagesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.archive = Path(temp.name) / 'test-package.exe'
        self.partial = self.archive.with_suffix('.exe.part')
        opener = patch.object(packages, 'urlopen')
        self.open = opener.start()
        self.addCleanup(opener.stop)
        delay = patch.object(packages, 'sleep')
        delay.start()
        self.addCleanup(delay.stop)

    def download(self):
        return packages.download_archive(URL, self.archive, len(DATA), HASH, lambda *_: None)

    def ranges(self):
        return [call.args[0].get_header('Range') for call in self.open.call_args_list]

    def assert_verified(self):
        self.assertEqual(self.archive.read_bytes(), DATA)
        self.assertFalse(self.partial.exists())

    def test_resumes_truncated_transfer_and_reuses_cached_archive(self):
        self.open.side_effect = [Response(DATA[:10]), Response(DATA[10:], 206, 10)]
        self.download()
        self.download()
        self.assertEqual(self.ranges(), [None, 'bytes=10-'])
        self.assert_verified()

    def test_retains_partial_after_retries_and_resumes_next_setup(self):
        self.open.side_effect = [Response(DATA[:8]), TimeoutError(), URLError('offline')]
        with self.assertRaisesRegex(RuntimeError, 'Retry setup to resume'):
            self.download()
        self.assertEqual(self.partial.read_bytes(), DATA[:8])
        self.assertFalse(self.archive.exists())
        self.open.side_effect = [Response(DATA[8:], 206, 8)]
        self.download()
        self.assertEqual(self.ranges(), [None, 'bytes=8-', 'bytes=8-', 'bytes=8-'])
        self.assert_verified()

    def test_server_ignoring_range_restarts_without_appending(self):
        self.partial.write_bytes(DATA[:10])
        self.open.return_value = Response(DATA)
        self.download()
        self.assertEqual(self.ranges(), ['bytes=10-'])
        self.assert_verified()

    def test_retries_http_503_and_restarts_after_http_416(self):
        self.partial.write_bytes(DATA[:8])
        self.open.side_effect = [
            HTTPError(URL, 503, 'unavailable', {}, None),
            HTTPError(URL, 416, 'range not satisfiable', {}, None),
            Response(DATA),
        ]
        self.download()
        self.assertEqual(self.ranges(), ['bytes=8-', 'bytes=8-', None])
        self.assert_verified()

    def test_rejects_bad_range_without_damaging_existing_bytes(self):
        self.partial.write_bytes(DATA[:8])
        self.open.return_value = Response(DATA[9:], 206, 9)
        with self.assertRaisesRegex(RuntimeError, 'unexpected download range'):
            self.download()
        self.assertEqual(self.partial.read_bytes(), DATA[:8])
        self.assertFalse(self.archive.exists())

    def test_discards_corrupt_partial_and_retries_from_start(self):
        self.partial.write_bytes(b'xxxxxxxx')
        self.open.side_effect = [Response(DATA[8:], 206, 8), Response(DATA)]
        self.download()
        self.assertEqual(self.ranges(), ['bytes=8-', None])
        self.assert_verified()

    def test_verifies_complete_partial_without_contacting_server(self):
        self.partial.write_bytes(DATA)
        self.download()
        self.open.assert_not_called()
        self.assert_verified()

    def test_permanent_http_error_does_not_retry(self):
        self.open.side_effect = HTTPError(URL, 404, 'missing', {}, None)
        with self.assertRaisesRegex(RuntimeError, 'HTTP 404'):
            self.download()
        self.open.assert_called_once()
        self.assertFalse(self.archive.exists())

    def test_rejects_unexpected_host(self):
        self.open.return_value = Response(DATA, url='https://example.test/test-package.exe')
        with self.assertRaisesRegex(RuntimeError, 'redirected'):
            self.download()
        self.assertFalse(self.archive.exists())


if __name__ == '__main__':
    unittest.main()
