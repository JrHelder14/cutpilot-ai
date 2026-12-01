import json
from pathlib import Path
import tempfile
import unittest
import io
from unittest.mock import patch

import acquisition


class AcquisitionTests(unittest.TestCase):
    def test_url_validation(self):
        self.assertEqual(acquisition.check_url('https://example.org/video.webm').hostname, 'example.org')
        for value in ('https://youtube.com/watch?v=abcdefghijk', 'https://example.org/live.m3u8',
                      'https://user:pass@example.org/movie.mp4', 'file:///video.mp4'):
            with self.subTest(value=value), self.assertRaises(ValueError): acquisition.check_url(value)

    def test_download_reuse_and_cache_integrity(self):
        class FakeDownloader:
            calls = 0
            headers = {'Content-Length':'5','Content-Type':'video/webm'}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def open(self, request, timeout):
                FakeDownloader.calls += 1
                self.body=io.BytesIO(b'video')
                return self
            def read(self, size): return self.body.read(size)
        with tempfile.TemporaryDirectory() as tmp, patch('acquisition.build_opener', return_value=FakeDownloader()):
            path, data = acquisition.acquire('https://example.org/video.webm', tmp, 1)
            self.assertEqual(path.read_bytes(), b'video')
            _, data = acquisition.acquire('https://example.org/video.webm', tmp, 1)
            self.assertTrue(data['reused'])
            self.assertEqual(FakeDownloader.calls, 1)
            path.write_bytes(b'corrupted')
            with self.assertRaisesRegex(ValueError, 'Cache inconsistente'):
                acquisition.acquire('https://example.org/video.webm', tmp, 1)

    def test_oversized_download_removes_temporary_files(self):
        class TooLarge:
            headers = {'Content-Length':str(2*1024*1024)}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def open(self, request, timeout): return self
        with tempfile.TemporaryDirectory() as tmp, patch('acquisition.build_opener', return_value=TooLarge()):
            with self.assertRaisesRegex(ValueError, 'excede'):
                acquisition.acquire('https://example.org/video.webm', tmp, 1)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_redirect_to_platform_is_not_followed(self):
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as tmp, patch('acquisition.build_opener') as opener:
            opener.return_value.open.side_effect=HTTPError('https://example.org/a.mp4',302,'redirect',{'Location':'https://youtube.com/watch?v=abcdefghijk'},None)
            with self.assertRaisesRegex(ValueError,'Redirecionamento'):
                acquisition.acquire('https://example.org/a.mp4',tmp,1)


if __name__ == '__main__': unittest.main()
