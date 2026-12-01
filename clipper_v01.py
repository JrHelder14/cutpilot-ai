import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORDS = ['mano','meu deus','olha','não é possível','que isso','caramba','absurdo','descobri','incrível','polícia','realismo','rockstar','gta','risos','jacaré']

def run(args, cwd=None):
    subprocess.run([str(x) for x in args], cwd=cwd, check=True)

def seconds(t):
    ms = max(0, round(t*1000)); h, ms = divmod(ms,3600000); m, ms = divmod(ms,60000); s, ms = divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def parse_srt(path):
    def stamp(s):
        h,m,sec = s.replace(',','.').split(':'); return int(h)*3600+int(m)*60+float(sec)
    result=[]
    for block in re.split(r'\n\s*\n',path.read_text(encoding='utf-8-sig').strip()):
        lines=block.splitlines()
        for i,line in enumerate(lines):
            if '-->' in line:
                a,b=line.split('-->'); result.append(dict(start=stamp(a.strip()),end=stamp(b.strip().split()[0]),text=' '.join(lines[i+1:]).strip())); break
    return result

def transcribe(video, model):
    from faster_whisper import WhisperModel
    print('Transcrevendo em CPU. O primeiro uso baixa o modelo.')
    engine=WhisperModel(model,device='cpu',compute_type='int8',cpu_threads=4,num_workers=1)
    segments,_=engine.transcribe(str(video),language='pt',vad_filter=True,beam_size=1)
    return [dict(start=s.start,end=s.end,text=s.text.strip()) for s in segments]

def duration(video):
    return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(video)],text=True).strip())

def choose(rows, length, count):
    candidates=[]
    for row in rows:
        start=max(0,min(row['start']-5,max(0,length-30)))
        end=min(length,start+30)
        window=[r for r in rows if r['end']>start and r['start']<end]
        text=' '.join(r['text'] for r in window).lower()
        hits=sum(text.count(w) for w in WORDS)
        score=min(100, 20+hits*8+min(20,len(text.split())//4)+min(10,text.count('!')*3))
        candidates.append((score,start,end))
    chosen=[]
    for score,start,end in sorted(candidates,reverse=True):
        if any(max(0,min(end,b)-max(start,a))>5 for _,a,b in chosen): continue
        chosen.append((score,start,end))
        if len(chosen)>=count: break
    return chosen

def render(video, rows, start,end, target):
    subs=[]
    for row in rows:
        a=max(start,row['start']); b=min(end,row['end'])
        if b>a and row['text']:
            subs.append(f'{len(subs)+1}\n{seconds(a-start)} --> {seconds(b-start)}\n{row["text"]}\n')
    srt=target.with_suffix('.srt'); srt.write_text('\n'.join(subs),encoding='utf-8')
    vf='scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1'
    if subs:
        vf+=f",subtitles={srt.name}:force_style='FontName=Arial,FontSize=17,Bold=1,Outline=2,Alignment=2,MarginV=70'"
    run(['ffmpeg','-hide_banner','-loglevel','warning','-y','-ss',f'{start:.3f}','-i',video,'-t',f'{end-start:.3f}','-vf',vf,'-map','0:v:0','-map','0:a?','-c:v','libx264','-preset','veryfast','-crf','23','-threads','4','-c:a','aac','-b:a','128k','-movflags','+faststart',target],cwd=target.parent)

def main():
    p=argparse.ArgumentParser(description='Clipper local: cortes candidatos com legendas.')
    p.add_argument('video',type=Path,nargs='?'); p.add_argument('--srt',type=Path); p.add_argument('--model',default='base'); p.add_argument('--count',type=int,default=3); p.add_argument('--capture-url',help='URL direta de mídia autorizada (HLS/MP4), não página de Twitch/YouTube'); p.add_argument('--capture-seconds',type=int,default=180)
    args=p.parse_args()
    for tool in ('ffmpeg','ffprobe'):
        if not shutil.which(tool): p.error(f'{tool} não encontrado no PATH')
    if not 1<=args.count<=10: p.error('--count deve estar entre 1 e 10')
    if args.capture_url:
        if not 10<=args.capture_seconds<=600: p.error('Captura deve durar de 10 a 600 segundos')
        if not args.capture_url.startswith(('https://','http://')): p.error('URL HTTP(S) necessária')
        folder=ROOT/'input'; folder.mkdir(exist_ok=True); video=folder/'captura.mp4'
        print('Capturando trecho autorizado...'); run(['ffmpeg','-y','-rw_timeout','15000000','-i',args.capture_url,'-t',str(args.capture_seconds),'-map','0:v:0','-map','0:a?','-c:v','libx264','-preset','ultrafast','-c:a','aac',video])
    elif args.video: video=args.video.resolve()
    else: p.error('Informe um vídeo local ou --capture-url')
    if not video.is_file(): p.error(f'Arquivo inexistente: {video}')
    rows=parse_srt(args.srt) if args.srt else transcribe(video,args.model)
    if not rows: print('Nenhuma fala identificada; nenhum corte criado.'); return
    output=ROOT/'output'; output.mkdir(exist_ok=True)
    chosen=choose(rows,duration(video),args.count); report=[]
    for i,(score,a,b) in enumerate(chosen,1):
        target=output/f'clip_{i:02}.mp4'; print(f'Renderizando {i}: {a:.1f}s a {b:.1f}s (score {score})'); render(video,rows,a,b,target)
        report.append(dict(file=target.name,start=a,end=b,score=score,text=' '.join(r['text'] for r in rows if r['end']>a and r['start']<b)))
    (output/'relatorio.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Cortes candidatos em:',output)
if __name__=='__main__': main()
