import io
import logging
import os
import sqlite3
import tempfile
import unittest
from collections import deque
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import app
import monitor
from log_sanitizer import SecretFilter, redact


class SecretRedactionTests(unittest.TestCase):
    def test_environment_secrets_urls_headers_and_oauth_patterns(self):
        secrets={'YOUTUBE_API_KEY':'YT-fake-123', 'GEMINI_API_KEY':'GE-fake/secret',
                 'ELEVENLABS_API_KEY':'EL-fake-secret', 'YOUTUBE_ACCESS_TOKEN':'oauth-fake-token',
                 'GOOGLE_CLIENT_SECRET':'client-fake-secret'}
        text=(' '.join(secrets.values())+' '+quote(secrets['GEMINI_API_KEY'],safe='')+' '+quote(secrets['GEMINI_API_KEY'],safe='').replace('%2F','%2f')+
              ' https://user:pw@media.example/path?signature=unknown&foo=bar'
              ' Authorization: Bearer arbitrary-token xi-api-key: unlabelled-secret'
              ' access_token=hidden-token ya29.synthetic-token 1//synthetic-refresh')
        with patch.dict(os.environ,secrets,clear=True): safe=redact(text)
        for secret in [*secrets.values(),quote(secrets['GEMINI_API_KEY'],safe=''),
                       'user:pw','signature=unknown','arbitrary-token','unlabelled-secret',
                       'hidden-token','ya29.synthetic-token','1//synthetic-refresh',quote(secrets['GEMINI_API_KEY'],safe='').replace('%2F','%2f')]:
            self.assertNotIn(secret,safe)
        self.assertIn('[chave ocultada]',safe)

    def test_sensitive_request_body_is_omitted(self):
        with patch.dict(os.environ,{},clear=True):
            result=redact('request body: {"access_token":"not-in-environment","text":"private"}')
        self.assertNotIn('not-in-environment',result)
        self.assertNotIn('private',result)
        self.assertIn('[corpo sensível omitido]',result)

    def test_request_paths_and_cookie_headers_are_redacted(self):
        with patch.dict(os.environ,{},clear=True):
            request=redact('GET /media?signature=unknown-value&x=1 HTTP/1.1')
            cookie=redact('Cookie: session=unknown-one; other=unknown-two')
        self.assertNotIn('unknown-value',request)
        self.assertNotIn('unknown-one',cookie);self.assertNotIn('unknown-two',cookie)

    def test_oauth_json_lines_are_redacted_without_known_environment_values(self):
        with patch.dict(os.environ,{},clear=True):
            for line in ('  "token": "unknown-access",', '  "refresh_token": "unknown-refresh",',
                         '  "client_secret": "unknown-client",'):
                self.assertNotIn('unknown-',redact(line))

    def test_mixed_case_percent_escapes_are_redacted_in_exception_text(self):
        secret='fictional/key+value'
        encoded=quote(secret,safe='').replace('%2F','%2f')
        with patch.dict(os.environ,{'GEMINI_API_KEY':secret},clear=True):
            result=redact('erro de serialização: '+encoded)
        self.assertNotIn(encoded,result)
        self.assertIn('[chave ocultada]',result)

    def test_logging_filter_redacts_exception_and_arguments(self):
        stream=io.StringIO(); handler=logging.StreamHandler(stream);handler.addFilter(SecretFilter())
        logger=logging.getLogger('test-cutpilot-redaction');logger.handlers=[handler];logger.propagate=False;logger.setLevel(logging.INFO)
        with patch.dict(os.environ,{'GEMINI_API_KEY':'fake-exception-secret'},clear=True):
            try: raise ValueError('fake-exception-secret')
            except ValueError: logger.exception('Falha em %s','fake-exception-secret')
        self.assertNotIn('fake-exception-secret',stream.getvalue())
        self.assertIn('[chave ocultada]',stream.getvalue())
        logger.handlers=[]

    def test_monitor_and_werkzeug_loggers_use_filter(self):
        with patch.dict(os.environ,{'ELEVENLABS_API_KEY':'fake-monitor-secret'},clear=True):
            with self.assertLogs(monitor.LOG,level='ERROR') as monitor_log:
                try: raise ValueError('fake-monitor-secret')
                except ValueError: monitor.LOG.exception('Falha')
            with self.assertLogs('werkzeug',level='INFO') as server_log:
                logging.getLogger('werkzeug').info('GET /path?key=fake-monitor-secret HTTP/1.1')
        self.assertNotIn('fake-monitor-secret',str(monitor_log.output))
        self.assertNotIn('fake-monitor-secret',str(server_log.output))

    def test_collect_status_and_history_redact_fictitious_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            dbfile=Path(temp)/'history.sqlite3'
            def db():
                conn=sqlite3.connect(dbfile)
                conn.execute('CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,kind TEXT,started REAL,ended REAL,exit_code INTEGER,log TEXT)')
                conn.execute("INSERT OR IGNORE INTO jobs(id,kind) VALUES (1,'teste')")
                conn.commit();return conn
            fake=type('Process',(),{'stdout':['GEM-FAKE-EXAMPLE EL-FAKE-EXAMPLE\n'],'wait':lambda self:1,'poll':lambda self:1})()
            state={'process':fake,'logs':deque(['anterior GEM-FAKE-EXAMPLE'],maxlen=500),'exit':None,'started':None}
            env={'GEMINI_API_KEY':'GEM-FAKE-EXAMPLE','ELEVENLABS_API_KEY':'EL-FAKE-EXAMPLE'}
            with patch.object(app,'task',state),patch.object(app,'history_db',side_effect=db),patch.dict(os.environ,env,clear=True):
                app.collect(fake,1)
                client=app.app.test_client();status=client.get('/api/status').get_data(as_text=True);history=client.get('/api/history').get_data(as_text=True)
                with closing(db()) as conn: persisted=conn.execute('SELECT log FROM jobs WHERE id=1').fetchone()[0]
            for text in (status,history,persisted):
                self.assertNotIn('GEM-FAKE-EXAMPLE',text);self.assertNotIn('EL-FAKE-EXAMPLE',text)

    def test_existing_history_is_redacted_on_read_without_modifying_database(self):
        with tempfile.TemporaryDirectory() as temp:
            dbfile=Path(temp)/'history.sqlite3'
            def db():
                return sqlite3.connect(dbfile)
            with closing(db()) as conn:
                conn.execute('CREATE TABLE jobs(id INTEGER PRIMARY KEY,kind TEXT,started REAL,ended REAL,exit_code INTEGER,log TEXT)')
                conn.execute('INSERT INTO jobs VALUES (1,?,?,?,?,?)',('teste',0,1,1,'erro OLD-FAKE-SECRET'))
                conn.commit()
            with patch.object(app,'history_db',side_effect=db),patch.dict(os.environ,{'GEMINI_API_KEY':'OLD-FAKE-SECRET'},clear=True):
                response=app.app.test_client().get('/api/history').get_data(as_text=True)
            self.assertNotIn('OLD-FAKE-SECRET',response)
            with closing(db()) as conn:self.assertEqual(conn.execute('SELECT log FROM jobs').fetchone()[0],'erro OLD-FAKE-SECRET')


if __name__ == '__main__': unittest.main()
