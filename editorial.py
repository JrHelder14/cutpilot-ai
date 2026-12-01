"""Heurísticas editoriais auditáveis; não predizem viralização nem emoções."""
import math
import json
import re
import subprocess
from difflib import SequenceMatcher

DEFAULTS = {'threshold': 70, 'min_duration': 15, 'max_duration': 60,
            'min_confidence': -1.0, 'min_word_probability': .35, 'max_repetition': 0.45,
            'weights': {'text': 35, 'context': 30, 'audio': 20, 'visual': 15}}

CATEGORIES = {'polícia': ('polícia', 'police', 'cops'), 'NPC': ('npc', 'npcs'),
              'física': ('physics', 'física'), 'GTA': ('gta', 'vice city', 'rockstar'),
              'bugs': ('bug', 'bugs', 'glitch'), 'easter eggs': ('easter egg',),
              'descobertas': ('descobri', 'discovered', 'discovery'),
              'veículos': ('carro', 'vehicle', 'vehicles')}
REACTION = ('caramba', 'meu deus', 'que isso', 'não acredito', 'oh my god', 'wow', 'what the', 'incrível', 'unbelievable')

def load_config(path=None, threshold=None):
    cfg = dict(DEFAULTS)
    if path:
        with open(path, encoding='utf-8-sig') as f:
            user = json.load(f)
        if not isinstance(user, dict) or set(user) - set(DEFAULTS):
            raise ValueError('Configuração editorial contém campos inválidos')
        cfg.update(user)
    weights = cfg['weights']
    if not isinstance(weights,dict) or set(weights) != set(DEFAULTS['weights']) or any(not isinstance(v,(int,float)) or not math.isfinite(v) or v < 0 for v in weights.values()) or sum(weights.values()) <= 0:
        raise ValueError('Pesos editoriais inválidos')
    if threshold is not None: cfg['threshold'] = threshold
    if not 0 <= cfg['threshold'] <= 100 or not 0 < cfg['min_duration'] <= cfg['max_duration'] <= 120 or not -10 <= cfg['min_confidence'] <= 0 or not 0 <= cfg['min_word_probability'] <= 1 or not 0 <= cfg['max_repetition'] <= 1:
        raise ValueError('Limites editoriais inválidos')
    return cfg

def tokenize(text):
    return re.findall(r'[^\W_]+', text.casefold(), re.UNICODE)

def repetition(text):
    words = tokenize(text)
    triples = list(zip(words,words[1:],words[2:]))
    return 1-len(set(triples))/len(triples) if triples else 0.0

def visual_samples(video):
    """1 fps, 64x36 tons de cinza: diferença de quadros, não interpretação de cena."""
    cmd=['ffmpeg','-v','error','-i',str(video),'-an','-vf','fps=1,scale=64:36,format=gray','-f','rawvideo','-']
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    frame_size=64*36; previous=None; values=[]
    try:
        while True:
            chunk=p.stdout.read(frame_size)
            if len(chunk)!=frame_size: break
            values.append(sum(abs(a-b) for a,b in zip(chunk,previous))/(frame_size*255) if previous else 0.0)
            previous=chunk
    finally:
        p.stdout.close()
        code=p.wait()
    if code: raise RuntimeError('FFmpeg não conseguiu analisar quadros')
    return values


def visual_profile(video):
    """Amostra 1 fps; diferença absoluta em grade 4x4, sem reconhecer objetos."""
    import numpy as np
    cmd=['ffmpeg','-v','error','-i',str(video),'-an','-vf','fps=1,scale=64:36,format=gray','-f','rawvideo','-']
    process=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    previous=None; values=[]; cells=np.zeros((4,4),dtype=np.float64)
    try:
        while True:
            data=process.stdout.read(64*36)
            if len(data)!=64*36: break
            image=np.frombuffer(data,dtype=np.uint8).reshape(36,64).astype(np.int16)
            if previous is None: values.append(0.0)
            else:
                delta=np.abs(image-previous)
                values.append(float(delta.mean()/255))
                cells += delta.reshape(4,9,4,16).mean(axis=(1,3))/255
            previous=image
    finally:
        process.stdout.close(); code=process.wait()
    if code: raise RuntimeError('FFmpeg não conseguiu analisar quadros')
    if len(values)>1: cells/=len(values)-1
    _,column=np.unravel_index(int(cells.argmax()),cells.shape)
    return {'motion':values,'grid_activity':cells.round(5).tolist(),
            'scene_changes':[i for i,v in enumerate(values) if v>=.30],
            'suggested_layout':'generic',
            'activity_focus_x':round((int(column)+.5)/4,3) if cells.max()>0 else None,
            'note':'diferença de pixels, não identifica acontecimentos, rostos, facecam ou HUD; revisar foco antes de recortar'}


