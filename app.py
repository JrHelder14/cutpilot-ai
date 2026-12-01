"""Interface local para processamento e revisão manual."""
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import sqlite3
import shutil
from urllib.request import build_opener, ProxyHandler
from collections import deque
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, render_template, request, send_file
import review_queue
import capture
import editing
import resource_metrics
import benchmark_monitor
import youtube_provider
import source_policy
import youtube_publications
import youtube_auth
import copilot
import creator
import director
import gemini_director
import autopilot
import elevenlabs_voice
import clipper
import math
import logging
from log_sanitizer import SecretFilter, redact
from studio_routes import studio
import library_routes
import publication_routes

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
app.logger.addFilter(SecretFilter())
logging.getLogger('werkzeug').addFilter(SecretFilter())
app.config['MAX_CONTENT_LENGTH'] = 4 * 1024**3
app.register_blueprint(studio)
library_routes.register(app, lambda: ROOT)
publication_routes.register(app)
TOKEN = secrets.token_urlsafe(32)
lock = threading.Lock()
task = {'process': None, 'logs': deque(maxlen=500), 'exit': None, 'started': None}
cpu_previous = None
youtube_previews = {}
autopilot_thread = None
autopilot_worker_id = None
autopilot_worker_error = None


def history_db():
    (ROOT/'output').mkdir(exist_ok=True)
    db=sqlite3.connect(ROOT/'output'/'interface_history.sqlite3')
    db.execute('CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, started REAL NOT NULL, ended REAL, exit_code INTEGER, log TEXT)')
    return db


def register_task(process, kind):
    started=time.time()
    with closing(history_db()) as db:
        job=db.execute('INSERT INTO jobs(kind,started) VALUES (?,?)',(kind,started)).lastrowid
        db.commit()
    task.update(process=process,exit=None,logs=deque(maxlen=500),started=started)
    threading.Thread(target=collect,args=(process,job),daemon=True).start()


@app.before_request
def protect():
    if request.host.split(':')[0] not in ('127.0.0.1', 'localhost'):
        abort(403)
    if request.method == 'POST' and request.headers.get('X-Local-Token') != TOKEN:
        abort(403)
    if request.method == 'POST' and (request.path in ('/api/start','/api/rerender','/api/creator/render','/api/director/gemini','/api/director/voice','/api/creator/preview') or request.path.startswith('/api/copilot/')) and autopilot_thread and autopilot_thread.is_alive():
        return jsonify(error='Aguarde a produção Autopilot em andamento.'), 409


@app.get('/')
def index():
    return render_template('index.html', token=TOKEN)


def autopilot_launch(identifier):
    global autopilot_thread, autopilot_worker_id, autopilot_worker_error
    with lock:
        if (autopilot_thread and autopilot_thread.is_alive()) or (task['process'] and task['process'].poll() is None):
            raise ValueError('Já existe processamento ativo; aguarde.')
        job=autopilot.status(identifier)
        if job['state'] not in ('pronta','falha local','em andamento'):
            raise ValueError('A tarefa exige aprovação ou reconciliação antes de continuar.')
        def work():
            global autopilot_worker_error
            try:
                while True:
                    current=autopilot.advance(identifier)
                    if current['state']!='pronta': break
            except Exception as exc:
                autopilot_worker_error='Não foi possível avançar a etapa ('+type(exc).__name__+'). Confira o estado e o erro registrados.'
        autopilot_worker_id=identifier
        autopilot_worker_error=None
        autopilot_thread=threading.Thread(target=work,daemon=True)
        autopilot_thread.start()


@app.get('/api/autopilot/latest')
def autopilot_latest():
    with closing(autopilot.connect()) as db:
        row=db.execute('SELECT id FROM jobs ORDER BY updated DESC LIMIT 1').fetchone()
    return jsonify(id=row[0] if row else None)


@app.post('/api/autopilot')
def autopilot_create():
    data=request.get_json(silent=True) or {}
    try:
        if data.get('rights') is not True or data.get('external') is not True:
            raise ValueError('Confirme os direitos e o processamento externo.')
        source_policy.validate(str(data.get('url','')),True)
        if not os.environ.get('GEMINI_API_KEY') or not os.environ.get('GEMINI_MODEL'):
            raise ValueError('Configure GEMINI_API_KEY e GEMINI_MODEL no servidor.')
        with lock:
            if (autopilot_thread and autopilot_thread.is_alive()) or (task['process'] and task['process'].poll() is None):
                raise ValueError('Já existe processamento ativo; aguarde.')
            identifier=autopilot.create(data['url'],True,True)
        autopilot_launch(identifier)
        return jsonify(id=identifier),202
    except (ValueError,TypeError,KeyError) as exc: return jsonify(error=str(exc)),400


