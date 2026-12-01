import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import review_queue


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'queue.sqlite'
        original = review_queue.connect
        self.patch = patch.object(review_queue, 'connect', side_effect=lambda *args: original(self.db))
        self.patch.start()
        original_status = review_queue.set_status
        self.status_patch = patch.object(review_queue, 'set_status', side_effect=lambda i, s: original_status(i, s, self.db))
        self.status_patch.start()
        with closing_db() as db:
            db.execute('INSERT INTO clips(file,status,metadata) VALUES (?,?,?)', ('missing.mp4', 'aguardando revisão', '{}'))
            db.commit()
        self.client = app.app.test_client()
        self.headers = {'X-Local-Token': app.TOKEN}

    def tearDown(self):
        self.patch.stop()
        self.status_patch.stop()
        self.tmp.cleanup()

    def test_token_and_host(self):
        self.assertEqual(self.client.post('/api/stop').status_code, 403)
        self.assertEqual(self.client.get('/', headers={'Host':'evil.example'}).status_code, 403)

    def test_empty_state_text_is_served_in_utf8(self):
        library_response = self.client.get('/static/app.js')
        publications_response = self.client.get('/static/publications.js')
        self.addCleanup(library_response.close)
        self.addCleanup(publications_response.close)
        library = library_response.get_data(as_text=True)
        publications = publications_response.get_data(as_text=True)
        self.assertIn('Nenhum vídeo por aqui', library)
        self.assertIn('Prévia do corte', library)
        self.assertIn('Após aprovar um corte', publications)

    def test_studio_integrations_are_local_and_do_not_expose_secrets(self):
        with patch.dict('os.environ', {'GEMINI_API_KEY':'secret-gemini', 'GEMINI_MODEL':'model',
                                      'ELEVENLABS_API_KEY':'secret-voice', 'ELEVENLABS_VOICE_ID':'voice'}), \
             patch('app.youtube_auth.channel') as channel, patch('app.build_opener') as network:
            response=self.client.get('/api/studio/integrations')
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json['gemini']); self.assertTrue(response.json['elevenlabs'])
        self.assertNotIn('secret-gemini',response.get_data(as_text=True))
        self.assertNotIn('secret-voice',response.get_data(as_text=True))
        channel.assert_not_called(); network.assert_not_called()

    def test_studio_keeps_core_controls(self):
        page=self.client.get('/').get_data(as_text=True)
        for value in ('<title>CutPilot AI</title>', 'Plataforma de produção de vídeos curtos com inteligência artificial.', 'id="form"', 'id="biblioteca"', 'id="configuracoes"', 'id="quick-source-form"', 'id="quick-source"', 'id="quick-file"', '/static/studio.js'):
            self.assertIn(value,page)
        self.assertNotIn('GTA Radar Studio',page)

    def test_review_and_export_boundary(self):
        self.assertEqual(self.client.get('/api/clips').json[0]['status'], 'aguardando revisão')
        self.assertEqual(self.client.post('/api/clips/1', headers=self.headers, json={'titulo':'Teste', 'motivo':'contexto'}).status_code, 200)
        self.assertEqual(self.client.post('/api/clips/1', headers=self.headers, json={'status':'aprovado'}).status_code, 200)
        item = self.client.get('/api/clips').json[0]
        self.assertEqual(item['status'], 'aprovado')
        self.assertEqual(item['metadata']['revisao_manual']['motivo'], 'contexto')
        self.assertEqual(self.client.get('/api/clips/1/video').status_code, 404)

    def test_library_route_contract_security_and_download(self):
        root=Path(self.tmp.name); output=root/'output'; output.mkdir()
        video=output/'clip.mp4'; video.write_bytes(b'fake-mp4')
        with closing_db() as db:
            db.execute('UPDATE clips SET file=? WHERE id=1',(str(video),)); db.commit()
        with patch.object(app,'ROOT',root):
            response=self.client.get('/api/clips/1/video?download=1')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.data,b'fake-mp4')
            self.assertIn('attachment',response.headers['Content-Disposition'])
            response.close()
            partial=self.client.get('/api/clips/1/video',headers={'Range':'bytes=0-3'})
            self.assertEqual(partial.status_code,206)
            partial.close()
            self.assertEqual(self.client.post('/api/clips/1',json={'status':'aprovado'}).status_code,403)
            self.assertEqual(self.client.get('/api/clips',headers={'Host':'evil.example'}).status_code,403)
            self.assertEqual(self.client.post('/api/clips/1',headers=self.headers,json={'status':'invalido'}).status_code,400)
            self.assertEqual(self.client.post('/api/clips/999',headers=self.headers,json={'titulo':'x'}).status_code,400)
            outside=root/'outside.mp4'; outside.write_bytes(b'outside')
            with closing_db() as db:
                db.execute('UPDATE clips SET file=? WHERE id=1',(str(outside),)); db.commit()
            self.assertEqual(self.client.get('/api/clips/1/video').status_code,404)

    def test_library_endpoint_names_and_methods_preserved(self):
        rules={rule.endpoint:(rule.rule,rule.methods) for rule in app.app.url_map.iter_rules()}
        self.assertEqual(rules['clips'][0],'/api/clips')
        self.assertIn('GET',rules['clips'][1])
        self.assertEqual(rules['video'][0],'/api/clips/<int:identifier>/video')
        self.assertEqual(rules['update_clip'][0],'/api/clips/<int:identifier>')
        self.assertIn('POST',rules['update_clip'][1])

    def test_editorial_contribution_persists_on_partial_update(self):
        self.assertEqual(self.client.post('/api/clips/1',headers=self.headers,json={'contribuicao':'Minha análise','creditos':'Criador'}).status_code,200)
        self.assertEqual(self.client.post('/api/clips/1',headers=self.headers,json={'titulo':'Título'}).status_code,200)
        data=self.client.get('/api/clips').json[0]['metadata']['revisao_manual']
        self.assertEqual(data['contribuicao'],'Minha análise'); self.assertEqual(data['creditos'],'Criador')
        review_queue.edit_details(1,'Outro','Descrição',[],path=self.db)
        data=self.client.get('/api/clips').json[0]['metadata']['revisao_manual']
        self.assertEqual(data['contribuicao'],'Minha análise'); self.assertEqual(data['creditos'],'Criador')

    def test_requires_authorization(self):
        self.assertEqual(self.client.post('/api/start', headers=self.headers, data={'source':'missing.mp4'}).status_code, 400)

    def test_creator_requires_authorization_and_offers_preview(self):
        self.assertEqual(self.client.post('/api/creator/render',headers=self.headers,json={}).status_code,400)
        self.assertEqual(self.client.post('/api/creator/preview',headers=self.headers,json={'text':''}).status_code,400)
        self.assertEqual(self.client.get('/api/creator/preview/../../secret').status_code,404)

    def test_rerender_rejects_invalid_input(self):
        response=self.client.post('/api/rerender',headers=self.headers,json={'id':1,'source':'missing.mp4','start':0,'end':10,'font_size':88,'margin_v':310,'split_top':.4})
        self.assertEqual(response.status_code,400)

    def test_failed_task_is_visible_and_api_key_is_redacted(self):
        fake=type('Process',(),{'stdout':['erro: segredo-exemplo\n'],'wait':lambda self:1,'poll':lambda self:1})()
        state={'process':fake,'logs':__import__('collections').deque(maxlen=500),'exit':None,'started':None}
        def db():
            connection=sqlite3.connect(self.db)
            connection.execute('CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, ended REAL,exit_code INTEGER,log TEXT)')
            connection.execute('INSERT OR IGNORE INTO jobs(id) VALUES (1)')
            connection.commit()
            return connection
        with patch.object(app,'task',state),patch.object(app,'history_db',side_effect=db),patch.dict('os.environ',{'YOUTUBE_API_KEY':'segredo-exemplo'}):
            app.collect(fake,1)
            response=self.client.get('/api/status').json
            self.assertEqual(response['exit'],1)
            self.assertIn('[chave ocultada]',response['error'])
            self.assertNotIn('segredo-exemplo',str(response))
            with closing_db_history(db) as connection:
                self.assertNotIn('segredo-exemplo',connection.execute('SELECT log FROM jobs WHERE id=1').fetchone()[0])

    def test_metrics_report_real_resources(self):
        response=self.client.get('/api/metrics')
        self.assertEqual(response.status_code,200)
        self.assertGreater(response.json['disk_free_bytes'],0)
        self.assertIn(response.json['ollama'],('disponível','indisponível'))

    def test_rejects_unsupported_layout(self):
        source=Path(self.tmp.name)/'source.mp4'; source.write_bytes(b'test')
        response=self.client.post('/api/rerender',headers=self.headers,json={'id':1,'source':str(source),'start':0,'end':10,'font_size':88,'margin_v':310,'split_top':.4,'layout':'invalid'})
        self.assertEqual(response.status_code,400)

    def test_rerender_game_region_validation_and_arguments(self):
        source=Path(self.tmp.name)/'source.mp4'; source.write_bytes(b'test')
        data={'id':1,'source':str(source),'start':0,'end':10,'font_size':88,'margin_v':310,'split_top':.36,
              'layout':'split_streamer_top','facecam':'0 0 0.2 0.2','game_region':'0 0 0.5 0.5','game_fit':'fit'}
        self.assertEqual(self.client.post('/api/rerender',headers=self.headers,json=data).status_code,400)
        data['game_region']='0.3 0 0.7 1'
        with patch('app.subprocess.Popen') as popen, patch('app.register_task'):
            self.assertEqual(self.client.post('/api/rerender',headers=self.headers,json=data).status_code,200)
            command=popen.call_args.args[0]
            self.assertIn('--game-region',command)
            self.assertEqual(command[command.index('--game-fit')+1],'fit')

    def test_copilot_proposals_persist_without_rendering(self):
        current={'font_size':88,'margin_v':310,'split_top':.36,'split_band':.12,'subtitle_offset':0,'start':10,'end':18,
                 'layout':'split_streamer_top','facecam':'0 0 .2 .2','game_region':'.3 0 .7 1','game_fit':'fit'}
        with patch('app.subprocess.Popen') as popen:
            response=self.client.post('/api/copilot/1',headers=self.headers,json={'command':'Aumente a legenda para 100','current':current})
            self.assertEqual(response.status_code,200); self.assertEqual(response.json['changes'],{'font_size':100}); popen.assert_not_called()
        self.assertEqual(len(self.client.get('/api/copilot/1').json),1)
        current['font_size']=100
        response=self.client.post('/api/copilot/1',headers=self.headers,json={'command':'Aumente a legenda','current':current})
        self.assertEqual(response.status_code,400)

    def test_youtube_requires_preview_and_platform_permission(self):
        data={'source':'https://youtu.be/abcdefghijk','mode':'youtube','authorized':'true'}
        self.assertEqual(self.client.post('/api/start',headers=self.headers,data=data).status_code,400)
        metadata={'id':'abcdefghijk','title':'Teste','channel':'Canal','duration_iso8601':'PT2M','state':'published'}
        with patch('youtube_provider.get_metadata',return_value=metadata):
            response=self.client.post('/api/youtube/preview',headers=self.headers,json={'url':data['source']})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['duration'],120)
        data['youtube_preview']=response.json['token']
        self.assertEqual(self.client.post('/api/start',headers=self.headers,data=data).status_code,400)
        data['source']='https://youtu.be/abcdefghijk?list=abc'
        self.assertEqual(self.client.post('/api/start',headers=self.headers,data=data).status_code,400)
        data.update(source='https://youtu.be/abcdefghijk?t=10',platform_authorized='true')
        with patch('app.subprocess.Popen') as popen, patch('app.register_task'):
            response=self.client.post('/api/start',headers=self.headers,data=data)
            self.assertEqual(response.status_code,400)
            self.assertIn('desabilitada',response.json['error'])
            popen.assert_not_called()


def closing_db():
    from contextlib import closing
    return closing(review_queue.connect())

def closing_db_history(db):
    from contextlib import closing
    return closing(db())
