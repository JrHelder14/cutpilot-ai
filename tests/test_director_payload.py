import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class BrowserPayloadTests(unittest.TestCase):
    def test_javascript_payload_reaches_flask(self):
        js=(Path(__file__).resolve().parent.parent/'static'/'director.js').read_text(encoding='utf-8')
        helpers='\n'.join(line for line in js.splitlines() if line.startswith(('const directorFrontendVersion=','function draftDiagnostic(','function draftPayload(','function selectImportedAnalysis(')))
        script=helpers+"\nconst c=JSON.parse(process.argv[1]);console.log(JSON.stringify(draftPayload(selectImportedAnalysis(c),'video.mp4','1','21','Uma frase suficientemente longa.',true,'importação manual')))"
        cache={'result':{'titulo':'Teste','evidencia':'Fala','rejeitar':False}}
        payload=json.loads(subprocess.run(['node','-e',script,json.dumps(cache)],capture_output=True,text=True,check=True).stdout)
        self.assertIs(payload['analysis']['rejeitar'],False)
        client=app.app.test_client(); headers={'X-Local-Token':app.TOKEN}
        with patch('director.creator.validate'):
            response=client.post('/api/director/draft',headers=headers,json=payload)
            self.assertEqual(response.status_code,200); self.assertIn('plan',response.json)
            payload['analysis']['rejeitar']=True
            self.assertEqual(client.post('/api/director/draft',headers=headers,json=payload).status_code,400)