@app.get('/api/autopilot/<identifier>')
def autopilot_status(identifier):
    try:
        job=autopilot.status(identifier)
        job['worker_active']=bool(autopilot_thread and autopilot_thread.is_alive() and autopilot_worker_id==identifier)
        job['worker_error']=autopilot_worker_error if autopilot_worker_id==identifier else None
        return jsonify(job)
    except ValueError as exc: return jsonify(error=str(exc)),404


@app.get('/api/autopilot/<identifier>/source')
def autopilot_source(identifier):
    try:
        data=autopilot.status(identifier)['data']
        source=Path(data['source']).resolve()
        local_authorized=(data.get('authorized') is True and data.get('source_policy',{}).get('kind')=='local')
        if (not local_authorized and not source.is_relative_to((ROOT/'output').resolve())) or source.suffix.lower() not in ('.mp4','.mkv','.webm','.mov') or not source.is_file(): abort(404)
        return send_file(source,conditional=True)
    except (ValueError,KeyError): abort(404)


@app.post('/api/autopilot/<identifier>/continue')
def autopilot_continue(identifier):
    try:
        autopilot_launch(identifier)
        return jsonify(ok=True),202
    except ValueError as exc: return jsonify(error=str(exc)),409


@app.post('/api/autopilot/<identifier>/cancel')
def autopilot_cancel(identifier):
    data=request.get_json(silent=True) or {}
    try:
        if data.get('confirmed') is not True: raise ValueError('Confirme o cancelamento da tarefa.')
        autopilot.cancel(identifier)
        return jsonify(ok=True)
    except ValueError as exc: return jsonify(error=str(exc)),409


@app.post('/api/autopilot/<identifier>/approve')
def autopilot_approve(identifier):
    data=request.get_json(silent=True) or {}
    try:
        job=autopilot.status(identifier); length=clipper.duration(job['data']['source'])
        gameplay=data['gameplay']; speech=data['speech']; compositions=data['compositions']
        if not isinstance(gameplay,list) or not gameplay or not isinstance(speech,list) or len(speech)!=2 or not isinstance(compositions,list) or not compositions:
            raise ValueError('Informe os trechos de gameplay e de fala.')
        for item in gameplay+compositions:
            a,b=float(item['start']),float(item['end'])
            if not all(map(math.isfinite,(a,b))) or not 0<=a<b<=length: raise ValueError('Intervalo fora da fonte.')
            layout=item.get('layout','gameplay')
            if layout not in ('gameplay','generic','presenter_safe','streamer_full','split_streamer_top'): raise ValueError('Layout inválido.')
            if layout=='split_streamer_top' and not item.get('facecam'): raise ValueError('Marque a facecam para usar o split.')
            editing.config(layout=layout,facecam=item.get('facecam'))
        s,e=map(float,speech)
        if not all(map(math.isfinite,(s,e))) or not 0<=s<e<=length: raise ValueError('Intervalo da fala inválido.')
        if abs(float(compositions[0]['start'])-s)>.001 or abs(float(compositions[-1]['end'])-e)>.001 or any(abs(float(x['end'])-float(y['start']))>.001 for x,y in zip(compositions,compositions[1:])):
            raise ValueError('As composições devem cobrir toda a fala, sem lacunas.')
        if job['stage']=='montagem' and job['state']=='falha local':
            voice_duration,_=creator.probe(job['data']['voice'])
            if sum(float(x['end'])-float(x['start']) for x in gameplay)<voice_duration:
                raise ValueError('A gameplay selecionada não cobre a narração já gerada.')
            autopilot.correct_composition(identifier,data.get('script'),gameplay,speech,compositions,data.get('confirmed'))
            autopilot_launch(identifier)
        else:
            autopilot.approve(identifier,data.get('script'),gameplay,speech,compositions,data.get('confirmed'))
        return jsonify(ok=True)
    except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as exc: return jsonify(error=str(exc)),400


@app.get('/api/autopilot/<identifier>/voice-estimate')
def autopilot_voice_estimate(identifier):
    try:
        job=autopilot.status(identifier)
        if job['stage']!='autorizacao_voz': raise ValueError('Aprove o roteiro primeiro.')
        voice=os.environ.get('ELEVENLABS_VOICE_ID','')
        if not voice: raise ValueError('Configure ELEVENLABS_VOICE_ID no servidor.')
        text=job['data']['script']; cache=ROOT/'output'/'elevenlabs_cache'
        key=elevenlabs_voice.key_for(text,voice); audio=cache/(key+'.mp3'); alignment=cache/(key+'.json')
        cached=False
        if audio.is_file() and alignment.is_file():
            try:
                elevenlabs_voice.words_from_alignment(text,json.loads(alignment.read_text(encoding='utf-8')))
                cached=audio.stat().st_size>0
            except (ValueError,OSError,TypeError): pass
        return jsonify(script=text,voice_id=voice,characters=len(text),cache=cached,model=elevenlabs_voice.MODEL,
                       key_available=bool(os.environ.get('ELEVENLABS_API_KEY')),
                       warning='Caracteres não são créditos; custo e multiplicadores não foram confirmados. Autorize o teto mesmo se o cache ficar indisponível.')
    except ValueError as exc: return jsonify(error=str(exc)),400


