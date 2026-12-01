from contextlib import closing
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import review_queue
import semantic
import main


def valid():
    return {'resumo':'Uma informação','categoria':'curiosidade','score':60,'justificativa':'explica',
            'gancho':'Um detalhe curioso','titulo':'Detalhe','descricao':'Uma explicação',
            'evidencia':'mais de 300 línguas','contexto_suficiente':True,'hashtags':['#wikipedia']}


class SemanticQueueTests(unittest.TestCase):
    def test_literal_evidence_and_invalid_response(self):
        text='A Wikipédia existe em mais de 300 línguas.'
        self.assertTrue(semantic.validate(valid(),text)['evidencia_literal'])
        with self.assertRaises(ValueError): semantic.validate(valid(),'texto sem evidência')
        data=valid(); data['contexto_suficiente']=False
        with self.assertRaises(ValueError): semantic.validate(data,'texto sem evidência')
        data=valid(); data['score']=101
        with self.assertRaises(ValueError): semantic.validate(data,text)

    def test_fallback_service_unavailable(self):
        with patch('semantic.build_opener',side_effect=OSError('offline')):
            self.assertEqual(semantic.analyze('texto')['status'],'revisão humana necessária')

    def test_cache_reuses_validated_result(self):
        text='A Wikipédia existe em mais de 300 línguas.'
        body=json.dumps({'message':{'content':json.dumps(valid())}}).encode()
        class Response(io.BytesIO):
            status=200
        class Opener:
            def open(self, request, timeout): return Response(body)
        with tempfile.TemporaryDirectory() as tmp:
            with patch('semantic.build_opener',return_value=Opener()):
                self.assertFalse(semantic.analyze(text,cache_dir=tmp)['cache'])
            with patch('semantic.build_opener',side_effect=AssertionError('não deve consultar')):
                self.assertTrue(semantic.analyze(text,cache_dir=tmp)['cache'])

    def test_queue_requires_manual_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'clip.mp4'; file.write_bytes(b'test')
            db=Path(tmp)/'queue.sqlite3'
            review_queue.add(file,{'score':50},db)
            review_queue.edit_details(1,'Título','Descrição',['#teste'],db)
            with self.assertRaises(ValueError): review_queue.set_status(1,'publicado',db)
            review_queue.set_status(1,'aprovado',db)
            review_queue.set_status(1,'publicado',db)
            with closing(review_queue.connect(db)) as conn:
                self.assertEqual(conn.execute('SELECT status FROM clips').fetchone()[0],'publicado')
                metadata=json.loads(conn.execute('SELECT metadata FROM clips').fetchone()[0])
                self.assertEqual(metadata['revisao_manual']['titulo'],'Título')

    def test_inbox_reuses_whisper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'output').mkdir(); file=root/'original.webm'; file.write_bytes(b'a')
            args=SimpleNamespace(language='auto',model='small',layout='hybrid',count=1,threshold=None,semantic=False,inbox=root)
            with patch.object(main,'ROOT',root), patch.object(main,'INBOX_ENGINE',None), \
                 patch('faster_whisper.WhisperModel') as model, patch('clipper.main') as process:
                self.assertEqual(main.process_file(file,{},args),0)
                self.assertEqual(main.process_file(file,{},args),0)
                self.assertEqual(model.call_count,1)
                self.assertEqual(process.call_count,2)
                self.assertIs(process.call_args.kwargs['engine'],model.return_value)

if __name__=='__main__': unittest.main()
