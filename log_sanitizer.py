"""Redação complementar para logs; não substitui evitar registrar dados sensíveis."""
import logging
import os
import re
import json
from urllib.parse import quote, quote_plus

REDACTED = '[chave ocultada]'
_ENV_NAME = re.compile(r'(?:^|_)(?:API_?KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)(?:_|$)', re.I)
_URL = re.compile(r'https?://[^\s<>"\']+', re.I)
_REQUEST_QUERY = re.compile(r'(?i)(\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+[^\s?"\']+)\?[^\s"\']+')
_BEARER = re.compile(r'(?i)\b(Bearer|Basic)\s+[^\s,;"\'<>]+')
_GOOGLE_TOKEN = re.compile(r'\b(?:ya29\.[A-Za-z0-9._~-]+|1//[A-Za-z0-9._~-]+)')
_FIELD = r'(?:authorization|proxy-authorization|x-local-token|x-api-key|xi-api-key|x-goog-api-key|api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|id[_-]?token|token|secret|password|cookie|set-cookie|key)'
_ASSIGNMENT = re.compile(r'(?i)(\b' + _FIELD + r'["\']?\s*[:=]\s*)(["\']?)([^\s,;"\'&}\]]+)')
_SENSITIVE_BODY = re.compile(r'(?i)["\']' + _FIELD + r'["\']\s*:')
_HEADER = re.compile(r'(?i)\b(authorization|proxy-authorization|cookie|set-cookie)\s*:\s*[^\r\n]*')


def redact(value):
    """Não consulta arquivos OAuth; remove valores conhecidos e estruturas sensíveis."""
    text = str(value)
    values = set()
    encoded_values = set()
    for name, secret in os.environ.items():
        if _ENV_NAME.search(name) and secret and secret.strip():
            encoded = (quote(secret, safe=''), quote_plus(secret, safe=''))
            encoded_values.update(item for item in encoded if '%' in item)
            values.update((secret, *encoded, json.dumps(secret, ensure_ascii=True)[1:-1]))
            values.update(re.sub(r'%[0-9A-F]{2}', lambda match: match.group().lower(), item) for item in encoded)
    for secret in sorted(values, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    # Escapes percentuais aceitam maiúsculas/minúsculas independentemente.
    for encoded in sorted(encoded_values, key=len, reverse=True):
        parts = re.split(r'(%[0-9A-Fa-f]{2})', encoded)
        pattern = ''.join('(?i:' + re.escape(part) + ')' if re.fullmatch(r'%[0-9A-Fa-f]{2}', part) else re.escape(part) for part in parts)
        text = re.sub(pattern, lambda _: REDACTED, text)
    # Corpos JSON com campos sensíveis não devem ser armazenados integralmente.
    if '{' in text and _SENSITIVE_BODY.search(text):
        text = text[:text.index('{')] + '[corpo sensível omitido]'

    def clean_url(match):
        url = match.group()
        base = re.split(r'[?#]', url, maxsplit=1)[0]
        base = re.sub(r'(?i)^(https?://)[^/@\s]+@', r'\1[credenciais ocultadas]@', base)
        return base + ('?[parâmetros ocultados]' if '?' in url or '#' in url else '')

    text = _URL.sub(clean_url, text)
    text = _REQUEST_QUERY.sub(r'\1?[parâmetros ocultados]', text)
    text = _HEADER.sub(lambda match: match.group(1) + ': ' + REDACTED, text)
    text = _BEARER.sub(lambda match: match.group(1) + ' ' + REDACTED, text)
    text = _GOOGLE_TOKEN.sub(REDACTED, text)
    return _ASSIGNMENT.sub(lambda match: match.group(1) + match.group(2) + REDACTED, text)


class SecretFilter(logging.Filter):
    def filter(self, record):
        try:
            message = record.getMessage()
            if record.exc_info:
                message += '\n' + logging.Formatter().formatException(record.exc_info)
            if record.stack_info:
                message += '\n' + record.stack_info
            record.msg = redact(message)
            record.args = ()
            record.exc_info = record.exc_text = record.stack_info = None
        except Exception:
            record.msg, record.args = '[log omitido por falha de proteção]', ()
            record.exc_info = record.exc_text = record.stack_info = None
        return True