def silent_candidates(length, count, levels, visuals, config=None):
    """Janelas sem fala são hipóteses audiovisuais, nunca interpretação de evento."""
    cfg=dict(DEFAULTS); cfg.update(config or {})
    if not visuals or not levels: return []
    positive=sorted(x for x in levels if x>0)
    if not positive: return []
    typical=positive[len(positive)//2]; events=[]
    for i in range(1,min(len(visuals),len(levels))):
        if visuals[i]>=.12 and levels[i]>=max(150,typical*1.5): events.append(i)
    groups=[]
    for i in events:
        if groups and i-groups[-1][-1]<=5: groups[-1].append(i)
        else: groups.append([i])
    found=[]
    for group in groups:
        peak=max(group,key=lambda i:visuals[i]); start=max(0,peak-7); end=min(length,start+max(15,cfg['min_duration']))
        start=max(0,end-max(15,cfg['min_duration']))
        if end-start<cfg['min_duration']: continue
        if any(min(end,x['end'])>max(start,x['start']) for x in found): continue
        found.append(dict(start=start,end=end,text='',score=None,hook='',hook_status='revisão humana necessária',
                          status='revisar',reasons=[],evidence=['atividade visual e áudio elevados; relevância não verificada'],
                          audio_peak=max(levels[int(start):math.ceil(end)] or [0]),visual_change=max(visuals[int(start):math.ceil(end)] or [0]),
                          category='hipótese audiovisual sem fala', diagnostic_only=True))
        if len(found)>=count: break
    return found

def classify(rows, length, count, levels, visuals=None, config=None):
    cfg=dict(DEFAULTS); cfg.update(config or {})
    profile=cfg.get('production_profile','padrao')
    if profile not in ('padrao','rapidos','completos'): raise ValueError('Perfil de produção inválido')
    preferred={'rapidos':(20,45),'completos':(61,90)}.get(profile)
    max_duration=min(cfg['max_duration'],45) if profile=='rapidos' else (90 if profile=='completos' else cfg['max_duration'])
    weights=cfg['weights']; result=[]
    positive=[x for x in levels if x>0]; typical=sorted(positive)[len(positive)//2] if positive else 0
    for i,row in enumerate(rows):
        if i and not rows[i-1]['text'].strip().endswith(('.', '!', '?')):
            continue
        group=[]; start=max(0,float(row['start'])-.2)
        if i:
            start=max(start, min(float(row['start']), float(rows[i-1]['end'])))
        for index,entry in enumerate(rows[i:],start=i):
            if entry['end']-start>max_duration: break
            group.append(entry)
            if entry['end']-start>=cfg['min_duration'] and entry['text'].strip().endswith(('.', '!', '?')):
                next_gap=(rows[index+1]['start']-entry['end']) if index+1<len(rows) else float('inf')
                if not preferred or entry['end']-start>=preferred[0] or next_gap>=1.5: break
        if not group: continue
        end=min(length,group[-1]['end']+.2)
        next_index=i+len(group)
        if next_index < len(rows):
            end=min(end,max(group[-1]['end'],rows[next_index]['start']))
        text=' '.join(r['text'].strip() for r in group)
        words=tokenize(text); complete=group[-1]['text'].strip().endswith(('.', '!', '?'))
        confidence=[r['confidence'] for r in group if r.get('confidence') is not None]
        conf=sum(confidence)/len(confidence) if confidence else None
        probabilities=[w['prob'] for r in group for w in r.get('words',[]) if w.get('prob') is not None]
        word_probability=sum(probabilities)/len(probabilities) if probabilities else None
        rep=repetition(text); reasons=[]
        if end-start < cfg['min_duration']: reasons.append('duração insuficiente')
        if not complete: reasons.append('frase final incompleta')
        if i and rows[i-1]['end'] > row['start']: reasons.append('fala anterior sobreposta ao início')
        if next_index < len(rows) and rows[next_index]['start'] < group[-1]['end']: reasons.append('fala seguinte sobreposta ao final')
        if conf is not None and conf < cfg['min_confidence']: reasons.append('confiança média baixa')
        if word_probability is not None and word_probability < cfg['min_word_probability']: reasons.append('probabilidade média das palavras baixa')
        if rep > cfg['max_repetition']: reasons.append('transcrição repetitiva')
        if len(words)<8: reasons.append('fala insuficiente')
        low=text.casefold(); categories=[name for name,terms in CATEGORIES.items() if any(re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',low) for t in terms)]
        has_reaction=any(x in low for x in REACTION)
        sample=levels[int(start):math.ceil(end)] if levels else []
        peak=max(sample,default=0); quiet=sum(x<max(100,typical*.15) for x in sample)/len(sample) if sample else None
        changes=max((abs(a-b)/max(typical,100) for a,b in zip(sample,sample[1:])),default=0) if sample else None
        vs=visuals[int(start):math.ceil(end)] if visuals is not None else []
        motion=sum(vs)/len(vs) if vs else None
        # Componentes são proxies locais, não avaliação de emoção, novidade ou qualidade visual.
        diversity=len(set(words))/len(words) if words else 0
        components={'text':min(1.0,.35*diversity+(.25 if has_reaction else 0)+(.2 if categories else 0)+(.2 if '?' in text else 0)),
                    'context': (0.6 if complete else 0)+min(.4,len(words)/100),
                    'audio': min(1, (peak/max(typical,100))/4) if sample else None,
                    'visual': min(1,motion/.15) if motion is not None else None}
        available={k:v for k,v in components.items() if v is not None and weights.get(k,0)>0}
        total=sum(weights[k] for k in available)
        score=round(sum(weights[k]*v for k,v in available.items())/total*100) if total else 0
        if score < cfg['threshold']: reasons.append('abaixo do limiar')
        # Sem compreensão semântica confiável, não afirmar eventos ou inventar ganchos.
        hook=''
        evidence = []
        if complete: evidence.append('pontuação final de frase detectada')
        if has_reaction: evidence.append('expressão textual de reação')
        if categories: evidence.append('termos observados: '+', '.join(categories))
        if sample: evidence.append('níveis de áudio disponíveis')
        if vs: evidence.append('diferenças de quadros disponíveis')
        if preferred:
            evidence.append('faixa preferencial de duração; continuidade editorial requer revisão')
        result.append(dict(start=start,end=end,text=text,score=score,components=components,
                           confidence=conf,word_probability=word_probability,repetition=rep, audio_peak=peak if sample else None,
                           audio_silence_fraction=quiet,audio_change=changes,visual_change=motion,
                           reaction_expression=has_reaction,
                           scene_change_samples=sum(x>=.30 for x in vs),categories=categories,
                           hook=hook,hook_status='revisão humana necessária',evidence=evidence,reasons=reasons,status='rejeitado' if reasons else 'candidato',
                           production_profile=profile,preferred_duration=bool(preferred and preferred[0]<=end-start<=preferred[1])))
    chosen=[]
    for item in sorted(result,key=lambda x:(x['score'],x['preferred_duration']),reverse=True):
        if item['reasons']: continue
        if any(min(item['end'],x['end'])>max(item['start'],x['start']) for x in chosen):
            item['reasons'].append('sobreposição'); item['status']='rejeitado'; continue
        if any(SequenceMatcher(None,' '.join(tokenize(item['text'])),' '.join(tokenize(x['text']))).ratio() >= .8 for x in chosen):
            item['reasons'].append('texto semelhante'); item['status']='rejeitado'; continue
        if len(chosen)>=count:
            item['reasons'].append('limite de cortes'); item['status']='rejeitado'; continue
        item['status']='revisar'; chosen.append(item)
    return result
