#!/usr/bin/env python3
"""Le prove di parità fra Claude Code e Codex, una per riga della matrice e per client.

Ogni riga di `.claude/templates/parita-client.json` nomina due prove, una per Claude Code e una per
Codex, e `verifica-parita.py --esegui` le lancia tutte. Le prove esercitano il meccanismo vero
dove si può eseguire senza un client acceso: il ponte con gli hook del template, il generatore sui
file del template, gli installatori su un profilo finto, la passata su un progetto finto. Dove il
meccanismo è il client stesso, cioè Claude Code che carica un file, la prova verifica che il file
che il client carica esista e sia nella forma che il client richiede. Le prove sul client acceso,
che nessuna sessione dell'agente può fare da sé perché richiedono l'approvazione degli hook,
stanno nel piano di test versionato.

    python .claude/templates/tools/test-parita.py <riga> <claude|codex>
    python .claude/templates/tools/test-parita.py --tutte
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

QUI = Path(__file__).resolve().parent
R = QUI.parents[2]
TPL = R / ".claude" / "templates"
AGENTI = TPL / "agenti-terminale"
WINDOWS = os.name == "nt"


def modulo(nome: str, percorso: Path):
    spec = importlib.util.spec_from_file_location(nome, percorso)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ponte():
    return modulo("codex_ponte", QUI / "codex-ponte.py")


def parita():
    return modulo("codex_parita", QUI / "codex-parita.py")


def esegui(argomenti: list[str], cwd: Path = R) -> tuple[bool, str]:
    r = subprocess.run(argomenti, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")
    uscita = (r.stdout + r.stderr).strip()
    return r.returncode == 0, (uscita.splitlines() or [""])[-1]


def powershell(script: Path, *extra: str) -> tuple[bool, str]:
    if not WINDOWS:
        return True, "prova PowerShell: si esegue su Windows, dove vivono gli account"
    return esegui(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *extra])


def impostazioni(f: Path) -> dict:
    return json.loads(f.read_text(encoding="utf-8-sig"))


def comandi_sessionstart(matcher_scelto) -> list[str]:
    s = impostazioni(R / ".claude" / "settings.json")
    return [h["command"] for g in s["hooks"]["SessionStart"] if matcher_scelto(g.get("matcher", "")) for h in g["hooks"]]


def ponte_esegue(source: str, cwd: Path = R) -> list[str]:
    p = ponte()
    chiamati = []

    def finto(h, radice, entrata, bash):
        chiamati.append(h["command"])
        return 0, "", ""
    p.ponte("SessionStart", {"cwd": str(cwd), "source": source}, "bash", finto)
    return chiamati


def frontmatter(testo: str) -> dict:
    return parita().frontmatter(testo)


# --- le prove ---------------------------------------------------------------------------------

def istruzioni(client):
    if client == "claude":
        modello = (TPL / "CLAUDE.md").read_text(encoding="utf-8")
        sempre = [f for f in (R / ".claude" / "rules").glob("*.md") if not f.read_text(encoding="utf-8").startswith("---")]
        return "riprendi" in modello and len(sempre) > 0, f"CLAUDE.md modello e {len(sempre)} regole sempre attive"
    modello = (TPL / "AGENTS.md").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as t:
        prj = Path(t)
        (prj / ".claude" / "skills").mkdir(parents=True)
        (prj / ".claude" / "templates").mkdir(parents=True)
        (prj / ".claude" / "PROJECT-SYSTEM.md").write_text("x", encoding="utf-8")
        shutil.copyfile(TPL / "AGENTS.md", prj / ".claude" / "templates" / "AGENTS.md")
        voci = parita().voci_skill(prj)
        creato = any(v["file"] == "AGENTS.md" and v["esito"] == "NUOVO" for v in voci)
    ok = creato and "CLAUDE.md" in modello and ".claude/rules/" in modello and "paths" in modello
    return ok, "AGENTS.md nasce dove manca e fa leggere CLAUDE.md e le regole"


def skill(client):
    if client == "claude":
        cattive = []
        for f in (R / ".claude" / "skills").glob("*/SKILL.md"):
            if frontmatter(f.read_text(encoding="utf-8-sig")).get("name", f.parent.name) != f.parent.name:
                cattive.append(f.parent.name)
        return not cattive, "nome e cartella coincidono" if not cattive else str(cattive)
    voci = parita().voci_skill(R)
    return not voci, "wrapper .agents/skills del template allineati" if not voci else str([v["file"] for v in voci])


def hook_progetto(client):
    if client == "claude":
        mancanti = []
        for c in comandi_sessionstart(lambda m: True):
            for rel in re.findall(r"\$CLAUDE_PROJECT_DIR/([\w./-]+\.(?:py|sh|ps1))", c):
                if not (R / rel).is_file():
                    mancanti.append(rel)
        return not mancanti, "gli script degli hook esistono" if not mancanti else str(mancanti)
    attesi = comandi_sessionstart(lambda m: m in ("", "startup") or "startup" in m.split("|"))
    eseguiti = ponte_esegue("startup")
    voci = [v for v in parita().piano(R) if v["esito"] != "UGUALE"]
    ok = sorted(attesi) == sorted(eseguiti) and not voci
    return ok, f"il ponte esegue gli stessi {len(attesi)} hook di apertura; .codex/hooks.json allineato" if ok else f"{eseguiti} contro {attesi}; {voci}"


def ripresa(client):
    if client == "claude":
        c = comandi_sessionstart(lambda m: m == "clear|compact")
        return any("verifica-ripresa.py" in x and "--dopo-azzeramento" in x for x in c), "matcher clear|compact"
    ok = all(any("verifica-ripresa.py" in x for x in ponte_esegue(s)) and not any("lezioni-template" in x for x in ponte_esegue(s))
             for s in ("clear", "compact"))
    return ok, "con sorgente clear o compact il ponte esegue la sola ripresa"


def subagent(client):
    modelli = sorted((TPL / "agents").glob("*.md"))
    if client == "claude":
        cattivi = [f.name for f in modelli if not (frontmatter(f.read_text(encoding="utf-8-sig")).get("name")
                                                  and frontmatter(f.read_text(encoding="utf-8-sig")).get("description"))]
        return bool(modelli) and not cattivi, f"{len(modelli)} agenti modello con nome e descrizione" if not cattivi else str(cattivi)
    import tomllib
    with tempfile.TemporaryDirectory() as t:
        prj = Path(t)
        (prj / ".claude" / "agents").mkdir(parents=True)
        for f in modelli:
            shutil.copyfile(f, prj / ".claude" / "agents" / f.name)
        attesi = parita().agenti_attesi(prj)
        letti = [tomllib.loads(d.decode("utf-8")) for d in attesi.values()]
    ok = len(letti) == len(modelli) and all(x.get("name") and x.get("description") and ".claude/agents/" in x.get("developer_instructions", "") for x in letti)
    return ok, f"{len(letti)} ruoli Codex validi, con rimando al file canonico"


def divieti(client):
    s = impostazioni(TPL / "settings.json")
    deny = s["permissions"]["deny"]
    if client == "claude":
        return "Read(.env)" in deny and "Bash(git commit:*)" in deny, f"{len(deny)} divieti nel modello di settings.json"
    p = ponte()
    with tempfile.TemporaryDirectory() as t:
        prj = Path(t)
        (prj / ".claude").mkdir()
        (prj / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": deny}}), encoding="utf-8")

        def nega(nome, ingresso):
            o = p.ponte("PreToolUse", {"cwd": str(prj), "tool_name": nome, "tool_input": ingresso}, "bash", lambda *a: (0, "", "")) or {}
            return o.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
        ok = (nega("shell", {"command": ["git", "commit", "-m", "x"]}) and nega("shell", {"command": "cat .env"})
              and nega("shell", {"command": ["git", "push"]}) and not nega("shell", {"command": ["git", "status"]}))
    return ok, "il ponte applica i divieti del modello di settings.json"


def scratchpad(client):
    if client == "claude":
        ok, ultima = esegui([sys.executable, str(QUI / "pulisci-scratchpad.py"), "--autotest"])
        permesso = "pulisci-scratchpad" in (AGENTI / "tools" / "merge-claude-settings.js").read_text(encoding="utf-8")
        return ok and permesso, ultima
    ok, ultima = esegui([sys.executable, str(QUI / "codex-ponte.py"), "--autotest"])
    regole = "pulisci-scratchpad.py" in (AGENTI / "tools" / "codex-account.py").read_text(encoding="utf-8")
    return ok and regole, ultima


def wipe(client):
    if client == "claude":
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "settings.json"
            ok, ultima = esegui(["node", str(AGENTI / "tools" / "merge-claude-settings.js"), str(f), "C:/x/hooks/session-end-wipe.ps1"])
            ok = ok and "SessionEnd" in json.loads(f.read_text(encoding="utf-8")).get("hooks", {})
        return ok, "hook SessionEnd di account scritto dalla fusione"
    ok1, u1 = esegui([sys.executable, str(AGENTI / "tools" / "codex-account.py"), "--autotest"])
    ok2, u2 = powershell(AGENTI / "tests" / "test-codex-fine-sessione.ps1")
    return ok1 and ok2, f"{u1}; {u2}"


def installazione(client):
    return powershell(AGENTI / "tests" / "test-installatori-idempotenti.ps1", "-Solo", "Claude" if client == "claude" else "Codex")


def passata(client):
    if client == "claude":
        return esegui([sys.executable, "-m", "unittest", "-q", "test_allinea_dal_template"], cwd=QUI / "tests")
    return esegui([sys.executable, "-m", "unittest", "-q", "test_parita_passata"], cwd=QUI / "tests")


def riserva(client):
    if client == "claude":
        ok, ultima = esegui([sys.executable, str(TPL / "instradamento-modelli" / "tools" / "test-instradamento.py")])
        return ok and "riservaAgenti" in (TPL / "instradamento-modelli" / "instradamento-modelli.riferimento.json").read_text(encoding="utf-8"), ultima
    return esegui([sys.executable, str(AGENTI / "tools" / "riserva-agenti.py"), "--autotest"])


def instradamento(client):
    if client == "claude":
        return esegui([sys.executable, str(TPL / "instradamento-modelli" / "tools" / "test-instradamento.py")])
    t = parita().agente_toml("x", "d", ".claude/agents/x.md", {"modello": "m", "sforzo": "low"}).decode("utf-8")
    return 'model = "m"' in t and 'model_reasoning_effort = "low"' in t, "il ruolo porta modello e sforzo"


def memoria_nascosta(client):
    if client == "claude":
        js = (AGENTI / "tools" / "merge-claude-settings.js").read_text(encoding="utf-8")
        return "autoMemoryEnabled = false" in js and impostazioni(TPL / "settings.json").get("autoMemoryEnabled") is False, "autoMemoryEnabled false"
    import tomllib
    d = tomllib.loads((AGENTI / "codex-config.riferimento.toml").read_text(encoding="utf-8"))
    return d.get("features", {}).get("memories") is False, "[features] memories = false"


def avvio(client):
    comandi = (AGENTI / "tools" / "Installa-Comandi.ps1").read_text(encoding="utf-8")
    posta_ok, _ = esegui([sys.executable, str(AGENTI / "tools" / "posta-hook.py"), "--autotest"])
    if client == "claude":
        fusione = (AGENTI / "tools" / "merge-claude-settings.js").read_text(encoding="utf-8")
        installa = (AGENTI / "tools" / "Installa-Claude.ps1").read_text(encoding="utf-8")
        ok = ("claude-account$n" in comandi and (AGENTI / "tools" / "Avvia-Claude.ps1").is_file() and posta_ok
              and "posta('apertura')" in fusione and "posta('chiusura')" in fusione and "posta-hook.py" in installa)
        return ok, "claude-account<N>; iscrizione alla cassetta dagli hook di account"
    avvia = (AGENTI / "tools" / "Avvia-Codex.ps1").read_text(encoding="utf-8")
    ponte_src = (QUI / "codex-ponte.py").read_text(encoding="utf-8")
    ok = "codex-account$n" in comandi and "AGENTI_PULIZIA_DAL_WRAPPER" in avvia and posta_ok and "posta-hook.py" in ponte_src
    return ok, "codex-account<N>, con il segnale per l'hook di fine sessione; iscrizione alla cassetta dal ponte"


def strumenti_condivisi(client):
    testo = (TPL / ("CLAUDE.md" if client == "claude" else "AGENTS.md")).read_text(encoding="utf-8")
    return ".claude/skills/riprendi/SKILL.md" in testo and "chiudi" in testo, "riprendi e chiudi nominati dal file che il client legge"



def consegne_persistenti(client):
    modello = (TPL / ("CLAUDE.md" if client == "claude" else "AGENTS.md")).read_text(encoding="utf-8")
    skill = (R / ".claude/skills/riprendi/SKILL.md").read_text(encoding="utf-8")
    if "consegne-progetto.py" not in modello or ".claude/memory/consegne" not in skill or not (R / ".claude/skills/riprendi/CONSEGNE.md").is_file():
        return False, "istruzioni del client prive della consegna persistente"
    for suite in ("test_consegne.py", "test-apertura-consegne.py"):
        ok, dettaglio = esegui([sys.executable, "-B", str(QUI / suite)])
        if not ok:
            return False, suite + ": " + dettaglio
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        (root / "prova.txt").write_text("prova", encoding="utf-8")
        data = {"titolo": "Consegna senza sessione", "sintesi": "Riesame aperto", "file": ["prova.txt"], "prossimi_passi": ["Leggere la prova"]}
        source = root / "input.json"
        source.write_text(json.dumps(data), encoding="utf-8")
        result = subprocess.run([sys.executable, str(QUI / "consegne-progetto.py"), "--radice", str(root), "deposita", "--file", str(source)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            return False, result.stderr
        deposited = json.loads(result.stdout)
        reader = subprocess.run([sys.executable, str(QUI / "verifica-ripresa.py"), "--radice", str(root), "--hook"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = reader.returncode == 0 and "Traceback" not in (reader.stderr + result.stderr) and deposited["percorso"] in reader.stdout and "da leggere e riconciliare" in reader.stdout
        return ok, "nuovo processo senza cassetta vede la consegna tramite la ripresa"


PROVE = {"consegne-persistenti": consegne_persistenti, "istruzioni": istruzioni, "skill": skill, "hook-progetto": hook_progetto, "ripresa": ripresa,
         "subagent": subagent, "divieti": divieti, "scratchpad": scratchpad, "wipe": wipe,
         "installazione": installazione, "passata": passata, "riserva": riserva, "instradamento": instradamento,
         "memoria-nascosta": memoria_nascosta, "avvio": avvio, "strumenti-condivisi": strumenti_condivisi}


def main(argv: list[str]) -> int:
    coppie = [(r, c) for r in PROVE for c in ("claude", "codex")] if argv[:1] == ["--tutte"] else [tuple(argv[:2])]
    if not coppie or len(coppie[0]) != 2 or coppie[0][0] not in PROVE or coppie[0][1] not in ("claude", "codex"):
        print(__doc__)
        print("righe: " + ", ".join(PROVE))
        return 2
    rossi = 0
    for riga, client in coppie:
        try:
            ok, dettaglio = PROVE[riga](client)
        except Exception as e:  # una prova che si rompe è una prova rossa, non un'eccezione
            ok, dettaglio = False, f"{type(e).__name__}: {e}"
        rossi += 0 if ok else 1
        print(f"{'ok   ' if ok else 'ROSSO'} {riga} {client}: {dettaglio}")
    return 1 if rossi else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
