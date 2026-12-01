"""Layouts e legendas ASS para renderização local com FFmpeg."""
import json
import re
from pathlib import Path

DEFAULT = {'layout':'generic','facecam':None,'focus_x':0.5,'font':'Arial',
           'font_size':74,'margin_v':310,'margin_h':120,'outline':4,'split_top':0.36,'split_band':0.12,
           'subtitle_offset':0,'accent':'FFD400','primary':'FFFFFF', 'game_region':None, 'game_fit':'fill'}
LAYOUTS = ('generic','gameplay','hybrid','facecam','reaction','split_streamer_top','streamer_full','presenter_safe')

def config(path=None, layout=None, facecam=None):
    settings=DEFAULT.copy()
    if path:
        values=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        if not isinstance(values,dict) or set(values)-set(DEFAULT): raise ValueError('configuração de edição inválida')
        settings.update(values)
    if layout: settings['layout']=layout
    if facecam is not None: settings['facecam']=facecam
    if settings['facecam'] is not None and not layout and not (path and 'layout' in values): settings['layout']='split_streamer_top'
    if settings['layout']=='split_streamer_top' and not (path and 'font_size' in values): settings['font_size']=88
    if settings['layout']=='split_streamer_top' and not (path and 'margin_v' in values): settings['margin_v']=200
    if settings['layout'] not in LAYOUTS: raise ValueError('layout inválido')
    if not isinstance(settings['focus_x'],(float,int)) or not 0<=settings['focus_x']<=1: raise ValueError('focus_x deve estar entre 0 e 1')
    if not isinstance(settings['font'],str) or not re.fullmatch(r'[\w -]{1,40}',settings['font']): raise ValueError('fonte inválida')
    for key in ('accent','primary'):
        if not isinstance(settings[key],str) or not re.fullmatch(r'[0-9A-Fa-f]{6}',settings[key]): raise ValueError('cor deve ser RRGGBB')
    if not isinstance(settings['font_size'],int) or not 36<=settings['font_size']<=100 or not isinstance(settings['margin_v'],int) or not 180<=settings['margin_v']<=1100: raise ValueError('posição ou tamanho inválido')
    if not isinstance(settings['outline'],int) or not 1<=settings['outline']<=10: raise ValueError('contorno inválido')
    if not isinstance(settings['margin_h'],int) or not 60<=settings['margin_h']<=300: raise ValueError('margem horizontal inválida')
    if not isinstance(settings['split_top'],(int,float)) or not .30<=settings['split_top']<=.45: raise ValueError('split_top deve estar entre 0.30 e 0.45')
    if not isinstance(settings['split_band'],(int,float)) or not .10<=settings['split_band']<=.20: raise ValueError('split_band deve estar entre 0.10 e 0.20')
    if type(settings['subtitle_offset']) is not int: raise ValueError('subtitle_offset deve ser inteiro')
    face=settings['facecam']
    if face is not None:
        if not isinstance(face,(list,tuple)) or len(face)!=4 or any(not isinstance(x,(int,float)) for x in face): raise ValueError('facecam requer x,y,largura,altura normalizados')
        x,y,w,h=face
        if not (0<=x<1 and 0<=y<1 and w>0 and h>0 and x+w<=1 and y+h<=1): raise ValueError('facecam fora da imagem')
    region=settings['game_region']
    if region is not None:
        if not isinstance(region,(list,tuple)) or len(region)!=4 or any(not isinstance(v,(int,float)) for v in region): raise ValueError('Região de gameplay inválida')
        gx,gy,gw,gh=region
        if not (0<=gx<1 and 0<=gy<1 and gw>0 and gh>0 and gx+gw<=1 and gy+gh<=1): raise ValueError('Região de gameplay fora da imagem')
    if settings['game_fit'] not in ('fill','fit'): raise ValueError('Modo de gameplay inválido')
    if settings['layout'] in ('facecam','reaction','streamer_full') and face is None: raise ValueError('layout exige região manual de facecam')
    if settings['layout']=='split_streamer_top' and face is None: settings['layout']='generic'
    if settings['layout']=='split_streamer_top':
        gameplay_region(settings['facecam'])
        if region:
            gx,gy,gw,gh=region; x,y,w,h=face
            if gx<x+w and gx+gw>x and gy<y+h and gy+gh>y: raise ValueError('A região da gameplay não pode incluir a facecam')
        half_band=round(1920*settings['split_band']/2)
        if abs(settings['subtitle_offset']) + settings['font_size'] + settings['outline'] + 4 > half_band:
            raise ValueError('Legenda não cabe na faixa; aumente a faixa ou reduza tamanho/deslocamento')
    return settings

