import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
TOOL = HERE / 'consegne-progetto.py'
READER = Path(os.environ.get('RIPRESA_TOOL', HERE / 'verifica-ripresa.py')).resolve()


class OpeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'proof.txt').write_text('prova locale', encoding='utf-8')
        payload = self.root / 'input.json'
        payload.write_text(json.dumps({'titolo': 'Consegna offline', 'sintesi': 'Riesame aperto', 'file': ['proof.txt'], 'prossimi_passi': ['Confrontare le prove']}), encoding='utf-8')
        p = subprocess.run([sys.executable, str(TOOL), '--radice', str(self.root), 'deposita', '--file', str(payload)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.item = json.loads(p.stdout)

    def tearDown(self):
        self.tmp.cleanup()

    def invoke(self, *args, reader=READER):
        return subprocess.run([sys.executable, str(reader), '--radice', str(self.root), *args], capture_output=True, text=True, encoding='utf-8', errors='replace')

    def test_hook_shows_delivery_without_session_or_resume_file(self):
        p = self.invoke('--hook')
        self.assertEqual(p.returncode, 0)
        self.assertIn(self.item['percorso'], p.stdout)

    def test_clear_shows_delivery_before_reading_previous_resume(self):
        p = self.invoke('--dopo-azzeramento', '--sorgente', 'clear')
        self.assertEqual(p.returncode, 0)
        self.assertIn(self.item['percorso'], p.stdout)

    def test_missing_helper_with_existing_register_is_not_silent(self):
        standalone = self.root / 'reader.py'
        shutil.copyfile(READER, standalone)
        p = self.invoke('--hook', reader=standalone)
        self.assertEqual(p.returncode, 0)
        self.assertIn('helper mancante', p.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
