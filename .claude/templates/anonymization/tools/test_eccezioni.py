"""Eccezioni puntuali e perimetro pubblico del controllo di anonimizzazione."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).with_name('Test-Anonymization.py')
spec = importlib.util.spec_from_file_location('anon', TOOL)
anon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(anon)


class EccezioniPuntuali(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='anon-contratto-')
        self.addCleanup(self.tmp.cleanup)
        self.before = Path.cwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.before)
        subprocess.run(['git', 'init', '-q'], check=True, capture_output=True)
        Path('docs').mkdir()
        Path('_notes').mkdir()
        Path('.gitignore').write_text('_notes/\n', encoding='utf-8')
        self.pat = dict(reti_documentali_ammesse=['192.0.2.'], ip_ammessi=[],
                        prefissi_reali=['10.'], mac_ammessi_prefissi=[],
                        email_ammesse=[], nomi_propri=['Persona Riservata'])
        self.line = 'Listino pubblico del componente: '+str(80)+' euro.'
        self.path = 'docs/distinta.md'
        Path(self.path).write_text(self.line+'\n', encoding='utf-8')
        self.exception = dict(file=self.path, categoria='IMPORTO',
                              sha256_riga=hashlib.sha256(('IMPORTO\0'+self.path+'\0'+self.line).encode()).hexdigest(),
                              motivo='Listino pubblico, letto e verificato.')
        self.pat['riscontri_ammessi'] = [self.exception]

    def scan(self):
        found, _ = anon.analizza(self.pat, [(self.path, 'non-tracciato')])
        return anon.escludi_per_decisione(self.pat, found)

    def cli(self, patterns=True):
        config = Path('_notes/.anonymization-patterns.json')
        if patterns:
            config.write_text(json.dumps(self.pat), encoding='utf-8')
        return subprocess.run([sys.executable, '-B', '-X', 'utf8', str(TOOL), '--radice', str(Path.cwd()), '--quiet'],
                              capture_output=True, text=True, encoding='utf-8').returncode

    def test_listino_verificato_viene_ammesso(self):
        self.assertFalse(self.scan().get('IMPORTO'))

    def test_prezzo_cambiato_richiede_nuova_revisione(self):
        Path(self.path).write_text(self.line.replace('80', '81')+'\n', encoding='utf-8')
        self.assertEqual(len(self.scan()['IMPORTO']), 1)

    def test_modifica_oltre_anteprima_invalida_eccezione(self):
        Path(self.path).write_text(self.line+' '*200+'condizione privata\n', encoding='utf-8')
        self.assertEqual(len(self.scan()['IMPORTO']), 1)

    def test_stessa_riga_in_altro_file_resta_controllata(self):
        self.path = 'docs/altro.md'
        Path(self.path).write_text(self.line+'\n', encoding='utf-8')
        self.assertEqual(len(self.scan()['IMPORTO']), 1)

    def test_eccezione_senza_motivo_non_nasconde_riscontro(self):
        self.exception.pop('motivo')
        self.assertEqual(len(self.scan()['IMPORTO']), 1)

    def test_nome_aggiunto_alla_riga_ammessa_blocca_cli(self):
        Path(self.path).write_text(self.line+' Persona Riservata\n', encoding='utf-8')
        self.assertEqual(self.cli(), 1)

    def test_cli_accetta_solo_la_riga_verificata(self):
        self.assertEqual(self.cli(), 0)
        self.pat['riscontri_ammessi'] = []
        self.assertEqual(self.cli(), 1)

    def test_file_privato_non_blocca_quello_nuovo_si(self):
        Path(self.path).write_text('Descrizione pubblicabile.\n', encoding='utf-8')
        Path('_notes/privato.md').write_text('Persona Riservata\n', encoding='utf-8')
        self.assertEqual(self.cli(), 0)
        Path('nuovo.md').write_text('Persona Riservata\n', encoding='utf-8')
        self.assertEqual(self.cli(), 1)

    def test_configurazione_assente_ferma_la_cli(self):
        self.assertEqual(self.cli(patterns=False), 2)

    def test_categoria_personale_presente_nel_riepilogo(self):
        # Il dato fittizio viene composto qui e scritto completo nella fixture.
        Path(self.path).write_text('/' + 'home/' + 'persona-locale/prova\n', encoding='utf-8')
        Path('_notes/.anonymization-patterns.json').write_text(json.dumps(self.pat), encoding='utf-8')
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(TOOL), '--radice', str(Path.cwd()), '--quiet'],
                                capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0)
        self.assertIn('Da valutare a mano: 1.', result.stdout)




if __name__ == '__main__':
    unittest.main()
