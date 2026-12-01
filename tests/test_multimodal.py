import unittest
from unittest.mock import patch
import multimodal


class MultimodalTests(unittest.TestCase):
    def test_timestamps_and_bounds(self):
        self.assertEqual(multimodal.timestamps(0,12,3),[2,6,10])
        for count in (2,6):
            with self.assertRaises(ValueError): multimodal.timestamps(0,12,count)

    def test_failure_does_not_approve(self):
        with patch('multimodal.frames',side_effect=ValueError('falha')):
            result=multimodal.analyze('fake',0,12)
        self.assertEqual(result['status'],'revisão humana necessária')
        self.assertEqual(result['erro'],'ValueError')

if __name__=='__main__': unittest.main()
