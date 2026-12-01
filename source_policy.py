"""Classificação local de fontes e bloqueio preventivo da aquisição YouTube."""
from pathlib import Path
import os
import logging
from urllib.parse import urlsplit

import capture
import youtube_provider

EXTENSIONS = {'.mp4', '.webm', '.mkv', '.mov'}
YOUTUBE_BLOCKED = ('Aquisição do YouTube desabilitada: a aprovação aplicável da plataforma '
                   'precisa ser verificada antes de habilitar este fluxo. '
                   'Use um arquivo local obtido legitimamente.')


def youtube_host(host):
    return any(host == domain or host.endswith('.' + domain) for domain in
               ('youtube.com', 'youtu.be', 'youtube-nocookie.com', 'googlevideo.com'))


def validate(source, authorized, *, allow_stream=False):
    if authorized is not True:
        logging.getLogger(__name__).warning('Fonte recusada: autorização não declarada.')
        raise ValueError('Confirme a autorização de uso e obtenção da fonte.')
    if isinstance(source, os.PathLike): source = os.fspath(source)
    if not isinstance(source, str) or not source.strip():
        raise ValueError('Informe uma fonte válida.')
    source = source.strip()
    try:
        parsed = urlsplit(source)
        host = (parsed.hostname or '').lower().rstrip('.')
        if parsed.scheme.lower() in ('http', 'https'):
            if not host or parsed.username or parsed.password or (parsed.port is not None and not 1 <= parsed.port <= 65535):
                raise ValueError('URL inválida ou com credenciais.')
            if youtube_host(host):
                logging.getLogger(__name__).warning('Fonte recusada: aquisição YouTube desabilitada.')
                raise ValueError(YOUTUBE_BLOCKED)
            if capture.platform_name(source):
                raise ValueError('Página de plataforma não suportada; utilize mídia direta autorizada.')
            if Path(parsed.path).suffix.lower() not in EXTENSIONS and not (allow_stream and parsed.path.lower().endswith('.m3u8')):
                raise ValueError('Informe uma URL direta de mídia com formato suportado.')
            return {'kind': 'direct', 'source': source, 'authorization': 'declarada pelo operador'}
        if '://' in source or source.lower().startswith(('http:', 'https:')):
            raise ValueError('URL inválida; use HTTP(S) ou arquivo local.')
    except ValueError:
        raise
    path = Path(source).resolve()
    if path.suffix.lower() not in EXTENSIONS or not path.is_file() or path.stat().st_size == 0:
        raise ValueError('Arquivo local inexistente, vazio ou em formato não suportado.')
    return {'kind': 'local', 'source': str(path), 'authorization': 'declarada pelo operador'}


def require_youtube_acquisition(parsed):
    youtube_provider.parse_single_video(parsed['url'])
    raise ValueError(YOUTUBE_BLOCKED)
