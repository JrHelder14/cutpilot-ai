import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import capture
from monitor import Monitor

class CaptureTests(unittest.TestCase):
    def test_source_types(self):
        self.assertEqual(capture.source_type('https://example.org/live.m3u8'), 'direct')
        self.assertEqual(capture.source_type('https://www.twitch.tv/channel'), 'platform')
        self.assertEqual(capture.platform_name('https://www.twitch.tv/channel'), 'Twitch')
        self.assertIsNone(capture.platform_name('https://twitch.tv.example.org/channel'))
        with self.assertRaises(ValueError): capture.source_type('https://user:secret@example.org/live')
        with self.assertRaises(ValueError): capture.source_type('rtsp://example.org/live')

    def test_queue_overload_preserves_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); m=Monitor('none','file',root,limit=1)
            f=m.work/'segment.ts'; f.write_bytes(b'video')
            segment=(f,0.,60.,0)
            m.enqueue(segment,None)
            with self.assertRaises(RuntimeError): m.enqueue(segment,None)
            self.assertTrue(f.exists())

    def test_real_local_capture_and_cleanup(self):
        source=Path('portugues.webm').resolve()
        if not source.exists(): self.skipTest('mídia local ausente')
        with tempfile.TemporaryDirectory(dir='output') as tmp:
            root=Path(tmp); m=Monitor(str(source),'file',root,seconds=60,limit=20,realtime=False)
            seen=[]
            def process(current, following):
                seen.append((current[1], current[2], following is not None))
                current[0].unlink()
            with patch.object(m,'process_segment',side_effect=process):
                self.assertTrue(m.run())
            self.assertGreaterEqual(len(seen),2)
            self.assertTrue(all(b > a for a,b,_ in seen))
            self.assertTrue(all(abs(seen[i][1]-seen[i+1][0]) < .1 for i in range(len(seen)-1)))
            self.assertTrue(all(c for _,_,c in seen[:-1]))
            self.assertFalse((root/'buffer').exists())

    def test_closed_segments_not_enqueued_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); m=Monitor('none','file',root)
            folder=m.work/'g000'; folder.mkdir()
            for n in range(2): (folder/f'segment_{n:06d}.ts').write_bytes(b'x')
            (folder/'closed.csv').write_text('segment_000000.ts,0,60\nsegment_000001.ts,60,120\n')
            m.scan(folder,0); m.scan(folder,0)
            self.assertEqual(m.jobs.qsize(),1)

    def test_remote_failure_retries_and_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=Monitor('https://example.org/live.m3u8','direct',Path(tmp))
            class Process:
                def poll(self): return 1
                def wait(self): return 1
            attempts=[]
            def launch(*args, **kwargs):
                attempts.append(1)
                if len(attempts) == 2: m.stop.set()
                return Process()
            def wait(timeout): return m.stop.is_set()
            with patch('monitor.subprocess.Popen', side_effect=launch), patch.object(m.stop,'wait',side_effect=wait):
                self.assertTrue(m.run())
            self.assertEqual(len(attempts),2)

    def test_identical_segment_after_reconnect_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=Monitor('none','file',Path(tmp))
            for generation in (0,1):
                folder=m.work/f'g{generation:03d}'; folder.mkdir()
                (folder/'segment_000000.mkv').write_bytes(b'same segment')
                (folder/'closed.csv').write_text('segment_000000.mkv,0,60\n')
                m.pending=[]
                m.scan(folder,generation)
            self.assertFalse((m.work/'g001'/'segment_000000.mkv').exists())
            self.assertEqual(len(m.pending),0)

    def test_worker_preserves_jobs_after_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=Monitor('none','file',Path(tmp),limit=3)
            files=[m.work/'first.mkv',m.work/'second.mkv']
            for f in files: f.write_bytes(b'x')
            for f in files: m.enqueue((f,0,60,0),None)
            m.jobs.put(None)
            with patch.object(m,'process_segment',side_effect=RuntimeError('falha')) as process:
                m.worker()
            self.assertEqual(process.call_count,1)
            self.assertTrue(all(f.exists() for f in files))
            self.assertTrue(m.failed.is_set())

    def test_incomplete_csv_is_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=Monitor('none','file',Path(tmp))
            folder=m.work/'g000'; folder.mkdir()
            (folder/'segment_000000.mkv').write_bytes(b'x')
            listing=folder/'closed.csv'
            listing.write_text('segment_000000.mkv,0,6')
            m.scan(folder,0)
            self.assertFalse(m.seen)
            listing.write_text('segment_000000.mkv,0,60\n')
            m.scan(folder,0)
            self.assertEqual(len(m.pending),1)

    def test_editorial_monitor_integration(self):
        source=Path('output/fase_b_amostra.webm').resolve()
        if not source.exists(): self.skipTest('amostra local ausente')
        with tempfile.TemporaryDirectory(dir='output') as tmp:
            root=Path(tmp); m=Monitor(str(source),'file',root,seconds=60,realtime=False)
            m.engine=object()
            rows=[dict(start=0,end=8,text='Caramba, a polícia chegou!',confidence=-.2),
                  dict(start=8,end=14.5,text='Então aconteceu algo bastante inesperado.',confidence=-.2)]
            with patch('clipper.transcribe',return_value=(rows,{'language':'pt','language_probability':.99})):
                self.assertTrue(m.run())
            folder=next(root.glob('g*'))
            self.assertTrue((folder/'diagnostico.json').is_file())
            self.assertTrue((folder/'idioma.json').is_file())
            self.assertFalse((root/'buffer').exists())

if __name__=='__main__': unittest.main()
