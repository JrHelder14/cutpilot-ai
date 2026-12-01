import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import autopilot_budget as budget


class BudgetTests(unittest.TestCase):
    def test_voice_cache_and_uncertain_error(self):
        import elevenlabs_voice
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'batch.sqlite3'; budget.create_batch('batch',1,100,True,path)
            with patch.object(elevenlabs_voice,'generate',return_value=('audio',{},True)) as generate:
                self.assertTrue(budget.generate_voice('batch','texto','voice',tmp,path)[2])
                self.assertFalse(generate.call_args.kwargs['allow_paid'])
            with patch.object(elevenlabs_voice,'generate',side_effect=[ValueError('Narração não está em cache; gere a prévia após confirmar consumo.'),ValueError('Narração não está em cache; gere a prévia após confirmar consumo.'),OSError('falha')]):
                with self.assertRaises(OSError): budget.generate_voice('batch','texto','voice',tmp,path)
            with self.assertRaises(ValueError): budget.reserve('batch',1,path)

    def test_concurrent_reservations_allow_only_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'batch.sqlite3'; budget.create_batch('batch',2,100,True,path)
            def attempt():
                try: budget.reserve('batch',40,path); return 'ok'
                except ValueError: return 'blocked'
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(list(pool.map(lambda _:attempt(),range(2))),['ok','blocked'])

    def test_limits_and_uncertain_survive_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'batch.sqlite3'
            budget.create_batch('batch',2,100,True,path)
            first=budget.reserve('batch',60,path)
            with self.assertRaises(ValueError): budget.reserve('batch',20,path)
            budget.finish(first,'concluida',path)
            with self.assertRaises(ValueError): budget.reserve('batch',41,path)
            second=budget.reserve('batch',40,path)
            budget.finish(second,'incerta',path)
            with self.assertRaises(ValueError): budget.reserve('batch',1,path)

    def test_approval_and_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'batch.sqlite3'
            with self.assertRaises(ValueError): budget.create_batch('a',1,100,False,path)
            with self.assertRaises(ValueError): budget.create_batch('a',4,100,True,path)
            with self.assertRaises(ValueError): budget.reserve('missing',1,path)
