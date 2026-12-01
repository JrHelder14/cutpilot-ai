import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gemini_director as gd
import app
from urllib.error import HTTPError


class GeminiTests(unittest.TestCase):
    def test_diagnostics_distinguish_presend_and_network_failures(self):
        cases=[('extracao_quadros',ValueError('segredo'),False,False),('envio',OSError('segredo'),True,False),('envio',TimeoutError('segredo'),True,False),('envio',HTTPError('https://example.invalid',429,'x',{},None),True,True),('envio',HTTPError('https://example.invalid',503,'x',{},None),True,True),('validacao_resposta',ValueError('segredo'),True,True)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'gemini_marker',Path(tmp)/'state.json'), patch.object(app,'gemini_worker_thread',None):
            client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
            for stage, failure, sent, received in cases:
                app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None,diagnostic=None)
                app.gemini_save('resolved')
                def fail(*args,**kwargs):
                    if sent: kwargs['progress']('envio')
                    if received and stage!='envio': kwargs['progress']('resposta_recebida')
                    kwargs['progress'](stage)
                    raise failure
                with patch.object(gd,'analyze',side_effect=fail):
                    self.assertEqual(client.post('/api/director/gemini',headers=headers,json={'consent':True}).status_code,200)
                    app.gemini_worker_thread.join(5)
                status=client.get('/api/director/gemini').json
                diag=status['diagnostic']
                self.assertEqual((diag['send_started'],diag['response_received']),(sent,received))
                self.assertNotIn('segredo',json.dumps(status))
                self.assertTrue(status['uncertain'])
                if stage=='validacao_resposta': self.assertIn('rejection_reason',diag)
            app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None,diagnostic=None)

    def test_watchdog_blocks_retry_until_worker_stops(self):
        class Worker:
            def is_alive(self): return True
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'gemini_marker',Path(tmp)/'state.json'), patch.object(app,'gemini_worker_thread',Worker()):
            app.gemini_job.update(running=True,result=None,error=None,uncertain=False,started=0)
            client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
            self.assertTrue(client.get('/api/director/gemini').json['uncertain'])
            self.assertEqual(client.post('/api/director/gemini/resolve',headers=headers,json={'confirmed':True}).status_code,409)
            app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None)

    def test_timeout_invalid_response_and_503_are_final(self):
        failures=[TimeoutError(), ValueError('resposta inválida'), HTTPError('https://example.invalid',503,'x',{},None)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'gemini_marker',Path(tmp)/'state.json'), patch.object(app,'gemini_worker_thread',None):
            client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
            for failure in failures:
                app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None)
                app.gemini_save('resolved')
                with patch.object(gd,'analyze',side_effect=failure):
                    self.assertEqual(client.post('/api/director/gemini',headers=headers,json={'consent':True}).status_code,200)
                    app.gemini_worker_thread.join(5)
                status=client.get('/api/director/gemini').json
                self.assertFalse(status['running']); self.assertTrue(status['uncertain']); self.assertTrue(status['error'])
            app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None)

    def test_status_failure_and_interruption_recovery(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'gemini_marker',Path(tmp)/'state.json'), patch.object(app,'gemini_worker_thread',None):
            app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None)
            client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
            self.assertEqual(client.get('/api/director/gemini').status_code,200)
            with patch.object(gd,'analyze',side_effect=HTTPError('https://example.invalid',429,'x',{},None)):
                self.assertEqual(client.post('/api/director/gemini',headers=headers,json={'consent':True}).status_code,200)
                app.gemini_worker_thread.join(5)
            status=client.get('/api/director/gemini').json
            self.assertFalse(status['running']); self.assertTrue(status['uncertain']); self.assertIn('429',status['error'])
            self.assertEqual(client.post('/api/director/gemini',headers=headers,json={'consent':True}).status_code,409)
            self.assertEqual(client.post('/api/director/gemini/resolve',headers=headers,json={'confirmed':True}).status_code,200)
            app.gemini_save('running'); app.gemini_worker_thread=None
            self.assertTrue(client.get('/api/director/gemini').json['uncertain'])
            app.gemini_job.update(running=False,result=None,error=None,uncertain=False,started=None)
    def test_consent_and_key_required(self):
        with self.assertRaises(ValueError): gd.analyze('none',0,1,'',False)
        with patch.dict('os.environ', {'GEMINI_API_KEY':''}):
            with self.assertRaises(ValueError): gd.analyze('none',0,1,'',True)

    def test_frames_request_cache_and_quota(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'video.mp4'; source.write_bytes(b'x')
            result={'titulo':'t','gancho':'g','roteiro':'r','evidencia':'e','incertezas':'i','rejeitar':False}
            response={'candidates':[{'content':{'parts':[{'text':json.dumps(result)}]}}], 'usageMetadata':{'totalTokenCount':17}}
            class Reply(io.BytesIO):
                def __enter__(self): return self
                def __exit__(self,*args): self.close()
            class Opener:
                def open(self,req,timeout): return Reply(json.dumps(response).encode())
            with patch.object(gd,'ROOT',root), patch.dict('os.environ',{'GEMINI_API_KEY':'dummy','GEMINI_MODEL':'gemini-2.5-flash'}), patch.object(gd.subprocess,'run') as run, patch.object(gd,'build_opener',return_value=Opener()):
                run.return_value.stdout=b'frame'
                one=gd.analyze(source,0,3,'fala',True,daily_limit=1)
                two=gd.analyze(source,0,3,'fala',True,daily_limit=1)
                self.assertFalse(one['cache']); self.assertTrue(two['cache'])
                self.assertEqual(one['usage']['totalTokenCount'],17)
                with self.assertRaises(ValueError): gd.analyze(source,0,3,'outra',True,daily_limit=1)

    def test_script_request_uses_evidence_and_distinct_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'video.mp4'; source.write_bytes(b'x'); requests=[]
            result={'titulo':'t','gancho':'g','roteiro':'Texto completo.','evidencia':'fala','incertezas':'revisar','rejeitar':False}
            response={'candidates':[{'content':{'parts':[{'text':json.dumps(result)}]}}]}
            class Reply(io.BytesIO):
                def __enter__(self): return self
                def __exit__(self,*args): self.close()
            class Opener:
                def open(self,req,timeout): requests.append(json.loads(req.data)); return Reply(json.dumps(response).encode())
            with patch.object(gd,'ROOT',root), patch.dict('os.environ',{'GEMINI_API_KEY':'dummy','GEMINI_MODEL':'gemini-2.5-flash'}), patch.object(gd.subprocess,'run') as run, patch.object(gd,'build_opener',return_value=Opener()):
                run.return_value.stdout=b'frame'
                gd.analyze(source,0,3,'fala',True)
                answer=gd.analyze(source,0,3,'fala',True,script_input={'evidencia':'fala','rejeitar':False})
                self.assertEqual(len(requests),2)
                self.assertIn('roteiro original',requests[1]['contents'][0]['parts'][0]['text'])
                self.assertEqual(len(requests[1]['contents'][0]['parts']),1)
                self.assertEqual(answer['result']['roteiro'],'Texto completo.')
