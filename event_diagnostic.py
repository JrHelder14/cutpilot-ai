"""Diagnóstico local de intervalos; não interpreta quadros nem aprova cenas."""
import argparse
import json
import math
from pathlib import Path
from difflib import SequenceMatcher
import clipper
import editorial


def propose(rows, length, narration_seconds=24.0, after=0.0, visuals=None):
    if not all(math.isfinite(x) for x in (length,narration_seconds,after)) or length<=0 or narration_seconds<=0 or not 0<=after<length:
        raise ValueError('Duração ou limite inválido.')
    eligible=[]
    for row in rows:
        start,end=float(row['start']),float(row['end'])
        text=row.get('text','').strip()
        if not all(math.isfinite(x) for x in (start,end)) or not 0<=start<end<=length:
            raise ValueError('Transcrição contém intervalo inválido.')
        if start<after or not text.endswith(('.', '!', '?')) or len(text.split())<4:
            continue
        if start-narration_seconds<after:
            continue
        a=start-narration_seconds
        normalized=' '.join(editorial.tokenize(text))
        if any(min(end,b)>max(a,previous_start) or SequenceMatcher(None,normalized,previous_text).ratio()>=.8
               for previous_start,b,previous_text in eligible):
            continue
        eligible.append((a,end,normalized))
        change=max((visuals or [])[int(a):math.ceil(end)],default=None)
        yield {'inicio':start,'fim':end,'fala':text,'gameplay':{'start':a,'end':start},
               'duracao_gameplay':narration_seconds,'mudanca_visual_maxima':change,
               'evidencias':['Fala com pontuação final na transcrição.',
                             'Diferenças de quadros são atividade, não identificação de acontecimentos.'],
               'status':'diagnóstico não validado',
               'alertas':['Não há prova de que a gameplay mostre a fala ou sustente um roteiro.',
                          'Confira início, fim, conteúdo, rosto, HUD e mudanças de composição.',
                          'Estimativa de duração não substitui a duração real da voz.']}


def main():
    p=argparse.ArgumentParser(description='Sugerir intervalos experimentais sem chamadas externas')
    p.add_argument('video');p.add_argument('transcricao',type=Path)
    p.add_argument('--apos',type=float,default=0);p.add_argument('--voz',type=float,default=24)
    p.add_argument('--saida',type=Path,required=True)
    args=p.parse_args(); length=clipper.duration(args.video)
    rows=clipper.load_transcript(args.transcricao,length)
    visuals=editorial.visual_samples(args.video)
    result=list(propose(rows,length,args.voz,args.apos,visuals))
    with args.saida.open('x',encoding='utf-8') as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2)
    print('Propostas de diagnóstico:',len(result),'— revisão humana obrigatória.')


if __name__=='__main__': main()
