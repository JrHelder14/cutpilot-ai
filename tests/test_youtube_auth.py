import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
import youtube_auth

class AuthTests(unittest.TestCase):
    def test_missing_client_and_missing_token(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(youtube_auth,'CLIENT',Path(tmp)/'missing.json'),patch.object(youtube_auth,'TOKEN',Path(tmp)/'missing.bin'):
            with self.assertRaises(ValueError): youtube_auth.begin()
            with self.assertRaises(ValueError): youtube_auth.credentials()
    def test_refresh_and_safe_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            token=Path(tmp)/'token.bin';token.write_bytes(b'cipher')
            fake=MagicMock();fake.expired=True;fake.refresh_token='secret';fake.valid=True
            with patch.object(youtube_auth,'TOKEN',token),patch.object(youtube_auth,'crypt',return_value=json.dumps({'token':'ignored'}).encode()),patch('google.oauth2.credentials.Credentials.from_authorized_user_info',return_value=fake),patch.object(youtube_auth,'save') as save:
                self.assertIs(youtube_auth.credentials(),fake);fake.refresh.assert_called_once();save.assert_called_once()
    def test_channel_requires_one_result(self):
        service=MagicMock();service.channels.return_value.list.return_value.execute.return_value={'items':[]}
        with patch.object(youtube_auth,'service',return_value=service),self.assertRaises(ValueError): youtube_auth.channel()

if __name__=='__main__':unittest.main()
