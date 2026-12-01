#!/usr/bin/env python3
"""Doppia esecuzione della passata e parità Codex in un progetto che Codex non l'aveva mai scelto.

Dal 2026-11-30, su direttiva del proprietario: ogni passata di allineamento è idempotente, cioè la
seconda corsa sullo stesso progetto non cambia niente, e porta in ogni progetto i file con cui Codex
si comporta come Claude Code (AGENTS.md, wrapper delle skill, hook e agenti in .codex/), elencati
nel rapporto come ogni altro file consegnato.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
STRUMENTO = TOOLS / "allinea-dal-template.py"


class ParitaNellaPassata(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="parita-passata-")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.tpl, self.prj = base / "template", base / "progetto"
        for rel, testo in {
            ".claude/templates/AGENTS.md": "# Istruzioni per Codex\n\nLeggi CLAUDE.md.\n",
            ".claude/skills/riprendi/SKILL.md": "---\nname: riprendi\ndescription: Riprende la sessione.\n---\ncorpo\n",
            ".claude/PROJECT-SYSTEM.md": "# Sistema\n",
        }.items():
            f = self.tpl / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(testo, encoding="utf-8", newline="\n")
        ponte = self.tpl / ".claude/templates/tools/codex-ponte.py"
        ponte.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TOOLS / "codex-ponte.py", ponte)
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "prova"],
                     ["config", "user.email", "prova@example.invalid"], ["add", "-A"], ["commit", "-q", "-m", "base"]):
            subprocess.run(["git", "-C", str(self.tpl), *args], check=True, capture_output=True)
        (self.prj / ".claude/agents").mkdir(parents=True)
        (self.prj / ".claude/settings.json").write_text(json.dumps({
            "permissions": {"deny": ["Read(.env)"]},
            "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo ciao"}]}]}}), encoding="utf-8")
        (self.prj / ".claude/agents/revisore.md").write_text(
            "---\nname: revisore\ndescription: Rilegge il codice.\n---\ncorpo\n", encoding="utf-8")

    def corsa(self, nome):
        rapporto = Path(self.tmp.name) / f"{nome}.json"
        r = subprocess.run([sys.executable, str(STRUMENTO), "--template", str(self.tpl), "--progetto", str(self.prj),
                            "--applica", "--rimuovi", "--json", str(rapporto)], capture_output=True, text=True, encoding="utf-8")
        self.assertIn(r.returncode, (0, 1), r.stdout + r.stderr)
        return json.loads(rapporto.read_text(encoding="utf-8")), r.stdout

    def fotografia(self):
        return {p.relative_to(self.prj).as_posix(): p.read_bytes() for p in self.prj.rglob("*") if p.is_file()}

    def test_la_prima_corsa_porta_codex_e_la_seconda_non_cambia_niente(self):
        esiti, uscita = self.corsa("prima")
        scritti = {e["file"] for e in esiti if e["esito"] in ("NUOVO", "VECCHIO")}
        for atteso in ("AGENTS.md", ".agents/skills/riprendi/SKILL.md", ".codex/hooks.json",
                       ".codex/agents/revisore.toml", ".claude/templates/tools/codex-ponte.py"):
            self.assertIn(atteso, scritti, uscita)
            self.assertTrue((self.prj / atteso).is_file(), atteso)
        hooks = json.loads((self.prj / ".codex/hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual(sorted(hooks), ["PreToolUse", "SessionStart"])
        prima = self.fotografia()
        esiti2, uscita2 = self.corsa("seconda")
        azionabili = [e for e in esiti2 if e["esito"] in ("NUOVO", "VECCHIO", "MERGE", "SUPERATO", "RIMOSSO", "SPOSTATO", "CONFLITTO")]
        self.assertEqual(azionabili, [], uscita2)
        self.assertEqual(prima, self.fotografia())

    def test_un_agente_tolto_porta_via_il_suo_ruolo_alla_corsa_dopo(self):
        self.corsa("prima")
        (self.prj / ".claude/agents/revisore.md").unlink()
        esiti, _ = self.corsa("seconda")
        self.assertIn({"file": ".codex/agents/revisore.toml", "esito": "RIMOSSO"},
                      [{"file": e["file"], "esito": e["esito"]} for e in esiti])
        self.assertFalse((self.prj / ".codex/agents").exists())
        esiti3, _ = self.corsa("terza")
        self.assertFalse([e for e in esiti3 if e["file"].startswith(".codex/") and e["esito"] != "UGUALE"])


if __name__ == "__main__":
    unittest.main()
