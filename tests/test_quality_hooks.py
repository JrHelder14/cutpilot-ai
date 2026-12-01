import json
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import hooks
import quality


class Checks(unittest.TestCase):
    def test_hook_strategies(self):
        text='Como essa porta abriu? Vamos ver.'
        self.assertEqual(hooks.choose(text)['text'],'Como essa porta abriu?')
        self.assertEqual(hooks.choose('ele está...')['strategy'],'ausente')
        assessment={'contexto_suficiente':True,'evidencia_literal':True,'evidencia':'Como essa porta abriu?', 'gancho':'O segredo da porta'}
        self.assertEqual(hooks.choose(text,assessment)['strategy'],'semantico')
        assessment['evidencia']='frase inexistente'
        self.assertEqual(hooks.choose(text,assessment)['strategy'],'extrativo')

    def test_hook_rejects_invented_quote(self):
        class Response(io.BytesIO): pass
        class Opener:
            def open(self,request,timeout):
                return Response(json.dumps({'message':{'content':json.dumps({'gancho':'Uma revelação','evidencia':'citação inventada'})}}).encode())
        with patch('hooks.build_opener',return_value=Opener()):
            self.assertEqual(hooks.propose('Uma transcrição real suficiente.',{'score':90,'contexto_suficiente':True}),{})

    def test_quality_probes_and_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip=Path(tmp)/'one.mp4'; other=Path(tmp)/'two.mp4'
            clip.write_bytes(b'test'); other.write_bytes(b'test')
            clip.with_suffix('.ass').write_text('Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,olá\n',encoding='utf-8')
            class Response:
                returncode=0
                stdout=json.dumps({'format':{'duration':'10'},'streams':[{'codec_type':'video','width':1080,'height':1920},{'codec_type':'audio'}]})
            with patch('quality.subprocess.run',return_value=Response()):
                result=quality.inspect(clip,{'source':{'credit':'Criador'}},[other])
            self.assertEqual(result['checks']['vertical'],'ok')
            self.assertEqual(result['checks']['audio'],'ok')
            self.assertEqual(result['duplicates'],[str(other)])
            self.assertIn('revisão',result['checks']['legendas_timestamps'])
            self.assertEqual(result['revisao_humana'],'obrigatória')

    def test_missing_file(self):
        self.assertEqual(quality.inspect('arquivo-inexistente.mp4')['checks']['arquivo'],'falha')

if __name__=='__main__': unittest.main()
