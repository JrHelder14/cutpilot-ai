"""Entrada para metadados YouTube e arquivos originais autorizados."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sqlite3
import sys
import tempfile
import time

import youtube_provider
import acquisition
import source_policy

ROOT = Path(__file__).resolve().parent
INBOX_ENGINE = None


def watch_inbox(folder, args):
    folder = Path(folder).resolve()
    if not folder.is_dir(): raise ValueError('Pasta inbox inexistente')
    (ROOT / 'output').mkdir(exist_ok=True)
    seen = {}; failed = set()
    with closing(sqlite3.connect(ROOT / 'output' / 'inbox.sqlite3')) as db:
        db.execute('CREATE TABLE IF NOT EXISTS processed (sha256 TEXT PRIMARY KEY)')
        while True:
            for path in sorted(folder.iterdir()):
                if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ('.mp4', '.webm', '.mkv', '.mov'):
                    continue
                try:
                    stat = path.stat(); signature = (stat.st_size, stat.st_mtime_ns)
                    previous = seen.get(path); seen[path] = signature
                    if previous != signature or signature[0] == 0: continue
                    digest = hashlib.sha256()
                    with path.open('rb') as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b''): digest.update(chunk)
                    if (path.stat().st_size, path.stat().st_mtime_ns) != signature: continue
                    key = digest.hexdigest()
                    if key in failed or db.execute('SELECT 1 FROM processed WHERE sha256=?', (key,)).fetchone(): continue
                    print('Processando original autorizado:', path.name, flush=True)
                    result = process_file(path, {'kind': 'inbox', 'filename': path.name, 'sha256': key}, args)
                    if result: failed.add(key); print('Falha; será tentado novamente após reiniciar.', flush=True)
                    else:
                        db.execute('INSERT OR IGNORE INTO processed VALUES (?)', (key,)); db.commit()
                except OSError as exc: print('Arquivo indisponível:', path.name, type(exc).__name__, flush=True)
            try: time.sleep(args.interval)
            except KeyboardInterrupt: return 0


def process_file(path, metadata, args):
    global INBOX_ENGINE
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('Arquivo original não encontrado')
    with tempfile.TemporaryDirectory(dir=ROOT / 'output') as tmp:
        source = Path(tmp) / 'fonte.json'
        source.write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
        command = [sys.executable, str(ROOT / 'clipper.py'), str(path), '--source-metadata', str(source),
                   '--language', args.language, '--model', args.model,
                   '--count', str(args.count)]
        facecam = getattr(args, 'facecam', None)
        if args.layout or not facecam: command += ['--layout', args.layout or 'hybrid']
        if facecam: command += ['--facecam', *map(str, facecam)]
        if args.threshold is not None: command += ['--threshold', str(args.threshold)]
        command += ['--production-profile',getattr(args,'production_profile','padrao')]
        if getattr(args,'transcript_json',None): command += ['--transcript-json',str(args.transcript_json)]
        if args.semantic: command += ['--semantic']
        if args.inbox:
            import clipper
            if INBOX_ENGINE is None:
                from faster_whisper import WhisperModel
                INBOX_ENGINE=WhisperModel(args.model,device='cpu',compute_type='int8',cpu_threads=4,num_workers=1)
            try: clipper.main(command[2:],engine=INBOX_ENGINE)
            except (SystemExit, OSError, subprocess.SubprocessError) as exc:
                print('Falha no processamento da inbox:', type(exc).__name__, flush=True)
                return 1
            return 0
        return subprocess.call(command, cwd=ROOT)


def main():
    p = argparse.ArgumentParser(description='Metadados YouTube e arquivo original autorizado')
    p.add_argument('source', nargs='?', help='Link YouTube ou arquivo original')
    p.add_argument('--file', type=Path, help='Arquivo original correspondente ao link')
    p.add_argument('--authorized', action='store_true', help='Confirma autorização de uso do arquivo')
    p.add_argument('--watch-metadata', action='store_true', help='Consultar periodicamente a API oficial')
    p.add_argument('--inbox', type=Path, help='Monitorar pasta de originais autorizados, sem apagá-los')
    p.add_argument('--interval', type=int, default=120)
    p.add_argument('--model', default='small'); p.add_argument('--language', default='auto')
    p.add_argument('--layout', choices=('hybrid','generic','gameplay','facecam','reaction','split_streamer_top'))
    p.add_argument('--facecam', type=float, nargs=4, metavar=('X','Y','W','H'))
    p.add_argument('--count', type=int, default=3)
    p.add_argument('--threshold', type=int, help='Limiar experimental do score editorial')
    p.add_argument('--production-profile',choices=('padrao','rapidos','completos'),default='padrao')
    p.add_argument('--transcript-json',type=Path,help='Transcrição existente do mesmo arquivo')
    p.add_argument('--semantic', action='store_true', help='Ativar análise editorial local experimental')
    p.add_argument('--acquire', action='store_true', help='Adquirir arquivo direto autorizado com yt-dlp')
    p.add_argument('--youtube-download', action='store_true', help='Adquirir gravação YouTube quando expressamente autorizado')
    p.add_argument('--platform-authorized', action='store_true', help='Confirma permissão aplicável da plataforma e dos titulares')
    p.add_argument('--max-acquisition-mb', type=int, default=512)
    p.add_argument('--quality', type=int, choices=(720,1080), default=720)
    p.add_argument('--credit', help='Crédito e licença informados pelo operador')
    args = p.parse_args()
    if args.interval < 60: p.error('intervalo mínimo de consulta é 60 segundos')
    if args.layout in ('facecam', 'reaction') and not args.facecam: p.error('Informe --facecam com a região manual')
    if args.inbox:
        if args.transcript_json: p.error('Reutilização de transcrição não é compatível com inbox')
        if args.source or args.file or args.watch_metadata or args.acquire or args.youtube_download: p.error('--inbox não aceita fonte ou monitoramento de metadados')
        if not args.authorized: p.error('Confirme autorização dos arquivos com --authorized')
        try: return watch_inbox(args.inbox, args)
        except ValueError as exc: p.error(str(exc))
    if not args.source: p.error('Informe um link YouTube ou arquivo local')
    if args.youtube_download:
        if args.file or args.watch_metadata or args.acquire: p.error('Opções de aquisição incompatíveis')
        if not args.authorized or not args.platform_authorized: p.error('Confirme permissão da plataforma e dos titulares')
        try: source_policy.require_youtube_acquisition(youtube_provider.parse_single_video(args.source))
        except ValueError as exc: p.error(str(exc))
        try:
            import youtube_acquisition
            parsed=youtube_provider.parse_single_video(args.source)
            print('Consultando metadados oficiais e estado da gravação...',flush=True)
            metadata=youtube_provider.get_metadata(parsed,os.environ.get('YOUTUBE_API_KEY'))
            youtube_provider.validate_recording(metadata)
            print('Vídeo:',metadata['title'],'duração:',youtube_provider.duration_seconds(metadata['duration_iso8601']),'s',flush=True)
            file,metadata=youtube_acquisition.acquire(parsed,metadata,ROOT/'output'/'youtube_acquisitions',args.max_acquisition_mb,args.quality)
            if args.credit: metadata['credit']=args.credit
            print('Original preservado:',file,flush=True)
            return process_file(file,metadata,args)
        except (ValueError,OSError,ImportError,subprocess.SubprocessError) as exc: p.error(str(exc))
    if args.acquire:
        if args.file or args.watch_metadata: p.error('--acquire não aceita --file ou --watch-metadata')
        if not args.authorized: p.error('Confirme autorização da fonte e da aquisição com --authorized')
        start=time.monotonic()
        try:
            file, metadata = acquisition.acquire(args.source, ROOT / 'output' / 'acquisitions', args.max_acquisition_mb, args.quality, args.credit)
            metadata['acquisition_seconds'] = round(time.monotonic()-start, 3)
            print('Aquisição concluída:', file, 'tempo:', metadata['acquisition_seconds'], 's', flush=True)
            return process_file(file, metadata, args)
        except (ValueError, OSError) as exc: p.error(str(exc))
    if args.source.lower().startswith(('http://', 'https://')):
        try: parsed = youtube_provider.parse_url(args.source)
        except ValueError as exc: p.error(str(exc))
        key = os.environ.get('YOUTUBE_API_KEY')
        metadata = {'url': parsed['url'], 'kind': parsed['kind'], 'id': parsed['id'], 'state': 'desconhecido'}
        if key:
            while True:
                try: metadata = youtube_provider.get_metadata(parsed, key)
                except ValueError as exc:
                    print(str(exc), file=sys.stderr, flush=True)
                    if not args.watch_metadata:
                        if not args.file: return 1
                        break
                else: print(json.dumps(metadata, ensure_ascii=False), flush=True)
                if not args.watch_metadata: break
                try: time.sleep(args.interval)
                except KeyboardInterrupt: return 0
        elif args.watch_metadata:
            p.error('Defina YOUTUBE_API_KEY para monitorar metadados')
        else:
            print('Metadados não consultados: defina YOUTUBE_API_KEY.', flush=True)
        if not args.file:
            print('Página YouTube não fornece mídia aqui. Informe --file com original autorizado.', flush=True)
            return 0
        file = args.file
    else:
        if args.file or args.watch_metadata: p.error('--file e --watch-metadata exigem link YouTube')
        file = Path(args.source)
        metadata = {'kind': 'arquivo original fornecido', 'filename': file.name, 'state': 'local'}
    if not args.authorized: p.error('Confirme autorização de uso do arquivo com --authorized')
    if args.credit:
        metadata['credit'] = args.credit
    (ROOT / 'output').mkdir(exist_ok=True)
    try: return process_file(file, metadata, args)
    except ValueError as exc: p.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
