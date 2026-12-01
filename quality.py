"""Verificações técnicas aproximadas; não aprovam conteúdo editorial."""
import hashlib
import json
from pathlib import Path
import re
import subprocess


def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''): digest.update(chunk)
    return digest.hexdigest()


def seconds(value):
    h,m,s=value.split(':'); return int(h)*3600+int(m)*60+float(s)


def inspect(file, metadata=None, others=(), full_decode=True):
    file=Path(file); metadata=metadata or {}
    result={'revisao_humana':'obrigatória','sincronizacao_av':'não verificada', 'checks':{}}
    checks=result['checks']
    if not file.is_file() or file.stat().st_size==0:
        checks['arquivo']='falha'; return result
    checks['arquivo']='ok'
    try:
        probe=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,width,height',
                              '-of','json',str(file)],capture_output=True,text=True,timeout=30,check=True)
        info=json.loads(probe.stdout); duration=float(info['format']['duration'])
        streams=info['streams']; video=next((s for s in streams if s.get('codec_type')=='video'),{})
        width,height=video.get('width',0),video.get('height',0)
        checks['resolucao']='ok' if (width,height)==(1080,1920) else 'revisar'
        checks['vertical']='ok' if width and height and abs(width/height-9/16)<.01 else 'falha'
        checks['duracao']='ok' if 1<=duration<=180 else 'revisar'
        checks['audio']='ok' if any(s.get('codec_type')=='audio' for s in streams) else 'falha'
        checks['integridade']=('ok' if subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(file),'-f','null','-'],capture_output=True,timeout=120).returncode==0 else 'falha') if full_decode else 'decodificação completa pendente'
        ass=file.with_suffix('.ass')
        if ass.is_file():
            lines=[x.split(',',9) for x in ass.read_text(encoding='utf-8-sig').splitlines() if x.startswith('Dialogue:')]
            valid=all(len(x)==10 and 0<=seconds(x[1])<seconds(x[2])<=duration+.1 for x in lines)
            checks['legendas_timestamps']='limites ok; sincronização exige revisão' if lines and valid else 'revisar'
        else: checks['legendas_timestamps']='não disponíveis'
        result.update(duration=duration,width=width,height=height)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError,json.JSONDecodeError):
        checks['integridade']='falha ou verificação indisponível'
    source=metadata.get('source') or {}; sem=metadata.get('semantic') or {}; manual=metadata.get('revisao_manual') or {}
    source=source if isinstance(source,dict) else {}; sem=sem if isinstance(sem,dict) else {}; manual=manual if isinstance(manual,dict) else {}
    checks['creditos']='informados; revisar' if any(source.get(x) for x in ('credit','creator','channel')) else 'ausentes ou não informados'
    checks['metadados']='informados; revisar' if (manual.get('titulo') or sem.get('titulo')) and (manual.get('descricao') or sem.get('descricao')) else 'incompletos'
    digest=sha256(file); duplicates=[]
    for other in others:
        other=Path(other)
        try:
            if other.is_file() and other.resolve()!=file.resolve() and other.stat().st_size==file.stat().st_size and sha256(other)==digest: duplicates.append(str(other))
        except OSError: continue
    result['sha256']=digest; result['duplicates']=duplicates
    checks['duplicacao']='arquivo idêntico encontrado' if duplicates else 'nenhum arquivo idêntico comparado'
    return result
