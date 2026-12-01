"""OAuth desktop Google; tokens cifrados com DPAPI do usuário Windows."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import threading
import logging

ROOT=Path(__file__).resolve().parent
CLIENT=ROOT/'oauth'/'client_secret.json'
TOKEN=ROOT/'oauth'/'youtube_token.bin'
SCOPES=['https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.readonly']
state={'running':False,'error':None}

class Blob(ctypes.Structure):
    _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_byte))]

def crypt(data,protect=True):
    if os.name!='nt': raise ValueError('Proteção de credenciais disponível somente no Windows.')
    buf=ctypes.create_string_buffer(data); source=Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_byte))); dest=Blob()
    lib=ctypes.windll.crypt32
    fn=lib.CryptProtectData if protect else lib.CryptUnprotectData
    if not fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(dest)): raise ValueError('Falha na proteção de credenciais Windows.')
    try: return ctypes.string_at(dest.pbData,dest.cbData)
    finally: ctypes.windll.kernel32.LocalFree(dest.pbData)

def save(credentials):
    TOKEN.parent.mkdir(parents=True,exist_ok=True)
    data=crypt(credentials.to_json().encode('utf-8'))
    temporary=TOKEN.with_suffix('.tmp'); temporary.write_bytes(data); os.replace(temporary,TOKEN)

def credentials():
    if not TOKEN.is_file(): raise ValueError('Conecte a conta YouTube.')
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    try:
        data=json.loads(crypt(TOKEN.read_bytes(),False)); creds=Credentials.from_authorized_user_info(data,SCOPES)
        if creds.expired and creds.refresh_token: creds.refresh(Request()); save(creds)
        if not creds.valid: raise ValueError('Autorização expirada; conecte novamente.')
        return creds
    except Exception: raise ValueError('Credenciais indisponíveis, expiradas ou revogadas; conecte novamente.') from None

def service():
    from googleapiclient.discovery import build
    return build('youtube','v3',credentials=credentials(),cache_discovery=False)

def channel():
    try:
        result=service().channels().list(part='snippet',mine=True,maxResults=10).execute()
        items=result.get('items',[])
        if len(items)!=1: raise ValueError('Não foi possível identificar um único canal; confira a conta selecionada.')
        return {'id':items[0]['id'],'title':items[0]['snippet']['title']}
    except ValueError: raise
    except Exception: raise ValueError('Não foi possível consultar o canal conectado.') from None

def begin():
    if state['running']: raise ValueError('Conexão já em andamento.')
    if not CLIENT.is_file(): raise ValueError('Arquivo oauth/client_secret.json não encontrado.')
    state.update(running=True,error=None)
    def worker():
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
            # A URL de callback contém código OAuth; não registrar requisições do listener.
            logging.getLogger('google_auth_oauthlib.flow').setLevel(logging.WARNING)
            flow=InstalledAppFlow.from_client_secrets_file(str(CLIENT),SCOPES,autogenerate_code_verifier=True)
            creds=flow.run_local_server(host='127.0.0.1',port=0,open_browser=True,timeout_seconds=180,access_type='offline',prompt='consent',authorization_prompt_message=None)
            save(creds)
        except Exception: state['error']='Não foi possível conectar; confira OAuth e tente novamente.'
        finally: state['running']=False
    threading.Thread(target=worker,daemon=True).start()

def disconnect():
    # Remove apenas o token local. A revogação remota deve ser feita na conta Google.
    if TOKEN.exists(): TOKEN.unlink()
