import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import elevenlabs_voice as voice


class ElevenLabsTests(unittest.TestCase):
    def test_account_info_does_not_return_secrets(self):
        class Response:
            def __init__(self,data): self.data=data
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,n): return json.dumps(self.data).encode()
        with patch.dict('os.environ',{'ELEVENLABS_API_KEY':'test-secret'}),patch('elevenlabs_voice.build_opener') as opener:
            opener.return_value.open.side_effect=[Response({'character_count':10,'character_limit':100,'max_credit_limit_extension':0}),Response([{'model_id':'eleven_v3','model_rates':{'character_cost_multiplier':1}}])]
            result=voice.account_info()
            self.assertEqual(result['used'],10); self.assertEqual(result['model_multiplier'],1)
            self.assertNotIn('test-secret',str(result))
    def alignment(self,text):
        return {'characters':list(text),'character_start_times_seconds':[i*.1 for i in range(len(text))],
                'character_end_times_seconds':[(i+1)*.1 for i in range(len(text))]}
    def test_words_preserve_text_and_adjust_speed(self):
        words=voice.words_from_alignment('Olá mundo!',self.alignment('Olá mundo!'),2)
        self.assertEqual([x['text'] for x in words],['Olá','mundo!'])
        self.assertAlmostEqual(words[1]['start'],.2)
        with self.assertRaises(ValueError): voice.words_from_alignment('Outro',self.alignment('texto'))
    def test_no_request_without_confirmation_and_cache(self):
        text='Olá'; alignment=self.alignment(text)
        payload=json.dumps({'audio_base64':base64.b64encode(b'audio').decode(),'alignment':alignment}).encode()
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,n): return payload
        with tempfile.TemporaryDirectory() as tmp,patch.dict('os.environ',{'ELEVENLABS_API_KEY':'test-secret'}),patch('elevenlabs_voice.build_opener') as opener:
            opener.return_value.open.return_value=Response()
            with self.assertRaises(ValueError): voice.generate(text,'voice',tmp)
            opener.assert_not_called()
            audio,_,cached=voice.generate(text,'voice',tmp,True,10)
            self.assertFalse(cached); self.assertEqual(audio.read_bytes(),b'audio')
            self.assertTrue(voice.generate(text,'voice',tmp)[2]); self.assertEqual(opener.return_value.open.call_count,1)
            with self.assertRaises(ValueError): voice.generate(text,'other',tmp,True,2)
            self.assertEqual(opener.return_value.open.call_count,1)

if __name__=='__main__': unittest.main()