def gameplay_region(face):
    """Maior região retangular fora da webcam, com pequena margem de segurança."""
    x,y,w,h=face
    gap=.005
    candidates=[(0,min(1,y+h+gap),1,max(0,1-y-h-gap)),
                (0,0,1,max(0,y-gap)),
                (min(1,x+w+gap),0,max(0,1-x-w-gap),1),
                (0,0,max(0,x-gap),1)]
    region=max(candidates,key=lambda r:r[2]*r[3])
    if region[2]*region[3]<.05:
        raise ValueError('A região da facecam não deixa área suficiente para a gameplay')
    return region

def filter_graph(settings):
    layout=settings['layout']; focus=settings['focus_x']
    region=settings['game_region']
    if region:
        gx,gy,gw,gh=region
        game_input=f"[0:v]crop=iw*{gw}:ih*{gh}:iw*{gx}:ih*{gy}[src];[src]"
    else: game_input='[0:v]'
    if layout=='presenter_safe':
        # Área central limitada, com moldura de contexto desfocada; exige revisão do rosto.
        return ("[0:v]split=2[bg][fg];[bg]scale=360:640:force_original_aspect_ratio=increase,crop=360:640,boxblur=18:2,scale=1080:1920,eq=brightness=-0.25[b];"
                "[fg]scale=1080:1120:force_original_aspect_ratio=increase,crop=1080:1120,setsar=1[f];[b][f]overlay=0:400,setsar=1")
    # Modo generic mantém a fonte inteira. Gameplay corta as laterais; o usuário deve revisar o HUD.
    if layout=='generic':
        return game_input+"split=2[bg][fg];[bg]scale=360:640:force_original_aspect_ratio=increase,crop=360:640,boxblur=18:2,scale=1080:1920,eq=brightness=-0.15[b];[fg]scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2[f];[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1"
    if layout=='hybrid':
        # Quadro completo central sobre uma ampliação escurecida da mesma imagem.
        return (f"[0:v]split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920:x='max(0,min(iw-ow,(iw-ow)*{focus}))':y='(ih-oh)/2',"
                "eq=brightness=-0.25[b];[fg]scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2[f];"
                "[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1")
    if layout=='gameplay':
        return game_input+f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920:x='max(0,min(iw-ow,(iw-ow)*{focus}))':y='(ih-oh)/2',setsar=1"
    x,y,w,h=settings['facecam']
    if layout=='streamer_full':
        return (f"[0:v]crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},"
                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1")
    if layout=='split_streamer_top':
        face_h=round(1920*settings['split_top']/2)*2
        band_h=round(1920*settings['split_band']/2)*2
        game_h=1920-face_h-band_h
        gx,gy,gw,gh=settings['game_region'] or gameplay_region(settings['facecam'])
        if settings['game_fit']=='fit':
            game_scale=(f"scale=1080:{game_h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                        f"pad=1080:{game_h}:(ow-iw)/2:(oh-ih)/2:color=0x181818[game];")
        else:
            game_scale=(f"scale=1080:{game_h}:force_original_aspect_ratio=increase,"
                        f"crop=1080:{game_h}:x='max(0,min(iw-ow,(iw-ow)*{focus}))':y='(ih-oh)/2'[game];")
        # Preenche sem distorcer; o recorte pode excluir HUD ou ação.
        stack = (f"color=c=black:s=1080x{band_h}:r=30[band];[face][band][game]vstack=inputs=3:shortest=1"
                 if band_h else '[face][game]vstack=inputs=2:shortest=1')
        return (f"[0:v]split=2[g][f];[g]crop=iw*{gw}:ih*{gh}:iw*{gx}:ih*{gy},"
                f"{game_scale}"
                f"[f]crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},scale=1080:{face_h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                f"pad=1080:{face_h}:(ow-iw)/2:(oh-ih)/2:color=black[face];{stack},setsar=1")
    # Facecam selecionada manualmente; não usa detecção de rosto.
    face_h=720 if layout=='reaction' else 520
    game_h=1920-face_h
    return (f"[0:v]split=2[g][f];[g]scale=1080:{game_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:{game_h}:x='max(0,min(iw-ow,(iw-ow)*{focus}))':y='(ih-oh)/2'[game];"
            f"[f]crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},scale=1080:{face_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:{face_h}[face];[face][game]vstack=inputs=2,setsar=1")

def ass_time(t):
    cs=max(0,round(t*100)); hours,cs=divmod(cs,360000); minutes,cs=divmod(cs,6000); seconds,cs=divmod(cs,100)
    return f'{hours}:{minutes:02}:{seconds:02}.{cs:02}'

def clean(text):
    return str(text).replace('\\','').replace('{','').replace('}','').replace('\n',' ').replace('\r',' ')

def ass_color(rgb):
    return '&H00'+rgb[4:6]+rgb[2:4]+rgb[:2]

def build_credit_ass(credit, duration):
    text=clean(' '.join(str(credit).split())[:90])
    return ('[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n'
            '[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
            'Style: Credit,Arial,28,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,100,100,50,1\n'
            '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
            f'Dialogue: 0,0:00:00.00,{ass_time(min(4,duration))},Credit,,0,0,0,,Créditos: {text}\n')

def groups(rows,start,end):
    for row in rows:
        words=row.get('words') or []
        if not words:
            # Sem timestamps por palavra: distribui grupos proporcionalmente, sem destaque.
            tokens=row['text'].split(); a=max(start,row['start']); b=min(end,row['end'])
            if a<b and tokens:
                for i in range(0,len(tokens),3):
                    left=a+(b-a)*i/len(tokens); right=a+(b-a)*min(i+3,len(tokens))/len(tokens)
                    yield [(left,right,' '.join(tokens[i:i+3]),False)]
            continue
        batch=[]
        for word in words:
            if word['end']<=start or word['start']>=end or not word.get('text'): continue
            if batch and sum(len(item[2])+1 for item in batch)+len(word['text'])>30:
                yield batch; batch=[]
            batch.append((max(start,word['start']),min(end,word['end']),clean(word['text']),True))
            if len(batch)>=3 or word['text'].endswith(('.','?','!')):
                yield batch; batch=[]
        if batch: yield batch

def build_ass(rows,start,end,settings):
    white=ass_color(settings['primary']); yellow=ass_color(settings['accent'])
    lines=['[Script Info]','ScriptType: v4.00+','PlayResX: 1080','PlayResY: 1920','WrapStyle: 0',
           '[V4+ Styles]','Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
           f"Style: Default,{settings['font']},{settings['font_size']},{white},{yellow},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{settings['outline']},1,2,{settings['margin_h']},{settings['margin_h']},{settings['margin_v']},1",
           '[Events]','Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    for batch in groups(rows,start,end):
        if not batch: continue
        split = settings['layout']=='split_streamer_top'
        if split:
            top=round(1920*settings['split_top']/2)*2
            band=round(1920*settings['split_band']/2)*2
            pos=top+band//2+settings['subtitle_offset']
            prefix=f'{{\\an5\\pos(540,{pos})\\clip(0,{top},1080,{top+band})\\q2}}'
        else: prefix=''
        if not batch[0][3]:
            a,b,text,_=batch[0]; events=[(a,b,clean(text))]
        else:
            events=[]
            for index,(a,b,_,_) in enumerate(batch):
                words=[]
                for j,(_,_,text,_) in enumerate(batch):
                    words.append(('{\\c'+yellow+'&}'+text+'{\\c'+white+'&}') if j==index else text)
                if split and len(words)==3 and sum(len(item[2]) for item in batch)>18:
                    text=' '.join(words[:2])+r'\N'+words[2]
                else: text=' '.join(words)
                events.append((a,b,text))
        for a,b,text in events:
            if split:
                # Evita quebra automática em três linhas e comprime textos excepcionalmente longos.
                plain=re.sub(r'\{[^}]*\}','',text)
                if r'\N' not in plain and len(plain)>24 and ' ' in plain:
                    parts=text.split(' '); pivot=max(1,len(parts)//2); text=' '.join(parts[:pivot])+r'\N'+' '.join(parts[pivot:])
                    plain=re.sub(r'\{[^}]*\}','',text)
                longest=max(map(len,plain.split(r'\N')))
                scale=min(100,max(1,int(100*(1080-2*settings['margin_h'])/(max(1,longest)*settings['font_size']))))
                text=prefix+f'{{\\fscx{scale}}}'+text
            if b>a: lines.append(f'Dialogue: 0,{ass_time(a-start)},{ass_time(b-start)},Default,,0,0,0,,{text}')
    return '\n'.join(lines)+'\n'
