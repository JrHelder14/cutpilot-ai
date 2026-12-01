"""Captura segmentada autorizada; não resolve páginas de plataformas."""
from pathlib import Path
from urllib.parse import urlsplit

PLATFORMS = ('twitch.tv', 'youtube.com', 'youtu.be', 'kick.com')

def platform_name(source):
    host = (urlsplit(source).hostname or '').lower().rstrip('.')
    for domain in PLATFORMS:
        if host == domain or host.endswith('.' + domain):
            return {'twitch.tv': 'Twitch', 'youtube.com': 'YouTube',
                    'youtu.be': 'YouTube', 'kick.com': 'Kick'}[domain]
    return None

def source_type(source):
    url = urlsplit(source)
    if url.scheme.lower() in ('http', 'https'):
        host = (url.hostname or '').lower().rstrip('.')
        if not host or url.username or url.password:
            raise ValueError('URL inválida ou com credenciais embutidas')
        if platform_name(source):
            return 'platform'
        return 'direct'
    if '://' in source:
        raise ValueError('Apenas HTTP(S) ou arquivo local')
    if not Path(source).is_file():
        raise ValueError('Arquivo local inexistente')
    return 'file'

def command(source, kind, folder, seconds, realtime=True):
    args = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin']
    if kind == 'file' and realtime:
        args += ['-re']
    if kind == 'direct':
        args += ['-rw_timeout', '15000000']
    return args + ['-i', source, '-map', '0:v:0', '-map', '0:a?', '-c', 'copy',
                   '-f', 'segment', '-segment_time', str(seconds), '-reset_timestamps', '1',
                   '-segment_list', str(folder / 'closed.csv'), '-segment_list_type', 'csv',
                   str(folder / 'segment_%06d.mkv')]
