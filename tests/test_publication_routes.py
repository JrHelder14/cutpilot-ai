"""Contratos HTTP do publicador; nenhuma chamada externa ou banco real."""
import unittest
from unittest.mock import patch

import app


class PublicationRouteTests(unittest.TestCase):
    def setUp(self):
        self.client=app.app.test_client()
        self.headers={'X-Local-Token':app.TOKEN}

    def post(self,path,data=None):
        return self.client.post(path,json=data or {},headers=self.headers)

    def test_names_urls_and_methods(self):
        expected={
            'publications':('/api/publications',{'GET','POST'}),
            'publication_fortaleza':('/api/publications/fortaleza',{'POST'}),
            'approve_publication':('/api/publications/<int:identifier>/approve',{'POST'}),
            'youtube_connect':('/api/youtube/connect',{'POST'}),
            'youtube_disconnect':('/api/youtube/disconnect',{'POST'}),
            'youtube_connection':('/api/youtube/connection',{'GET'}),
            'upload_publication':('/api/publications/<int:identifier>/upload',{'POST'}),
            'refresh_publication':('/api/publications/<int:identifier>/refresh',{'POST'}),
            'reconcile_publication':('/api/publications/<int:identifier>/reconcile',{'POST'}),
        }
        rules={rule.endpoint:rule for rule in app.app.url_map.iter_rules()}
        for endpoint,(path,methods) in expected.items():
            self.assertEqual(rules[endpoint].rule,path)
            self.assertEqual(rules[endpoint].methods-{'HEAD','OPTIONS'},methods)

    def test_draft_create_list_and_errors(self):
        with patch('youtube_publications.list_items',return_value=[{'id':1}]), patch('youtube_publications.save') as save:
            self.assertEqual(self.client.get('/api/publications').json,[{'id':1}])
            self.assertEqual(self.post('/api/publications',{'clip_id':2,'publication':{'title':'teste'}}).json,{'ok':True})
            save.assert_called_once_with(2,{'title':'teste'})
            self.assertEqual(self.post('/api/publications',{'clip_id':'invalido'}).status_code,400)
        with patch('youtube_publications.save',side_effect=ValueError('duplicado')):
            r=self.post('/api/publications',{'clip_id':2,'publication':{}})
            self.assertEqual((r.status_code,r.json),(400,{'error':'duplicado'}))

    def test_approval_and_upload_require_token_and_report_uncertainty(self):
        with patch('youtube_publications.approve') as approve, patch('youtube_publications.start_upload') as upload:
            self.assertEqual(self.client.post('/api/publications/1/upload',json={}).status_code,403)
            self.assertEqual(self.post('/api/publications/1/approve').json,{'ok':True})
            self.assertEqual(self.post('/api/publications/1/upload',{'confirmed':True}).json,{'ok':True})
            approve.assert_called_once_with(1);upload.assert_called_once_with(1,{'confirmed':True})
        with patch('youtube_publications.start_upload',side_effect=ValueError('Resultado incerto')):
            r=self.post('/api/publications/1/upload');self.assertEqual((r.status_code,r.json),(400,{'error':'Resultado incerto'}))
        with patch('youtube_publications.start_upload',side_effect=RuntimeError('segredo')):
            r=self.post('/api/publications/1/upload');self.assertEqual(r.status_code,400);self.assertNotIn('segredo',str(r.json))

    def test_oauth_failures_do_not_connect(self):
        with patch('youtube_auth.begin',side_effect=ValueError('Cliente ausente')) as begin:
            r=self.post('/api/youtube/connect');self.assertEqual((r.status_code,r.json),(400,{'error':'Cliente ausente'}));begin.assert_called_once()
        with patch.dict('youtube_auth.state',{'running':True,'error':None}),patch('youtube_auth.disconnect') as disconnect:
            self.assertEqual(self.post('/api/youtube/disconnect').status_code,409)
            self.assertEqual(self.client.get('/api/youtube/connection').json,{'running':True,'connected':False})
            disconnect.assert_not_called()
        with patch.dict('youtube_auth.state',{'running':False,'error':None}),patch('youtube_auth.TOKEN') as token,patch('youtube_auth.channel',side_effect=ValueError('expired')):
            token.is_file.return_value=True
            r=self.client.get('/api/youtube/connection');self.assertEqual(r.status_code,200);self.assertFalse(r.json['connected'])
            self.assertIn('expirada',r.json['error'])

    def test_schedule_refresh_reconcile_and_host(self):
        self.assertEqual(self.client.get('/api/publications',headers={'Host':'evil.example'}).status_code,403)
        with patch('youtube_publications.fortaleza_utc',return_value='2030-01-01T15:00:00Z'):
            self.assertEqual(self.post('/api/publications/fortaleza',{'local':'2030-01-01T12:00'}).json,{'utc':'2030-01-01T15:00:00Z'})
        with patch('youtube_publications.refresh_remote',return_value={'state':'enviado'}):
            self.assertEqual(self.post('/api/publications/2/refresh').json,{'state':'enviado'})
        with patch('youtube_publications.reconcile',side_effect=ValueError('incerto')):
            r=self.post('/api/publications/2/reconcile',{'video_id':'id'});self.assertEqual((r.status_code,r.json),(400,{'error':'incerto'}))


if __name__=='__main__': unittest.main()
