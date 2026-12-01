"""Sinais visuais técnicos; não reconhece objetos ou acontecimentos."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time


def analyze(path, timeout=90):
    start=time.monotonic()
    command=['ffmpeg','-hide_banner','-nostats','-i',str(path),'-vf',
             'fps=2,scale=320:-2,blackdetect=d=1:pix_th=0.10,freezedetect=n=-50dB:d=2',
             '-an','-f','null','-']
    try:
        run=subprocess.run(command,capture_output=True,text=True,errors='replace',timeout=timeout)
        if run.returncode: raise ValueError('falha no FFmpeg')
        black=[{'start':float(a),'end':float(b)} for a,b in re.findall(r'black_start:([\d.]+) black_end:([\d.]+)',run.stderr)]
        freezes=[float(x) for x in re.findall(r'freeze_start:\s*([\d.]+)',run.stderr)]
        return {'black_intervals':black,'freeze_starts':freezes,'seconds':round(time.monotonic()-start,3),
                'limitations':'Sinais amostrados: tela escura ou cena parada podem ser intencionais; cortes, HUD, ação, facecam, legendas e sincronização requerem revisão humana.',
                'status':'revisão humana necessária'}
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        return {'status':'revisão humana necessária','error':type(exc).__name__,'seconds':round(time.monotonic()-start,3)}


def main():
    p=argparse.ArgumentParser(description='Sinais técnicos visuais, sem aprovação editorial')
    p.add_argument('video',type=Path); p.add_argument('--output',type=Path)
    args=p.parse_args()
    if not args.video.is_file(): p.error('vídeo inexistente')
    report=analyze(args.video)
    if args.output: args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
