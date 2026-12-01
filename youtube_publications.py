"""Rascunhos locais de publicação. Não executa upload nem guarda credenciais."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import quality
import review_queue
import threading
import re

STATES=('rascunho','aguardando aprovação','aprovado','aguardando envio','enviando','enviado','agendado','publicado','falha')


def fortaleza_utc(value):
    try: local=datetime.fromisoformat(value)
    except (ValueError,TypeError): raise ValueError('Horário local inválido.') from None
    if local.tzinfo is not None: raise ValueError('Informe horário local sem fuso.')
    zone=ZoneInfo('America/Fortaleza')
    first=local.replace(tzinfo=zone,fold=0); second=local.replace(tzinfo=zone,fold=1)
    if first.utcoffset()!=second.utcoffset(): raise ValueError('Horário local ambíguo ou inexistente.')
    return first.astimezone(timezone.utc).isoformat().replace('+00:00','Z')


def connect(path=None):
    db=review_queue.connect(path) if path is not None else review_queue.connect()
    db.execute('CREATE TABLE IF NOT EXISTS youtube_publications (id INTEGER PRIMARY KEY, clip_id INTEGER NOT NULL UNIQUE, state TEXT NOT NULL, data TEXT NOT NULL, sha256 TEXT, video_id TEXT, error TEXT)')
    columns={x[1] for x in db.execute('PRAGMA table_info(youtube_publications)')}
    for name,kind in (('progress','INTEGER'),('remote_status','TEXT')):
        if name not in columns: db.execute(f'ALTER TABLE youtube_publications ADD COLUMN {name} {kind}')
    db.commit(); return db


def validate(data):
    if not isinstance(data,dict): raise ValueError('Dados inválidos')
    allowed={'title','description','tags','category','privacy','publish_at','publish_local','made_for_kids','synthetic','credit','rights_confirmed'}
    if set(data)-allowed: raise ValueError('Campos não reconhecidos')
    title=data.get('title',''); description=data.get('description',''); tags=data.get('tags',[])
    if not isinstance(title,str) or not title.strip() or len(title)>100 or any(c in title for c in '<>'): raise ValueError('Título inválido')
    if not isinstance(description,str) or len(description)>5000 or any(c in description for c in '<>'): raise ValueError('Descrição inválida')
    if not isinstance(tags,list) or len(tags)>30 or any(not isinstance(x,str) or not x.strip() or len(x)>100 for x in tags) or sum(len(x)+1 for x in tags)>500: raise ValueError('Tags inválidas')
    if data.get('privacy') not in ('private','unlisted','public'): raise ValueError('Privacidade inválida')
    if not isinstance(data.get('category'),str) or not data['category'].isdigit() or len(data['category'])>4: raise ValueError('Categoria inválida')
    for key in ('made_for_kids','synthetic','rights_confirmed'):
        if type(data.get(key)) is not bool: raise ValueError('Confirme os campos de conteúdo e direitos')
    if not isinstance(data.get('credit',''),str) or len(data.get('credit',''))>1000: raise ValueError('Créditos inválidos')
    date=data.get('publish_at','')
    if not isinstance(date,str): raise ValueError('Data inválida')
    if date:
        try: stamp=datetime.fromisoformat(date.replace('Z','+00:00'))
        except ValueError: raise ValueError('Data inválida: informe ISO 8601 com fuso horário') from None
        if stamp.tzinfo is None or stamp.utcoffset() is None or stamp<=datetime.now(timezone.utc): raise ValueError('Agendamento requer data futura com fuso')
        if data['privacy']!='private': raise ValueError('Agendamento exige privacidade privada no envio')
    local=data.get('publish_local','')
    if not isinstance(local,str) or (local and fortaleza_utc(local)!=date): raise ValueError('Horário local não corresponde ao UTC informado')
    return data


def save(clip_id,data,path=None):
    validate(data)
    with closing(connect(path)) as db:
        if not db.execute('SELECT 1 FROM clips WHERE id=?',(clip_id,)).fetchone(): raise ValueError('Corte não encontrado')
        old=db.execute('SELECT state FROM youtube_publications WHERE clip_id=?',(clip_id,)).fetchone()
        if old and old[0] not in ('rascunho','aguardando aprovação'): raise ValueError('Este registro não pode ser alterado neste estado')
        db.execute('INSERT INTO youtube_publications(clip_id,state,data) VALUES (?, ?, ?) ON CONFLICT(clip_id) DO UPDATE SET data=excluded.data,state=excluded.state',
                   (clip_id,'rascunho',json.dumps(data,ensure_ascii=False))); db.commit()


def list_items(path=None):
    with closing(connect(path)) as db:
        return [dict(id=i,clip_id=c,state=s,data=json.loads(d),video_id=v,error=e,progress=p,remote_status=json.loads(r) if r else None) for i,c,s,d,v,e,p,r in db.execute('SELECT id,clip_id,state,data,video_id,error,progress,remote_status FROM youtube_publications ORDER BY id DESC')]


def approve(identifier,path=None):
    with closing(connect(path)) as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT p.clip_id,p.state,p.data,c.file,c.status FROM youtube_publications p JOIN clips c ON c.id=p.clip_id WHERE p.id=?',(identifier,)).fetchone()
        if not row: raise ValueError('Publicação não encontrada')
        clip_id,state,raw,file,status=row; data=validate(json.loads(raw))
        if state not in ('rascunho','aguardando aprovação'): raise ValueError('Estado não permite aprovação')
        if status!='aprovado' or not data['rights_confirmed']: raise ValueError('Exige corte aprovado e direitos confirmados')
        target=Path(file).resolve(); output=(Path(__file__).resolve().parent/'output').resolve()
        if not target.is_relative_to(output) or target.suffix.lower()!='.mp4': raise ValueError('Vídeo fora da biblioteca local')
        report=quality.inspect(target,full_decode=True); checks=report['checks']
        if any(checks.get(k)!='ok' for k in ('arquivo','integridade','vertical','audio')): raise ValueError('Validação técnica insuficiente')
        duplicate=db.execute("SELECT 1 FROM youtube_publications WHERE sha256=? AND id<>? AND state NOT IN ('rascunho','falha')",(report['sha256'],identifier)).fetchone()
        if duplicate: raise ValueError('Vídeo idêntico já está na fila')
        db.execute('UPDATE youtube_publications SET state=?,sha256=? WHERE id=?',('aprovado',report['sha256'],identifier)); db.commit()


def recover_interrupted(path=None):
    with closing(connect(path)) as db:
        db.execute("UPDATE youtube_publications SET state='falha',error='Resultado incerto após interrupção; verifique o YouTube Studio antes de qualquer nova tentativa.' WHERE state='enviando'")
        db.commit()


def start_upload(identifier,confirmation,path=None):
    import youtube_auth
    if not isinstance(confirmation,dict) or confirmation.get('confirmed') is not True or confirmation.get('rights') is not True:
        raise ValueError('Confirme canal, vídeo e direitos de publicação.')
    channel=youtube_auth.channel()
    if confirmation.get('channel_id')!=channel['id']: raise ValueError('Canal diferente do canal confirmado; revise.')
    with closing(connect(path)) as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT p.clip_id,p.state,p.data,p.sha256,c.file,c.status FROM youtube_publications p JOIN clips c ON c.id=p.clip_id WHERE p.id=?',(identifier,)).fetchone()
        if not row: raise ValueError('Publicação não encontrada')
        clip_id,state,raw,digest,file,clip_status=row; data=validate(json.loads(raw))
        if state!='aprovado' or clip_status!='aprovado' or not data['rights_confirmed'] or confirmation.get('clip_id')!=clip_id: raise ValueError('Corte, direitos ou aprovação inválidos.')
        if confirmation.get('privacy')!=data['privacy'] or confirmation.get('publish_at','')!=data.get('publish_at',''): raise ValueError('Privacidade ou horário foram alterados; confirme novamente.')
        if db.execute("SELECT 1 FROM youtube_publications WHERE state='enviando' OR (state='falha' AND error LIKE 'Resultado incerto%')").fetchone(): raise ValueError('Há envio em andamento ou resultado incerto; reconcilie antes de continuar.')
        first=not db.execute('SELECT 1 FROM youtube_publications WHERE video_id IS NOT NULL').fetchone()
        if first and (data['privacy']!='private' or data.get('publish_at')): raise ValueError('O primeiro envio deve ser privado e sem agendamento.')
        target=Path(file).resolve(); output=(Path(__file__).resolve().parent/'output').resolve()
        if not target.is_relative_to(output) or not target.is_file() or quality.sha256(target)!=digest: raise ValueError('O vídeo foi alterado ou está indisponível; revise novamente.')
        db.execute("UPDATE youtube_publications SET state='enviando',progress=0,error=NULL WHERE id=?",(identifier,));db.commit()
    threading.Thread(target=_upload,args=(identifier,target,data,path,channel['id'],digest),daemon=True).start()


def _upload(identifier,target,data,path=None,expected_channel=None,expected_hash=None):
    try:
        import youtube_auth
        from googleapiclient.http import MediaFileUpload
        service=youtube_auth.service()
        channels=service.channels().list(part='snippet',mine=True,maxResults=10).execute().get('items',[])
        if len(channels)!=1 or not expected_channel or channels[0].get('id')!=expected_channel: raise ValueError('Canal mudou antes do envio')
        if not expected_hash or quality.sha256(target)!=expected_hash: raise ValueError('Arquivo mudou antes do envio')
        status={'privacyStatus':data['privacy'],'selfDeclaredMadeForKids':data['made_for_kids'],'containsSyntheticMedia':data['synthetic']}
        if data.get('publish_at'):
            stamp=datetime.fromisoformat(data['publish_at'].replace('Z','+00:00')).astimezone(timezone.utc)
            status['publishAt']=stamp.isoformat().replace('+00:00','Z')
        description=data['description']+('\n\nCréditos: '+data['credit'] if data.get('credit') else '')
        if len(description)>5000: raise ValueError('Descrição com créditos excede o limite')
        body={'snippet':{'title':data['title'],'description':description,'tags':data['tags'],'categoryId':data['category']},'status':status}
        media=MediaFileUpload(str(target),mimetype='video/mp4',chunksize=8*1024*1024,resumable=True)
        request=service.videos().insert(part='snippet,status',body=body,media_body=media)
        result=None
        while result is None:
            progress,result=request.next_chunk(num_retries=0)
            if progress:
                with closing(connect(path)) as db: db.execute('UPDATE youtube_publications SET progress=? WHERE id=?',(max(0,min(99,int(progress.progress()*100))),identifier));db.commit()
        video_id=result.get('id')
        if not isinstance(video_id,str) or not video_id: raise ValueError('Resposta sem ID')
        # Persiste o ID antes de consultar status, para evitar um segundo envio.
        with closing(connect(path)) as db:
            db.execute("UPDATE youtube_publications SET state='enviado',video_id=?,progress=100 WHERE id=?",(video_id,identifier));db.commit()
        try:
            remote=service.videos().list(part='status,processingDetails',id=video_id).execute().get('items',[])
            if remote:
                info={'status':remote[0].get('status',{}),'processingDetails':remote[0].get('processingDetails',{})}
                confirmed=info['status'].get('publishAt')
                with closing(connect(path)) as db:
                    db.execute('UPDATE youtube_publications SET remote_status=?,state=? WHERE id=?',(json.dumps(info), 'agendado' if confirmed else 'enviado',identifier));db.commit()
        except Exception: pass
    except Exception:
        with closing(connect(path)) as db:
            db.execute("UPDATE youtube_publications SET state='falha',error='Resultado incerto; verifique o YouTube Studio antes de qualquer nova tentativa.' WHERE id=? AND video_id IS NULL",(identifier,));db.commit()


def refresh_remote(identifier,path=None):
    import youtube_auth
    with closing(connect(path)) as db:
        row=db.execute('SELECT video_id FROM youtube_publications WHERE id=?',(identifier,)).fetchone()
    if not row or not row[0]: raise ValueError('Não há ID remoto confirmado.')
    try:
        items=youtube_auth.service().videos().list(part='status,processingDetails',id=row[0]).execute().get('items',[])
        if len(items)!=1: raise ValueError('Vídeo não encontrado no canal conectado.')
        info={'status':items[0].get('status',{}),'processingDetails':items[0].get('processingDetails',{})}
        status=info['status']; state='agendado' if status.get('publishAt') else ('publicado' if status.get('privacyStatus')=='public' else 'enviado')
        with closing(connect(path)) as db:
            db.execute('UPDATE youtube_publications SET remote_status=?,state=? WHERE id=?',(json.dumps(info),state,identifier));db.commit()
        return info
    except ValueError: raise
    except Exception: raise ValueError('Não foi possível consultar o estado remoto.') from None


def reconcile(identifier,video_id,path=None):
    import youtube_auth
    if not isinstance(video_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{11}',video_id): raise ValueError('ID do vídeo inválido.')
    with closing(connect(path)) as db:
        row=db.execute('SELECT state,error,video_id,data FROM youtube_publications WHERE id=?',(identifier,)).fetchone()
    if not row or row[0]!='falha' or not (row[1] or '').startswith('Resultado incerto') or row[2]: raise ValueError('Este registro não está aguardando reconciliação.')
    try:
        channel=youtube_auth.channel(); result=youtube_auth.service().videos().list(part='snippet,status,processingDetails',id=video_id).execute()
        items=result.get('items',[])
        if len(items)!=1 or items[0].get('id')!=video_id or items[0].get('snippet',{}).get('channelId')!=channel['id'] or items[0].get('snippet',{}).get('title')!=json.loads(row[3])['title']: raise ValueError('Vídeo ou título não corresponde ao canal e ao rascunho.')
        info={'status':items[0].get('status',{}),'processingDetails':items[0].get('processingDetails',{})}
        with closing(connect(path)) as db:
            duplicate=db.execute('SELECT 1 FROM youtube_publications WHERE video_id=? AND id<>?',(video_id,identifier)).fetchone()
            if duplicate: raise ValueError('Este ID já está associado a outro registro.')
            db.execute("UPDATE youtube_publications SET state='enviado',video_id=?,progress=100,error=NULL,remote_status=? WHERE id=? AND state='falha' AND video_id IS NULL",(video_id,json.dumps(info),identifier));db.commit()
    except ValueError: raise
    except Exception: raise ValueError('Não foi possível verificar o vídeo no canal.') from None