@app.post('/api/autopilot/<identifier>/voice')
def autopilot_voice(identifier):
    data=request.get_json(silent=True) or {}
    try:
        job=autopilot.status(identifier); voice=os.environ.get('ELEVENLABS_VOICE_ID','')
        if data.get('script')!=job['data'].get('script') or data.get('voice_id')!=voice or not voice:
            raise ValueError('Roteiro ou voz mudaram; confira novamente a estimativa.')
        estimate=autopilot_voice_estimate(identifier)
        if isinstance(estimate,tuple): raise ValueError('Não foi possível verificar o cache de voz.')
        voice_info=estimate.get_json()
        if not voice_info['cache'] and not voice_info['key_available']:
            raise ValueError('Sem áudio em cache: configure ELEVENLABS_API_KEY no servidor antes de autorizar.')
        autopilot.authorize_voice(identifier,voice,data.get('max_chars'),data.get('confirmed'))
        autopilot_launch(identifier)
        return jsonify(ok=True),202
    except (ValueError,KeyError) as exc: return jsonify(error=str(exc)),400


def collect(process, job):
    for line in process.stdout:
        task['logs'].append(redact(line.rstrip()))
    task['exit'] = process.wait()
    with closing(history_db()) as db:
        db.execute('UPDATE jobs SET ended=?,exit_code=?,log=? WHERE id=?',(time.time(),task['exit'],redact('\n'.join(task['logs'])),job))
        db.commit()


@app.get('/api/status')
def status():
    process = task['process']
    running=bool(process and process.poll() is None)
    lines=[redact(line) for line in task['logs']]
    error=None
    if process and not running and task['exit'] not in (None,0):
        error=next((line.strip() for line in reversed(lines) if line.strip()),'O processo terminou com erro; consulte o registro.')
    return jsonify(running=running, exit=task['exit'], logs=lines,error=error,
                   elapsed_seconds=round(time.time()-task['started'],1) if process and process.poll() is None and task['started'] else None)


@app.get('/api/metrics')
def metrics():
    global cpu_previous
    now=benchmark_monitor.cpu_times(); cpu=None
    if now and cpu_previous and now[1]>cpu_previous[1]:
        cpu=round(100*(1-(now[0]-cpu_previous[0])/(now[1]-cpu_previous[1])),1)
    cpu_previous=now
    try:
        with build_opener(ProxyHandler({})).open('http://127.0.0.1:11434/api/tags',timeout=.5) as response:
            ollama='disponível' if response.status==200 else 'indisponível'
    except OSError: ollama='indisponível'
    return jsonify(cpu_percent=cpu,memory=resource_metrics.memory_snapshot(),disk_free_bytes=shutil.disk_usage(ROOT).free,ollama=ollama)


@app.get('/api/history')
def history():
    with closing(history_db()) as db:
        rows=db.execute('SELECT id,kind,started,ended,exit_code,log FROM jobs ORDER BY id DESC LIMIT 50').fetchall()
    return jsonify([dict(id=r[0],kind=redact(r[1]) if r[1] is not None else None,started=r[2],ended=r[3],exit_code=r[4],log=redact(r[5]) if r[5] is not None else None) for r in rows])


@app.post('/api/youtube/preview')
def youtube_preview():
    data=request.get_json(silent=True) or {}
    try:
        parsed=youtube_provider.parse_single_video(str(data.get('url','')))
        metadata=youtube_provider.get_metadata(parsed,os.environ.get('YOUTUBE_API_KEY'))
        duration=youtube_provider.validate_recording(metadata)
    except (ValueError,OSError) as exc:
        return jsonify(error=str(exc)),400
    token=secrets.token_urlsafe(24)
    with lock:
        now=time.time()
        for key in list(youtube_previews):
            if youtube_previews[key][1]<now: del youtube_previews[key]
        youtube_previews[token]=(parsed['id'],now+300)
    return jsonify(token=token,id=parsed['id'],title=metadata['title'],channel=metadata.get('channel'),duration=duration,state=metadata['state'])


