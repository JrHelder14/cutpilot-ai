import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import autopilot


class AutopilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.db=self.root/'jobs.db'; self.review=self.root/'review.db'; self.budget=self.root/'budget.db'
        self.source=self.root/'source.mp4'; self.source.write_bytes(b'media')
    def tearDown(self): self.tmp.cleanup()

    def test_single_job_and_interrupted_external_never_retries(self):
        job=autopilot.create(self.source,True,path=self.db)
        with self.assertRaisesRegex(ValueError,'pendente'): autopilot.create(self.source,True,path=self.db)
        item=autopilot.status(job,self.db); item.update(stage='analise',state='em andamento');autopilot.save(item,self.db)
        with patch('gemini_director.analyze') as api:
            with self.assertRaisesRegex(ValueError,'resultado incerto'): autopilot.advance(job,self.db)
            api.assert_not_called()
        self.assertEqual(autopilot.status(job,self.db)['state'],'resultado incerto')
        with self.assertRaisesRegex(ValueError,'Confirme'): autopilot.reconcile_absent(job,False,self.db)
        autopilot.reconcile_absent(job,True,self.db)
        self.assertEqual(autopilot.status(job,self.db)['state'],'pronta')

    def test_local_interrupted_stage_can_resume(self):
        job=autopilot.create(self.source,True,path=self.db)
        item=autopilot.status(job,self.db);item['state']='em andamento';autopilot.save(item,self.db)
        with patch('clipper.transcribe',return_value=([{'start':0,'end':1,'text':'Olá.'}],{'language':'pt'})):
            with patch.object(autopilot,'ROOT',self.root):
                result=autopilot.advance(job,self.db)
        self.assertEqual(result['stage'],'selecao')
        self.assertTrue(Path(result['data']['transcript']).is_file())

    def test_acquisition_failure_stays_uncertain(self):
        job=autopilot.create('https://example.test/video.mp4',True,True,self.db)
        with patch('acquisition.acquire',side_effect=OSError('dados privados')) as provider:
            with self.assertRaisesRegex(ValueError,'aquisicao'): autopilot.advance(job,self.db)
            with self.assertRaisesRegex(ValueError,'incerto'): autopilot.advance(job,self.db)
        self.assertEqual(provider.call_count,1)
        self.assertNotIn('dados privados',autopilot.status(job,self.db)['data']['error'])

    def test_gemini_failure_never_retries_automatically(self):
        job=autopilot.create(self.source,True,True,self.db)
        item=autopilot.status(job,self.db);item.update(stage='analise',state='pronta')
        item['data'].update(candidate={'start':1,'end':10},transcript='unused.json')
        autopilot.save(item,self.db)
        rows=[{'start':1,'end':10,'text':'Teste.'}]
        with patch.object(autopilot,'ROOT',self.root),patch('clipper.duration',return_value=100), \
             patch('clipper.load_transcript',return_value=rows),patch('gemini_director.analyze',side_effect=TimeoutError('privado')) as api:
            with self.assertRaisesRegex(ValueError,'analise'): autopilot.advance(job,self.db)
            with self.assertRaisesRegex(ValueError,'incerto'): autopilot.advance(job,self.db)
        self.assertEqual(api.call_count,1)

    def test_approval_and_budget_required(self):
        job=autopilot.create(self.source,True,path=self.db)
        item=autopilot.status(job,self.db);item.update(stage='revisao',state='aguardando revisao');autopilot.save(item,self.db)
        with self.assertRaisesRegex(ValueError,'Aprovação'): autopilot.approve(job,'texto',[{}],[1,2],[{}],False,self.db)
        autopilot.approve(job,'texto',[{'start':0,'end':10}],[1,2],[{'start':1,'end':2}],True,self.db)
        with self.assertRaisesRegex(ValueError,'orçamento'): autopilot.authorize_voice(job,'voz',10,False,self.db,self.budget)
        autopilot.authorize_voice(job,'voz',10,True,self.db,self.budget)
        with patch('autopilot_budget.generate_voice',side_effect=TimeoutError('segredo')):
            with self.assertRaisesRegex(ValueError,'TimeoutError'): autopilot.advance(job,self.db,self.budget)
        item=autopilot.status(job,self.db)
        self.assertEqual(item['state'],'resultado incerto');self.assertNotIn('segredo',item['data']['error'])

    def test_correct_composition_preserves_approved_voice_and_text(self):
        job=autopilot.create(self.source,True,path=self.db)
        item=autopilot.status(job,self.db);item.update(stage='montagem',state='falha local')
        item['data'].update(script='texto',voice='voz.mp3',alignment='voz.json');autopilot.save(item,self.db)
        with self.assertRaisesRegex(ValueError,'roteiro'):
            autopilot.correct_composition(job,'outro',[{}],[1,2],[{}],True,self.db)
        autopilot.correct_composition(job,'texto',[{'start':1,'end':3}],[1,2],[{'start':1,'end':2}],True,self.db)
        saved=autopilot.status(job,self.db)
        self.assertEqual(saved['state'],'pronta');self.assertEqual(saved['data']['voice'],'voz.mp3')

    def test_simulated_pipeline_through_library(self):
        job=autopilot.create('https://example.test/video.mp4',True,True,self.db)
        rows=[{'start':10,'end':30,'text':'Uma fala completa.'}]
        candidate={'start':10,'end':30,'status':'revisar'}
        answer={'result':{'rejeitar':False,'roteiro':'Roteiro revisado.','evidencia':'A fala.'}}
        final=self.root/'final.mp4'; final.write_bytes(b'arquivo simulado')
        with ExitStack() as stack:
            for target,kwargs in [
                ('autopilot.ROOT',{'new':self.root}),
                ('acquisition.acquire',{'return_value':(self.source,{})}),
                ('clipper.transcribe',{'return_value':(rows,{'language':'pt'})}),
                ('clipper.duration',{'return_value':100}),
                ('clipper.load_transcript',{'return_value':rows}),
                ('clipper.audio_levels',{'return_value':[]}),
                ('editorial.visual_samples',{'return_value':[]}),
                ('editorial.classify',{'return_value':[candidate]}),
                ('gemini_director.analyze',{'return_value':answer}),
                ('autopilot_budget.generate_voice',{'return_value':(self.root/'audio.mp3',{},True)}),
                ('two_part_montage.render',{'return_value':{'file':str(final)}}),
                ('quality.inspect',{'return_value':{'checks':{'integridade':'ok'},'duplicates':[]}})]:
                stack.enter_context(patch(target,**kwargs))
            for _ in range(5): result=autopilot.advance(job,self.db,self.budget,self.review)
            self.assertEqual(result['stage'],'revisao')
            autopilot.approve(job,'Roteiro revisado.',[{'start':0,'end':30}],[10,30],[{'start':10,'end':30}],True,self.db)
            autopilot.authorize_voice(job,'voz',100,True,self.db,self.budget)
            for _ in range(3): result=autopilot.advance(job,self.db,self.budget,self.review)
            self.assertEqual(result['state'],'concluida')
            self.assertEqual(result['data']['review_id'],1)


if __name__=='__main__': unittest.main()
