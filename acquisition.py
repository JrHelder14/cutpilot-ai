"""Aquisição limitada de arquivos HTTP(S) diretos expressamente autorizados."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request, ProxyHandler
from urllib.error import HTTPError, URLError

import capture
import source_policy

EXTENSIONS = {'.mp4', '.webm', '.mkv', '.mov'}


def check_url(url):
    source_policy.validate(url, True)
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('URL direta HTTP(S) inválida ou com credenciais')
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError('Porta inválida')
    except ValueError as exc:
        raise ValueError('URL direta inválida') from exc
    if capture.platform_name(url):
        raise ValueError('Página de plataforma não suportada; confirme permissão da plataforma e use uma URL direta autorizada')
    if Path(parsed.path).suffix.lower() not in EXTENSIONS:
        raise ValueError('Somente arquivos de mídia diretos; lives HLS devem usar monitor.py')
    return parsed


def digest_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''): digest.update(chunk)
    return digest.hexdigest()


def acquire(url, root, max_mb=512, quality=720, credit=None):
    """Download único em área própria. Nenhum dado é apagado fora da pasta temporária criada."""
    check_url(url)
    if not 1 <= max_mb <= 4096 or quality not in (720, 1080):
        raise ValueError('Limite de armazenamento ou qualidade inválidos')
    root = Path(root); root.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode('utf-8')).hexdigest()
    target = root / key
    manifest = target / 'metadata.json'
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding='utf-8'))
        name = data.get('filename', '')
        if name in ('source.mp4', 'source.webm', 'source.mkv', 'source.mov'):
            media = target / name
            if media.is_file() and media.stat().st_size <= max_mb * 1024 * 1024 and digest_file(media) == data.get('sha256'):
                data['reused'] = True
                if credit: data['credit'] = credit
                return media, data
        raise ValueError('Cache inconsistente; inspecione a pasta de aquisição')
    maximum = max_mb * 1024 * 1024 - sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
    if maximum <= 0:
        raise ValueError('Limite do armazenamento de aquisição atingido; libere espaço após inspeção')
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    with tempfile.TemporaryDirectory(prefix='partial_', dir=root) as temporary:
        temp = Path(temporary)
        media = temp / ('source' + Path(urlsplit(url).path).suffix.lower())
        try:
            with build_opener(ProxyHandler({}), NoRedirect()).open(Request(url), timeout=15) as response:
                length = response.headers.get('Content-Length')
                if length and int(length) > maximum: raise ValueError('Arquivo excede o limite de armazenamento')
                content_type = response.headers.get('Content-Type', '').lower()
                if 'text/html' in content_type: raise ValueError('A fonte retornou uma página, não uma mídia direta')
                size = 0
                with media.open('wb') as output:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk: break
                        size += len(chunk)
                        if size > maximum: raise ValueError('Arquivo excede o limite de armazenamento')
                        output.write(chunk)
                if length and size != int(length): raise ValueError('Mídia incompleta na fonte')
                if not size: raise ValueError('Mídia vazia na fonte')
        except HTTPError as exc:
            if 300 <= exc.code < 400: raise ValueError('Redirecionamento não permitido; informe a URL direta final autorizada') from None
            if exc.code in (401, 403):
                raise ValueError('Acesso restrito ou negado pela fonte') from None
            if exc.code in (404, 410):
                raise ValueError('Mídia indisponível na fonte') from None
            raise ValueError('Falha técnica na aquisição; verifique URL e conectividade') from None
        except (URLError, TimeoutError, OSError):
            raise ValueError('Falha técnica na aquisição; verifique URL e conectividade') from None
        sha = digest_file(media)
        data = {'url': url, 'title': None, 'creator': None,
                'credit': credit, 'duration': None, 'sha256': sha,
                'filename': 'source' + media.suffix.lower(), 'reused': False}
        target.mkdir(exist_ok=False)
        os.replace(media, target / data['filename'])
        manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return target / data['filename'], data
