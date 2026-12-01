import unittest
from event_diagnostic import propose


class DiagnosticTests(unittest.TestCase):
    def test_silence_and_insufficient_context_produce_no_candidates(self):
        self.assertEqual(list(propose([],100,24)),[])
        self.assertEqual(list(propose([{'start':5,'end':8,'text':'Frase suficientemente longa aqui.'}],100,24)),[])

    def test_proposal_is_explicitly_unverified_and_after_exclusion(self):
        rows=[{'start':50,'end':55,'text':'Uma frase com contexto suficiente.'}]
        result=list(propose(rows,100,24,after=20,visuals=[.1]*100))
        self.assertEqual(result[0]['gameplay'],{'start':26,'end':50})
        self.assertEqual(result[0]['status'],'diagnóstico não validado')
        self.assertTrue(result[0]['alertas'])

    def test_invalid_interval_fails(self):
        with self.assertRaises(ValueError):
            list(propose([{'start':99,'end':101,'text':'Uma frase completa de teste.'}],100))

    def test_overlapping_windows_and_similar_speech_are_dropped(self):
        rows=[{'start':50,'end':55,'text':'Uma frase com contexto suficiente.'},
              {'start':60,'end':65,'text':'Outra fala interessante para avaliar.'},
              {'start':90,'end':95,'text':'Uma frase com contexto suficiente.'}]
        self.assertEqual(len(list(propose(rows,120,24))),1)


if __name__=='__main__': unittest.main()
