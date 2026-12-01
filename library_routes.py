"""Rotas da Biblioteca; persistência e políticas editoriais ficam em review_queue."""
from contextlib import closing
import json
from pathlib import Path

from flask import abort, current_app, jsonify, request, send_file
import review_queue


def clips():
    with closing(review_queue.connect()) as db:
        rows = db.execute('SELECT id,file,status,metadata FROM clips ORDER BY id DESC').fetchall()
    return jsonify([{'id': i, 'file': Path(f).name, 'status': s, 'metadata': json.loads(m)} for i, f, s, m in rows])


def video(identifier):
    with closing(review_queue.connect()) as db:
        row = db.execute('SELECT file FROM clips WHERE id=?', (identifier,)).fetchone()
    if not row: abort(404)
    path = Path(row[0]).resolve()
    root = current_app.config['LIBRARY_ROOT']()
    if not path.is_relative_to((root / 'output').resolve()) or path.suffix.lower() != '.mp4' or not path.is_file(): abort(404)
    return send_file(path, conditional=True, as_attachment=request.args.get('download') == '1')


def update_clip(identifier):
    data = request.get_json(silent=True) or {}
    try:
        if 'status' in data:
            review_queue.set_status(identifier, data['status'])
        else:
            with closing(review_queue.connect()) as db:
                row = db.execute('SELECT metadata FROM clips WHERE id=?', (identifier,)).fetchone()
                if not row: raise ValueError('Vídeo não encontrado')
                metadata = json.loads(row[0])
                metadata['revisao_manual'] = {**metadata.get('revisao_manual',{}), **{key: str(data[key])[:4000] for key in ('titulo', 'descricao', 'hashtags', 'creditos', 'motivo','contribuicao') if key in data}}
                db.execute('UPDATE clips SET metadata=? WHERE id=?', (json.dumps(metadata, ensure_ascii=False), identifier))
                db.commit()
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(ok=True)


def register(app, root):
    """Mantém nomes de endpoints, inclusive para integrações Flask existentes."""
    app.config['LIBRARY_ROOT'] = root
    app.add_url_rule('/api/clips', endpoint='clips', view_func=clips, methods=['GET'])
    app.add_url_rule('/api/clips/<int:identifier>/video', endpoint='video', view_func=video, methods=['GET'])
    app.add_url_rule('/api/clips/<int:identifier>', endpoint='update_clip', view_func=update_clip, methods=['POST'])
