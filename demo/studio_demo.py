"""Demonstração local isolada: respostas fictícias e todas as mutações bloqueadas."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from flask import abort, jsonify, request
import app as studio

application = studio.app
SAFE_GETS = {'/api/status','/api/metrics','/api/history','/api/clips','/api/publications',
             '/api/autopilot/latest','/api/autopilot/demo', '/api/studio/integrations',
             '/api/director/gemini'}


@application.before_request
def isolate_demo():
    if request.path.startswith('/api/') and (request.method != 'GET' or request.path not in SAFE_GETS):
        abort(403)


application.view_functions['status'] = lambda: jsonify(running=False,exit=None,logs=[],error=None,elapsed_seconds=None)
application.view_functions['metrics'] = lambda: jsonify(cpu_percent=None,memory=None,disk_free_bytes=0,ollama='não consultado')
application.view_functions['history'] = lambda: jsonify([])
application.view_functions['clips'] = lambda: jsonify([{'id':7,'file':'demonstracao.mp4','status':'aguardando revisão',
    'metadata':{'revisao_manual':{'titulo':'Vídeo fictício para demonstração'}}}])
application.view_functions['publications'] = lambda: jsonify([])
application.view_functions['autopilot_latest'] = lambda: jsonify(id='demo')
application.view_functions['autopilot_status'] = lambda identifier: jsonify(id=identifier,stage='revisao',state='aguardando revisao',worker_active=False,
    data={'script':'Roteiro fictício de demonstração.','candidate':{'start':10,'end':20},'script_evidence':'Evidência fictícia.'})
application.view_functions['studio.studio_integrations'] = lambda: jsonify(whisper=False,ffmpeg=False,youtube_api=False,youtube_oauth_local=False,gemini=False,elevenlabs=False)
application.view_functions['gemini_status'] = lambda: jsonify(running=False,result=None,error=None,configured_model='demonstração')


if __name__ == '__main__':
    print('CutPilot AI: demonstração fictícia em http://127.0.0.1:5051/ — ações e serviços bloqueados.', flush=True)
    application.run(host='127.0.0.1',port=5051,debug=False,threaded=True)
