import subprocess
import unittest
from unittest.mock import patch
import visual_review


class VisualTests(unittest.TestCase):
    def test_detects_intervals_without_editorial_claims(self):
        class Result:
            returncode=0
            stderr='black_start:1.2 black_end:2.4 black_duration:1.2\nfreeze_start: 3.5'
        with patch('visual_review.subprocess.run',return_value=Result()):
            result=visual_review.analyze('fake.mp4')
        self.assertEqual(result['black_intervals'],[{'start':1.2,'end':2.4}])
        self.assertEqual(result['freeze_starts'],[3.5])
        self.assertEqual(result['status'],'revisão humana necessária')

    def test_timeout_fallback(self):
        with patch('visual_review.subprocess.run',side_effect=subprocess.TimeoutExpired('ffmpeg',1)):
            self.assertEqual(visual_review.analyze('fake.mp4')['error'],'TimeoutExpired')

if __name__=='__main__': unittest.main()
