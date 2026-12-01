"""Reedição de um candidato a partir da transcrição original, sem Whisper."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import tempfile
import time

import clipper
import editing
import quality
import review_queue

ROOT = Path(__file__).resolve().parent


def run(identifier, source, start, end, font_size=88, margin_v=310, split_top=.36, facecam=None, layout=None, split_band=.12, subtitle_offset=0, game_region=None, game_fit='fill'):
    with closing(review_queue.connect()) as db:
        row = db.execute('SELECT file,metadata FROM clips WHERE id=?', (identifier,)).fetchone()
    if not row: raise ValueError('Corte não encontrado')
    old = Path(row[0]).resolve()
    if not old.is_relative_to((ROOT/'output').resolve()): raise ValueError('Corte fora de output')
    transcript = old.parent/'transcricao.json'
    if not transcript.is_file(): raise ValueError('Transcrição original não disponível para este corte')
    data = json.loads(row[1]); source = Path(source).resolve()
    if not source.is_file(): raise ValueError('Arquivo original não encontrado')
    if not all(math.isfinite(x) for x in (start,end,split_top,split_band)) or start < 0 or end <= start or end-start > 600:
        raise ValueError('Intervalo inválido')
    duration = clipper.duration(source)
    if end > duration + .05: raise ValueError('Fim ultrapassa a duração da fonte')
    rows = json.loads(transcript.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list) or not any(r['start'] < end and r['end'] > start for r in rows):
        raise ValueError('Sem transcrição no intervalo solicitado')
    values = {'layout':layout or ('split_streamer_top' if facecam else 'generic'),'facecam':facecam,
              'font_size':font_size,'margin_v':margin_v,'split_top':split_top,'split_band':split_band,'subtitle_offset':subtitle_offset,'game_region':game_region,'game_fit':game_fit}
    with tempfile.TemporaryDirectory(dir=ROOT/'output') as temp:
        config = Path(temp)/'config.json'; config.write_text(json.dumps(values),encoding='utf-8')
        settings = editing.config(config)
    folder = Path(tempfile.mkdtemp(prefix='reedicao_',dir=ROOT/'output'))
    (folder/'transcricao.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
    target = folder/'clip_reeditado.mp4'
    credit = (data.get('source') or {}).get('credit','')
    t = time.monotonic()
    print('Renderizando nova versão a partir da transcrição existente...',flush=True)
    clipper.render(source,rows,start,end,target,'',edit_settings=settings,credit=credit)
    data.update(start=start,end=end,file=target.name, reedicao={'original_id':identifier,'source':str(source),
        'source_identity':'informada pelo operador, não verificada','editing':settings,
        'render_seconds':round(time.monotonic()-t,2),'gancho':'revisão humana necessária'})
    data['quality'] = quality.inspect(target,data,review_queue.existing_files())
    review_queue.add(target,data)
    print('Nova versão para revisão:',target,flush=True)


def main():
    p=argparse.ArgumentParser(); p.add_argument('identifier',type=int); p.add_argument('source')
    p.add_argument('--start',type=float,required=True); p.add_argument('--end',type=float,required=True)
    p.add_argument('--font-size',type=int,default=88); p.add_argument('--margin-v',type=int,default=310)
    p.add_argument('--split-top',type=float,default=.36); p.add_argument('--split-band',type=float,default=.12)
    p.add_argument('--subtitle-offset',type=int,default=0); p.add_argument('--facecam',type=float,nargs=4)
    p.add_argument('--layout',choices=editing.LAYOUTS)
    p.add_argument('--game-region',type=float,nargs=4); p.add_argument('--game-fit',choices=('fill','fit'),default='fill')
    a=p.parse_args()
    try: run(a.identifier,a.source,a.start,a.end,a.font_size,a.margin_v,a.split_top,a.facecam,a.layout,a.split_band,a.subtitle_offset,a.game_region,a.game_fit)
    except (ValueError,OSError,KeyError) as exc: p.error(str(exc))

if __name__=='__main__': main()
