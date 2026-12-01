"""Identificação de links e metadados públicos pela YouTube Data API oficial."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

VIDEO_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
HANDLE = re.compile(r'^@[A-Za-z0-9_.-]{3,30}$')


def parse_url(value):
    try:
        u = urlsplit(value)
        host = (u.hostname or '').lower().rstrip('.')
        if u.scheme != 'https' or u.username or u.password or u.port not in (None, 443):
            raise ValueError('URL deve usar HTTPS sem credenciais')
    except ValueError as exc:
        raise ValueError('URL inválida do YouTube') from exc
    path = u.path.strip('/').split('/')
    if host in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
        if len(path) == 1 and HANDLE.fullmatch(path[0]):
            return {'kind': 'channel', 'id': path[0], 'url': value}
        if path == ['watch']:
            ids = parse_qs(u.query).get('v', [])
            vid = ids[0] if len(ids) == 1 else ''
        elif len(path) == 2 and path[0] in ('live', 'shorts'):
            vid = path[1]
        else:
            vid = ''
    elif host == 'youtu.be' and len(path) == 1:
        vid = path[0]
    else:
        vid = ''
    if not VIDEO_ID.fullmatch(vid):
        raise ValueError('Link do YouTube inválido ou não suportado')
    return {'kind': 'video', 'id': vid, 'url': value}


def parse_single_video(value):
    parsed = parse_url(value)
    query = parse_qs(urlsplit(value).query, keep_blank_values=True)
    if parsed['kind'] != 'video' or any(k.lower() in ('list','index','playlist') for k in query):
        raise ValueError('Informe um vídeo individual; canais e playlists não são aceitos')
    return {'kind':'video','id':parsed['id'], 'url':'https://www.youtube.com/watch?v='+parsed['id']}


def duration_seconds(value):
    match = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?', value or '')
    if not match or not any(match.groups()): return None
    days,hours,minutes,seconds = match.groups()
    return int(days or 0)*86400+int(hours or 0)*3600+int(minutes or 0)*60+float(seconds or 0)


def validate_recording(metadata):
    state = metadata.get('state')
    if state in ('live','upcoming'):
        raise ValueError('Transmissões ao vivo ou agendadas ainda não são suportadas')
    if state not in ('published','ended'):
        raise ValueError('Não foi possível confirmar que a transmissão está encerrada')
    duration = duration_seconds(metadata.get('duration_iso8601'))
    if not duration or not metadata.get('title'):
        raise ValueError('Gravação indisponível ou duração não informada pelo YouTube')
    return duration


def get_metadata(parsed, api_key, opener=urlopen):
    if not api_key:
        raise ValueError('Defina YOUTUBE_API_KEY para consultar metadados oficiais')
    is_channel = parsed['kind'] == 'channel'
    resource = 'channels' if is_channel else 'videos'
    params = {'part': 'snippet' if is_channel else 'snippet,contentDetails,liveStreamingDetails',
              'forHandle' if is_channel else 'id': parsed['id']}
    request = Request('https://www.googleapis.com/youtube/v3/' + resource + '?' + urlencode(params),
                      headers={'X-Goog-Api-Key': api_key, 'Accept': 'application/json'})
    try:
        with opener(request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as exc:
        raise ValueError(f'API YouTube indisponível ou acesso negado (HTTP {exc.code})') from None
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise ValueError('Não foi possível consultar a API YouTube') from exc
    items = data.get('items', [])
    if not items:
        raise ValueError('Vídeo ou canal indisponível, privado ou inexistente')
    item = items[0]; snippet = item.get('snippet', {})
    live = item.get('liveStreamingDetails')
    state = 'channel' if is_channel else ('live' if snippet.get('liveBroadcastContent') == 'live' else
             'upcoming' if snippet.get('liveBroadcastContent') == 'upcoming' else
             'ended' if live and live.get('actualEndTime') else
             'unknown' if live and live.get('actualStartTime') else 'published')
    return {'url': parsed['url'], 'kind': parsed['kind'], 'id': item.get('id'),
            'title': snippet.get('title'), 'channel': snippet.get('channelTitle') if not is_channel else snippet.get('title'),
            'channel_id': snippet.get('channelId') if not is_channel else item.get('id'),
            'duration_iso8601': item.get('contentDetails', {}).get('duration'), 'state': state}
