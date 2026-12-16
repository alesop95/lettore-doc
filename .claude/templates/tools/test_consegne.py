import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(os.environ.get('CONSEGNE_TOOL', Path(__file__).with_name('consegne-progetto.py'))).resolve()


class ConsegneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'src').mkdir()
        (self.root / 'src/code.txt').write_text('prima', encoding='utf-8')
        (self.root / '.claude/memory').mkdir(parents=True)
        (self.root / '.claude/memory/progress.md').write_text('Riconciliato codice e limiti.', encoding='utf-8')
        self.payload = self.root / 'input.json'
        self.payload.write_text(json.dumps({'titolo': 'Passaggio fra agenti', 'sintesi': 'Codice fatto, prova operativa aperta', 'file': ['src/code.txt'], 'prossimi_passi': ['Verificare il comportamento']}), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, root=None, ok=0):
        result = subprocess.run([sys.executable, str(TOOL), '--radice', str(root or self.root), *args], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, ok, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def deposit(self):
        return self.cli('deposita', '--file', str(self.payload))

    def test_delivery_survives_sender_exit_without_session_registry(self):
        created = self.deposit()
        read = self.cli('elenca', ok=1)
        self.assertEqual(read['pendenti'][0]['id'], created['id'])
        self.assertFalse((self.root / 'sessioni').exists())

    def test_project_transfer_is_enough_for_new_process(self):
        created = self.deposit()
        other = self.root / 'secondo-clone'
        other.mkdir()
        shutil.copytree(self.root / '.claude', other / '.claude')
        shutil.copytree(self.root / 'src', other / 'src')
        self.assertEqual(self.cli('elenca', root=other, ok=1)['pendenti'][0]['id'], created['id'])

    def test_receipt_requires_same_content_and_existing_reconciliation_note(self):
        item = self.deposit()
        self.cli('riconcilia', '--id', item['id'], '--sha256', item['sha256'], '--nota', '.claude/memory/progress.md')
        self.assertEqual(self.cli('elenca')['pendenti'], [])
        self.assertEqual(len(list((self.root / '.claude/memory/consegne/ricevute').glob('*.json'))), 1)

    def test_large_existing_worklog_can_reconcile_small_delivery(self):
        item = self.deposit()
        (self.root / '.claude/memory/progress.md').write_text('Voce del registro storico.\n' * 10000, encoding='utf-8')
        self.cli('riconcilia', '--id', item['id'], '--sha256', item['sha256'], '--nota', '.claude/memory/progress.md')
        self.assertEqual(self.cli('elenca')['pendenti'], [])

    def test_changed_delivery_invalidates_prior_acknowledgment(self):
        item = self.deposit()
        self.cli('riconcilia', '--id', item['id'], '--sha256', item['sha256'], '--nota', '.claude/memory/progress.md')
        p = self.root / item['percorso']
        data = json.loads(p.read_text(encoding='utf-8'))
        data['sintesi'] = 'Modifica successiva alla lettura'
        p.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(len(self.cli('elenca', ok=1)['pendenti']), 1)
        self.cli('riconcilia', '--id', item['id'], '--sha256', item['sha256'], '--nota', '.claude/memory/progress.md', ok=2)

    def test_missing_reconciliation_note_cannot_ack(self):
        item = self.deposit()
        self.cli('riconcilia', '--id', item['id'], '--sha256', item['sha256'], '--nota', 'missing.md', ok=2)
        self.assertEqual(len(self.cli('elenca', ok=1)['pendenti']), 1)

    def test_bad_json_is_visible_and_never_green(self):
        self.deposit()
        folder = self.root / '.claude/memory/consegne'
        (folder / ('f' * 32 + '.json')).write_text('{', encoding='utf-8')
        self.assertTrue(self.cli('elenca', ok=2)['errori'])

    def test_paths_outside_repository_are_rejected(self):
        data = json.loads(self.payload.read_text())
        data['file'] = ['../other.txt']
        self.payload.write_text(json.dumps(data), encoding='utf-8')
        self.cli('deposita', '--file', str(self.payload), ok=2)

    def test_source_drift_is_reported_for_pending_delivery(self):
        self.deposit()
        (self.root / 'src/code.txt').write_text('dopo', encoding='utf-8')
        self.assertEqual(self.cli('elenca', ok=1)['pendenti'][0]['file_cambiati'], ['src/code.txt'])

    def test_claim_persists_and_overlapping_claim_is_rejected(self):
        claim = self.cli('prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', 'src')
        self.cli('prendi', '--attivita', 'TASK-B', '--operatore', 'collaboratore-b', '--percorsi', 'src/code.txt', ok=2)
        self.assertEqual(self.cli('elenca')['in_carico'][0]['id'], claim['id'])
        self.cli('rilascia', '--id', claim['id'], '--operatore', 'collaboratore-a', '--nota', '.claude/memory/progress.md')
        self.cli('prendi', '--attivita', 'TASK-B', '--operatore', 'collaboratore-b', '--percorsi', 'src/code.txt')

    def test_wrong_owner_cannot_silently_release_claim(self):
        claim = self.cli('prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', 'src')
        self.cli('rilascia', '--id', claim['id'], '--operatore', 'collaboratore-b', '--nota', '.claude/memory/progress.md', ok=2)

    def test_cross_clone_conflicting_claims_are_detected_after_merge(self):
        first = self.cli('prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', 'src')
        folder = self.root / '.claude/memory/consegne/incarichi'
        original = folder / (first['id'] + '.json')
        data = json.loads(original.read_text())
        data['id'] = 'f' * 32
        data['operatore'] = 'collaboratore-b'
        (folder / ('f' * 32 + '.json')).write_text(json.dumps(data), encoding='utf-8')
        self.assertTrue(self.cli('elenca', ok=2)['conflitti'])

    def test_existing_lock_blocks_mutations_without_deleting_it(self):
        lock = self.root / '_notes/consegne-progetto.lock'
        lock.mkdir(parents=True)
        self.cli('deposita', '--file', str(self.payload), ok=2)
        self.assertTrue(lock.exists())

    def test_incoming_text_is_never_executed(self):
        data = json.loads(self.payload.read_text())
        data['prossimi_passi'] = ['touch SENTINEL; powershell Remove-Item anything']
        self.payload.write_text(json.dumps(data), encoding='utf-8')
        self.deposit()
        self.cli('elenca', ok=1)
        self.assertFalse((self.root / 'SENTINEL').exists())

    def test_parallel_claims_have_only_one_winner(self):
        args = [sys.executable, str(TOOL), '--radice', str(self.root), 'prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', 'src']
        jobs = [subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        results = [job.communicate() for job in jobs]
        self.assertEqual(sorted(job.returncode for job in jobs), [0, 2], results)

    def test_dot_path_is_rejected_as_json_error(self):
        self.cli('prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', '.', ok=2)

    def test_explicit_takeover_is_recorded_without_needing_old_session(self):
        claim = self.cli('prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', 'src')
        self.cli('subentra', '--id', claim['id'], '--operatore', 'collaboratore-b', '--nota', '.claude/memory/progress.md')
        current = self.cli('elenca')['in_carico'][0]
        self.assertEqual(current['operatore'], 'collaboratore-b')
        self.cli('rilascia', '--id', claim['id'], '--operatore', 'collaboratore-a', '--nota', '.claude/memory/progress.md', ok=2)
        self.cli('rilascia', '--id', claim['id'], '--operatore', 'collaboratore-b', '--nota', '.claude/memory/progress.md')
        self.assertEqual(self.cli('elenca')['in_carico'], [])

    @unittest.skipUnless(os.name == 'nt', 'Filesystem Windows senza distinzione di maiuscole')
    def test_windows_case_does_not_bypass_claim_conflict(self):
        self.cli('prendi', '--attivita', 'TASK-A', '--operatore', 'collaboratore-a', '--percorsi', 'src')
        self.cli('prendi', '--attivita', 'TASK-B', '--operatore', 'collaboratore-b', '--percorsi', 'SRC/code.txt', ok=2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
