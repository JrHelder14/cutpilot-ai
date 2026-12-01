"""Cliente explícito ElevenLabs; nenhuma chamada é feita sem confirmação de custo."""
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import URLError, HTTPError

MODEL='eleven_v3'
SETTINGS={'stability':0.5}
FORMAT='mp3_44100_128'


def account_info():
    """Consulta somente quando solicitada pelo operador; não registra a chave."""
    api_key=os.environ.get('ELEVENLABS_API_KEY')
    if not api_key: raise ValueError('Configure ELEVENLABS_API_KEY no servidor.')
    def get(path):
        request=Request('https://api.elevenlabs.io'+path,headers={'xi-api-key':api_key})
        with build_opener(ProxyHandler({})).open(request,timeout=15) as response: raw=response.read(1024*1024+1)
        if len(raw)>1024*1024: raise ValueError('Resposta excessiva')
        return json.loads(raw)
    try:
        subscription=get('/v1/user/subscription'); models=get('/v1/models')
        model=next((m for m in models if m.get('model_id')==MODEL),{})
        rates=model.get('model_rates') or {}
        return {'used':subscription.get('character_count'),'limit':subscription.get('character_limit'),
                'overage_limit':subscription.get('max_credit_limit_extension'),
                'model_multiplier':rates.get('character_cost_multiplier'),
                'note':'Multiplicador por voz e cobrança efetiva podem diferir; consulte a conta.'}
    except (HTTPError,URLError,OSError,ValueError,TypeError,KeyError,AttributeError): raise ValueError('Não foi possível consultar a conta ElevenLabs; confira permissões e conexão.') from None


def words_from_alignment(text,alignment,speed=1):
    if not isinstance(alignment,dict) or not math.isfinite(speed) or speed<=0: raise ValueError('Alinhamento indisponível')
    chars=alignment.get('characters'); starts=alignment.get('character_start_times_seconds'); ends=alignment.get('character_end_times_seconds')
    if not isinstance(chars,list) or not isinstance(starts,list) or not isinstance(ends,list) or any(not isinstance(c,str) or len(c)!=1 for c in chars) or len(chars)!=len(starts) or len(chars)!=len(ends) or ''.join(chars)!=text:
        raise ValueError('Alinhamento não corresponde ao roteiro')
    previous=0.0
    for a,b in zip(starts,ends):
        if isinstance(a,bool) or isinstance(b,bool) or not isinstance(a,(int,float)) or not isinstance(b,(int,float)) or not math.isfinite(a) or not math.isfinite(b) or a<previous or b<a:
            raise ValueError('Timestamps inválidos')
        previous=a
    words=[]
    for match in re.finditer(r'\S+',text):
        words.append({'text':match.group(),'start':starts[match.start()]/speed,'end':ends[match.end()-1]/speed})
    if not words or any(w['end']<=w['start'] for w in words): raise ValueError('Palavras sem duração')
    return words


def key_for(text,voice_id):
    return hashlib.sha256(json.dumps([2,text,voice_id,MODEL,SETTINGS,FORMAT,'pt'],ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def generate(text,voice_id,cache,allow_paid=False,max_chars=500):
    if not isinstance(text,str) or not text.strip() or len(text)>1500: raise ValueError('Texto inválido')
    if not isinstance(voice_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',voice_id): raise ValueError('Informe um identificador de voz válido')
    if type(max_chars) is not int or not 1<=max_chars<=1500: raise ValueError('Limite de caracteres inválido')
    cache=Path(cache); cache.mkdir(parents=True,exist_ok=True); key=key_for(text,voice_id)
    audio=cache/(key+'.mp3'); timing=cache/(key+'.json')
    if audio.is_file() and timing.is_file():
        alignment=json.loads(timing.read_text(encoding='utf-8')); words_from_alignment(text,alignment)
        if audio.stat().st_size>0: return audio,alignment,True
    if not allow_paid: raise ValueError('Narração não está em cache; gere a prévia após confirmar consumo.')
    if len(text)>max_chars: raise ValueError('Roteiro excede o limite de caracteres autorizado.')
    api_key=os.environ.get('ELEVENLABS_API_KEY')
    if not api_key: raise ValueError('Configure ELEVENLABS_API_KEY no ambiente do servidor.')
    payload={'text':text,'model_id':MODEL,'language_code':'pt','voice_settings':SETTINGS}
    request=Request('https://api.elevenlabs.io/v1/text-to-speech/'+voice_id+'/with-timestamps?output_format='+FORMAT,
                    json.dumps(payload,ensure_ascii=False).encode(),{'xi-api-key':api_key,'Content-Type':'application/json'},method='POST')
    try:
        with build_opener(ProxyHandler({})).open(request,timeout=60) as response: raw=response.read(20*1024*1024+1)
        if len(raw)>20*1024*1024: raise ValueError('Resposta excede o limite')
        result=json.loads(raw); alignment=result.get('alignment'); words_from_alignment(text,alignment)
        data=base64.b64decode(result['audio_base64'],validate=True)
        if not data: raise ValueError('Áudio vazio')
        audio.write_bytes(data); timing.write_text(json.dumps(alignment,ensure_ascii=False),encoding='utf-8')
        return audio,alignment,False
    except HTTPError as exc: raise ValueError(f'ElevenLabs recusou a solicitação (HTTP {exc.code}); confira voz, permissões e créditos.') from None
    except (URLError,OSError,TimeoutError,KeyError,TypeError) as exc: raise ValueError('Falha de rede ou resposta ElevenLabs inválida; confira o histórico da conta antes de tentar novamente.') from None
