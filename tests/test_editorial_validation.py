import unittest
from editorial_validation import prepare,evaluate


class EditorialValidationTests(unittest.TestCase):
    def setUp(self):
        self.c={'gameplay':{'start':10,'end':34},'inicio':34,'fim':39,'fala':'Uma fala completa.'}
        self.rows=[{'start':34,'end':39,'text':'Uma fala completa.'}]
        self.prepared=prepare(self.c,self.rows,100,1)
        self.response={'rejeitar':False,'titulo':'Título','gancho':'Gancho','roteiro':'Resumo','evidencia':'Alegação','incertezas':'Não verificado'}

    def test_apparent_complete_event_still_requires_human(self):
        self.assertEqual(evaluate(self.response,self.prepared)['decisao'],'revisão humana necessária')

    def test_transcript_without_visual_is_rejected(self):
        self.prepared['quadros']=[]
        self.assertEqual(evaluate(self.response,self.prepared)['decisao'],'rejeitado')

    def test_visual_without_speech_is_rejected(self):
        self.prepared['transcricao']=[]
        self.assertEqual(evaluate(self.response,self.prepared)['decisao'],'rejeitado')

    def test_scene_change_is_not_an_event(self):
        self.assertTrue(any('Movimento' in x for x in self.prepared['limitacoes']))
        self.assertNotEqual(evaluate(self.response,self.prepared)['decisao'],'aprovado')

    def test_repeated_event_rejected(self):
        self.assertEqual(evaluate(self.response,self.prepared,repeated=True)['decisao'],'rejeitado')

    def test_incomplete_or_contradictory_response_rejected(self):
        self.assertEqual(evaluate({'rejeitar':False},self.prepared)['decisao'],'rejeitado')
        self.response['rejeitar']=True
        self.assertEqual(evaluate(self.response,self.prepared)['decisao'],'rejeitado')

    def test_unknown_outcome_never_approved(self):
        self.assertIn('consequência',evaluate(self.response,self.prepared)['motivo'])

    def test_fabricated_speech_is_not_prepared(self):
        self.c['fala']='Fala diferente inventada.'
        with self.assertRaisesRegex(ValueError,'não corresponde'):
            prepare(self.c,self.rows,100,1)


if __name__=='__main__': unittest.main()
