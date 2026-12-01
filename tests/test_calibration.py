import unittest
from calibrate import replay,diagnostic_candidates,safe_bounds
import editorial

class CalibrationTests(unittest.TestCase):
    def candidates(self):
        return [dict(score=55,start=0,end=20,text='primeiro texto',reasons=['abaixo do limiar'],status='rejeitado'),
                dict(score=50,start=5,end=25,text='outro texto',reasons=['abaixo do limiar'],status='rejeitado'),
                dict(score=45,start=25,end=45,text='último trecho',reasons=['duração insuficiente','abaixo do limiar'],status='rejeitado')]
    def test_replay_preserves_hard_rejections_and_overlap(self):
        d=replay(self.candidates(),40,3)
        self.assertEqual(d[0]['status'],'candidato para revisão')
        self.assertIn('sobreposição',d[1]['reasons'])
        self.assertIn('duração insuficiente',d[2]['reasons'])
        self.assertEqual(sum(x['status']=='candidato para revisão' for x in replay(self.candidates(),60,3)),0)
    def test_diagnostic_includes_rejected_without_overlaps(self):
        d=diagnostic_candidates(replay(self.candidates(),70,3),3)
        self.assertEqual(len(d),2)
        self.assertTrue(all(x['status']=='rejeitado' for x in d))
    def test_margins_do_not_cut_adjacent_speech(self):
        rows=[dict(start=0,end=3),dict(start=3.1,end=10),dict(start=10.1,end=15)]
        self.assertEqual(safe_bounds({'start':2.9,'end':10.2},rows,20),(3,10.1))
    def test_classify_never_pads_over_next_speech(self):
        rows=[dict(start=0,end=16,text='Uma frase completa com bastante conteúdo para o teste.',confidence=-.1),dict(start=16.05,end=20,text='Outra frase.',confidence=-.1)]
        d=editorial.classify(rows,25,1,[100]*25,None,{'threshold':0})
        self.assertLessEqual(d[0]['end'],16.05)

if __name__=='__main__': unittest.main()