@app.post('/api/start')
def start():
    with lock:
        if autopilot_thread and autopilot_thread.is_alive(): return jsonify(error='Aguarde a produção Autopilot em andamento.'),409
        if task['process'] and task['process'].poll() is None:
            return jsonify(error='Já existe uma tarefa em execução.'), 409
        if request.form.get('authorized') != 'true':
            return jsonify(error='Confirme a autorização da fonte.'), 400
        source = request.form.get('source', '').strip()
        upload = request.files.get('file')
        if upload and upload.filename:
            suffix = Path(upload.filename).suffix.lower()
            if suffix not in ('.mp4', '.webm', '.mkv', '.mov'):
                return jsonify(error='Formato de arquivo não suportado.'), 400
            folder = ROOT / 'output' / 'interface_imports'
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (secrets.token_hex(16) + suffix)
            upload.save(path)
            source = str(path)
        if not source:
            return jsonify(error='Informe uma fonte.'), 400
        mode = request.form.get('mode', 'file')
        if mode not in ('file', 'monitor', 'inbox', 'youtube'):
            return jsonify(error='Modo inválido.'), 400
        if mode=='youtube':
            if upload and upload.filename: return jsonify(error='Não envie arquivo junto ao link do YouTube.'),400
            try: video=youtube_provider.parse_single_video(source)
            except ValueError as exc: return jsonify(error=str(exc)),400
            try: source_policy.require_youtube_acquisition(video)
            except ValueError as exc: return jsonify(error=str(exc)),400
            confirmation=request.form.get('youtube_preview','')
            preview=youtube_previews.get(confirmation)
            if not preview or preview[0]!=video['id'] or preview[1]<time.time():
                return jsonify(error='Consulte título e duração do vídeo antes de iniciar.'),400
            if request.form.get('platform_authorized')!='true':
                return jsonify(error='Confirme permissão da plataforma e dos titulares.'),400
            source=video['url']
        if mode == 'inbox' and (upload and upload.filename or source.startswith(('http://','https://'))):
            return jsonify(error='A inbox exige o caminho local de uma pasta.'), 400
        if source.startswith(('http://', 'https://')):
            parsed = urlsplit(source)
            if not parsed.hostname or parsed.username or parsed.password:
                return jsonify(error='URL inválida.'), 400
        elif mode=='inbox' and not Path(source).is_dir():
            return jsonify(error='Pasta inbox inexistente.'), 400
        elif mode!='inbox' and not Path(source).is_file():
            return jsonify(error='Arquivo local inexistente.'), 400
        if mode != 'inbox':
            try: decision=source_policy.validate(source, True, allow_stream=mode=='monitor')
            except ValueError as exc: return jsonify(error=str(exc)),400
            if mode == 'monitor' and decision['kind'] == 'direct':
                return jsonify(error='Monitoramento remoto indisponível: redirecionamentos não podem ser validados com segurança. Use aquisição de arquivo direto.'),400
        command = [sys.executable, '-u', str(ROOT / ('monitor.py' if mode == 'monitor' else 'main.py'))]
        command += (['--inbox',source] if mode=='inbox' else [source]) + ['--authorized']
        if mode=='youtube':
            try:
                limit=int(request.form.get('max_youtube_mb','2048'))
                quality=int(request.form.get('youtube_quality','720'))
                if not 1<=limit<=4096 or quality not in (720,1080): raise ValueError()
            except ValueError: return jsonify(error='Limite de armazenamento ou qualidade inválidos.'),400
            command += ['--youtube-download','--platform-authorized','--max-acquisition-mb',str(limit),'--quality',str(quality)]
        if mode == 'file' and source.startswith(('http://', 'https://')) and capture.source_type(source) == 'direct':
            command.append('--acquire')
        try:
            threshold = int(request.form.get('threshold', '70'))
            count = int(request.form.get('count', '1'))
        except ValueError:
            return jsonify(error='Limiar ou quantidade inválidos.'), 400
        if not 0 <= threshold <= 100 or not 1 <= count <= 10:
            return jsonify(error='Limiar ou quantidade fora dos limites.'), 400
        command += ['--threshold', str(threshold), '--count', str(count)]
        production=request.form.get('production_profile','padrao')
        if production not in ('padrao','rapidos','completos'): return jsonify(error='Perfil de produção inválido.'),400
        if mode!='monitor': command += ['--production-profile',production]
        transcript=request.form.get('transcript_json','').strip()
        if transcript:
            if mode in ('monitor','inbox') or not Path(transcript).is_file() or Path(transcript).suffix.lower()!='.json': return jsonify(error='Informe uma transcrição JSON local válida para arquivo individual.'),400
            command += ['--transcript-json',transcript]
        layout = request.form.get('layout', '').strip()
        face_text = request.form.get('facecam', '').strip()
        try:
            facecam = [float(x) for x in face_text.replace(',', ' ').split()] if face_text else None
            editing.config(layout=layout or None, facecam=facecam)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if layout: command += ['--layout', layout]
        if facecam is not None: command += ['--facecam', *map(str, facecam)]
        if mode == 'monitor':
            profile = request.form.get('profile', 'rapido')
            if profile not in ('rapido', 'qualidade'): return jsonify(error='Perfil inválido.'), 400
            command += ['--mode', profile]
        elif request.form.get('semantic') == 'true':
            command.append('--semantic')
        credit = request.form.get('credit', '').strip()[:500]
        if credit and mode in ('file','youtube'): command += ['--credit', credit]
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
        env = os.environ.copy(); env['PYTHONIOENCODING'] = 'utf-8'
        process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding='utf-8', errors='replace', creationflags=flags,
                                   start_new_session=os.name != 'nt',env=env)
        register_task(process,mode)
        if mode=='youtube': youtube_previews.pop(confirmation,None)
        return jsonify(ok=True)


