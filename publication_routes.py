"""Rotas HTTP do publicador YouTube; regras e persistência permanecem nos serviços."""
from flask import jsonify, request

import youtube_auth
import youtube_publications


def publications():
    if request.method=='GET': return jsonify(youtube_publications.list_items())
    data=request.get_json(silent=True) or {}
    try:
        identifier=int(data['clip_id']); youtube_publications.save(identifier,data['publication'])
    except (ValueError,TypeError,KeyError) as exc: return jsonify(error=str(exc)),400
    return jsonify(ok=True)


def publication_fortaleza():
    try: return jsonify(utc=youtube_publications.fortaleza_utc((request.get_json(silent=True) or {}).get('local')))
    except (ValueError,KeyError): return jsonify(error='Horário local inválido ou ambíguo.'),400


def approve_publication(identifier):
    try: youtube_publications.approve(identifier)
    except (ValueError,OSError) as exc: return jsonify(error=str(exc)),400
    return jsonify(ok=True)


def youtube_connect():
    try: youtube_auth.begin(); return jsonify(ok=True)
    except ValueError as exc: return jsonify(error=str(exc)),400


def youtube_disconnect():
    if youtube_auth.state['running']: return jsonify(error='Aguarde a conexão em andamento.'),409
    try: youtube_auth.disconnect(); return jsonify(ok=True)
    except OSError: return jsonify(error='Não foi possível remover o token local.'),400


def youtube_connection():
    if youtube_auth.state['running']: return jsonify(running=True,connected=False)
    if not youtube_auth.TOKEN.is_file(): return jsonify(running=False,connected=False,error=youtube_auth.state['error'])
    try: return jsonify(running=False,connected=True,channel=youtube_auth.channel())
    except Exception: return jsonify(running=False,connected=False,error='Conta indisponível, expirada ou revogada; conecte novamente.')


def upload_publication(identifier):
    try: youtube_publications.start_upload(identifier,request.get_json(silent=True) or {}); return jsonify(ok=True)
    except (ValueError,OSError) as exc: return jsonify(error=str(exc)),400
    except Exception: return jsonify(error='Não foi possível confirmar o canal ou iniciar o envio.'),400


def refresh_publication(identifier):
    try: return jsonify(youtube_publications.refresh_remote(identifier))
    except ValueError as exc: return jsonify(error=str(exc)),400


def reconcile_publication(identifier):
    try: youtube_publications.reconcile(identifier,(request.get_json(silent=True) or {}).get('video_id')); return jsonify(ok=True)
    except ValueError as exc: return jsonify(error=str(exc)),400


def register(app):
    """Preserva nomes internos, URLs e métodos dos endpoints existentes."""
    app.add_url_rule('/api/publications',endpoint='publications',view_func=publications,methods=['GET','POST'])
    app.add_url_rule('/api/publications/fortaleza',endpoint='publication_fortaleza',view_func=publication_fortaleza,methods=['POST'])
    app.add_url_rule('/api/publications/<int:identifier>/approve',endpoint='approve_publication',view_func=approve_publication,methods=['POST'])
    app.add_url_rule('/api/youtube/connect',endpoint='youtube_connect',view_func=youtube_connect,methods=['POST'])
    app.add_url_rule('/api/youtube/disconnect',endpoint='youtube_disconnect',view_func=youtube_disconnect,methods=['POST'])
    app.add_url_rule('/api/youtube/connection',endpoint='youtube_connection',view_func=youtube_connection,methods=['GET'])
    app.add_url_rule('/api/publications/<int:identifier>/upload',endpoint='upload_publication',view_func=upload_publication,methods=['POST'])
    app.add_url_rule('/api/publications/<int:identifier>/refresh',endpoint='refresh_publication',view_func=refresh_publication,methods=['POST'])
    app.add_url_rule('/api/publications/<int:identifier>/reconcile',endpoint='reconcile_publication',view_func=reconcile_publication,methods=['POST'])
