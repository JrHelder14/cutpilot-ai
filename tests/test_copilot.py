import unittest
from unittest.mock import patch
import copilot

CURRENT={'font_size':88,'margin_v':310,'split_top':.36,'split_band':.12,'subtitle_offset':0,'start':270,'end':278,'layout':'split_streamer_top','facecam':'0.78 0.08 0.21 0.20','game_region':'0 0 0.77 1','game_fit':'fill'}

class CopilotTests(unittest.TestCase):
    def test_requests(self):
        cases={'Aumente a facecam':('split_top',.38),'Diminua a faixa de legendas':('split_band',.11),
               'Aumente a legenda para 100':('font_size',100),'Comece dois segundos antes':('start',268),
               'Deixe o corte com 30 segundos':('end',300),'Preserve a gameplay inteira':('game_fit','fit'),
               'Use streamer em tela cheia':('layout','streamer_full')}
        for text,(field,value) in cases.items():
            with self.subTest(text=text): self.assertEqual(copilot.propose(text,CURRENT)['changes'][field],value)
    def test_undo_does_not_delete(self):
        self.assertEqual(copilot.propose('Desfaça a última alteração',CURRENT)['operation'],'undo')
    def test_metadata_and_manual_region(self):
        self.assertEqual(copilot.propose('Altere o título para Novo título',CURRENT)['changes'],{'titulo':'Novo título'})
        self.assertEqual(copilot.propose('Região gameplay 0 0 0.7 1',CURRENT)['changes'],{'game_region':[0,0,.7,1]})
    def test_untrusted_model_cannot_apply_actions(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,n): return b'{"message":{"content":"{\\"changes\\":{\\"layout\\":\\"gameplay\\"},\\"clarify\\":false}"}}'
        with patch('copilot.build_opener') as opener:
            opener.return_value.open.return_value=Response()
            result=copilot.propose('alguma coisa',CURRENT)
        self.assertTrue(result['clarify']); self.assertEqual(result['changes'],{})
    def test_rejects_invalid_input(self):
        with self.assertRaises(ValueError): copilot.propose('x'*501,CURRENT)

if __name__=='__main__': unittest.main()