@app.post('/api/stop')
def stop():
    with lock:
        process = task['process']
        if process and process.poll() is None:
            try:
                if os.name == 'nt': process.send_signal(signal.CTRL_BREAK_EVENT)
                else: os.killpg(process.pid, signal.SIGINT)
            except OSError:
                return jsonify(error='Não foi possível solicitar interrupção segura; consulte os logs.'), 500
            return jsonify(ok=True, message='Interrupção solicitada; aguarde o encerramento.')
        return jsonify(error='Nenhuma tarefa ativa.'), 400


@app.post('/api/rerender')
def rerender():
    data = request.get_json(silent=True) or {}
    if data.get('subtitle_language', 'Original') != 'Original':
        return jsonify(error='Tradução ainda não validada; use o idioma original.'), 400
    with lock:
        if autopilot_thread and autopilot_thread.is_alive(): return jsonify(error='Aguarde a produção Autopilot em andamento.'),409
        if task['process'] and task['process'].poll() is None:
            return jsonify(error='Já existe uma tarefa em execução.'), 409
        try:
            identifier = int(data['id']); start = float(data['start']); end = float(data['end'])
            size = int(data['font_size']); margin = int(data['margin_v']); split = float(data['split_top'])
            band = float(data.get('split_band',.12)); offset = int(data.get('subtitle_offset',0))
            source = Path(data['source']).resolve()
            facecam = [float(x) for x in str(data.get('facecam','')).replace(',',' ').split()] or None
            game_region = [float(x) for x in str(data.get('game_region','')).replace(',',' ').split()] or None
            game_fit = data.get('game_fit','fill')
            layout = data.get('layout') or ('split_streamer_top' if facecam else 'generic')
            if not source.is_file(): raise ValueError('Arquivo original não encontrado')
            import math
            if not all(math.isfinite(x) for x in (start,end,split,band)) or start < 0 or end <= start or end-start > 600: raise ValueError('Intervalo inválido')
            if not 36<=size<=100 or not 180<=margin<=1100 or not .30<=split<=.45 or not .10<=band<=.20: raise ValueError('Configuração fora dos limites')
            if layout=='split_streamer_top' and facecam and abs(offset)+size+8 > round(1920*band/2): raise ValueError('Legenda não cabe na faixa central')
            import tempfile
            with tempfile.TemporaryDirectory(dir=ROOT/'output') as tmp:
                config_path=Path(tmp)/'editing.json'
                config_path.write_text(json.dumps({'layout':layout,'facecam':facecam,'game_region':game_region,'game_fit':game_fit}),encoding='utf-8')
                editing.config(config_path)
        except (KeyError,TypeError,ValueError,OSError) as exc:
            return jsonify(error=str(exc)), 400
        command=[sys.executable,'-u',str(ROOT/'rerender.py'),str(identifier),str(source),'--start',str(start),'--end',str(end),
                 '--font-size',str(size),'--margin-v',str(margin),'--split-top',str(split),'--split-band',str(band),'--subtitle-offset',str(offset)]
        if facecam: command += ['--facecam',*map(str,facecam)]
        if game_region: command += ['--game-region',*map(str,game_region)]
        command += ['--game-fit',game_fit]
        command += ['--layout',layout]
        flags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0
        env=os.environ.copy(); env['PYTHONIOENCODING']='utf-8'
        process=subprocess.Popen(command,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',
                                 errors='replace',creationflags=flags,start_new_session=os.name!='nt',env=env)
        register_task(process,'reedicao')
        return jsonify(ok=True)


