"""Aquisição opcional de gravação com autorização declarada do YouTube e titulares."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import acquisition
import youtube_provider
import source_policy


def acquire(parsed, metadata, root, max_mb=2048, quality=720):
    source_policy.require_youtube_acquisition(parsed)
    import yt_dlp
    if parsed != youtube_provider.parse_single_video(parsed['url']):
        raise ValueError('Identificação da fonte inconsistente')
    youtube_provider.validate_recording(metadata)
    if metadata.get('id') != parsed['id']: raise ValueError('Metadados não correspondem ao vídeo')
    if not 1 <= max_mb <= 4096 or quality not in (720,1080): raise ValueError('Limite ou qualidade inválidos')
    for binary in ('ffmpeg','ffprobe'):
        if not shutil.which(binary): raise ValueError(binary+' não encontrado no PATH')
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    target=root/parsed['id']; manifest=target/'metadata.json'; limit=max_mb*1024*1024
    if manifest.is_file():
        cached=json.loads(manifest.read_text(encoding='utf-8'))
        if cached.get('simulated') or any(cached.get(key)!=metadata.get(key) for key in ('id','title','duration_iso8601')):
            raise ValueError('Metadados do arquivo anterior divergem da fonte; inspecione a pasta de aquisição')
        name=cached.get('filename','')
        if name in ('source.mp4','source.mkv','source.webm'):
            file=target/name
            if file.is_file() and file.stat().st_size<=limit and acquisition.digest_file(file)==cached.get('sha256'):
                cached['reused']=True
                print('Arquivo existente validado; reutilizando original.',flush=True)
                return file,cached
        raise ValueError('Arquivo anterior inconsistente; inspecione a pasta de aquisição')
    if target.exists(): raise ValueError('Pasta anterior incompleta; inspecione antes de tentar novamente')
    used=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
    available=min(limit-used,shutil.disk_usage(root).free-128*1024*1024)
    if available<=0: raise ValueError('Limite de armazenamento ou espaço livre insuficiente')
    last=[-1]
    with tempfile.TemporaryDirectory(prefix='youtube_partial_',dir=root) as work:
        temp=Path(work)
        def progress(data):
            size=sum(p.stat().st_size for p in temp.rglob('*') if p.is_file())
            if size>available: raise ValueError('Download excedeu o limite de armazenamento')
            total=data.get('total_bytes') or data.get('total_bytes_estimate')
            downloaded=data.get('downloaded_bytes') or 0
            if total and total>available: raise ValueError('Arquivo excede o limite de armazenamento')
            if total and data.get('status')=='downloading':
                percent=max(0,min(100,int(downloaded*100/total)))
                bucket=percent//5
                if bucket!=last[0]: print(f'Download da faixa atual: {percent}% ({downloaded}/{total} bytes)',flush=True); last[0]=bucket
            elif data.get('status')=='downloading' and last[0]<0:
                print('Download iniciado; tamanho total desconhecido.',flush=True); last[0]=0
        options={'outtmpl':str(temp/'source.%(ext)s'),'noplaylist':True,'allowed_extractors':['youtube'],
                 'quiet':True,'no_warnings':True,'socket_timeout':15,'retries':2,'max_filesize':available,
                 'format':f'bv*[height<={quality}][has_drm!=true]+ba[has_drm!=true]/b[height<={quality}][has_drm!=true]',
                 'merge_output_format':'mkv','progress_hooks':[progress], 'js_runtimes':{}, 'remote_components':[], 'proxy':''}
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info=ydl.extract_info(parsed['url'],download=False)
                if not info or info.get('id')!=parsed['id']: raise ValueError('Gravação indisponível ou identificador inconsistente')
                if info.get('is_live') or info.get('live_status') in ('is_live','is_upcoming','is_post_live'):
                    raise ValueError('Live em andamento ou gravação ainda não finalizada')
                if info.get('live_status') not in ('not_live','was_live'):
                    raise ValueError('Não foi possível confirmar a disponibilidade da gravação')
                print('Estado confirmado; iniciando aquisição autorizada.',flush=True)
                ydl.process_ie_result(info,download=True)
        except yt_dlp.utils.DownloadError as exc:
            message=str(exc).lower()
            if 'requested format' in message or 'no video formats' in message:
                raise ValueError('Nenhum formato permitido foi disponibilizado. O adaptador não executa desafios JavaScript; use o arquivo original autorizado.') from None
            if any(x in message for x in ('403','401','forbidden','sign in','login','private','age-restricted','members-only')):
                raise ValueError('Acesso restrito ou negado; use original autorizado fornecido pelo criador') from None
            if any(x in message for x in ('404','unavailable','removed','not found')):
                raise ValueError('Vídeo indisponível ou gravação ainda não publicada') from None
            raise ValueError('Falha de rede ou extração; verifique dependências e acesso permitido') from None
        files=[p for p in temp.iterdir() if p.is_file() and p.name in ('source.mp4','source.mkv','source.webm')]
        if len(files)!=1 or not files[0].stat().st_size or sum(p.stat().st_size for p in temp.rglob('*') if p.is_file())>available:
            raise ValueError('Aquisição incompleta ou acima do limite de armazenamento')
        media=files[0]
        probe=subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_type','-of','json',str(media)],capture_output=True,text=True,timeout=30)
        if probe.returncode: raise ValueError('Arquivo obtido não pôde ser validado pelo ffprobe')
        try: types={s['codec_type'] for s in json.loads(probe.stdout)['streams']}
        except (ValueError,KeyError,TypeError): raise ValueError('Metadados da mídia inválidos') from None
        if not {'audio','video'}<=types: raise ValueError('Arquivo obtido não contém áudio e vídeo')
        result={**metadata,'url':parsed['url'],'credit':metadata.get('channel'),'sha256':acquisition.digest_file(media),
                'filename':media.name,'kind':'youtube','reused':False,'local_path':str((target/media.name).resolve())}
        target.mkdir(exist_ok=False)
        os.replace(media,target/media.name)
        (target/'metadata.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return target/result['filename'],result
