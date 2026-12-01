import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import review_queue
import youtube_publications as pubs


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir='output'); self.root=Path(self.tmp.name).resolve(); self.db=self.root/'queue.sqlite'
        self.file=self.root/'video.mp4';self.file.write_bytes(b'video')
        with closing(review_queue.connect(self.db)) as db:
            db.execute('INSERT INTO clips(file,status,metadata) VALUES (?,?,?)',(str(self.file),'aguardando revisão','{}'));db.commit()
        self.data={'title':'Título','description':'Descrição','tags':['gta'],'category':'20','privacy':'private','publish_at':'',
                   'made_for_kids':False,'synthetic':False,'credit':'Fonte','rights_confirmed':True}
    def tearDown(self): self.tmp.cleanup()
    def test_persistence_and_review_gate(self):
        pubs.save(1,self.data,self.db); item=pubs.list_items(self.db)[0]; self.assertEqual(item['state'],'rascunho')
        with self.assertRaisesRegex(ValueError,'aprovado'): pubs.approve(item['id'],self.db)
        with closing(review_queue.connect(self.db)) as db: db.execute("UPDATE clips SET status='aprovado'");db.commit()
        report={'checks':dict.fromkeys(('arquivo','integridade','vertical','audio'),'ok'),'sha256':'hash'}
        with patch('youtube_publications.quality.inspect',return_value=report): pubs.approve(item['id'],self.db)
        self.assertEqual(pubs.list_items(self.db)[0]['state'],'aprovado')
        with self.assertRaises(ValueError): pubs.save(1,self.data,self.db)
    def test_invalid_and_schedule(self):
        for value in ({**self.data,'publish_at':'2030-01-01T10:00:00'}, {**self.data,'privacy':'public','publish_at':'2030-01-01T10:00:00+00:00'}, {**self.data,'made_for_kids':'false'}):
            with self.assertRaises(ValueError): pubs.save(1,value,self.db)
    def test_quality_failure(self):
        pubs.save(1,self.data,self.db)
        with closing(review_queue.connect(self.db)) as db: db.execute("UPDATE clips SET status='aprovado'");db.commit()
        with patch('youtube_publications.quality.inspect',return_value={'checks':{'arquivo':'falha'}}):
            with self.assertRaisesRegex(ValueError,'técnica'): pubs.approve(1,self.db)
    def test_identical_file_cannot_be_approved_twice(self):
        second=self.root/'outro.mp4';second.write_bytes(b'video')
        with closing(review_queue.connect(self.db)) as db:
            db.execute("UPDATE clips SET status='aprovado'");db.execute('INSERT INTO clips(file,status,metadata) VALUES (?,?,?)',(str(second),'aprovado','{}'));db.commit()
        pubs.save(1,self.data,self.db);pubs.save(2,self.data,self.db)
        report={'checks':dict.fromkeys(('arquivo','integridade','vertical','audio'),'ok'),'sha256':'mesmo'}
        with patch('youtube_publications.quality.inspect',return_value=report):
            pubs.approve(1,self.db)
            with self.assertRaisesRegex(ValueError,'idêntico'): pubs.approve(2,self.db)

    def test_upload_private_mocked_and_uncertain_blocks_retry(self):
        pubs.save(1,self.data,self.db)
        with closing(review_queue.connect(self.db)) as db:
            db.execute("UPDATE clips SET status='aprovado'");db.commit()
        report={'checks':dict.fromkeys(('arquivo','integridade','vertical','audio'),'ok'),'sha256':'hash'}
        with patch('youtube_publications.quality.inspect',return_value=report): pubs.approve(1,self.db)
        confirmation={'confirmed':True,'rights':True,'channel_id':'cid','clip_id':1,'privacy':'private','publish_at':''}
        with patch('youtube_auth.channel',return_value={'id':'cid','title':'Canal'}),patch('youtube_publications.quality.sha256',return_value='hash'),patch('youtube_publications.threading.Thread') as thread:
            pubs.start_upload(1,confirmation,self.db)
            self.assertEqual(pubs.list_items(self.db)[0]['state'],'enviando')
            thread.assert_called_once()
        pubs.recover_interrupted(self.db)
        self.assertIn('incerto',pubs.list_items(self.db)[0]['error'])
        with patch('youtube_auth.channel',return_value={'id':'cid'}),self.assertRaises(ValueError): pubs.start_upload(1,confirmation,self.db)

    def test_complete_upload_with_mocked_api(self):
        from unittest.mock import MagicMock
        pubs.save(1,self.data,self.db)
        service=MagicMock(); service.videos.return_value.insert.return_value.next_chunk.return_value=(None,{'id':'video123'})
        service.channels.return_value.list.return_value.execute.return_value={'items':[{'id':'cid'}]}
        service.videos.return_value.list.return_value.execute.return_value={'items':[{'status':{'privacyStatus':'private'}}]}
        with patch('youtube_auth.service',return_value=service),patch('googleapiclient.http.MediaFileUpload'),patch('youtube_publications.quality.sha256',return_value='hash'):
            pubs._upload(1,self.file,self.data,self.db,'cid','hash')
        item=pubs.list_items(self.db)[0]
        self.assertEqual(item['video_id'],'video123');self.assertEqual(item['state'],'enviado');self.assertEqual(item['progress'],100)
        self.assertEqual(service.videos.return_value.insert.call_args.kwargs['body']['status']['privacyStatus'],'private')

    def test_schedule_fortaleza_conversion(self):
        self.assertEqual(pubs.fortaleza_utc('2030-01-01T12:00'),'2030-01-01T15:00:00Z')
        with self.assertRaises(ValueError): pubs.fortaleza_utc('2030-01-01T12:00:00-03:00')

    def test_first_upload_rejects_public(self):
        data={**self.data,'privacy':'public'};pubs.save(1,data,self.db)
        with closing(review_queue.connect(self.db)) as db: db.execute("UPDATE clips SET status='aprovado'");db.commit()
        report={'checks':dict.fromkeys(('arquivo','integridade','vertical','audio'),'ok'),'sha256':'hash'}
        with patch('youtube_publications.quality.inspect',return_value=report): pubs.approve(1,self.db)
        confirm={'confirmed':True,'rights':True,'channel_id':'cid','clip_id':1,'privacy':'public','publish_at':''}
        with patch('youtube_auth.channel',return_value={'id':'cid'}),patch('youtube_publications.threading.Thread') as worker:
            with self.assertRaisesRegex(ValueError,'primeiro envio'): pubs.start_upload(1,confirm,self.db)
            worker.assert_not_called()

    def test_reconcile_requires_same_channel_and_title(self):
        from unittest.mock import MagicMock
        pubs.save(1,self.data,self.db)
        with closing(pubs.connect(self.db)) as db:
            db.execute("UPDATE youtube_publications SET state='falha',error='Resultado incerto; revisar'");db.commit()
        service=MagicMock();service.videos.return_value.list.return_value.execute.return_value={'items':[{'id':'12345678901','snippet':{'channelId':'cid','title':'Título'},'status':{'privacyStatus':'private'}}]}
        with patch('youtube_auth.channel',return_value={'id':'cid'}),patch('youtube_auth.service',return_value=service): pubs.reconcile(1,'12345678901',self.db)
        self.assertEqual(pubs.list_items(self.db)[0]['video_id'],'12345678901')

if __name__=='__main__': unittest.main()
