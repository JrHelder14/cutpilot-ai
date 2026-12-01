"""Modo Creator local. O roteiro é fornecido pelo operador; nenhuma informação é inventada."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time
import hashlib
import shutil
import re
import unicodedata

import clipper
import editing
import review_queue

ROOT=Path(__file__).resolve().parent
SPEECH_COMMAND = r"""$ErrorActionPreference='Stop'; [Console]::InputEncoding=[System.Text.UTF8Encoding]::new($false); $d=[Console]::In.ReadToEnd() | ConvertFrom-Json; $v=New-Object -ComObject SAPI.SpVoice; $selected=$null; foreach($x in $v.GetVoices()) { if($x.GetDescription() -like '*Maria*Portuguese*') { $selected=$x; break } }; if($null -eq $selected) { throw 'Voz Maria em português brasileiro não disponível' }; $v.Voice=$selected; $f=New-Object -ComObject SAPI.SpFileStream; try { $f.Open($d.output,3,$false); $v.AudioOutputStream=$f; [void]$v.Speak($d.text,16) } finally { $f.Close() }"""


class WindowsVoice:
    name='Windows SAPI Maria pt-BR'
    def generate(self,text,target):
        if os.name!='nt': raise ValueError('Voz do Windows disponível somente no Windows')
        data=json.dumps({'text':text,'output':str(Path(target).resolve())},ensure_ascii=True)
        result=subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',SPEECH_COMMAND],input=data,
                              text=True,encoding='utf-8',capture_output=True,timeout=90)
        if result.returncode: raise ValueError('Falha na voz Windows; confira a instalação da voz Maria pt-BR.')
        if not Path(target).is_file(): raise ValueError('A voz não produziu áudio.')


class PiperVoice:
    name='Piper pt_BR-cadu-medium'
    def generate(self,text,target):
        executable=ROOT/'.venv'/'Scripts'/'piper.exe'
        model=ROOT/'models'/'piper'/'pt_BR-cadu-medium.onnx'
        if not executable.is_file() or not model.is_file() or not model.with_suffix('.onnx.json').is_file():
            raise ValueError('Piper ou modelo Cadu ausente; consulte a documentação.')
        subprocess.run([str(executable),'--model',str(model),'--output_file',str(target)],input=text,
                       encoding='utf-8',text=True,check=True,timeout=120,capture_output=True)


def generate_voice(text,target,provider='windows',voice_id=None,allow_paid=False,max_chars=500):
    if provider=='elevenlabs':
        import elevenlabs_voice
        voice_id=voice_id or os.environ.get('ELEVENLABS_VOICE_ID','')
        audio,alignment,_=elevenlabs_voice.generate(text,voice_id,ROOT/'output'/'elevenlabs_cache',allow_paid,max_chars)
        shutil.copyfile(audio,target)
        Path(str(target)+'.alignment.json').write_text(json.dumps(alignment,ensure_ascii=False),encoding='utf-8')
        return
    providers={'windows':WindowsVoice,'piper':PiperVoice}
    if provider not in providers: raise ValueError('Provedor de voz indisponível.')
    cache=ROOT/'output'/'creator_voice_cache'; cache.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(json.dumps([provider,text],ensure_ascii=False).encode('utf-8')).hexdigest()
    cached=cache/(key+'.wav')
    if cached.is_file() and cached.stat().st_size>44:
        shutil.copyfile(cached,target); return
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        generated=Path(tmp)/'voice.wav'; providers[provider]().generate(text,generated)
        duration,streams=probe(generated)
        if duration<=0 or 'audio' not in streams: raise ValueError('Áudio de voz inválido.')
        shutil.copyfile(generated,cached); shutil.copyfile(generated,target)


def probe(path):
    data=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type','-of','json',str(path)],capture_output=True,text=True,timeout=30,check=True)
    parsed=json.loads(data.stdout)
    return float(parsed['format']['duration']),{s['codec_type'] for s in parsed['streams']}


def whisper_words(audio,text,speed=1):
    """Usa só correspondências literais; divergências exigem revisão, sem inventar tempos."""
    cache=ROOT/'output'/'creator_alignment_cache'; cache.mkdir(parents=True,exist_ok=True)
    h=hashlib.sha256()
    with Path(audio).open('rb') as source:
        for block in iter(lambda:source.read(1024*1024),b''): h.update(block)
    h.update(('small-pt-v1:'+text).encode('utf-8')); path=cache/(h.hexdigest()+'.json')
    if path.is_file(): recognized=json.loads(path.read_text(encoding='utf-8'))
    else:
        rows=clipper.transcribe(audio,'small','pt')
        recognized=[w for row in rows for w in row.get('words',[])]
        path.write_text(json.dumps(recognized,ensure_ascii=False),encoding='utf-8')
    originals=re.findall(r'\S+',text)
    def norm(s): return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if c.isalnum())
    if len(originals)!=len(recognized) or any(norm(a)!=norm(b.get('text','')) for a,b in zip(originals,recognized)):
        raise ValueError('Transcrição da narração diverge do roteiro; ajuste e revise antes de renderizar.')
    result=[]
    for word,item in zip(originals,recognized):
        a=float(item['start'])/speed; b=float(item['end'])/speed
        if not math.isfinite(a) or not math.isfinite(b) or a<0 or b<=a or result and a<result[-1]['start']: raise ValueError('Timestamps Whisper inválidos.')
        result.append({'text':word,'start':a,'end':b})
    return result


def hook_ass(text,duration):
    text=editing.clean(text).strip()
    return ('[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n'
            '[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
            'Style: Hook,Arial,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,8,100,100,140,1\n'
            '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
            f'Dialogue: 0,0:00:00.00,{editing.ass_time(min(3,duration))},Hook,,0,0,0,,{text}\n')


def validate(project, inspect_media=True):
    if not isinstance(project,dict) or project.get('authorized') is not True: raise ValueError('Confirme a autorização da fonte e da narração.')
    source=Path(str(project.get('source',''))).resolve()
    if not source.is_file() or source.suffix.lower() not in ('.mp4','.mkv','.webm','.mov'): raise ValueError('Vídeo original inválido.')
    if project.get('layout','generic') not in ('generic','gameplay','presenter_safe'): raise ValueError('Layout inválido.')
    if project.get('voice_provider','windows') not in ('windows','piper','elevenlabs'): raise ValueError('Provedor de voz inválido.')
    hook=project.get('hook','')
    if not isinstance(hook,str) or len(hook)>100: raise ValueError('Gancho deve ter até 100 caracteres.')
    speed=float(project.get('speed',1)); volume=float(project.get('voice_volume',1)); duck=float(project.get('duck',.05))
    if not all(math.isfinite(x) for x in (speed,volume,duck)) or not .5<=speed<=2 or not .1<=volume<=2 or not 0<=duck<=1: raise ValueError('Velocidade ou volume inválido.')
    segments=project.get('segments')
    if not isinstance(segments,list) or not 1<=len(segments)<=12: raise ValueError('Informe de 1 a 12 trechos.')
    length,streams=probe(source) if inspect_media else (float('inf'),{'video','audio'})
    if 'video' not in streams or 'audio' not in streams: raise ValueError('Fonte deve conter vídeo e áudio.')
    total=0
    for index,segment in enumerate(segments,1):
        if not isinstance(segment,dict): raise ValueError('Trecho inválido.')
        layout=segment.get('layout') or project.get('layout','generic')
        if layout not in ('generic','gameplay','streamer_full','presenter_safe'): raise ValueError('Layout de trecho inválido.')
        editing.config(layout=layout,facecam=segment.get('facecam'))
        start=float(segment['start']); end=float(segment['end']); text=segment.get('text','')
        if not all(math.isfinite(x) for x in (start,end)) or start<0 or end<=start or end>length+.05: raise ValueError('Intervalo fora da mídia.')
        if not isinstance(text,str) or not text.strip() or len(text)>1500: raise ValueError(f'Trecho {index}: roteiro deve ter 1 a 1500 caracteres.')
        if segment.get('audio'):
            audio=Path(segment['audio']).resolve()
            if not audio.is_file() or audio.suffix.lower() not in ('.wav','.mp3','.m4a','.aac','.flac'): raise ValueError('Narração importada inválida.')
        overlay=segment.get('overlay')
        if overlay:
            if not isinstance(overlay,dict) or overlay.get('authorized') is not True: raise ValueError(f'Trecho {index}: confirme autorização da mídia complementar.')
            media=Path(str(overlay.get('path',''))).resolve()
            if not media.is_file() or media.suffix.lower() not in ('.mp4','.mkv','.webm','.mov','.jpg','.jpeg','.png'): raise ValueError(f'Trecho {index}: mídia complementar inválida.')
            left=float(overlay['start']); right=float(overlay['end'])
            media_start=float(overlay.get('media_start',0))
            if not all(math.isfinite(x) for x in (left,right,media_start)) or media_start<0 or left<0 or right<=left or right>end-start or overlay.get('mode') not in ('gameplay','mixed'): raise ValueError(f'Trecho {index}: intervalo ou composição complementar inválidos.')
            if inspect_media and media.suffix.lower() not in ('.jpg','.jpeg','.png'):
                media_length,media_streams=probe(media)
                if 'video' not in media_streams or media_start+right-left>media_length+.05: raise ValueError(f'Trecho {index}: mídia complementar não cobre o intervalo.')
        total+=end-start
    if total>600: raise ValueError('Duração total máxima: 600 segundos.')
    return source


def render(project):
    source=validate(project); folder=Path(tempfile.mkdtemp(prefix='creator_',dir=ROOT/'output'))
    (folder/'projeto.json').write_text(json.dumps(project,ensure_ascii=False,indent=2),encoding='utf-8')
    speed=float(project.get('speed',1)); volume=float(project.get('voice_volume',1)); duck=float(project.get('duck',.05))
    clips=[]; started=time.monotonic(); voice_seconds=0.0; render_seconds=0.0; subtitle_sources=[]
    for i,segment in enumerate(project['segments'],1):
        settings=editing.config(layout=segment.get('layout') or project.get('layout','generic'),facecam=segment.get('facecam'))
        settings.update(font_size=78,primary='FFD400')
        print(f'Preparando narração {i}/{len(project["segments"])}...',flush=True)
        provider=project.get('voice_provider','windows')
        audio=Path(segment['audio']).resolve() if segment.get('audio') else folder/f'voz_{i:02}{".mp3" if provider=="elevenlabs" else ".wav"}'
        if not segment.get('audio'):
            tick=time.monotonic(); generate_voice(segment['text'],audio,provider,project.get('voice_id'),False); voice_seconds+=time.monotonic()-tick
        voice_duration,streams=probe(audio)
        if 'audio' not in streams: raise ValueError('Arquivo de narração não contém áudio.')
        voice_duration/=speed
        duration=float(segment['end'])-float(segment['start'])
        if voice_duration>duration-.05: raise ValueError(f'Narração do trecho {i} não cabe; amplie o trecho ou ajuste a velocidade.')
        # Sem alinhamento forçado: grupos por duração proporcional, sujeitos a revisão humana.
        rows=[{'start':0,'end':voice_duration,'text':segment['text']}]
        alignment_path=Path(str(audio)+'.alignment.json')
        timing_source='proporcional; revisão necessária'
        if provider=='elevenlabs':
            import elevenlabs_voice
            try:
                alignment=json.loads(alignment_path.read_text(encoding='utf-8'))
                words=elevenlabs_voice.words_from_alignment(segment['text'],alignment,speed)
                timing_source='alinhamento ElevenLabs; revisão necessária'
            except (OSError,ValueError,TypeError,KeyError):
                print(f'Trecho {i}: alinhamento indisponível; verificando com Whisper local...',flush=True)
                words=whisper_words(audio,segment['text'],speed)
                timing_source='Whisper; revisão necessária'
            if words[-1]['end']>voice_duration+.1: raise ValueError('Alinhamento ultrapassa a duração da narração.')
            rows=[{'start':0,'end':voice_duration,'text':segment['text'],'words':words}]
            settings.update(primary='FFFFFF')
        subtitle_sources.append(timing_source)
        ass=folder/f'legenda_{i:02}.ass'; ass.write_text(editing.build_ass(rows,0,duration,settings),encoding='utf-8')
        overlay=segment.get('overlay')
        graph=editing.filter_graph(settings)
        if overlay:
            height=1920 if overlay['mode']=='gameplay' else 720
            top=0 if overlay['mode']=='gameplay' else 1200
            graph+=f"[base];[2:v]fps=30,scale=1080:{height}:force_original_aspect_ratio=increase,crop=1080:{height},setsar=1,setpts=PTS-STARTPTS+{float(overlay['start'])}/TB[extra];"
            graph+=f"[base][extra]overlay=0:{top}:enable='between(t,{float(overlay['start'])},{float(overlay['end'])})':eof_action=pass"
        graph+=f',ass={ass.name}'
        if i==1 and project.get('hook','').strip():
            hook_file=folder/'gancho.ass'; hook_file.write_text(hook_ass(project['hook'],duration),encoding='utf-8')
            graph+=f',ass={hook_file.name}'
        graph+='[v];'
        graph+=f"[0:a]asetpts=PTS-STARTPTS,volume='if(lt(t,{voice_duration:.3f}),{duck},1)':eval=frame[orig];"
        graph+=f'[1:a]asetpts=PTS-STARTPTS,atempo={speed},volume={volume},apad,atrim=0:{duration:.3f}[voice];'
        graph+='[orig][voice]amix=inputs=2:duration=first:normalize=0'
        if project.get('normalize_audio') is True: graph+=',loudnorm=I=-16:TP=-1.5:LRA=11'
        graph+='[a]'
        target=folder/f'trecho_{i:02}.mp4'; clips.append(target)
        cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-ss',str(segment['start']),'-i',str(source),'-i',str(audio)]
        if overlay:
            media=Path(overlay['path']).resolve()
            if media.suffix.lower() in ('.jpg','.jpeg','.png'): cmd+=['-loop','1','-i',str(media)]
            else: cmd+=['-ss',str(overlay.get('media_start',0)),'-i',str(media)]
        cmd+=['-t',str(duration),'-filter_complex_threads','2','-filter_complex',graph,'-map','[v]','-map','[a]',
             '-c:v','libx264','-preset','veryfast','-crf','23','-threads','4','-r','30','-c:a','aac','-b:a','128k',str(target)]
        print(f'Renderizando trecho {i}/{len(project["segments"])}...',flush=True)
        tick=time.monotonic(); subprocess.run(cmd,cwd=folder,check=True,timeout=900); render_seconds+=time.monotonic()-tick
    listing=folder/'trechos.txt'; listing.write_text(''.join(f"file '{p.name}'\n" for p in clips),encoding='utf-8')
    final=folder/'creator.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(final)],cwd=folder,check=True,timeout=120)
    metadata={'source':{'local_path':str(source),'credit':str(project.get('credit',''))[:500], 'authorization':'informada pelo operador'},
              'creator':{'script':[x['text'] for x in project['segments']],'segments':project['segments'],'provider':project.get('voice_provider','windows')+' ou arquivo informado',
                         'subtitle_timing':subtitle_sources,'total_seconds':round(time.monotonic()-started,2),
                         'voice_seconds':round(voice_seconds,2),'render_seconds':round(render_seconds,2),
                         'contribution':'roteiro e narração informados pelo operador','permissions':str(project.get('permissions',''))[:1000]},
              'start':0,'end':sum(float(s['end'])-float(s['start']) for s in project['segments'])}
    review_queue.add(final,metadata)
    print('Vídeo Creator aguardando revisão:',final,flush=True)
    return final


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('project',type=Path); args=parser.parse_args()
    try: render(json.loads(args.project.read_text(encoding='utf-8-sig')))
    except (ValueError,KeyError,OSError,subprocess.SubprocessError) as exc: parser.exit(1,f'Erro Creator: {exc}\n')

if __name__=='__main__': main()
