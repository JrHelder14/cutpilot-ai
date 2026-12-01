"""Reavalia diagnósticos existentes e cria vídeos exclusivamente para revisão."""
import argparse
import json
import time
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import clipper
import editing
from editorial import tokenize

ROOT = Path(__file__).resolve().parent
DYNAMIC = {'abaixo do limiar', 'sobreposição', 'texto semelhante', 'limite de cortes'}

def replay(candidates, threshold, limit):
    chosen=[]; decisions=[]
    for old in sorted(candidates,key=lambda item:item['score'],reverse=True):
        item=dict(old)
        reasons=[reason for reason in old.get('reasons',[]) if reason not in DYNAMIC]
        if item['score'] < threshold: reasons.append('abaixo do limiar')
        if not reasons and any(min(item['end'], x['end']) > max(item['start'], x['start']) for x in chosen):
            reasons.append('sobreposição')
        if not reasons and any(SequenceMatcher(None,' '.join(tokenize(item['text'])),' '.join(tokenize(x['text']))).ratio() >= .8 for x in chosen):
            reasons.append('texto semelhante')
        if not reasons and len(chosen)>=limit: reasons.append('limite de cortes')
        if not reasons: chosen.append(item)
        item['reasons']=reasons
        item['status']='rejeitado' if reasons else 'candidato para revisão'
        decisions.append(item)
    return decisions

def diagnostic_candidates(decisions, count):
    selected=[]
    for item in decisions:
        if any(min(item['end'],x['end']) > max(item['start'],x['start']) for x in selected): continue
        selected.append(dict(item))
        if len(selected)>=count: break
    return selected

def safe_bounds(item, rows, length):
    """Reduz a margem se ela invadir uma fala adjacente; não altera palavras."""
    start,end=item['start'],item['end']
    inside=[r for r in rows if r['start'] >= start and r['end'] <= end]
    if not inside: return max(0,start),min(length,end)
    first=min(r['start'] for r in inside); last=max(r['end'] for r in inside)
    before=[r['end'] for r in rows if r['end'] <= first and r['start'] < first]
    after=[r['start'] for r in rows if r['start'] >= last and r['end'] > last]
    if before: start=max(start,max(before))
    if after: end=min(end,min(after))
    return max(0,start),min(length,end)

def main():
    p=argparse.ArgumentParser(description='Calibração: saída apenas para diagnóstico, sem aprovação')
    p.add_argument('source',type=Path,help='mesmo arquivo usado na análise anterior')
    p.add_argument('--analysis-dir',type=Path,required=True)
    p.add_argument('--count',type=int,default=3)
    p.add_argument('--threshold',type=int,default=70)
    p.add_argument('--layout',choices=editing.LAYOUTS); p.add_argument('--facecam',type=float,nargs=4,metavar=('X','Y','W','H')); p.add_argument('--edit-config',type=Path)
    args=p.parse_args()
    if not 1<=args.count<=3 or not 0<=args.threshold<=100: p.error('count deve ser 1 a 3 e threshold 0 a 100')
    if not args.source.is_file(): p.error('arquivo de vídeo inexistente')
    try: edit_settings=editing.config(args.edit_config,args.layout,args.facecam)
    except (ValueError,TypeError,OSError) as exc: p.error('Configuração de edição inválida: '+str(exc))
    try:
        def read(name): return json.loads((args.analysis_dir/name).read_text(encoding='utf-8-sig'))
        rows=read('transcricao.json'); candidates=read('diagnostico.json'); language=read('idioma.json')
    except (OSError,ValueError) as exc: p.error('diagnóstico anterior indisponível: '+str(exc))
    length=clipper.duration(args.source)
    if not rows or not candidates or max(r['end'] for r in rows)>length+.5:
        p.error('transcrição incompatível com a duração da fonte; informe o arquivo analisado')
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    output=ROOT/'output'/('calibracao_'+stamp); output.mkdir(parents=True)
    t=time.monotonic()
    comparison={str(n):replay(candidates,n,3) for n in (40,50,60,70)}
    selection=replay(candidates,args.threshold,3)
    picked=diagnostic_candidates(selection,args.count)
    evaluation_seconds=time.monotonic()-t
    for i,item in enumerate(picked,1):
        start,end=safe_bounds(item,rows,length)
        if end<=start: raise ValueError('limites de diagnóstico inválidos')
        filename=f'diagnostico_{i:02}.mp4'; t=time.monotonic()
        clipper.render(args.source.resolve(),rows,start,end,output/filename,'',edit_settings=edit_settings)
        item.update(file=filename,start=start,end=end,render_seconds=time.monotonic()-t,
                    status='somente diagnóstico; revisão humana necessária',original_status=item['status'])
    summary={'source':str(args.source.resolve()),'analysis_dir':str(args.analysis_dir.resolve()),
             'source_matching':'informada pelo usuário; identidade exata não verificada',
             'language':language,'editing':edit_settings,'comparison_counts':{k:sum(x['status']=='candidato para revisão' for x in v) for k,v in comparison.items()},
             'comparison':comparison,'evaluation_seconds':evaluation_seconds,'diagnostics':picked}
    (output/'calibracao.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Somente diagnóstico, sem aprovação:',output)
    print('Candidatos por limiar:',summary['comparison_counts'])
    for item in picked: print(item['file'], 'score',item['score'],'motivos',item['reasons'],'render',round(item['render_seconds'],1),'s')

if __name__=='__main__': main()
