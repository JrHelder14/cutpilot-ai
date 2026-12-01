"""Monitor experimental para fonte direta autorizada ou arquivo local."""
import argparse
import csv
import hashlib
import json
import logging
import queue
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import capture
import clipper
import editorial
import editing
from log_sanitizer import SecretFilter

LOG = logging.getLogger('monitor')
LOG.addFilter(SecretFilter())

class Monitor:
    def __init__(self, source, kind, root, seconds=90, limit=4, max_mb=2048,
                 model='small', language='auto', count=3, realtime=True, threshold=None, editorial_config=None, edit_settings=None, semantic_enabled=False, mode=None):
        self.source, self.kind, self.root = source, kind, root
        self.seconds, self.limit, self.max_bytes = seconds, limit, max_mb * 1024 * 1024
        self.model, self.language, self.count, self.realtime = model, language, count, realtime
        self.editorial_config = editorial.load_config(editorial_config, threshold)
        self.edit_settings = edit_settings or editing.config()
        self.semantic_enabled = semantic_enabled or mode=='qualidade'
        self.mode = mode
        self.work = root / 'buffer'
        self.work.mkdir(parents=True)
        self.jobs = queue.Queue(maxsize=limit)
        self.stop = threading.Event()
        self.failed = threading.Event()
        self.process = None
        self.seen = set()
        self.intervals = []
        self.engine = None
        self.pending = []
        self.segment_hashes = {}
        self.queue_peak = 0

    def stop_capture(self):
        self.stop.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()

    def buffer_size(self):
        size = 0
        for path in self.work.rglob('*.mkv'):
            try:
                size += path.stat().st_size
            except FileNotFoundError:
                pass  # O trabalhador pode terminar e remover o segmento ao mesmo tempo.
        return size

    def scan(self, folder, generation):
        listing = folder / 'closed.csv'
        if not listing.exists():
            return
        with listing.open(encoding='utf-8', newline='') as f:
            entries = list(csv.reader(line for line in f if line.endswith('\n')))
        for row in entries:
            if len(row) < 3:
                continue
            try:
                start, end = float(row[1]), float(row[2])
            except ValueError:
                continue  # A linha pode ainda estar sendo escrita pelo FFmpeg.
            if end <= start:
                continue
            name = Path(row[0]).name
            key = (generation, name)
            if key in self.seen:
                continue
            path = folder / name
            if not path.is_file():
                raise RuntimeError('Segmento listado não existe: ' + name)
            self.seen.add(key)
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            fingerprint = digest.hexdigest()
            prior = self.segment_hashes.get(fingerprint)
            if prior is not None and prior != generation:
                LOG.warning('Segmento idêntico de geração anterior ignorado: %s', name)
                path.unlink()
                continue
            self.segment_hashes[fingerprint] = generation
            segment = (path, start, end, generation)
            self.pending.append(segment)
            if len(self.pending) >= 2:
                self.enqueue(self.pending[-2], self.pending[-1])
                self.pending = self.pending[-1:]

    def enqueue(self, current, following):
        try:
            self.jobs.put_nowait((current, following))
            self.queue_peak = max(self.queue_peak, self.jobs.qsize())
            LOG.info('Fila: %d/%d', self.jobs.qsize(), self.limit)
        except queue.Full:
            raise RuntimeError('Fila cheia: captura interrompida; buffer preservado')

    def worker(self):
        while True:
            job = self.jobs.get()
            try:
                if job is None:
                    return
                if self.failed.is_set():
                    LOG.warning('Segmento pendente preservado após falha anterior: %s', job[0][0].name)
                    continue
                self.process_segment(*job)
            except Exception:
                LOG.exception('Falha no processamento; buffer preservado')
                self.failed.set()
                self.stop_capture()
            finally:
                self.jobs.task_done()

    def process_segment(self, current, following):
        path, start, end, generation = current
        # Uma janela usa o segmento atual e o seguinte como contexto posterior.
        # A seleção é atribuída ao segmento em que o corte começa.
        folder = self.root / ('g%03d_%s' % (generation, path.stem))
        folder.mkdir()
        parts = [path] + ([following[0]] if following else [])
        manifest = folder / 'concat.txt'
        manifest.write_text(''.join("file '" + str(p.resolve()).replace("'", "'\\''") + "'\n" for p in parts), encoding='utf-8')
        video = folder / 'janela.mkv'
        subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(manifest),'-c','copy',str(video)],check=True)
        t0 = time.monotonic()
        load_seconds = 0.0
        if self.engine is None:
            from faster_whisper import WhisperModel
            started = time.monotonic()
            self.engine = WhisperModel(self.model,device='cpu',compute_type='int8',cpu_threads=4,num_workers=1)
            load_seconds = time.monotonic() - started
        started = time.monotonic()
        rows, language_info = clipper.transcribe(video, self.model, self.language, engine=self.engine, return_info=True)
        transcription_seconds = time.monotonic() - started
        report = []
        selection_seconds = 0.0
        render_seconds = 0.0
        if rows or self.mode:
            started = time.monotonic()
            length = clipper.duration(video)
            levels = clipper.audio_levels(video)
            try:
                profile = editorial.visual_profile(video) if self.mode else None
                visuals = profile['motion'] if profile else editorial.visual_samples(video)
                if profile:
                    (folder/'visual_profile.json').write_text(json.dumps(profile,ensure_ascii=False),encoding='utf-8')
            except RuntimeError:
                visuals = None
            candidates = editorial.classify(rows, length, self.count, levels, visuals, self.editorial_config) if rows else editorial.silent_candidates(length,self.count,levels,visuals,self.editorial_config)
            selection_seconds = time.monotonic() - started
            for item in candidates:
                if item['status'] != 'revisar':
                    continue
                score,a,b,text = item['score'],item['start'],item['end'],item['text']
                # Não repetir o contexto posterior na janela seguinte.
                if a >= end-start or any(g == generation and min(start+b, y) > max(start+a, x) for g,x,y in self.intervals):
                    item['status']='rejeitado'
                    item['reasons'].append('fora do segmento atual ou sobreposição com corte anterior')
                    continue
                target = folder / ('clip_%02d.mp4' % (len(report)+1))
                hook = item['hook']
                sem={}
                if self.semantic_enabled and text and not report:
                    import semantic
                    context=' '.join(r['text'] for r in rows if r['end']>=a-10 and r['start']<=b+10)
                    sem=semantic.analyze(text,context,language_info.get('language') or 'auto',
                          {'audio_peak':item.get('audio_peak'),'visual_change':item.get('visual_change')},
                          Path(__file__).resolve().parent/'output'/'semantic_cache')
                    import hooks
                    decision=hooks.choose(text,hooks.propose(text,sem))
                    hook=' '.join(decision['text'].replace('{','').replace('}','').replace('\\','').split())[:100]
                started = time.monotonic()
                clipper.render(video, rows, a, b, target, hook, edit_settings=self.edit_settings)
                render_seconds += time.monotonic() - started
                entry=dict(file=target.name,start=a,end=b,score=score,text=text,hook=hook,hook_status=item['hook_status'],semantic=sem,source={'kind':self.kind,'source':self.source.split('?',1)[0]},status='revisar',diagnostic_only=item.get('diagnostic_only',False))
                import review_queue, quality
                entry['quality']=quality.inspect(target,entry,review_queue.existing_files(),full_decode=self.mode!='rapido')
                review_queue.add(target,entry)
                report.append(entry)
                self.intervals.append((generation, start+a, start+b))
            (folder/'diagnostico.json').write_text(json.dumps(candidates,ensure_ascii=False,indent=2),encoding='utf-8')
        (folder/'transcricao.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
        (folder/'idioma.json').write_text(json.dumps(language_info,ensure_ascii=False,indent=2),encoding='utf-8')
        (folder/'relatorio.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        metrics = dict(model_load_seconds=load_seconds, transcription_seconds=transcription_seconds,
                       selection_seconds=selection_seconds, render_seconds=render_seconds,
                       segment_seconds=end-start, queue_peak=self.queue_peak,
                       candidate_count=len(candidates) if rows or self.mode else 0, rendered_count=len(report))
        (folder/'tempos.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
        video.unlink()
        manifest.unlink()
        LOG.info('Processado %s em %.1fs para %.1fs de segmento; %d cortes',path.name,time.monotonic()-t0,end-start,len(report))
        LOG.info('Tempos: modelo %.1fs; transcrição %.1fs; seleção %.1fs; renderização %.1fs',load_seconds,transcription_seconds,selection_seconds,render_seconds)
        # O segmento atual deixa de ser necessário após seu processamento.
        path.unlink()

    def run(self):
        worker = threading.Thread(target=self.worker, name='clipper', daemon=False)
        worker.start()
        generation = 0
        failures = 0
        try:
            while not self.stop.is_set():
                folder = self.work / ('g%03d' % generation)
                folder.mkdir()
                self.pending = []
                cmd = capture.command(self.source,self.kind,folder,self.seconds,self.realtime)
                LOG.info('Iniciando captura geração %d', generation)
                self.process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                while self.process.poll() is None and not self.stop.wait(0.5):
                    self.scan(folder,generation)
                    size = self.buffer_size()
                    if size > self.max_bytes:
                        raise RuntimeError('Limite de armazenamento excedido; buffer preservado')
                if self.stop.is_set() and self.process.poll() is None:
                    self.process.terminate()
                code = self.process.wait()
                self.scan(folder,generation)
                if self.pending and not self.failed.is_set():
                    self.enqueue(self.pending[-1],None)
                if self.kind == 'file' or self.stop.is_set():
                    if code != 0 and not self.stop.is_set():
                        raise RuntimeError('Captura local falhou')
                    break
                failures = 0 if self.pending else failures + 1
                delay = min(60, 5 * 2 ** min(failures, 4))
                LOG.warning('Fonte remota indisponível ou encerrada (código %s); nova tentativa em %d s. Pode haver lacunas ou repetição.', code, delay)
                generation += 1
                self.stop.wait(delay)
        except KeyboardInterrupt:
            LOG.info('Interrupção solicitada; finalizando captura e fila')
            self.stop_capture()
            if self.process:
                self.process.wait()
            # O muxer pode não finalizar o arquivo ativo após interrupção no Windows.
            self.failed.set()
            LOG.warning('Buffer preservado para inspeção após interrupção')
        except Exception:
            LOG.exception('Monitoramento interrompido; buffer preservado')
            self.failed.set()
            self.stop_capture()
            if self.process:
                self.process.wait()
        finally:
            self.jobs.put(None)
            worker.join()
            if not self.failed.is_set():
                shutil.rmtree(self.work)
            else:
                LOG.error('Dados pendentes preservados em %s', self.work)
        return not self.failed.is_set()

def main():
    # No Windows, CTRL_BREAK_EVENT não gera KeyboardInterrupt por padrão.
    # Converter o sinal permite que Monitor.run preserve o buffer na interrupção.
    import signal
    if hasattr(signal, 'SIGBREAK'):
        def on_break(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGBREAK, on_break)
    p = argparse.ArgumentParser(description='Monitor de mídia direta autorizada')
    p.add_argument('source'); p.add_argument('--authorized', action='store_true')
    p.add_argument('--segment-seconds',type=int,default=90); p.add_argument('--queue-size',type=int,default=4)
    p.add_argument('--max-buffer-mb',type=int,default=2048); p.add_argument('--model',default='small')
    p.add_argument('--language',default='auto'); p.add_argument('--count',type=int,default=3)
    p.add_argument('--threshold',type=int); p.add_argument('--editorial-config',type=Path)
    p.add_argument('--semantic',action='store_true',help='Análise local opcional no trabalhador')
    p.add_argument('--mode',choices=('rapido','qualidade'),help='Perfis de processamento explícitos')
    p.add_argument('--layout',choices=editing.LAYOUTS); p.add_argument('--facecam',type=float,nargs=4,metavar=('X','Y','W','H')); p.add_argument('--edit-config',type=Path)
    args=p.parse_args()
    if args.mode=='rapido' and args.semantic: p.error('modo rápido não usa inferência semântica')
    if not args.authorized: p.error('Informe --authorized para confirmar permissão de captura e edição')
    if not 60 <= args.segment_seconds <= 120: p.error('segment-seconds deve estar entre 60 e 120')
    if not 1 <= args.queue_size <= 20 or args.max_buffer_mb < 64 or not 1 <= args.count <= 10: p.error('limites inválidos')
    if args.threshold is not None and not 0 <= args.threshold <= 100: p.error('threshold deve estar entre 0 e 100')
    try: editorial.load_config(args.editorial_config,args.threshold)
    except (ValueError, TypeError, OSError) as exc: p.error('Configuração editorial inválida: '+str(exc))
    try: edit_settings=editing.config(args.edit_config,args.layout,args.facecam)
    except (ValueError,TypeError,OSError) as exc: p.error('Configuração de edição inválida: '+str(exc))
    try: kind=capture.source_type(args.source)
    except ValueError as exc: p.error(str(exc))
    if kind == 'platform':
        p.error('Página %s não suportada; status online/offline não foi consultado. Use mídia direta disponibilizada por meio permitido.' % capture.platform_name(args.source))
    if kind == 'direct':
        p.error('Monitoramento remoto indisponível: redirecionamentos não podem ser validados com segurança. Use aquisição de arquivo direto.')
    for binary in ('ffmpeg','ffprobe'):
        if not shutil.which(binary): p.error(binary+' não encontrado')
    root=Path(__file__).resolve().parent/'output'/('monitor_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    root.mkdir(parents=True)
    handlers=[logging.StreamHandler(),logging.FileHandler(root/'monitor.log',encoding='utf-8')]
    for handler in handlers: handler.addFilter(SecretFilter())
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=handlers)
    monitor=Monitor(args.source,kind,root,args.segment_seconds,args.queue_size,args.max_buffer_mb,args.model,args.language,args.count,threshold=args.threshold,editorial_config=args.editorial_config,edit_settings=edit_settings,semantic_enabled=args.semantic,mode=args.mode)
    try:
        success=monitor.run()
    except KeyboardInterrupt:
        monitor.stop_capture()
        raise
    return 0 if success else 1

if __name__ == '__main__':
    raise SystemExit(main())
