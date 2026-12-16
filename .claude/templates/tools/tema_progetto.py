#!/usr/bin/env python3
"""Quale design system usa il progetto: la sola regola, per tutti i generatori del template.

    python .claude/templates/tools/tema_progetto.py            # dice tema e motivo per la cartella corrente
    python .claude/templates/tools/tema_progetto.py --autotest

I generatori dei documenti (`documento-stampa`, `analisi-codice/documento-genera.py`) chiedono qui
il tema invece di deciderlo da sé, così che un progetto aziendale esca sempre aziendale e uno
personale sempre personale, qualunque sia il tipo di documento. Nessun nome né valore di un design
system sta in questo file: i design system vivono nel magazzino della macchina, e l'ordine è
quello delle istruzioni di account.

1. `--tema` del generatore;
2. `_notes/.tema.txt` del progetto, privato: il percorso della cartella (righe con # = commenti);
3. `.claude/craft-stile.json` del progetto: `{"design_system": "<nome>"}`, cercato nel magazzino;
4. `~/.craft-apps/stili-per-identita.json`: il dominio della posta dell'identità git del progetto
   assegna uno stile; la posta aziendale dà il design aziendale, quella personale il personale;
5. `<magazzino>/predefinito.txt`: il nome del design system predefinito della macchina;
6. nessuno: il documento esce neutro e lo dichiara.

Il magazzino è la cartella in `DESIGN_SYSTEMS_DEPOSITO`, altrimenti `~/.design-systems`; lo
popola l'installatore dei design system della macchina dalle loro sorgenti private.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def radice_progetto(partenza: Path | None = None) -> Path:
    inizio = (partenza or Path.cwd()).resolve()
    for cartella in (inizio, *inizio.parents):
        if (cartella / ".claude").is_dir():
            return cartella
    return inizio


def magazzino() -> Path:
    return Path(os.environ.get("DESIGN_SYSTEMS_DEPOSITO") or Path.home() / ".design-systems")


def dal_magazzino(nome: str) -> Path | None:
    """La cartella del design system con quel nome, o il cui nome comincia così."""
    radice = magazzino()
    if not nome or not radice.is_dir():
        return None
    if (radice / nome).is_dir():
        return radice / nome
    simili = sorted(c for c in radice.iterdir() if c.is_dir() and c.name.startswith(nome))
    return simili[0] if simili else None


def dominio_identita(radice: Path) -> str:
    try:
        posta = subprocess.run(["git", "config", "user.email"], cwd=radice, capture_output=True,
                               text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return posta.rpartition("@")[2].lower()


def _nome_da_stile(voce: str) -> str:
    """Una voce della mappa per identità: un nome, oppure un file JSON con design_system o nome."""
    percorso = Path(voce)
    if percorso.suffix == ".json" and percorso.exists():
        dati = json.loads(percorso.read_text(encoding="utf-8-sig"))
        return str(dati.get("design_system") or dati.get("nome") or "")
    return voce


def tema_del_progetto(esplicito: str | None = None, partenza: Path | None = None) -> tuple[Path | None, str]:
    """Il tema e da dove viene."""
    if esplicito:
        return Path(esplicito), "--tema"
    radice = radice_progetto(partenza)
    dichiarazione = radice / "_notes" / ".tema.txt"
    if dichiarazione.exists():
        for riga in dichiarazione.read_text(encoding="utf-8-sig").splitlines():
            riga = riga.strip()
            if riga and not riga.startswith("#"):
                return Path(riga), "_notes/.tema.txt"
    stile = radice / ".claude" / "craft-stile.json"
    if stile.exists():
        try:
            trovato = dal_magazzino(json.loads(stile.read_text(encoding="utf-8-sig")).get("design_system", ""))
        except (ValueError, AttributeError):
            trovato = None
        if trovato:
            return trovato, ".claude/craft-stile.json"
    mappa = Path.home() / ".craft-apps" / "stili-per-identita.json"
    dominio = dominio_identita(radice)
    if dominio and mappa.exists():
        try:
            voce = json.loads(mappa.read_text(encoding="utf-8-sig")).get(dominio)
            trovato = dal_magazzino(_nome_da_stile(str(voce))) if voce else None
        except (ValueError, AttributeError, OSError):
            trovato = None
        if trovato:
            return trovato, f"identità git ({dominio})"
    predefinito = magazzino() / "predefinito.txt"
    if predefinito.exists():
        trovato = dal_magazzino(predefinito.read_text(encoding="utf-8-sig").strip())
        if trovato:
            return trovato, "predefinito della macchina"
    return None, "nessuno"


def autotest() -> int:
    prove = fallite = 0

    def prova(nome, condizione):
        nonlocal prove, fallite
        prove += 1
        if not condizione:
            fallite += 1
            print("FALLITA:", nome)

    with tempfile.TemporaryDirectory() as cartella:
        base = Path(cartella)
        deposito, progetto = base / "deposito", base / "progetto"
        for nome in ("ds-azienda", "ds-personale"):
            (deposito / nome).mkdir(parents=True)
        (progetto / ".claude").mkdir(parents=True)
        prima = os.environ.get("DESIGN_SYSTEMS_DEPOSITO")
        os.environ["DESIGN_SYSTEMS_DEPOSITO"] = str(deposito)
        try:
            prova("senza dichiarazioni e senza predefinito nessun tema", tema_del_progetto(None, progetto)[0] is None)
            (deposito / "predefinito.txt").write_text("ds-personale", encoding="utf-8")
            prova("il predefinito della macchina vale per ultimo", tema_del_progetto(None, progetto)[0] == deposito / "ds-personale")
            (progetto / ".claude" / "craft-stile.json").write_text('{"design_system": "ds-azienda"}', encoding="utf-8")
            prova("craft-stile.json batte il predefinito", tema_del_progetto(None, progetto)[0] == deposito / "ds-azienda")
            (progetto / "_notes").mkdir()
            (progetto / "_notes" / ".tema.txt").write_text("# commento\n" + str(deposito / "ds-personale"), encoding="utf-8")
            prova("_notes/.tema.txt batte craft-stile.json e salta i commenti", tema_del_progetto(None, progetto)[0] == deposito / "ds-personale")
            prova("--tema batte tutto", tema_del_progetto(str(deposito / "ds-azienda"), progetto)[1] == "--tema")
            prova("una sottocartella risale alla radice del progetto", tema_del_progetto(None, progetto / "_notes")[1] == "_notes/.tema.txt")
            stile = base / "stile.json"
            stile.write_text('{"nome": "ds-azienda"}', encoding="utf-8")
            prova("una voce della mappa per identità può essere un file di stile", _nome_da_stile(str(stile)) == "ds-azienda")
        finally:
            if prima is None:
                os.environ.pop("DESIGN_SYSTEMS_DEPOSITO", None)
            else:
                os.environ["DESIGN_SYSTEMS_DEPOSITO"] = prima
    print(f"tema_progetto: {prove - fallite}/{prove} prove superate")
    return 1 if fallite else 0


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    if "--autotest" in sys.argv[1:]:
        return autotest()
    tema, origine = tema_del_progetto()
    print(f"{tema if tema else 'nessun tema, documento neutro'} (da {origine})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