@app.route('/api/copilot/<int:identifier>', methods=['GET','POST'])
def copilot_session(identifier):
    with closing(review_queue.connect()) as db:
        if not db.execute('SELECT 1 FROM clips WHERE id=?',(identifier,)).fetchone(): return jsonify(error='Corte não encontrado.'),404
        db.execute('CREATE TABLE IF NOT EXISTS copilot_history (id INTEGER PRIMARY KEY, clip_id INTEGER NOT NULL, command TEXT NOT NULL, response TEXT NOT NULL, created REAL NOT NULL)')
        if request.method=='GET':
            rows=db.execute('SELECT command,response FROM copilot_history WHERE clip_id=? ORDER BY id DESC LIMIT 30',(identifier,)).fetchall()
            return jsonify([{'command':x,'response':json.loads(y)} for x,y in reversed(rows)])
        if task['process'] and task['process'].poll() is None: return jsonify(error='Aguarde a tarefa atual terminar.'),409
        data=request.get_json(silent=True) or {}; current=data.get('current')
        if not isinstance(current,dict): return jsonify(error='Configuração atual inválida.'),400
        try:
            previous=[row[0] for row in db.execute('SELECT command FROM copilot_history WHERE clip_id=? ORDER BY id DESC LIMIT 3',(identifier,)).fetchall()][::-1]
            result=copilot.propose(data.get('command'),current,history=previous)
            if result['operation']=='metadata':
                if set(result['changes'])-{'titulo','descricao','hashtags','creditos'} or any(not isinstance(v,str) or len(v)>500 for v in result['changes'].values()): raise ValueError('Metadados inválidos')
            elif result['changes']:
                import tempfile, math
                proposed={**current,**result['changes']}
                start=float(proposed['start']); end=float(proposed['end'])
                if not all(math.isfinite(x) for x in (start,end)) or start<0 or end<=start or end-start>600: raise ValueError('Intervalo inválido')
                values={key:proposed[key] for key in editing.DEFAULT if key in proposed}
                for key in ('facecam','game_region'):
                    if isinstance(values.get(key),str): values[key]=[float(x) for x in values[key].replace(',',' ').split()] or None
                with tempfile.TemporaryDirectory(dir=ROOT/'output') as tmp:
                    path=Path(tmp)/'edit.json'; path.write_text(json.dumps(values),encoding='utf-8'); editing.config(path)
        except (ValueError,KeyError,TypeError,OverflowError) as exc:
            return jsonify(error=str(exc)),400
        db.execute('INSERT INTO copilot_history(clip_id,command,response,created) VALUES (?,?,?,?)',(identifier,data['command'],json.dumps(result,ensure_ascii=False),time.time())); db.commit()
        return jsonify(result)


gemini_marker=ROOT/'output'/'gemini_director'/'job_state.json'
gemini_job={'running':False,'result':None,'error':None,'uncertain':False,'started':None,'diagnostic':None}
gemini_job_lock=threading.Lock()
gemini_worker_thread=None


def gemini_save(state):
    gemini_marker.parent.mkdir(parents=True,exist_ok=True)
    temp=gemini_marker.with_suffix('.tmp')
    temp.write_text(json.dumps({'state':state,'diagnostic':gemini_job.get('diagnostic')}),encoding='utf-8')
    os.replace(temp,gemini_marker)


def gemini_recover():
    if gemini_worker_thread is None and gemini_marker.exists():
        try:
            stored=json.loads(gemini_marker.read_text(encoding='utf-8')); state=stored.get('state')
            gemini_job['diagnostic']=stored.get('diagnostic')
        except (OSError,ValueError): state='uncertain'
        if state in ('running','uncertain'):
            gemini_job.update(running=False,uncertain=True,error='Análise interrompida ou resultado incerto. Confira o AI Studio antes de liberar nova tentativa.')


@app.get('/api/director/gemini')
def gemini_status():
    with gemini_job_lock:
        gemini_recover()
        if gemini_job['running'] and time.monotonic()-gemini_job['started']>210:
            gemini_job.update(running=False,uncertain=True,error='Tempo limite excedido; resultado incerto. Confira o AI Studio antes de tentar novamente.')
            gemini_save('uncertain')
        return jsonify({**gemini_job, 'configured_model':os.environ.get('GEMINI_MODEL','')})


@app.post('/api/director/gemini/resolve')
def gemini_resolve():
    with gemini_job_lock:
        gemini_recover()
        if (request.get_json(silent=True) or {}).get('confirmed') is not True: return jsonify(error='Confirme a verificação do resultado no AI Studio.'),400
        if gemini_worker_thread and gemini_worker_thread.is_alive(): return jsonify(error='O trabalhador ainda está ativo; aguarde ou reinicie o servidor.'),409
        gemini_save('resolved')
        gemini_job.update(running=False,uncertain=False,error=None,result=None,started=None,diagnostic=None)
    return jsonify(ok=True)


