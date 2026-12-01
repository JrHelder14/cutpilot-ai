import tempfile
import unittest
from pathlib import Path
import subprocess
import editing
import clipper
import editorial

class EditingTests(unittest.TestCase):
    def test_hybrid_retains_full_frame_and_larger_subtitles(self):
        settings=editing.config(layout='hybrid')
        graph=editing.filter_graph(settings)
        self.assertIn('[fg]scale=1080:1920:force_original_aspect_ratio=decrease',graph)
        self.assertEqual(settings['font_size'],74)
    def test_config_facecam_validation(self):
        with self.assertRaises(ValueError): editing.config(layout='facecam')
        with self.assertRaises(ValueError): editing.config(layout='reaction',facecam=[.9,.2,.2,.2])
        self.assertEqual(editing.config(layout='facecam',facecam=[0,.1,.3,.3])['layout'],'facecam')
    def test_word_highlighting_and_escaping(self):
        rows=[{'start':0,'end':1,'text':'olá mundo','words':[{'start':0,'end':.5,'text':'olá'},{'start':.5,'end':1,'text':'mundo'}]}]
        text=editing.build_ass(rows,0,1,editing.config())
        self.assertIn(r'{\c&H0000D4FF&}olá',text)
        self.assertIn(r'{\c&H0000D4FF&}mundo',text)
        self.assertEqual(sum(1 for line in text.splitlines() if line.startswith('Dialogue:')),2)
        self.assertNotIn('{evil}',editing.build_ass([{'start':0,'end':1,'text':'{evil}'}],0,1,editing.config()))
    def test_no_word_timestamps_has_no_highlight(self):
        text=editing.build_ass([{'start':0,'end':2,'text':'um dois três quatro'}],0,2,editing.config())
        self.assertNotIn(r'{\c',text)
        self.assertIn('quatro',text)
    def test_score_allows_non_keyword_text_and_no_invented_hook(self):
        text=' '.join('termo'+str(i) for i in range(40))+'.'
        rows=[dict(start=0,end=17,text=text,confidence=-.1)]
        item=editorial.classify(rows,20,1,[500]+[100]*19,[.2]*20)[0]
        self.assertGreater(item['components']['text'],0)
        self.assertGreaterEqual(item['score'],70)
        self.assertEqual(item['status'],'revisar')
        self.assertEqual(item['hook'],'')
        self.assertEqual(item['hook_status'],'revisão humana necessária')
    def test_manual_layouts_render(self):
        src=Path('output/fase_c_en.webm').resolve()
        if not src.exists(): self.skipTest('amostra local ausente')
        with tempfile.TemporaryDirectory(dir='output') as tmp:
            for layout in editing.LAYOUTS:
                target=Path(tmp).resolve()/(layout+'.mp4')
                face=[0,0,.3,.3] if layout in ('facecam','reaction','split_streamer_top','streamer_full') else None
                clipper.render(src,[],0,1,target,'',False,editing.config(layout=layout,facecam=face))
                video=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height','-of','csv=p=0',str(target)],text=True).strip()
                self.assertEqual(video,'1080,1920')
    def test_split_and_fallback(self):
        settings=editing.config(facecam=[.7,.02,.28,.25])
        self.assertEqual(settings['layout'],'split_streamer_top')
        self.assertEqual(settings['font_size'],88)
        graph=editing.filter_graph(settings)
        self.assertIn('crop=1080:998',graph)
        self.assertIn('pad=1080:692',graph)
        self.assertIn('force_original_aspect_ratio=decrease',graph)
        self.assertNotIn('drawbox=',graph)
        self.assertIn('vstack=inputs=3',graph)
        self.assertEqual(editing.config(layout='split_streamer_top')['layout'],'generic')
    def test_split_subtitles_stay_in_band_and_keep_highlight(self):
        settings=editing.config(facecam=[0,0,.3,.3])
        rows=[{'start':0,'end':1,'text':'olá mundo','words':[{'start':0,'end':.5,'text':'olá'},{'start':.5,'end':1,'text':'mundo'}]}]
        ass=editing.build_ass(rows,0,1,settings)
        self.assertIn(r'\pos(540,807)',ass)
        self.assertIn(r'\clip(0,692,1080,922)',ass)
        self.assertIn(r'{\c&H0000D4FF&}olá',ass)
    def test_split_masks_facecam_in_all_positions(self):
        self.assertGreater(editing.gameplay_region([0,.75,.2,.2])[2],0)
        self.assertGreater(editing.gameplay_region([0,0,.2,1])[0],.2)
        with self.assertRaises(ValueError): editing.config(facecam=[0,0,1,1])
    def test_manual_game_region_and_fit(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'edit.json'
            values={'layout':'split_streamer_top','facecam':[0,0,.2,.2], 'game_region':[.3,0,.7,1], 'game_fit':'fit'}
            path.write_text(json.dumps(values),encoding='utf-8')
            graph=editing.filter_graph(editing.config(path))
            self.assertIn('color=0x181818',graph)
            values['game_region']=[0,0,.5,.5]; path.write_text(json.dumps(values),encoding='utf-8')
            with self.assertRaises(ValueError): editing.config(path)
    def test_full_streamer_requires_explicit_region(self):
        with self.assertRaises(ValueError): editing.config(layout='streamer_full')
        self.assertIn('crop=iw*1:ih*1',editing.filter_graph(editing.config(layout='streamer_full',facecam=[0,0,1,1])))
    def test_credit_is_small_and_escaped(self):
        credit=editing.build_credit_ass('Teste {override} \\texto',8)
        self.assertIn('Style: Credit,Arial,28,',credit)
        self.assertNotIn('{override}',credit)
        self.assertIn('0:00:04.00',credit)
    def test_webcam_removed_from_gameplay_real_render(self):
        import numpy as np
        with tempfile.TemporaryDirectory(dir='output') as temp:
            source=Path(temp).resolve()/'source.mp4'; target=Path(temp).resolve()/'split.mp4'
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=blue:s=320x180:r=1:d=1',
                            '-vf','drawbox=x=0:y=0:w=96:h=54:color=red:t=fill','-c:v','libx264','-pix_fmt','yuv420p',str(source)],check=True)
            rows=[{'start':0,'end':1,'text':'olá mundo','words':[{'start':0,'end':.5,'text':'olá'},{'start':.5,'end':1,'text':'mundo'}]}]
            clipper.render(source,rows,0,1,target,'',True,editing.config(facecam=[0,0,.3,.3]))
            raw=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-i',str(target),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
            frame=np.frombuffer(raw,dtype=np.uint8).reshape((1920,1080,3))
            red=(frame[:,:,0]>180)&(frame[:,:,1]<80)&(frame[:,:,2]<80)
            self.assertGreater(int(red[:692].sum()),1000)
            self.assertEqual(int(red[930:].sum()),0)
            self.assertGreater(int((frame[930:,:,2]>180).mean()*100),95)
            band=frame[692:922]
            self.assertGreater(int(((band[:,:,0]>150)&(band[:,:,1]>150)).sum()),100)
    def test_subtitle_outline_and_position_validation(self):
        settings=editing.config(); settings.update(outline=6,margin_v=1000)
        ass=editing.build_ass([],0,1,settings)
        self.assertIn(',1,6,1,2,',ass)
        self.assertIn(',1000,1',ass)

if __name__=='__main__': unittest.main()
