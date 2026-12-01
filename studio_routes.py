"""Rotas locais de configuração do Studio, sem consulta a serviços externos."""
import importlib.util
import os
import shutil

from flask import Blueprint, jsonify
import youtube_auth

studio = Blueprint('studio', __name__)


@studio.get('/api/studio/integrations')
def studio_integrations():
    """Retorna apenas indicadores locais; não expõe valores de credenciais."""
    return jsonify(
        whisper=importlib.util.find_spec('faster_whisper') is not None,
        ffmpeg=bool(shutil.which('ffmpeg') and shutil.which('ffprobe')),
        youtube_api=bool(os.environ.get('YOUTUBE_API_KEY', '').strip()),
        youtube_oauth_local=youtube_auth.TOKEN.is_file(),
        gemini=bool(os.environ.get('GEMINI_API_KEY', '').strip() and os.environ.get('GEMINI_MODEL', '').strip()),
        elevenlabs=bool(os.environ.get('ELEVENLABS_API_KEY', '').strip() and os.environ.get('ELEVENLABS_VOICE_ID', '').strip()),
    )