@app.post('/api/director/gemini')
def gemini_start():
    global gemini_worker_thread
    data=request.get_json(silent=True) or {}
    if data.get('consent') is not True: return jsonify(error='Confirme autorização para envio externo e camada gratuita.'),400
    if data.get('purpose')=='script' and (not isinstance(data.get('script_input'),dict) or data['script_input'].get('rejeitar') is not False): return jsonify(error='Selecione uma análise não rejeitada.'),400
    with gemini_job_lock:
        gemini_recover()
        if gemini_job['running'] or (gemini_worker_thread and gemini_worker_thread.is_alive()): return jsonify(error='Já existe uma tarefa Gemini ativa; aguarde antes de solicitar roteiro.'),409
        if gemini_job['uncertain']:
            code=(gemini_job.get('diagnostic') or {}).get('http_status')
            detail=f' Última resposta HTTP {code}.' if isinstance(code,int) else ''
            return jsonify(error='Resultado anterior incerto; confira o AI Studio e use a liberação manual antes de repetir.'+detail),409
        gemini_job.update(running=True,result=None,error=None,uncertain=False,started=time.monotonic(),diagnostic={'stage':'iniciando','response_received':False,'send_started':False})
        gemini_save('running')
    def worker():
        def progress(stage):
            with gemini_job_lock:
                diag=gemini_job['diagnostic']; diag['stage']=stage
                diag['elapsed_seconds']=round(time.monotonic()-gemini_job['started'],2)
                if stage=='envio': diag['send_started']=True
                if stage=='resposta_recebida': diag['response_received']=True
                gemini_save('uncertain' if gemini_job['uncertain'] else 'running')
        try:
            script_input=data.get('script_input') if data.get('purpose')=='script' else None
            result=gemini_director.analyze(data.get('source',''),data.get('start'),data.get('end'),data.get('transcript',''),True,data.get('model') or None,data.get('daily_limit',5),progress=progress,script_input=script_input)
            with gemini_job_lock:
                if not gemini_job['uncertain']:
                    gemini_job['result']=result
                    gemini_save('complete')
        except Exception as exc:
            with gemini_job_lock:
                from urllib.error import HTTPError
                diag=gemini_job['diagnostic']
                diag.update(exception_type=type(exc).__name__,elapsed_seconds=round(time.monotonic()-gemini_job['started'],2))
                if isinstance(exc, HTTPError):
                    diag.update(http_status=exc.code,response_received=True)
                    message=f'Gemini retornou HTTP {exc.code}; nenhuma repetição automática foi feita.'
                elif isinstance(exc, TimeoutError): message='Tempo de rede excedido; resultado incerto. Confira o AI Studio.'
                else: message='Falha na análise ou resposta inválida; confira configuração e AI Studio. Nenhuma repetição automática foi feita.'
                if diag['stage'] in ('resposta_recebida','validacao_resposta'): diag['rejection_reason']='JSON ausente, inválido ou fora do esquema esperado'
                gemini_job.update(error=message,uncertain=True)
                gemini_save('uncertain')
        finally:
            with gemini_job_lock: gemini_job['running']=False
    gemini_worker_thread=threading.Thread(target=worker,daemon=True)
    gemini_worker_thread.start()
    return jsonify(ok=True)


@app.post('/api/director/analyze')
def director_analyze():
    data=request.get_json(silent=True) or {}
    try:
        path=Path(str(data.get('diagnostic',''))).resolve()
        if not path.is_relative_to((ROOT/'output').resolve()) or path.name != 'diagnostico.json' or not path.is_file() or path.stat().st_size > 5_000_000:
            raise ValueError('Informe um diagnostico.json existente dentro de output.')
        report=json.loads(path.read_text(encoding='utf-8-sig'))
        return jsonify(candidates=director.DiagnosticProvider().analyze(report,data.get('count',3),data.get('profile','rapidos')))
    except (ValueError,KeyError,TypeError,OSError) as exc:
        return jsonify(error=str(exc)),400


@app.post('/api/director/validate')
def director_validate():
    try:
        return jsonify(director.validate_plan(request.get_json(silent=True)))
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as exc:
        return jsonify(error=str(exc)),400


@app.post('/api/creator/upload')
def creator_upload():
    item=request.files.get('file')
    if not item or not item.filename: return jsonify(error='Selecione um arquivo.'),400
    suffix=Path(item.filename).suffix.lower()
    if suffix not in ('.mp4','.webm','.mkv','.mov','.wav','.mp3','.m4a','.aac','.flac','.jpg','.jpeg','.png'): return jsonify(error='Formato não suportado.'),400
    folder=ROOT/'output'/'creator_imports'; folder.mkdir(parents=True,exist_ok=True)
    path=folder/(secrets.token_hex(16)+suffix); item.save(path)
    return jsonify(path=str(path))


@app.get('/api/creator/source/<int:identifier>')
def creator_source(identifier):
    with closing(review_queue.connect()) as db:
        row=db.execute('SELECT file FROM clips WHERE id=?',(identifier,)).fetchone()
    if not row: abort(404)
    path=Path(row[0]).resolve()
    if not path.is_relative_to((ROOT/'output').resolve()) or path.suffix.lower()!='.mp4' or not path.is_file(): abort(404)
    return jsonify(path=str(path))


@app.post('/api/creator/preview')
def creator_preview():
    data=request.get_json(silent=True) or {}; text=data.get('text')
    if not isinstance(text,str) or not 1<=len(text.strip())<=1500: return jsonify(error='Informe roteiro de até 1500 caracteres.'),400
    if task['process'] and task['process'].poll() is None: return jsonify(error='Aguarde o processamento atual.'),409
    folder=ROOT/'output'/'creator_previews'; folder.mkdir(parents=True,exist_ok=True)
    name=secrets.token_hex(16); provider=data.get('provider','windows'); ext='.mp3' if provider=='elevenlabs' else '.wav'; path=folder/(name+ext)
    try: creator.generate_voice(text,path,provider,data.get('voice_id'),data.get('confirm_paid') is True,int(data.get('max_chars',500)))
    except (ValueError,OSError,subprocess.SubprocessError) as exc: return jsonify(error=str(exc)),400
    return jsonify(url='/api/creator/preview/'+name+'?format='+ext[1:])


