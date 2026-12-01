import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import youtube_acquisition
import youtube_provider as yt

VIDEO='abcdefghijk'
META={'id':VIDEO,'title':'Amostra','channel':'Canal','duration_iso8601':'PT1M10S','state':'published'}


class YouTubeAcquisitionTests(unittest.TestCase):
    def test_default_policy_blocks_without_downloader(self):
        with tempfile.TemporaryDirectory() as folder, patch('yt_dlp.YoutubeDL') as downloader:
            with self.assertRaisesRegex(ValueError, 'desabilitada'):
                youtube_acquisition.acquire(yt.parse_single_video('https://youtu.be/'+VIDEO),META,folder)
            downloader.assert_not_called()

    def test_strict_links_and_recording_states(self):
        for url in ('https://youtube.com/watch?v=abcdefghijk&list=abc','https://youtu.be/abcdefghijk?list=abc',
                    'https://youtube.com/@canal','https://youtube.com.evil.test/watch?v=abcdefghijk'):
            with self.subTest(url=url), self.assertRaises(ValueError): yt.parse_single_video(url)
        parsed=yt.parse_single_video('https://youtu.be/abcdefghijk?t=12')
        self.assertEqual(parsed['url'],'https://www.youtube.com/watch?v=abcdefghijk')
        self.assertEqual(yt.validate_recording(META),70)
        for state in ('live','upcoming','unknown'):
            with self.assertRaises(ValueError): yt.validate_recording({**META,'state':state})

    @patch('source_policy.require_youtube_acquisition')
    def test_download_reuse_and_restrictions(self, _policy):
        class Downloader:
            calls=0
            def __init__(self,options): self.options=options
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def extract_info(self,url,download):
                self.assertions()
                return {'id':VIDEO,'live_status':'not_live'}
            def assertions(self):
                assert self.options['js_runtimes']=={} and self.options['remote_components']==[]
                assert 'cookiefile' not in self.options and self.options['proxy']==''
                assert 'has_drm!=true' in self.options['format']
            def process_ie_result(self,info,download):
                Downloader.calls+=1
                output=Path(self.options['outtmpl'].replace('%(ext)s','mkv'))
                output.write_bytes(b'media')
                self.options['progress_hooks'][0]({'status':'downloading','downloaded_bytes':5,'total_bytes':5})
        result=type('Probe',(),{'returncode':0,'stdout':json.dumps({'streams':[{'codec_type':'video'},{'codec_type':'audio'}]})})()
        with tempfile.TemporaryDirectory() as folder,patch('yt_dlp.YoutubeDL',Downloader),patch('youtube_acquisition.subprocess.run',return_value=result):
            parsed=yt.parse_single_video('https://youtu.be/'+VIDEO)
            path,data=youtube_acquisition.acquire(parsed,META,folder,1)
            self.assertEqual(path.read_bytes(),b'media')
            self.assertEqual(data['url'],parsed['url'])
            self.assertEqual(Path(data['local_path']),path.resolve())
            _,again=youtube_acquisition.acquire(parsed,META,folder,1)
            self.assertTrue(again['reused']); self.assertEqual(Downloader.calls,1)
            with self.assertRaisesRegex(ValueError,'divergem'):
                youtube_acquisition.acquire(parsed,{**META,'title':'Mudou'},folder,1)

    def test_ended_or_offline_is_required_before_download(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                youtube_acquisition.acquire(yt.parse_single_video('https://youtu.be/'+VIDEO),{**META,'state':'live'},folder)

    @patch('source_policy.require_youtube_acquisition')
    def test_live_rechecked_by_extractor(self, _policy):
        class LiveDownloader:
            def __init__(self,options): pass
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def extract_info(self,url,download): return {'id':VIDEO,'live_status':'is_live','is_live':True}
            def process_ie_result(self,*args,**kwargs): raise AssertionError('Download não deve ocorrer')
        with tempfile.TemporaryDirectory() as folder,patch('yt_dlp.YoutubeDL',LiveDownloader):
            with self.assertRaisesRegex(ValueError,'Live em andamento'):
                youtube_acquisition.acquire(yt.parse_single_video('https://youtu.be/'+VIDEO),META,folder)

    @patch('source_policy.require_youtube_acquisition')
    def test_missing_formats_has_actionable_error(self, _policy):
        from yt_dlp.utils import DownloadError
        class NoFormats:
            def __init__(self,options): pass
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def extract_info(self,url,download): raise DownloadError('Requested format is not available')
        with tempfile.TemporaryDirectory() as folder,patch('yt_dlp.YoutubeDL',NoFormats):
            with self.assertRaisesRegex(ValueError,'desafios JavaScript'):
                youtube_acquisition.acquire(yt.parse_single_video('https://youtu.be/'+VIDEO),META,folder)


if __name__=='__main__': unittest.main()
