import unittest
import subprocess
from unittest.mock import patch

import app
import director


class DirectorTests(unittest.TestCase):
    def test_voice_requires_exact_approved_text(self):
        client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
        plan={'version':1,'profile':'rapidos','evidence':'fala','project':{'authorized':True,'voice_provider':'elevenlabs','segments':[{'start':0,'end':20,'text':'Texto revisado.'}]}}
        data={'plan':plan,'text':'Texto diferente.','approved':True,'confirm_paid':True}
        with patch('director.creator.validate'), patch('app.creator.generate_voice') as generate, patch('app.ROOT') as root:
            root.__truediv__.return_value.__truediv__.return_value.mkdir.return_value=None
            response=client.post('/api/director/voice',headers=headers,json=data)
            self.assertEqual(response.status_code,400); generate.assert_not_called()
            data['text']='Texto revisado.'; data['approved']=False
            self.assertEqual(client.post('/api/director/voice',headers=headers,json=data).status_code,400)
            data['approved']=True
            self.assertEqual(client.post('/api/director/voice',headers=headers,json=data).status_code,200)
            self.assertEqual(generate.call_args.args[0],'Texto revisado.')
    def test_draft_route_accepts_cache_wrapper_and_reports_validation(self):
        client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
        payload={'analysis':{'result':{'titulo':'Imersão','evidencia':'Fala','rejeitar':False}},'source':'video.mp4','start':1,'end':21,'transcript':'O streamer fala sobre trânsito.','authorized':True}
        with patch('director.creator.validate'):
            response=client.post('/api/director/draft',headers=headers,json=payload)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json['plan']['title'],'Imersão')
            response=client.post('/api/director/draft',headers=headers,json={**payload,'analysis':{'result':{'titulo':'Imersão','evidencia':'Fala','rejeitar':True}}})
            self.assertEqual(response.status_code,400)
            response=client.post('/api/director/draft',headers=headers,json={**payload,'analysis':{'result':{'titulo':'Imersão','rejeitar':False}}})
            self.assertEqual(response.status_code,400)
            response=client.post('/api/director/draft',headers=headers,json={**payload,'source':''})
            self.assertIn('caminho',response.json['error'])
            response=client.post('/api/director/draft',headers=headers,json={**payload,'end':1})
            self.assertIn('tempos',response.json['error'])
        with patch('director.creator.validate',side_effect=subprocess.CalledProcessError(1,['ffprobe'])):
            response=client.post('/api/director/draft',headers=headers,json=payload)
            self.assertEqual(response.status_code,400); self.assertIn('FFprobe',response.json['error'])
    def test_draft_uses_literal_speech_and_requires_rights(self):
        analysis={'titulo':'Imersão','evidencia':'Fala e quadros','rejeitar':False}
        transcript='O streamer fala sobre trânsito. Ele prefere explorar o mundo.'
        with patch('director.creator.validate'):
            plan=director.draft_from_analysis(analysis,'video.mp4',0,21,transcript,True)
            self.assertEqual(plan['project']['segments'][0]['text'],transcript)
            self.assertEqual(plan['project']['hook'],'')
            with self.assertRaises(ValueError): director.draft_from_analysis(analysis,'video.mp4',0,21,transcript,False)
            with self.assertRaises(ValueError): director.draft_from_analysis(dict(analysis,rejeitar=True),'video.mp4',0,21,transcript,True)
    def test_candidates_keep_evidence_and_exclude_overlap_and_similar_text(self):
        rows = [dict(start=0, end=20, score=80, text='uma descoberta interessante', evidence=['fala']),
                dict(start=10, end=30, score=79, text='outro'),
                dict(start=40, end=60, score=78, text='uma descoberta interessante'),
                dict(start=70, end=90, score=70, text='outra cena')]
        result = director.DiagnosticProvider().analyze(rows, 3, 'rapidos')
        self.assertEqual([x['start'] for x in result], [0, 70])
        self.assertEqual(result[0]['evidence'], ['fala'])
        self.assertIn('revisão humana', result[0]['director_status'])

    def test_plan_calls_creator_validation_and_requires_evidence(self):
        plan = {'version': 1, 'profile': 'rapidos', 'evidence': 'fala 10–20 s',
                'project': {'segments': [{'start': 10, 'end': 20, 'text': 'Teste'}]}}
        with patch('director.creator.validate') as validate:
            result = director.validate_plan(plan)
            validate.assert_called_once_with(plan['project'])
            self.assertEqual((result['duration'], result['characters']), (10, 5))
        plan['evidence'] = ''
        with self.assertRaises(ValueError): director.validate_plan(plan)

    def test_interface_requires_token_and_rejects_non_output_diagnostic(self):
        client = app.app.test_client()
        self.assertEqual(client.post('/api/director/analyze', json={}).status_code, 403)
        response = client.post('/api/director/analyze', headers={'X-Local-Token': app.TOKEN},
                               json={'diagnostic': 'CONTEXT.md', 'count': 3, 'profile': 'rapidos'})
        self.assertEqual(response.status_code, 400)
