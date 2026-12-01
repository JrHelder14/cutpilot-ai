import unittest
import editorial
import clipper
import tempfile
import json
from pathlib import Path

class EditorialTests(unittest.TestCase):
    def rows(self, confidence=-.2, final='!'):
        return [dict(start=0,end=9,text='Caramba, a polícia apareceu nesta situação incrível!',confidence=confidence),
                dict(start=9,end=19,text='E depois aconteceu uma coisa que ninguém esperava'+final,confidence=confidence)]
    def test_threshold_and_observed_signals(self):
        result=editorial.classify(self.rows(),30,2,[1000]*30,[.1]*30,{'threshold':0})
        self.assertEqual(result[0]['status'],'revisar')
        self.assertTrue(result[0]['reaction_expression'])
        self.assertIn('polícia',result[0]['categories'])
        self.assertNotEqual(result[0]['hook'],self.rows()[0]['text'])
    def test_low_confidence_and_incomplete_are_rejected(self):
        result=editorial.classify(self.rows(-2, final=''),30,2,[1000]*30,None,{'threshold':0})
        self.assertIn('confiança média baixa',result[0]['reasons'])
        self.assertIn('frase final incompleta',result[0]['reasons'])
        self.assertFalse(any(x['status']=='revisar' for x in result))
    def test_missing_modalities_redistribute(self):
        result=editorial.classify(self.rows(),30,1,[],None,{'threshold':0})[0]
        self.assertIsNone(result['components']['audio'])
        self.assertIsNone(result['components']['visual'])
        self.assertGreaterEqual(result['score'],0)
        self.assertLessEqual(result['score'],100)
    def test_repetition(self):
        self.assertGreater(editorial.repetition('um dois três um dois três um dois três um dois três'),.45)
    def test_word_confidence_rejects(self):
        rows=self.rows()
        rows[0]['words']=[{'prob':.1}]
        self.assertIn('probabilidade média das palavras baixa', editorial.classify(rows,30,1,[1000]*30,None,{'threshold':0})[0]['reasons'])
    def test_config_and_invalid_weights(self):
        cfg=editorial.load_config('editorial_config.example.json',40)
        self.assertEqual(cfg['threshold'],40)
        self.assertEqual(sum(cfg['weights'].values()),100)
    def test_overlap_is_rejected(self):
        rows=self.rows()+[dict(start=20,end=30,text='Caramba, a polícia chegou mais uma vez por aqui!',confidence=-.2)]
        result=editorial.classify(rows,45,5,[1000]*45,[.1]*45,{'threshold':0})
        selected=[x for x in result if x['status']=='revisar']
        self.assertTrue(all(a['end']<=b['start'] or b['end']<=a['start'] for i,a in enumerate(selected) for b in selected[i+1:]))

    def test_production_profiles_and_natural_pause(self):
        rows=[dict(start=i*10,end=(i+1)*10-.2,text='Esta é uma frase completa sobre o jogo incrível.',confidence=-.2) for i in range(9)]
        rapid=editorial.classify(rows,100,1,[1000]*100,None,{'threshold':0,'production_profile':'rapidos'})
        complete=editorial.classify(rows,100,1,[1000]*100,None,{'threshold':0,'production_profile':'completos'})
        self.assertTrue(rapid[0]['preferred_duration'])
        self.assertTrue(complete[0]['preferred_duration'])
        self.assertLessEqual(rapid[0]['end']-rapid[0]['start'],45)
        paused=[dict(r) for r in rows]; paused[2]['start']=22
        short=editorial.classify(paused,100,1,[1000]*100,None,{'threshold':0,'production_profile':'completos'})
        self.assertLess(short[0]['end']-short[0]['start'],61)
        self.assertFalse(short[0]['preferred_duration'])

    def test_reused_transcript_checks_timestamps(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'transcript.json'
            path.write_text(json.dumps(self.rows()),encoding='utf-8')
            self.assertEqual(len(clipper.load_transcript(path,30)),2)
            with self.assertRaises(ValueError): clipper.load_transcript(path,5)
            path.write_text(json.dumps([{'start':1,'end':0,'text':'inválido'}]),encoding='utf-8')
            with self.assertRaises(ValueError): clipper.load_transcript(path,30)

if __name__=='__main__': unittest.main()