@app.post('/api/creator/elevenlabs/account')
def creator_elevenlabs_account():
    import elevenlabs_voice
    try: return jsonify(elevenlabs_voice.account_info())
    except ValueError as exc: return jsonify(error=str(exc)),400


@app.get('/api/creator/preview/<name>')
def creator_preview_file(name):
    if len(name)!=32 or any(c not in '0123456789abcdef' for c in name): abort(404)
    ext=request.args.get('format','wav')
    if ext not in ('wav','mp3'): abort(404)
    path=ROOT/'output'/'creator_previews'/(name+'.'+ext)
    if not path.is_file(): abort(404)
    return send_file(path,conditional=True)


@app.post('/api/creator/render')
def creator_render():
    data=request.get_json(silent=True) or {}
    with lock:
        if autopilot_thread and autopilot_thread.is_alive(): return jsonify(error='Aguarde a produção Autopilot em andamento.'),409
        if task['process'] and task['process'].poll() is None: return jsonify(error='Já existe uma tarefa em execução.'),409
        try: creator.validate(data)
        except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as exc: return jsonify(error=str(exc)),400
        folder=ROOT/'output'/'creator_jobs'; folder.mkdir(parents=True,exist_ok=True)
        project=folder/(secrets.token_hex(16)+'.json'); project.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        flags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0
        env=os.environ.copy(); env['PYTHONIOENCODING']='utf-8'
        process=subprocess.Popen([sys.executable,'-u',str(ROOT/'creator.py'),str(project)],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',creationflags=flags,start_new_session=os.name!='nt',env=env)
        register_task(process,'creator'); return jsonify(ok=True)


@app.post('/api/director/draft')
def director_draft():
    data=request.get_json(silent=True) or {}
    analysis=data.get('analysis'); nested=isinstance(analysis,dict) and isinstance(analysis.get('result'),dict)
    candidate=analysis['result'] if nested else analysis
    diagnostic={'has_result':nested,'has_rejeitar':isinstance(candidate,dict) and 'rejeitar' in candidate,'rejeitar_type':type(candidate.get('rejeitar')).__name__ if isinstance(candidate,dict) and 'rejeitar' in candidate else 'ausente','rejeitar':candidate.get('rejeitar') if isinstance(candidate,dict) and type(candidate.get('rejeitar')) is bool else None,'has_evidence':isinstance(candidate,dict) and isinstance(candidate.get('evidencia'),str) and bool(candidate['evidencia'].strip())}
    try:
        plan=director.draft_from_analysis(analysis,data.get('source'),data.get('start'),data.get('end'),data.get('transcript'),data.get('authorized'))
        return jsonify(plan=plan,diagnostic=diagnostic, warning='Rascunho literal: revise fala, fatos, imagens, direitos e duração da voz antes de gerar áudio.')
    except (subprocess.SubprocessError,FileNotFoundError): return jsonify(error='Não foi possível ler a mídia com FFprobe. Confira o caminho, acesso ao arquivo e instalação do FFprobe.',diagnostic={**diagnostic,'validation':'mídia/FFprobe'}),400
    except (ValueError,KeyError,TypeError,OSError) as exc: return jsonify(error=str(exc),diagnostic={**diagnostic,'validation':'director.draft_from_analysis'}),400


@app.post('/api/director/voice')
def director_voice():
    data=request.get_json(silent=True) or {}
    if data.get('approved') is not True or data.get('confirm_paid') is not True: return jsonify(error='Aprove o texto e confirme a geração.'),400
    try:
        plan=data['plan']; checked=director.validate_plan(plan); segments=checked['project']['segments']
        text=data['text']
        if len(segments)!=1 or not isinstance(text,str) or not text.strip() or text!=segments[0]['text']:
            raise ValueError('O texto aprovado deve corresponder exatamente ao roteiro do plano.')
        if checked['project'].get('voice_provider')!='elevenlabs': raise ValueError('Selecione ElevenLabs no plano.')
        folder=ROOT/'output'/'creator_previews'; folder.mkdir(parents=True,exist_ok=True)
        name=secrets.token_hex(16); path=folder/(name+'.mp3')
        creator.generate_voice(text,path,'elevenlabs',checked['project'].get('voice_id'),True,int(data.get('max_chars',500)))
        return jsonify(url='/api/creator/preview/'+name+'?format=mp3')
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as exc: return jsonify(error=str(exc)),400


if __name__ == '__main__':
    youtube_publications.recover_interrupted()
    app.run(host='127.0.0.1', port=5000, debug=False, threaded=True)
