import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch
import creator


class CreatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        (self.root/'output').mkdir(); self.source=self.root/'source.mp4'; self.source.touch()
        self.audio=self.root/'voice.wav'; self.audio.touch()
        self.project={'source':str(self.source),'authorized':True,'segments':[{'start':0,'end':5,'text':'Um roteiro próprio.','audio':str(self.audio)}]}
    def tearDown(self): self.tmp.cleanup()
    def test_validation_and_permissions(self):
        self.assertEqual(creator.validate(self.project,inspect_media=False),self.source)
        with self.assertRaises(ValueError): creator.validate({**self.project,'authorized':False},inspect_media=False)
        with self.assertRaises(ValueError): creator.validate({**self.project,'speed':float('nan')},inspect_media=False)
        with self.assertRaises(ValueError): creator.validate({**self.project,'segments':[{'start':0,'end':5,'text':''}]},inspect_media=False)
        self.project['segments'][0]['overlay']={'path':str(self.source),'start':0,'end':1,'mode':'gameplay','authorized':False}
        with self.assertRaisesRegex(ValueError,'autorização'): creator.validate(self.project,inspect_media=False)
    def test_long_voice_rejected_before_ffmpeg_render(self):
        def probe(path): return (10,{'video','audio'}) if Path(path)==self.source else (6,{'audio'})
        with patch.object(creator,'ROOT',self.root),patch.object(creator,'probe',side_effect=probe),patch.object(creator.subprocess,'run') as run:
            with self.assertRaisesRegex(ValueError,'não cabe'): creator.render(self.project)
            run.assert_not_called()
    def test_provider_does_not_interpolate_untrusted_text(self):
        self.assertNotIn('roteiro próprio',creator.SPEECH_COMMAND)
        self.assertIn('[Console]::In.ReadToEnd()',creator.SPEECH_COMMAND)

    def test_whisper_fallback_preserves_words_and_rejects_mismatch(self):
        self.audio.write_bytes(b'audio')
        rows=[{'words':[{'start':0.1,'end':0.5,'text':'ola'},{'start':.5,'end':.9,'text':'mundo'}]}]
        with patch.object(creator,'ROOT',self.root),patch.object(creator.clipper,'transcribe',return_value=rows) as transcribe:
            words=creator.whisper_words(self.audio,'Olá mundo!',2)
            self.assertEqual([w['text'] for w in words],['Olá','mundo!'])
            self.assertAlmostEqual(words[0]['start'],.05)
            creator.whisper_words(self.audio,'Olá mundo!',1); self.assertEqual(transcribe.call_count,1)
            with self.assertRaisesRegex(ValueError,'diverge'): creator.whisper_words(self.audio,'Outro texto',1)

    def test_hook_is_short_and_positioned_at_top(self):
        data=creator.hook_ass('Título {injetado}',2)
        self.assertIn('Style: Hook,Arial,58,',data)
        self.assertIn('0:00:02.00',data)
        self.assertNotIn('{injetado}',data)

    def test_voice_cache_and_provider_validation(self):
        target=self.root/'voice_out.wav'
        def generate(_self,_text,path): Path(path).write_bytes(b'x'*100)
        with patch.object(creator,'ROOT',self.root),patch.object(creator.WindowsVoice,'generate',generate),patch.object(creator,'probe',return_value=(1,{'audio'})):
            creator.generate_voice('teste',target)
            with patch.object(creator.WindowsVoice,'generate',side_effect=AssertionError('cache não usado')):
                creator.generate_voice('teste',target)
            with self.assertRaises(ValueError): creator.generate_voice('teste',target,'inválido')

    def test_real_ffmpeg_with_imported_audio(self):
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=blue:s=320x180:r=30:d=2',
                        '-f','lavfi','-i','sine=frequency=300:duration=2','-c:v','libx264','-c:a','aac',str(self.source)],check=True)
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=700:duration=0.6',str(self.audio)],check=True)
        self.project['segments'][0]['end']=1.8
        self.project['duck']=0
        extra=self.root/'extra.mp4'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s=320x180:r=30:d=1', '-c:v','libx264',str(extra)],check=True)
        self.project['segments'][0]['overlay']={'path':str(extra),'start':.2,'end':1.2,'mode':'gameplay','authorized':True}
        with patch.object(creator,'ROOT',self.root),patch.object(creator.review_queue,'add') as add:
            final=creator.render(self.project)
            duration,streams=creator.probe(final)
            self.assertGreater(duration,1.7); self.assertIn('video',streams); self.assertIn('audio',streams)
            import numpy as np
            raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(final),'-vn','-ar','8000','-ac','1','-f','f32le','-'])
            samples=np.frombuffer(raw,dtype='<f4')
            def energy(frequency,start):
                chunk=samples[int(start*8000):int((start+.25)*8000)]
                return abs(np.dot(chunk,np.exp(-2j*np.pi*frequency*np.arange(len(chunk))/8000)))
            self.assertGreater(energy(700,.15),energy(300,.15)*4)
            self.assertGreater(energy(300,1.0),energy(700,1.0)*4)
            frame=subprocess.check_output(['ffmpeg','-v','error','-ss','0.6','-i',str(final),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
            pixel=np.frombuffer(frame,dtype=np.uint8).reshape(1920,1080,3)[100,100]
            self.assertGreater(int(pixel[0]),int(pixel[2])+100)
            add.assert_called_once()

if __name__=='__main__': unittest.main()
