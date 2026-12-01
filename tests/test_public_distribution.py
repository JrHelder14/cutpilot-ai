import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.export_public import export


class PublicDistributionTests(unittest.TestCase):
    def test_public_manifest_excludes_media(self):
        manifest = Path(__file__).resolve().parent.parent / 'public_manifest.txt'
        entries = [line.strip() for line in manifest.read_text(encoding='utf-8').splitlines()
                   if line.strip() and not line.lstrip().startswith('#')]
        media = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.mp4', '.mkv', '.mp3', '.wav'}
        self.assertFalse([entry for entry in entries if Path(entry).suffix.lower() in media])

    def test_explicit_manifest_and_existing_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); (root/'output').mkdir(); (root/'source.py').write_text('ok',encoding='utf-8')
            (root/'public_manifest.txt').write_text('source.py\n',encoding='utf-8')
            dest=root/'output'/'snapshot'
            self.assertEqual(export(dest,root),1)
            self.assertEqual((dest/'source.py').read_text(encoding='utf-8'),'ok')
            self.assertTrue((dest/'output').is_dir())
            with self.assertRaisesRegex(ValueError,'já existe'): export(dest,root)
            with self.assertRaises(ValueError): export(root/'outside',root)

    def test_private_or_traversal_paths_are_rejected_before_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); (root/'output').mkdir()
            for entry in ('../secret.txt','oauth/token.json','output/secret.json','video.mp4','model.onnx',
                          '.env','credentials.json','CONTEXT.md','docs/HISTORICO_EXPERIMENTAL.md'):
                (root/'public_manifest.txt').write_text(entry+'\n',encoding='utf-8')
                with self.assertRaises(ValueError): export(root/'output'/'snapshot',root)
                self.assertFalse((root/'output'/'snapshot').exists())

    def test_demo_blocks_mutations_and_uses_fixtures(self):
        code=("import runpy; d=runpy.run_path('demo/studio_demo.py'); c=d['application'].test_client(); "
              "assert c.get('/').status_code==200; "
              "assert c.get('/api/clips').json[0]['file']=='demonstracao.mp4'; "
              "assert c.get('/api/youtube/connection').status_code==403; "
              "assert c.post('/api/publications',headers={'X-Local-Token':d['studio'].TOKEN},json={}).status_code==403")
        subprocess.run([sys.executable,'-c',code],check=True,timeout=30)


if __name__ == '__main__': unittest.main()
