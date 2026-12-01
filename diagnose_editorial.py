"""Compara diagnóstico heurístico salvo com análise semântica, sem renderizar."""
import argparse
import json
from pathlib import Path
import time

import hooks
import semantic


def main():
    p=argparse.ArgumentParser(description='Comparação editorial de execução existente, não aprova cortes')
    p.add_argument('--analysis-dir',type=Path,required=True); p.add_argument('--top',type=int,default=3)
    args=p.parse_args()
    if not 1<=args.top<=3: p.error('top deve estar entre 1 e 3')
    try:
        def read(name): return json.loads((args.analysis_dir/name).read_text(encoding='utf-8-sig'))
        rows=read('transcricao.json'); candidates=read('diagnostico.json'); lang=read('idioma.json')
    except (OSError,ValueError) as exc: p.error('Dados da execução indisponíveis: '+str(exc))
    results=[]
    for item in sorted(candidates,key=lambda x:x['score'],reverse=True)[:args.top]:
        before=time.monotonic(); a=item['start']; b=item['end']
        context=' '.join(row['text'] for row in rows if row['end']>=a-10 and row['start']<=b+10)
        result=semantic.analyze(item['text'],context,lang.get('language') or 'auto',
                  {'audio_peak':item.get('audio_peak'),'visual_change':item.get('visual_change')},
                  Path(__file__).resolve().parent/'output'/'semantic_cache')
        results.append({'start':a,'end':b,'heuristic_score':item['score'],'heuristic_status':item['status'],
                        'heuristic_reasons':item.get('reasons',[]),'semantic':result,
                        'hook':hooks.choose(item['text'],hooks.propose(item['text'],result)), 'seconds':round(time.monotonic()-before,3)})
    out=args.analysis_dir/'comparacao_editorial.json'
    out.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    for item in results:
        print(f"{item['start']:.1f}-{item['end']:.1f}s heurística={item['heuristic_score']} semântica={item['semantic'].get('score','indisponível')} gancho={item['hook']['strategy']} tempo={item['seconds']}s")
    print('Somente diagnóstico, revisão humana obrigatória:',out)


if __name__=='__main__': main()
