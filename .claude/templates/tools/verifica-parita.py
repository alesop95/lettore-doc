#!/usr/bin/env python3
"""Rifiuta una funzionalità o una lezione del template che non ha la versione per Claude Code e per Codex.

Dal 2026-11-30, su direttiva del proprietario (regola `.claude/rules/parita-client.md`): nessuna
funzionalità entra nel template, e nessuna passata la propaga, senza la versione per entrambi i
client e una prova per ciascuno. `chiudi` lancia questo controllo a ogni commit del template e si
ferma se una delle condizioni seguenti non vale.

1. Ogni riga di `.claude/templates/parita-client.json` ha nome, meccanismo in Claude Code,
   meccanismo in Codex o wrapper, e due prove, una per client, che esistono.
2. Ogni strumento sotto `.claude/templates/tools/` e `.claude/templates/agenti-terminale/tools/` è
   coperto da una riga, per nome: uno strumento nuovo non coperto ferma il commit finché qualcuno
   non decide dove sta la sua parità. Una voce che nomina un file sparito ferma allo stesso modo.
3. Ogni lezione recepita dal 2026-11-30 in poi porta il campo `parita`, con l'identificativo della
   riga che la attua in entrambi i client, oppure `nessuna: <motivo>` quando la lezione non tocca
   il comportamento di un client.
4. Il template stesso è allineato: `codex-parita.py --check` sulla sua radice è verde.

Con `--esegui` lancia anche tutte le prove della matrice e si ferma alla prima rossa di ciascuna.

    python .claude/templates/tools/verifica-parita.py [--esegui]
    python .claude/templates/tools/verifica-parita.py --autotest
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

QUI = Path(__file__).resolve().parent
RADICE = QUI.parents[2]
MATRICE = ".claude/templates/parita-client.json"
RECEPITE = ".claude/templates/lezioni-recepite.json"
CARTELLE = (".claude/templates/tools", ".claude/templates/agenti-terminale/tools")
ESTENSIONI = {".py", ".ps1", ".sh", ".js", ".mjs"}
DAL = "2026-11-30"
CAMPI = ("id", "nome", "claude", "codex", "prova_claude", "prova_codex")


def strumenti(radice: Path) -> list[str]:
    fuori = []
    for c in CARTELLE:
        d = radice / c
        if d.is_dir():
            fuori += [f"{c}/{p.name}" for p in sorted(d.iterdir()) if p.is_file() and p.suffix in ESTENSIONI]
    return fuori


def controlla(radice: Path) -> list[str]:
    errori = []
    try:
        m = json.loads((radice / MATRICE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"{MATRICE} illeggibile: {e}"]
    righe = m.get("funzionalita") or []
    ids = [r.get("id") for r in righe]
    for d in sorted({i for i in ids if ids.count(i) > 1}):
        errori.append(f"riga duplicata: {d}")
    for r in righe:
        nome = r.get("id") or "?"
        for campo in CAMPI:
            if not r.get(campo):
                errori.append(f"riga {nome}: manca {campo}")
        if not isinstance(r.get("wrapper"), bool):
            errori.append(f"riga {nome}: wrapper deve dire true o false, cioè se Codex ha un meccanismo equivalente o il template ne fornisce uno")
        for campo in ("prova_claude", "prova_codex"):
            prova = r.get(campo) or []
            script = next((a for a in prova if a.endswith((".py", ".ps1", ".sh"))), None)
            if prova and (not script or not (radice / script).is_file()):
                errori.append(f"riga {nome}: la prova {campo} non nomina uno script che esiste: {prova}")
    validi = set(ids)
    speciale = m.get("copertura_speciale") or {}
    condivisi = set(m.get("strumenti_condivisi") or [])
    for f, riga in speciale.items():
        if riga not in validi:
            errori.append(f"copertura di {f}: la riga {riga} non esiste")
    if condivisi and "strumenti-condivisi" not in validi:
        errori.append("strumenti_condivisi elenca file ma manca la riga strumenti-condivisi")
    presenti = strumenti(radice)
    for f in presenti:
        if f not in speciale and f not in condivisi:
            errori.append(f"strumento senza riga di parità: {f} (aggiungerlo a copertura_speciale o a strumenti_condivisi in {MATRICE})")
    for f in sorted(set(speciale) | condivisi):
        if f not in presenti:
            errori.append(f"la matrice copre un file che non c'è più: {f}")
    try:
        recepite = json.loads((radice / RECEPITE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        recepite = []
    for v in recepite:
        if str(v.get("data", "")) >= DAL:
            p = str(v.get("parita", ""))
            if not (p in validi or p.startswith("nessuna:") and len(p) > len("nessuna:") + 3):
                errori.append(f"lezione {v.get('progetto')} {v.get('id')} recepita il {v.get('data')} senza parita valida: {p or 'campo assente'}")
    return errori


def esegui_prove(radice: Path) -> list[str]:
    m = json.loads((radice / MATRICE).read_text(encoding="utf-8"))
    errori = []
    for r in m.get("funzionalita") or []:
        for campo in ("prova_claude", "prova_codex"):
            argomenti = [sys.executable if a in ("python", "python3") else a for a in r.get(campo) or []]
            esito = subprocess.run(argomenti, cwd=str(radice), capture_output=True, text=True, encoding="utf-8", errors="replace")
            ultima = ((esito.stdout + esito.stderr).strip().splitlines() or [""])[-1]
            print(f"  {'ok   ' if esito.returncode == 0 else 'ROSSO'} {r['id']} {campo[6:]}: {ultima[:150]}")
            if esito.returncode != 0:
                errori.append(f"prova rossa: {r['id']} {campo}")
    return errori


def autotest() -> int:
    esiti = []

    def caso(nome, ok, dettaglio=""):
        esiti.append(bool(ok))
        print(("ok    " if ok else "ROSSO ") + nome + ("" if ok else "  " + str(dettaglio)))

    with tempfile.TemporaryDirectory(prefix="verifica-parita-") as t:
        r = Path(t)
        (r / ".claude/templates/tools").mkdir(parents=True)
        (r / ".claude/templates/tools/prova.py").write_text("", encoding="utf-8")
        (r / ".claude/templates/tools/nuovo.py").write_text("", encoding="utf-8")
        riga = {"id": "a", "nome": "A", "claude": "x", "codex": "y", "wrapper": False,
                "prova_claude": ["python", ".claude/templates/tools/prova.py"], "prova_codex": ["python", ".claude/templates/tools/prova.py"]}
        matrice = {"funzionalita": [riga], "copertura_speciale": {".claude/templates/tools/prova.py": "a"}, "strumenti_condivisi": []}

        def scrivi(mat, recepite=None):
            (r / MATRICE).write_text(json.dumps(mat), encoding="utf-8")
            (r / RECEPITE).write_text(json.dumps(recepite or []), encoding="utf-8")

        scrivi(matrice)
        e = controlla(r)
        caso("uno strumento nuovo senza riga ferma il commit", any("nuovo.py" in x for x in e), e)
        matrice["copertura_speciale"][".claude/templates/tools/nuovo.py"] = "a"
        scrivi(matrice)
        caso("coperto lo strumento, il controllo è verde", controlla(r) == [], controlla(r))
        senza = dict(riga, prova_codex=[])
        scrivi(dict(matrice, funzionalita=[senza]))
        caso("una riga senza la prova per Codex ferma il commit", any("prova_codex" in x for x in controlla(r)))
        scrivi(dict(matrice, funzionalita=[dict(riga, codex="")]))
        caso("una riga senza il meccanismo Codex ferma il commit", any("manca codex" in x for x in controlla(r)))
        scrivi(dict(matrice, funzionalita=[dict(riga, prova_claude=["python", "manca.py"])]))
        caso("una prova che nomina un file assente ferma il commit", any("prova_claude" in x for x in controlla(r)))
        scrivi(matrice, [{"progetto": "p", "id": "L-1", "data": "2026-12-01", "dove": "x"}])
        caso("una lezione recepita dopo la data senza parita ferma il commit", any("L-1" in x for x in controlla(r)))
        scrivi(matrice, [{"progetto": "p", "id": "L-1", "data": "2026-12-01", "dove": "x", "parita": "a"}])
        caso("con la riga che la attua passa", controlla(r) == [])
        scrivi(matrice, [{"progetto": "p", "id": "L-1", "data": "2026-12-01", "dove": "x", "parita": "nessuna: solo prosa di una norma"}])
        caso("con nessuna e un motivo passa", controlla(r) == [])
        scrivi(matrice, [{"progetto": "p", "id": "L-1", "data": "2026-11-12", "dove": "x"}])
        caso("una lezione di prima della regola non si giudica", controlla(r) == [])
        (r / ".claude/templates/tools/nuovo.py").unlink()
        scrivi(matrice)
        caso("una voce che nomina un file sparito ferma il commit", any("non c'è più" in x for x in controlla(r)))
    print("verifica-parita: %d prove, %d fallite" % (len(esiti), esiti.count(False)))
    return 1 if esiti.count(False) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radice", type=Path, default=RADICE)
    ap.add_argument("--esegui", action="store_true", help="lancia anche tutte le prove della matrice")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args(argv)
    if a.autotest:
        return autotest()
    radice = a.radice.resolve()
    errori = controlla(radice)
    parita = subprocess.run([sys.executable, str(QUI / "codex-parita.py"), "--project-root", str(radice), "--check"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if parita.returncode != 0:
        errori.append("il template non è allineato a se stesso per Codex: lanciare codex-parita.py --project-root . ("
                      + " ".join(parita.stdout.split()[:12]) + ")")
    if a.esegui and not errori:
        errori += esegui_prove(radice)
    for e in errori:
        print("ROSSO " + e)
    righe = len(json.loads((radice / MATRICE).read_text(encoding="utf-8")).get("funzionalita") or []) if (radice / MATRICE).is_file() else 0
    print(f"verifica-parita: {righe} funzionalità, {len(strumenti(radice))} strumenti, {len(errori)} problemi")
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
