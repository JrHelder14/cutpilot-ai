import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import youtube_provider as yt
import main


class YouTubeTests(unittest.TestCase):
    def test_supported_links(self):
        for url in ('https://youtube.com/watch?v=abcdefghijk', 'https://youtu.be/abcdefghijk',
                    'https://www.youtube.com/live/abcdefghijk', 'https://youtube.com/shorts/abcdefghijk'):
            self.assertEqual(yt.parse_url(url)['id'], 'abcdefghijk')
        self.assertEqual(yt.parse_url('https://youtube.com/@canal')['kind'], 'channel')

    def test_invalid_links(self):
        for url in ('https://youtube.com.evil.test/watch?v=abcdefghijk', 'http://youtu.be/abcdefghijk',
                    'https://youtube.com/watch?v=bad', 'https://user@youtube.com/watch?v=abcdefghijk',
                    'https://youtube.com/watch?v=abcdefghijk&v=zzzzzzzzzzz'):
            with self.subTest(url=url), self.assertRaises(ValueError): yt.parse_url(url)

    def test_states_and_credentials_header(self):
        parsed = yt.parse_url('https://youtu.be/abcdefghijk')
        for snippet, live, expected in [({'liveBroadcastContent': 'live'}, {}, 'live'),
                                        ({'liveBroadcastContent': 'upcoming'}, {}, 'upcoming'),
                                        ({'liveBroadcastContent': 'none'}, {'actualEndTime': 'now'}, 'ended'),
                                        ({'liveBroadcastContent': 'none'}, None, 'published')]:
            item = {'id':'abcdefghijk', 'snippet':snippet, 'contentDetails':{'duration':'PT3M'}}
            if live is not None: item['liveStreamingDetails'] = live
            def opener(request, timeout):
                self.assertNotIn('secret', request.full_url)
                self.assertEqual(request.get_header('X-goog-api-key'), 'secret')
                return io.BytesIO(json.dumps({'items':[item]}).encode())
            self.assertEqual(yt.get_metadata(parsed, 'secret', opener)['state'], expected)

    def test_unavailable_and_channel(self):
        parsed = yt.parse_url('https://youtube.com/@canal')
        with self.assertRaisesRegex(ValueError, 'indisponível'):
            yt.get_metadata(parsed, 'key', lambda req, timeout: io.BytesIO(b'{"items":[]}'))
        response = {'items':[{'id':'UC123', 'snippet':{'title':'Canal'}}]}
        result = yt.get_metadata(parsed, 'key', lambda req, timeout: io.BytesIO(json.dumps(response).encode()))
        self.assertEqual((result['state'], result['channel_id']), ('channel','UC123'))

    def test_missing_key_and_launcher(self):
        with self.assertRaisesRegex(ValueError, 'YOUTUBE_API_KEY'):
            yt.get_metadata(yt.parse_url('https://youtu.be/abcdefghijk'), '')
        with patch('sys.argv', ['main.py','https://youtu.be/abcdefghijk']), patch.dict('os.environ', {}, clear=True):
            self.assertEqual(main.main(), 0)

    def test_inbox_stability_and_hash_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); folder = root / 'inbox'; folder.mkdir()
            (folder / 'a.mp4').write_bytes(b'identical')
            (folder / 'b.mp4').write_bytes(b'identical')
            args = type('Args', (), {'interval':60})()
            with patch.object(main, 'ROOT', root), patch.object(main, 'process_file', return_value=0) as process, \
                 patch.object(main.time, 'sleep', side_effect=[None, KeyboardInterrupt]):
                self.assertEqual(main.watch_inbox(folder, args), 0)
                self.assertEqual(process.call_count, 1)
            self.assertTrue((folder / 'a.mp4').exists())


if __name__ == '__main__': unittest.main()
