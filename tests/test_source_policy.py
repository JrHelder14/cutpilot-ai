import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import acquisition
import autopilot
import source_policy


class SourcePolicyTests(unittest.TestCase):
    def test_local_direct_and_denials(self):
        with tempfile.TemporaryDirectory() as tmp:
            media=Path(tmp)/'video.mp4'; media.write_bytes(b'fixture')
            self.assertEqual(source_policy.validate(media,True)['kind'],'local')
            self.assertEqual(source_policy.validate('https://example.org/a.mp4',True)['kind'],'direct')
            for source in (media, 'https://example.org/a.mp4'):
                with self.assertRaises(ValueError): source_policy.validate(source,False)
            for source in ('https://youtu.be/abcdefghijk','https://m.youtube.com/watch?v=abcdefghijk',
                           'https://r1.googlevideo.com/a.mp4','https://youtube-nocookie.com/a.mp4',
                           'https://example.org/a.txt','https://user:pass@example.org/a.mp4',
                           'https://example.org.evil/a',str(Path(tmp)/'missing.mp4')):
                with self.subTest(source=source), self.assertRaises(ValueError): source_policy.validate(source,True)

    def test_previous_youtube_job_blocked_before_external_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'jobs.sqlite'
            ident=autopilot.create('https://example.org/a.mp4',True,True,db)
            job=autopilot.status(ident,db); job['data']['source']='https://youtu.be/abcdefghijk';autopilot.save(job,db)
            with patch('acquisition.acquire') as download:
                with self.assertRaisesRegex(ValueError,'desabilitada'): autopilot.advance(ident,db)
                download.assert_not_called()
            self.assertEqual(autopilot.status(ident,db)['state'],'falha local')

    def test_unavailable_direct_media(self):
        with tempfile.TemporaryDirectory() as tmp, patch('acquisition.build_opener') as opener:
            opener.return_value.open.side_effect=HTTPError('https://example.org/a.mp4',404,'not found',{},None)
            with self.assertRaisesRegex(ValueError,'indisponível'): acquisition.acquire('https://example.org/a.mp4',tmp)


if __name__ == '__main__': unittest.main()
