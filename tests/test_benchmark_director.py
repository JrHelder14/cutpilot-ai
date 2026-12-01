import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import benchmark_director as bench


class BenchmarkDirectorTests(unittest.TestCase):
    def test_same_cases_for_both_models_and_unloads(self):
        rows = [{'start': a, 'end': b, 'text': f'fala {a}'} for a, b in bench.WINDOWS]
        with tempfile.TemporaryDirectory() as tmp:
            source, output = Path(tmp)/'transcript.json', Path(tmp)/'results.json'
            source.write_text(json.dumps(rows), encoding='utf-8')
            def fake(model, text):
                bench.query.peak = 123
                return {'seconds': 1, 'json_valid': True, 'response': {'evidencia_literal': text}}
            with patch.object(bench, 'query', side_effect=fake), patch.object(bench, 'unload') as unload:
                bench.run(source, output)
            data = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(len(data['cases']), 10)
            self.assertEqual([x['response'] for x in data['models'][bench.MODELS[0]]],
                             [x['response'] for x in data['models'][bench.MODELS[1]]])
            self.assertEqual(unload.call_count, 2)

    def test_rejects_transcript_missing_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'transcript.json'; source.write_text('[]')
            with self.assertRaises(ValueError): bench.run(source, Path(tmp)/'out.json')
