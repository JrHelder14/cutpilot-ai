import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class AutopilotWebTests(unittest.TestCase):
    def setUp(self):
        self.client=app.app.test_client(); self.headers={'X-Local-Token':app.TOKEN}

    def post(self,path,data): return self.client.post(path,json=data,headers=self.headers)

    def test_create_rejects_invalid_missing_consent_and_key(self):
        self.assertEqual(self.post('/api/autopilot',{'url':'https://evil.test/x','rights':True,'external':True}).status_code,400)
        self.assertEqual(self.post('/api/autopilot',{'url':'https://youtu.be/ABCDEFGHIJK','rights':False,'external':True}).status_code,400)
        with patch.dict(os.environ,{},clear=True):
            r=self.post('/api/autopilot',{'url':'https://youtu.be/ABCDEFGHIJK','rights':True,'external':True})
        self.assertEqual(r.status_code,400);self.assertIn('desabilitada',r.json['error'])

    def test_create_launches_worker(self):
        with patch.dict(os.environ,{'YOUTUBE_API_KEY':'x','GEMINI_API_KEY':'x','GEMINI_MODEL':'gemini-test'}), \
             patch('app.autopilot.create',return_value='abc'),patch('app.autopilot_launch') as launch:
            r=self.post('/api/autopilot',{'url':'https://example.test/video.mp4','rights':True,'external':True})
        self.assertEqual(r.status_code,202);launch.assert_called_once_with('abc')

    def test_local_source_starts_without_youtube_key(self):
        with tempfile.TemporaryDirectory() as folder:
            media=Path(folder)/'source.mp4';media.write_bytes(b'fixture')
            with patch.dict(os.environ,{'GEMINI_API_KEY':'x','GEMINI_MODEL':'model'},clear=True), \
                 patch('app.autopilot.create',return_value='abc') as create,patch('app.autopilot_launch'):
                r=self.post('/api/autopilot',{'url':str(media),'rights':True,'external':True})
            self.assertEqual(r.status_code,202); create.assert_called_once_with(str(media),True,True)

    def test_local_source_preview_requires_recorded_authorization(self):
        with tempfile.TemporaryDirectory() as folder:
            media=Path(folder)/'source.mp4';media.write_bytes(b'fixture')
            data={'source':str(media),'authorized':True,'source_policy':{'kind':'local'}}
            with patch('app.autopilot.status',return_value={'data':data}):
                response=self.client.get('/api/autopilot/abc/source')
                self.assertEqual(response.status_code,200);response.close()
            data['authorized']=False
            with patch('app.autopilot.status',return_value={'data':data}):
                self.assertEqual(self.client.get('/api/autopilot/abc/source').status_code,404)

    def test_approval_validates_facecam_and_confirmation(self):
        job={'data':{'source':'source.mp4'}}
        data={'script':'Texto','gameplay':[{'start':0,'end':20}], 'speech':[10,20],
              'compositions':[{'start':10,'end':20,'layout':'split_streamer_top'}], 'confirmed':True}
        with patch('app.autopilot.status',return_value=job),patch('app.clipper.duration',return_value=100):
            r=self.post('/api/autopilot/abc/approve',data)
        self.assertEqual(r.status_code,400);self.assertIn('facecam',r.json['error'])

    def test_voice_estimate_binds_exact_approved_text(self):
        job={'stage':'autorizacao_voz','data':{'script':'texto aprovado'}}
        with patch.dict(os.environ,{'ELEVENLABS_VOICE_ID':'voice1'}),patch('app.autopilot.status',return_value=job), \
             patch('app.autopilot.authorize_voice') as authorize:
            r=self.post('/api/autopilot/abc/voice',{'script':'texto alterado','voice_id':'voice1','max_chars':20,'confirmed':True})
        self.assertEqual(r.status_code,400);authorize.assert_not_called()

    def test_uncertain_cannot_continue_or_cancel(self):
        with patch('app.autopilot_launch',side_effect=ValueError('resultado incerto')):
            r=self.post('/api/autopilot/abc/continue',{})
        self.assertEqual(r.status_code,409);self.assertIn('incerto',r.json['error'])

    def test_reject_requires_confirmation(self):
        with patch('app.autopilot.cancel') as cancel:
            r=self.post('/api/autopilot/abc/cancel',{'confirmed':False})
        self.assertEqual(r.status_code,409);cancel.assert_not_called()

    def test_insufficient_voice_budget_is_reported(self):
        job={'stage':'autorizacao_voz','data':{'script':'texto aprovado'}}
        with patch.dict(os.environ,{'ELEVENLABS_VOICE_ID':'voice1','ELEVENLABS_API_KEY':'test'}),patch('app.autopilot.status',return_value=job), \
             patch('app.autopilot.authorize_voice',side_effect=ValueError('Orçamento insuficiente')):
            r=self.post('/api/autopilot/abc/voice',{'script':'texto aprovado','voice_id':'voice1','max_chars':1,'confirmed':True})
        self.assertEqual(r.status_code,400);self.assertIn('insuficiente',r.json['error'])

    def test_approved_voice_starts_only_after_authorization(self):
        job={'stage':'autorizacao_voz','data':{'script':'texto aprovado'}}
        with patch.dict(os.environ,{'ELEVENLABS_VOICE_ID':'voice1','ELEVENLABS_API_KEY':'test'}),patch('app.autopilot.status',return_value=job), \
             patch('app.autopilot.authorize_voice') as authorize,patch('app.autopilot_launch') as launch:
            r=self.post('/api/autopilot/abc/voice',{'script':'texto aprovado','voice_id':'voice1','max_chars':20,'confirmed':True})
        self.assertEqual(r.status_code,202);authorize.assert_called_once_with('abc','voice1',20,True);launch.assert_called_once_with('abc')

    def test_missing_elevenlabs_key_blocks_uncached_request(self):
        job={'stage':'autorizacao_voz','data':{'script':'texto sem cache'}}
        with patch.dict(os.environ,{'ELEVENLABS_VOICE_ID':'voice1'},clear=True),patch('app.autopilot.status',return_value=job), \
             patch('app.autopilot.authorize_voice') as authorize:
            r=self.post('/api/autopilot/abc/voice',{'script':'texto sem cache','voice_id':'voice1','max_chars':20,'confirmed':True})
        self.assertEqual(r.status_code,400);self.assertIn('ELEVENLABS_API_KEY',r.json['error']);authorize.assert_not_called()


if __name__=='__main__': unittest.main()
