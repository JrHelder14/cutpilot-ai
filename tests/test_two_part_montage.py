import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import two_part_montage
import editing


class MontageValidationTests(unittest.TestCase):
    def test_split_without_band_uses_two_surfaces(self):
        settings=editing.config(layout='split_streamer_top',facecam=[.78,.09,.22,.23])
        settings['split_band']=0
        graph=editing.filter_graph(settings)
        self.assertIn('[face][game]vstack=inputs=2',graph)
        self.assertNotIn('1080x0',graph)

    def test_incomplete_speech_composition_is_rejected_before_render(self):
        alignment = {'characters':['a'], 'character_start_times_seconds':[0], 'character_end_times_seconds':[.5]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'alignment.json'
            import json
            path.write_text(json.dumps(alignment), encoding='utf-8')
            with patch('creator.probe', side_effect=[(100, {'video','audio'}),(1, {'audio'})]), patch('subprocess.run') as run:
                with self.assertRaisesRegex(ValueError, 'cobrir a fala'):
                    two_part_montage.render('source.mp4','voice.mp3',path,
                        [{'start':0,'end':2}], [10,20], [{'start':10,'end':15}], [], tmp)
                run.assert_not_called()

    def test_rejects_missing_facecam_and_short_gameplay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'alignment.json'
            path.write_text('{"characters":["a"],"character_start_times_seconds":[0],"character_end_times_seconds":[0.5]}',encoding='utf-8')
            with patch('creator.probe', side_effect=[(100, {'video','audio'}),(4, {'audio'})]):
                with self.assertRaisesRegex(ValueError, 'não cobre'):
                    two_part_montage.render('source','voice',path,[{'start':0,'end':1}],[10,20],[{'start':10,'end':20}],[],tmp)
            with patch('creator.probe', side_effect=[(100, {'video','audio'}),(1, {'audio'})]):
                with self.assertRaisesRegex(ValueError, 'facecam'):
                    two_part_montage.render('source','voice',path,[{'start':0,'end':2}],[10,20],
                        [{'start':10,'end':20,'layout':'split_streamer_top'}],[],tmp)


if __name__ == '__main__': unittest.main()
