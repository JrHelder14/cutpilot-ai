import argparse, json, re, shutil, subprocess, tempfile, wave, math, time
from array import array
from datetime import datetime
from pathlib import Path
from clipper_v01 import parse_srt, seconds, duration, run, WORDS
import editing
import resource_metrics
ROOT=Path(__file__).resolve().parent

def transcribe(video, model, language, engine=None, return_info=False):
    from faster_whisper import WhisperModel
    print('Transcrevendo em CPU com timestamps por palavra...',flush=True)
    if engine is None:
        engine=WhisperModel(model,device='cpu',compute_type='int8',cpu_threads=4,num_workers=1)
    # FFmpeg decodes media independently of the PyAV interface.
    with tempfile.TemporaryDirectory() as tmp:
        wav=Path(tmp)/'speech.wav'
        run(['ffmpeg','-v','error','-y','-i',video,'-vn','-ac','1','-ar','16000',wav])
        import numpy as np
        with wave.open(str(wav),'rb') as f: audio=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float32)/32768
        segs,info=engine.transcribe(audio,language=None if language=='auto' else language,vad_filter=True,word_timestamps=True,beam_size=3)
        rows=[dict(start=s.start,end=s.end,text=s.text.strip(),words=[dict(start=w.start,end=w.end,text=w.word.strip(),prob=w.probability) for w in (s.words or []) if w.start is not None and w.end is not None],confidence=s.avg_logprob) for s in segs if s.text.strip()]
        info_data=dict(language=info.language,language_probability=info.language_probability,requested_language=language)
        return (rows,info_data) if return_info else rows

def audio_levels(video):
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(video),'-vn','-ac','1','-ar','8000','-f','s16le','-'])
    samples=array('h'); samples.frombytes(raw)
    levels=[math.sqrt(sum(x*x for x in samples[i:i+8000])/max(1,len(samples[i:i+8000]))) for i in range(0,len(samples),8000)]
    return levels

def choose(rows,length,count,levels):
    candidates=[]
    typical=sorted(levels)[len(levels)//2] if levels else 1
    for i,r in enumerate(rows):
        start=max(0,r['start']-.25); group=[]
        if i and r['start']-rows[i-1]['end']<.25 and not rows[i-1]['text'].endswith(('.', '!', '?')): continue
        for q in rows[i:]:
            if q['end']-start>48: break
            group.append(q)
            if q['end']-start>=22 and q['text'].endswith(('.', '!', '?')): break
        if not group: continue
        end=min(length,group[-1]['end']+.35)
        if end-start<min(14,length*.75): continue
        text=' '.join(q['text'] for q in group); low=text.lower()
        hits=sum(low.count(w) for w in WORDS)
        peak=max(levels[int(start):math.ceil(end)] or [0]); ratio=peak/max(typical,100)
        clarity=sum(q.get('confidence',-.4) for q in group)/len(group)
        score=round(max(0,min(100,24+min(28,hits*6)+min(18,len(text.split())/4)+min(16,ratio*5)+ (8 if text.endswith(('.', '!', '?')) else 0)+min(6,text.count('!')*3)+min(0,(clarity+.5)*12))))
        if any(x in low for x in ['se inscreva no canal','deixe seu like','até o próximo vídeo']): score-=12
        candidates.append((score,start,end,text))
    chosen=[]
    for c in sorted(candidates,reverse=True):
        _,a,b,_=c
        if any(min(b,d)>max(a,c0) for _,c0,d,_ in chosen): continue
        chosen.append(c)
        if len(chosen)>=count: break
    return chosen

def subtitle_groups(rows,start,end):
    for r in rows:
        words=r.get('words') or []
        if not words: # SRT test fallback: approximate timing only
            tokens=r['text'].split(); step=(r['end']-r['start'])/max(1,len(tokens))
            words=[dict(start=r['start']+i*step,end=r['start']+(i+1)*step,text=t) for i,t in enumerate(tokens)]
        group=[]
        for w in words:
            if w['end']<=start or w['start']>=end or not w['text']: continue
            group.append(w)
            if len(group)>=3 or w['text'].endswith(('.', '?','!')) or sum(len(x['text'])+1 for x in group)>=22:
                yield max(0,group[0]['start']-start),min(end-start,group[-1]['end']-start),' '.join(x['text'] for x in group); group=[]
        if group: yield max(0,group[0]['start']-start),min(end-start,group[-1]['end']-start),' '.join(x['text'] for x in group)

def hook_for(text):
    # Excerpt from actual speech, not an invented factual claim.
    first=re.split(r'(?<=[.!?])\s+',text)[0]; words=first.split()
    return ' '.join(words[:8])+('…' if len(words)>8 else '')

def render(video,rows,start,end,target,hook,subtitles=True,edit_settings=None,credit=''):
    import editing
    settings=edit_settings or editing.config()
    subs=[(a,b,t) for a,b,t in subtitle_groups(rows,start,end) if b>a]
    srt=target.with_suffix('.srt'); srt.write_text('\n'.join(f'{i}\n{seconds(a)} --> {seconds(b)}\n{t}\n' for i,(a,b,t) in enumerate(subs,1)),encoding='utf-8')
    hookfile=target.with_suffix('.hook.srt'); hookfile.write_text(f'1\n00:00:00,000 --> {seconds(min(3,end-start))}\n{hook}\n',encoding='utf-8')
    vf=editing.filter_graph(settings)
    ass=target.with_suffix('.ass'); ass.write_text(editing.build_ass(rows,start,end,settings),encoding='utf-8')
    if subtitles and subs: vf+=f",ass={ass.name}"
    if hook: vf+=f",subtitles={hookfile.name}:force_style='FontName=Arial,FontSize=14,Bold=1,Outline=2,Alignment=8,MarginV=28,MarginL=18,MarginR=18'"
    if credit:
        creditfile=target.with_suffix('.credit.ass')
        creditfile.write_text(editing.build_credit_ass(credit,end-start),encoding='utf-8')
        vf+=f",ass={creditfile.name}"
    vf+='[v]'
    run(['ffmpeg','-hide_banner','-loglevel','error','-y','-ss',f'{start:.3f}','-i',video,'-t',f'{end-start:.3f}','-filter_complex_threads','2','-filter_complex',vf,'-map','[v]','-map','0:a?','-c:v','libx264','-preset','veryfast','-crf','23','-threads','4','-r','30','-c:a','aac','-b:a','128k','-movflags','+faststart',target],cwd=target.parent)

def load_transcript(path, length):
    rows=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list) or not rows: raise ValueError('lista vazia')
    last=0.0
    for row in rows:
        a=float(row['start']); b=float(row['end'])
        if not all(math.isfinite(v) for v in (a,b)) or a<last or b<=a or not isinstance(row['text'],str): raise ValueError('segmento inválido')
        last=a
    if max(float(row['end']) for row in rows)>length+.5: raise ValueError('transcrição excede duração da fonte')
    return rows

