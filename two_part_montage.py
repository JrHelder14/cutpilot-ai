"""Montagem local de narração e fala original, com composição marcada pelo operador."""
import json
import math
import subprocess
import tempfile
import time
from pathlib import Path

import creator
import editing
import elevenlabs_voice


def render(source, narration, alignment, gameplay, speech, compositions, transcript, output_root):
    """Renderiza duas partes; tempos e palavras da transcrição são absolutos na fonte.

    gameplay: lista de {start, end, layout?, facecam?}; compositions: lista
    contígua no intervalo speech, com os mesmos campos. Não identifica webcam.
    """
    source, narration, alignment = map(lambda p: Path(p).resolve(), (source, narration, alignment))
    source_duration, streams = creator.probe(source)
    voice_duration, voice_streams = creator.probe(narration)
    if not {'video', 'audio'} <= streams or 'audio' not in voice_streams:
        raise ValueError('Fonte deve ter vídeo e áudio; narração deve ter áudio.')
    data = json.loads(alignment.read_text(encoding='utf-8'))
    text = ''.join(data.get('characters', []))
    words = elevenlabs_voice.words_from_alignment(text, data)
    if words[-1]['end'] > voice_duration + .1:
        raise ValueError('Alinhamento excede a narração.')
    if not isinstance(speech, (list, tuple)) or len(speech) != 2:
        raise ValueError('Informe o intervalo contínuo da fala.')
    speech_start, speech_end = map(float, speech)
    if not all(map(math.isfinite, (speech_start, speech_end))) or not 0 <= speech_start < speech_end <= source_duration:
        raise ValueError('Intervalo da fala inválido.')

    def validate(items):
        if not isinstance(items, list) or not items:
            raise ValueError('Informe intervalos e layouts.')
        validated = []
        for item in items:
            a, b = float(item['start']), float(item['end'])
            if not all(map(math.isfinite, (a, b))) or not 0 <= a < b <= source_duration:
                raise ValueError('Intervalo fora da fonte.')
            layout = item.get('layout', 'gameplay')
            if layout not in ('gameplay', 'generic', 'presenter_safe', 'streamer_full', 'split_streamer_top'):
                raise ValueError('Layout não suportado.')
            if layout == 'split_streamer_top' and not item.get('facecam'):
                raise ValueError('Split exige facecam marcada manualmente.')
            settings = editing.config(layout=layout, facecam=item.get('facecam'))
            settings.update(font_size=78, primary='FFFFFF')
            if layout == 'split_streamer_top':
                # Neste montador a legenda fica sobre a gameplay, sem faixa vazia.
                settings['split_band'] = 0
            validated.append((a, b, settings))
        return validated

    gameplay, compositions = validate(gameplay), validate(compositions)
    if sum(b-a for a, b, _ in gameplay) + 1e-6 < voice_duration:
        raise ValueError('Gameplay não cobre a narração integral.')
    if abs(compositions[0][0]-speech_start) > .001 or abs(compositions[-1][1]-speech_end) > .001 or any(abs(a[1]-b[0]) > .001 for a,b in zip(compositions,compositions[1:])):
        raise ValueError('As composições devem cobrir a fala inteira, sem lacunas ou sobreposição.')
    if not isinstance(transcript, list):
        raise ValueError('Transcrição deve conter palavras com timestamps da fonte.')
    speech_words = [w for row in transcript if isinstance(row, dict) for w in row.get('words', [])
                    if isinstance(w, dict) and isinstance(w.get('start'), (int, float))
                    and isinstance(w.get('end'), (int, float)) and w.get('text')
                    and speech_start < w['end'] and w['start'] < speech_end]
    if not speech_words:
        raise ValueError('A fala exige transcrição com timestamps por palavra para legendas.')
    folder = Path(tempfile.mkdtemp(prefix='duas_partes_', dir=output_root))
    started = time.monotonic()
    clips, used, offsets = [], [], []
    remaining = voice_duration
    for a,b,settings in gameplay:
        if remaining <= 0: break
        length = min(b-a, remaining)
        used.append((a,a+length,settings,'narracao'))
        remaining -= length
    used.extend((a,b,s,'fala') for a,b,s in compositions)
    counts = [max(1, round((b-a)*30)) for a,b,_,_ in used]
    voice_count = len(used)-len(compositions)
    counts[voice_count-1] += max(0, math.ceil(voice_duration*30)-sum(counts[:voice_count]))
    counts[-1] += max(0, math.ceil((speech_end-speech_start)*30)-sum(counts[voice_count:]))
    elapsed_voice = 0.0
    for index,(a,b,settings,kind) in enumerate(used):
        frames = counts[index]; length = frames/30
        if kind == 'narracao':
            rows = [{'start':0,'end':voice_duration,'text':text,'words':words}]
            left,right = elapsed_voice,elapsed_voice+length
            elapsed_voice += length
        else:
            rows, left, right = transcript, a, b
        subtitle = folder/f'legenda_{index:02}.ass'
        sub_settings = dict(settings)
        if settings['layout'] == 'split_streamer_top':
            sub_settings.update(layout='gameplay', margin_v=1050)
        subtitle.write_text(editing.build_ass(rows,left,right,sub_settings),encoding='utf-8')
        target = folder/f'parte_{index:02}.mp4'
        graph = editing.filter_graph(settings)+f',ass={subtitle.name}[v]'
        subprocess.run(['ffmpeg','-v','error','-y','-ss',str(a),'-i',str(source),'-filter_complex_threads','2',
                        '-filter_complex',graph,'-map','[v]','-an','-frames:v',str(frames),'-r','30',
                        '-c:v','libx264','-preset','veryfast','-crf','23','-threads','4',str(target)],
                       cwd=folder,check=True,timeout=900)
        clips.append(target); offsets.append(length)
    listing = folder/'lista.txt'
    listing.write_text(''.join(f"file '{p.name}'\n" for p in clips),encoding='utf-8')
    video = folder/'video.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(video)],cwd=folder,check=True,timeout=300)
    voice_time = sum(offsets[:len(used)-len(compositions)])
    speech_time = sum(offsets[len(used)-len(compositions):])
    audio_graph = (f'[1:a]aresample=48000,apad,atrim=0:{voice_time},asetpts=PTS-STARTPTS[a];'
                   f'[2:a]aresample=48000,apad,atrim=0:{speech_time},asetpts=PTS-STARTPTS[b];'
                   '[a][b]concat=n=2:v=0:a=1[aout]')
    final = folder/'montagem.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(video),'-i',str(narration),'-ss',str(speech_start),'-i',str(source),
                    '-filter_complex',audio_graph,'-map','0:v:0','-map','[aout]','-c:v','copy','-c:a','aac','-b:a','160k',str(final)],check=True,timeout=300)
    duration, result_streams = creator.probe(final)
    subprocess.run(['ffmpeg','-v','error','-i',str(final),'-f','null','-'],check=True,timeout=600)
    probe = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(final)],timeout=30))
    video_stream = next((s for s in probe['streams'] if s.get('codec_type') == 'video'), {})
    audio_stream = next((s for s in probe['streams'] if s.get('codec_type') == 'audio'), {})
    technical = {'decoded':True, 'video_codec':video_stream.get('codec_name'),
                 'resolution':[video_stream.get('width'),video_stream.get('height')],
                 'fps':video_stream.get('r_frame_rate'), 'audio_codec':audio_stream.get('codec_name'),
                 'voice_seconds':voice_duration, 'speech_seconds':speech_end-speech_start}
    if technical['video_codec'] != 'h264' or technical['audio_codec'] != 'aac' or technical['resolution'] != [1080,1920] or technical['fps'] != '30/1':
        raise ValueError('MP4 não atende às especificações técnicas.')
    return {'file':str(final),'duration':duration,'intervals':[(a,b) for a,b,_,_ in used],
            'layouts':[s['layout'] for _,_,s,_ in used], 'streams':sorted(result_streams),
            'checks':technical, 'seconds':round(time.monotonic()-started,2),
            'warnings':['Webcam e correspondência visual exigem revisão humana.', 'Crops podem ocultar HUD; legendas da fonte podem competir.', 'Transcrição original e sincronização perceptiva exigem revisão.']}
