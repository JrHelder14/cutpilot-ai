import unittest
import editorial


class SilentTests(unittest.TestCase):
    def test_silent_event_is_review_hypothesis(self):
        visuals=[0.0]*40; levels=[100.0]*40
        visuals[15]=.3; levels[15]=500
        found=editorial.silent_candidates(40,2,levels,visuals)
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]['status'],'revisar')
        self.assertIsNone(found[0]['score'])
        self.assertTrue(found[0]['diagnostic_only'])

    def test_motion_alone_is_not_enough(self):
        self.assertEqual(editorial.silent_candidates(30,1,[100]*30,[.4]*30),[])

if __name__=='__main__': unittest.main()