def main(argv=None, engine=None):
    p=argparse.ArgumentParser(description='Auto Clipper V0.2 — revisão antes de publicar')
    p.add_argument('video',nargs='?'); p.add_argument('--capture-url'); p.add_argument('--capture-seconds',type=int,default=180); p.add_argument('--authorized',action='store_true'); p.add_argument('--model',default='small'); p.add_argument('--language',default='auto'); p.add_argument('--count',type=int,default=3); p.add_argument('--srt',type=Path); p.add_argument('--no-subtitles',action='store_true'); p.add_argument('--no-hook',action='store_true'); p.add_argument('--threshold',type=int); p.add_argument('--editorial-config',type=Path); p.add_argument('--source-metadata',type=Path)
    p.add_argument('--layout',choices=editing.LAYOUTS); p.add_argument('--facecam',type=float,nargs=4,metavar=('X','Y','W','H')); p.add_argument('--edit-config',type=Path)
    p.add_argument('--semantic',action='store_true',help='Avaliação local experimental, sempre para revisão'); p.add_argument('--semantic-limit',type=int,default=2)
    p.add_argument('--production-profile',choices=('padrao','rapidos','completos'),default='padrao')
    p.add_argument('--transcript-json',type=Path,help='Reutilizar transcrição do mesmo original; confirme identidade e idioma')
    args=p.parse_args(argv)
    if not 1<=args.count<=10: p.error('count entre 1 e 10')
    if not 1<=args.semantic_limit<=3: p.error('semantic-limit entre 1 e 3')
    if args.threshold is not None and not 0<=args.threshold<=100: p.error('threshold entre 0 e 100')
    if not 10<=args.capture_seconds<=600: p.error('capture-seconds entre 10 e 600')
    for tool in ('ffmpeg','ffprobe'):
        if not shutil.which(tool): p.error(f'{tool} não encontrado')
    source=args.capture_url or args.video
    if not source: p.error('Informe arquivo ou URL direta de mídia')
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f'); output=ROOT/'output'/stamp; output.mkdir(parents=True)
    metadata={'source':source.split('?',1)[0], 'authorization':'não verificada automaticamente'}
    if args.source_metadata:
        try: metadata=json.loads(args.source_metadata.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError) as exc: p.error(f'Metadados de origem inválidos: {exc}')
    (output/'fonte.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    if source.startswith(('http://','https://')):
        if not args.authorized: p.error('Confirme que a captura é permitida com --authorized')
        video=output/'fonte.mp4'; print('Capturando mídia direta autorizada (não página de live)...',flush=True)
        run(['ffmpeg','-v','error','-y','-rw_timeout','15000000','-i',source,'-t',str(args.capture_seconds),'-map','0:v:0','-map','0:a?','-c:v','libx264','-preset','ultrafast','-c:a','aac',video])
    else: video=Path(source).resolve()
    if not video.is_file(): p.error(f'Arquivo inexistente: {video}')
    import editorial
    try: config=editorial.load_config(args.editorial_config,args.threshold)
    except (ValueError,TypeError,OSError) as exc: p.error(f'Configuração editorial inválida: {exc}')
    config['production_profile']=args.production_profile
    try: edit_settings=editing.config(args.edit_config,args.layout,args.facecam)
    except (ValueError,TypeError,OSError) as exc: p.error(f'Configuração de edição inválida: {exc}')
    memory={'antes':resource_metrics.memory_snapshot()}; sampler=resource_metrics.PeakSampler(); sampler.start()
    t=time.monotonic()
    if args.srt and args.transcript_json: p.error('Escolha SRT ou transcrição JSON, não ambos')
    if args.transcript_json:
        try:
            rows=load_transcript(args.transcript_json,duration(video))
            language_info=dict(language=None,source='json reutilizado; identidade e idioma não verificados')
        except (OSError,ValueError,TypeError,KeyError) as exc: p.error(f'Transcrição JSON inválida: {exc}')
    elif args.srt: rows,language_info=parse_srt(args.srt),dict(language=None,source='srt')
    else: rows,language_info=transcribe(video,args.model,args.language,engine=engine,return_info=True)
    transcription_seconds=time.monotonic()-t
    memory['apos_transcricao']=resource_metrics.memory_snapshot()
    (output/'idioma.json').write_text(json.dumps(language_info,ensure_ascii=False,indent=2),encoding='utf-8')
    if not rows: sampler.stop(); print('Nenhuma fala detectada. Nenhum corte criado.'); return
    (output/'transcricao.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Transcrição concluída: {len(rows)} segmentos. Analisando áudio e imagem...',flush=True)
    t=time.monotonic(); length=duration(video); levels=audio_levels(video)
    try: visuals=editorial.visual_samples(video)
    except RuntimeError: visuals=None
    report=editorial.classify(rows,length,args.count,levels,visuals,config); analysis_seconds=time.monotonic()-t
    (output/'diagnostico.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    t=time.monotonic(); selected=[x for x in report if x['status']=='revisar']
    print(f'Seleção concluída: {len(report)} candidatos, {len(selected)} para renderização.',flush=True)
    semantic_seconds=0.0
    if args.semantic:
        import semantic
        started=time.monotonic()
        for item in selected[:args.semantic_limit]:
            context=' '.join(r['text'] for r in rows if r['end']>=item['start']-10 and r['start']<=item['end']+10)
            item['semantic']=semantic.analyze(item['text'],context,language_info.get('language') or 'auto',
                         {'audio_peak':item.get('audio_peak'),'visual_change':item.get('visual_change')},ROOT/'output'/'semantic_cache')
        semantic_seconds=time.monotonic()-started
        memory['apos_semantica']=resource_metrics.memory_snapshot()
    for i,item in enumerate(selected,1):
        a,b,score=item['start'],item['end'],item['score']; target=output/f'clip_{i:02}.mp4'; hook='' if args.no_hook else item['hook']
        sem=item.get('semantic',{})
        if not args.no_hook:
            import hooks
            proposal=hooks.propose(item['text'],sem) if args.semantic else {}
            item['hook_decision']=hooks.choose(item['text'],proposal)
            hook=' '.join(item['hook_decision']['text'].replace('{','').replace('}','').replace('\\','').split())[:100]
        credit=metadata.get('credit') or metadata.get('channel') or metadata.get('creator') or ''
        print(f'Renderizando {i}: {a:.1f} a {b:.1f}s (score {score})',flush=True); render(video,rows,a,b,target,hook,not args.no_subtitles,edit_settings,credit)
        item['file']=target.name
        item['title_candidate']=sem.get('titulo',hook)
        item['hashtags']=sem.get('hashtags',['gta6','gaming'] if 'gta' in item['text'].lower() else [])
        item['source']=metadata
        import review_queue, quality
        item['quality']=quality.inspect(target,item,review_queue.existing_files())
        review_queue.add(target,item)
    (output/'tempos.json').write_text(json.dumps(dict(transcription_seconds=transcription_seconds,analysis_seconds=analysis_seconds,semantic_seconds=semantic_seconds,render_seconds=time.monotonic()-t-semantic_seconds),indent=2),encoding='utf-8')
    memory['system_peak_used_bytes_sampled']=sampler.stop()
    (output/'memoria.json').write_text(json.dumps(memory,indent=2),encoding='utf-8')
    (output/'relatorio.json').write_text(json.dumps(selected,ensure_ascii=False,indent=2),encoding='utf-8'); print(f'{len(selected)} cortes candidatos em: {output}')
if __name__=='__main__': main()
