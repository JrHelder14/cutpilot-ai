"""Orquestração local, sequencial e persistente; não publica conteúdo."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid

import autopilot_budget
import clipper
import editorial
import gemini_director
import quality
import review_queue
import two_part_montage
import youtube_acquisition
import youtube_provider
import acquisition
import source_policy

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'output' / 'autopilot_jobs.sqlite3'
EXTERNAL = {'aquisicao', 'analise', 'roteiro', 'voz'}


class ProductionStop(ValueError):
    """Motivo seguro, produzido pelo próprio projeto e exibido ao operador."""


def connect(path=DB):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, stage TEXT NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL, updated REAL NOT NULL)')
    db.commit()
    return db


@contextmanager
def exclusive(path=DB):
    """Trava do sistema operacional, liberada se o processo morrer."""
    lock_path = Path(str(path) + '.lock')
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open('a+b') as f:
        f.seek(0, os.SEEK_END)
        if not f.tell(): f.write(b'0'); f.flush()
        f.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('Outra etapa de produção está em execução.') from None
        try:
            yield
        finally:
            if os.name == 'nt':
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


def status(identifier, path=DB):
    with closing(connect(path)) as db:
        row = db.execute('SELECT id,stage,state,data,updated FROM jobs WHERE id=?', (identifier,)).fetchone()
    if not row: raise ValueError('Tarefa não encontrada.')
    return {'id':row[0], 'stage':row[1], 'state':row[2], 'data':json.loads(row[3]), 'updated':row[4]}


def save(job, path=DB):
    with closing(connect(path)) as db:
        db.execute('UPDATE jobs SET stage=?,state=?,data=?,updated=? WHERE id=?',
                   (job['stage'], job['state'], json.dumps(job['data'], ensure_ascii=False), time.time(),job['id']))
        db.commit()


def create(source, authorized, external_consent=False, path=DB):
    decision = source_policy.validate(source, authorized)
    source = decision['source']
    if decision['kind'] == 'direct':
        if external_consent is not True: raise ValueError('Confirme o processamento externo.')
        stage = 'aquisicao'
    else:
        stage = 'transcricao'
    job = {'id':uuid.uuid4().hex, 'stage':stage, 'state':'pronta',
           'data':{'source':source,'source_policy':{'kind':decision['kind'],'authorization':decision['authorization']},'authorized':True,'external_consent':external_consent,'artifacts':{}}}
    with exclusive(path), closing(connect(path)) as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('concluida','cancelada')").fetchone():
            raise ValueError('Já existe produção pendente.')
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)', (job['id'],stage,'pronta',json.dumps(job['data']),time.time()))
        db.commit()
    return job['id']


def import_artifacts(identifier, transcript, candidate, analysis, script, confirmed, path=DB):
    """Reutilização explícita: operador confirma que os artefatos pertencem à fonte."""
    if confirmed is not True: raise ValueError('Confirme a identidade dos artefatos e da fonte.')
    with exclusive(path):
        job=status(identifier,path)
        if job['stage'] != 'transcricao' or job['state'] != 'pronta': raise ValueError('Importação indisponível nesta etapa.')
        rows=clipper.load_transcript(Path(transcript),clipper.duration(job['data']['source']))
        a,b=float(candidate['start']),float(candidate['end'])
        if not 0<=a<b<=clipper.duration(job['data']['source']) or b-a>60: raise ValueError('Candidato inválido.')
        if not isinstance(analysis,dict): raise ValueError('Análise inválida.')
        result=analysis.get('result',analysis)
        if not isinstance(result,dict) or result.get('rejeitar') is not False or not result.get('evidencia'): raise ValueError('Análise sem evidências ou rejeitada.')
        if not isinstance(script,str) or not script.strip() or len(script)>1500: raise ValueError('Roteiro inválido.')
        job['data'].update(transcript=str(Path(transcript).resolve()),candidate={'start':a,'end':b},analysis=analysis,script=script,
                           import_warning='Identidade e correspondência dos artefatos declaradas pelo operador; revisar.')
        job.update(stage='revisao',state='aguardando revisao');save(job,path)


def approve(identifier, script, gameplay, speech, compositions, confirmed, path=DB):
    if confirmed is not True: raise ValueError('Aprovação explícita obrigatória.')
    if not isinstance(script,str) or not script.strip() or len(script)>1500: raise ValueError('Roteiro inválido.')
    if not all(isinstance(x,list) and x for x in (gameplay,speech,compositions)): raise ValueError('Marque intervalos e composição manualmente.')
    with exclusive(path):
        job=status(identifier,path)
        if job['stage']!='revisao': raise ValueError('Tarefa não está em revisão.')
        job['data'].update(script=script,gameplay=gameplay,speech=speech,compositions=compositions,script_approved=True)
        job.update(stage='autorizacao_voz',state='aguardando autorizacao');save(job,path)


def correct_composition(identifier, script, gameplay, speech, compositions, confirmed, path=DB):
    """Ajusta uma montagem local falha sem alterar roteiro, áudio ou autorização."""
    if confirmed is not True: raise ValueError('Confirme a revisão da composição.')
    if not all(isinstance(x,list) and x for x in (gameplay,speech,compositions)): raise ValueError('Marque intervalos e composição.')
    with exclusive(path):
        job=status(identifier,path)
        if job['stage']!='montagem' or job['state']!='falha local': raise ValueError('Não há montagem falha para corrigir.')
        if script!=job['data'].get('script'): raise ValueError('O roteiro não pode mudar após gerar a voz.')
        job['data'].update(gameplay=gameplay,speech=speech,compositions=compositions)
        job['data'].pop('error',None)
        job['state']='pronta';save(job,path)


def authorize_voice(identifier, voice_id, max_chars, confirmed, path=DB, budget_db=autopilot_budget.DB):
    if confirmed is not True: raise ValueError('Confirme o orçamento para esta tarefa.')
    if not isinstance(voice_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',voice_id): raise ValueError('Identificador de voz inválido.')
    with exclusive(path):
        job=status(identifier,path)
        if job['stage']!='autorizacao_voz': raise ValueError('Tarefa não aguarda voz.')
        if type(max_chars) is not int or len(job['data']['script'])>max_chars: raise ValueError('Orçamento de caracteres insuficiente.')
        autopilot_budget.create_batch(identifier,1,max_chars,True,budget_db)
        job['data'].update(voice_id=voice_id,voice_budget_chars=max_chars)
        job.update(stage='voz',state='pronta');save(job,path)


def cancel(identifier, path=DB):
    with exclusive(path):
        job=status(identifier,path)
        if job['state']=='resultado incerto' or (job['state']=='em andamento' and job['stage'] in EXTERNAL):
            raise ValueError('Resultado externo incerto; reconciliação necessária antes de cancelar.')
        if job['state']=='concluida': raise ValueError('Tarefa já concluída.')
        job['state']='cancelada';save(job,path)


def reconcile_absent(identifier, confirmed_absent, path=DB):
    """Libera nova tentativa apenas após verificação humana explícita do resultado."""
    if confirmed_absent is not True: raise ValueError('Confirme que verificou a ausência do resultado remoto.')
    with exclusive(path):
        job=status(identifier,path)
        if job['state']!='resultado incerto' or job['stage'] not in ('aquisicao','analise','roteiro'):
            raise ValueError('Esta etapa não pode ser liberada por este procedimento; voz incerta exige reconciliação própria.')
        job['data']['reconciled_by_operator']=True
        job['state']='pronta';save(job,path)


def use_approved_cached_voice(identifier, audio, alignment, confirmed, path=DB):
    """Reutiliza arquivo já aprovado; não autoriza nem executa síntese paga."""
    if confirmed is not True: raise ValueError('Confirme a identidade da narração em cache.')
    import elevenlabs_voice
    with exclusive(path):
        job=status(identifier,path)
        if job['stage']!='autorizacao_voz': raise ValueError('Tarefa não aguarda voz.')
        audio=Path(audio).resolve(); alignment=Path(alignment).resolve()
        cache=(ROOT/'output'/'elevenlabs_cache').resolve()
        if audio.parent != cache or alignment != audio.with_suffix('.json') or not audio.is_file() or not alignment.is_file():
            raise ValueError('Informe áudio e alinhamento correspondentes no cache ElevenLabs.')
        elevenlabs_voice.words_from_alignment(job['data']['script'],json.loads(alignment.read_text(encoding='utf-8')))
        job['data'].update(voice=str(audio),alignment=str(alignment),voice_cached=True,
                           voice_identity='Identidade da voz confirmada pelo operador; não inferida do arquivo.')
        job.update(stage='montagem',state='pronta');save(job,path)


def advance(identifier, path=DB, budget_db=autopilot_budget.DB, review_db=review_queue.DB):
    """Executa uma única etapa; após interrupção externa não repete automaticamente."""
    with exclusive(path):
        job=status(identifier,path); stage=job['stage']; d=job['data']
        if job['state']=='em andamento':
            job['state']='resultado incerto' if stage in EXTERNAL else 'pronta';save(job,path)
        if job['state'] not in ('pronta','falha local'): raise ValueError('Etapa exige revisão ou reconciliação: '+job['state'])
        if stage == 'aquisicao':
            try: source_policy.validate(d['source'],d.get('authorized') is True)
            except ValueError as exc:
                d['error'] = str(exc); job['state'] = 'falha local'; save(job,path)
                raise
        job['state']='em andamento';save(job,path)
        try:
            if stage=='aquisicao':
                decision=source_policy.validate(d['source'],d.get('authorized') is True)
                if decision['kind'] != 'direct': raise ValueError('Fonte de aquisição inválida.')
                source,metadata=acquisition.acquire(decision['source'],ROOT/'output'/'acquisitions')
                d.update(source=str(source),source_metadata=metadata); next_stage='transcricao'
            elif stage=='transcricao':
                rows,info=clipper.transcribe(d['source'],'small','auto',return_info=True)
                folder=ROOT/'output'/'autopilot_jobs'/identifier;folder.mkdir(parents=True,exist_ok=True)
                target=folder/'transcricao.json';target.write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
                d.update(transcript=str(target),language=info); next_stage='selecao'
            elif stage=='selecao':
                rows=clipper.load_transcript(Path(d['transcript']),clipper.duration(d['source']))
                report=editorial.classify(rows,clipper.duration(d['source']),1,clipper.audio_levels(d['source']),editorial.visual_samples(d['source']))
                candidate=next((x for x in report if x.get('status')=='revisar'),None)
                if not candidate: raise ProductionStop('Nenhum candidato atingiu o limiar editorial; revise a fonte.')
                d['candidate']=candidate;next_stage='analise'
            elif stage in ('analise','roteiro'):
                if d.get('external_consent') is not True: raise ValueError('Processamento externo não autorizado.')
                marker=ROOT/'output'/'gemini_director'/'job_state.json'
                if marker.exists() and json.loads(marker.read_text(encoding='utf-8')).get('state') in ('running','uncertain'):
                    raise ValueError('Gemini possui resultado incerto; reconciliação necessária.')
                c=d['candidate']; rows=clipper.load_transcript(Path(d['transcript']),clipper.duration(d['source']))
                text=' '.join(r['text'] for r in rows if r['end']>c['start'] and r['start']<c['end'])
                result=gemini_director.analyze(d['source'],c['start'],c['end'],text,True,script_input=d['analysis']['result'] if stage=='roteiro' else None)
                if result['result'].get('rejeitar') is not False: raise ProductionStop('Gemini rejeitou o candidato; revisão necessária.')
                if stage=='analise': d['analysis']=result;next_stage='roteiro'
                else:
                    if not result['result'].get('roteiro','').strip() or not result['result'].get('evidencia','').strip():
                        raise ProductionStop('Resposta sem roteiro ou evidências; revisão necessária.')
                    d['script']=result['result']['roteiro']; d['script_evidence']=result['result']['evidencia'];next_stage='revisao'
            elif stage=='voz':
                audio,alignment,cached=autopilot_budget.generate_voice(identifier,d['script'],d['voice_id'],ROOT/'output'/'elevenlabs_cache',budget_db)
                alignment_path=Path(audio).with_suffix('.json')
                d.update(voice=str(audio),alignment=str(alignment_path),voice_cached=cached);next_stage='montagem'
            elif stage=='montagem':
                rows=clipper.load_transcript(Path(d['transcript']),clipper.duration(d['source']))
                result=two_part_montage.render(d['source'],d['voice'],d['alignment'],d['gameplay'],d['speech'],d['compositions'],rows,ROOT/'output')
                d['montage']=result;next_stage='qualidade'
            elif stage=='qualidade':
                file=d['montage']['file'];metadata={'source':{'local_path':d['source'],'authorization':'informada pelo operador'},'editorial':{'note':'Revisão humana obrigatória'},'autopilot':identifier}
                result=quality.inspect(file,metadata,review_queue.existing_files(review_db))
                if any(v in ('falha','falha ou verificação indisponível') for v in result['checks'].values()) or result['duplicates']:
                    raise ValueError('QA técnico falhou ou arquivo duplicado; revisão necessária.')
                metadata['quality']=result;review_queue.add(file,metadata,review_db)
                with closing(review_queue.connect(review_db)) as db:
                    d['review_id']=db.execute('SELECT id FROM clips WHERE file=?',(str(Path(file).resolve()),)).fetchone()[0]
                d['quality']=result;next_stage='concluida'
            else: raise ValueError('Etapa não executável.')
            job.update(stage=next_stage,state=('aguardando revisao' if next_stage=='revisao' else 'concluida' if next_stage=='concluida' else 'pronta'))
            d.pop('error',None);save(job,path)
        except Exception as exc:
            d['error']=str(exc) if isinstance(exc,ProductionStop) else 'Falha em '+stage+' ('+type(exc).__name__+'); consulte a configuração e os artefatos locais.'
            job['state']='resultado incerto' if stage in EXTERNAL and not isinstance(exc,ProductionStop) else 'falha local';save(job,path)
            raise ValueError(d['error']) from None
        return status(identifier,path)
