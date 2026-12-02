#!/usr/bin/env python3
"""Porta una radice di account Codex allo stato del template: hook di fine sessione e permessi.

Lo chiama Installa-Codex.ps1 per ogni radice. Dal 2026-11-30, su direttiva del proprietario, ogni
installazione deve essere idempotente, cioe' convergere allo stato del template corrente quante
volte la si rilanci, confrontando per contenuto e non per presenza, e Codex deve avere cio' che
Claude Code ha. Qui stanno le due cose che in Claude Code scrive `merge-claude-settings.js`:

- l'hook SessionEnd del wipe, in `<radice>/hooks.json`. Si fonde: la voce del wipe si riconosce dal
  nome dello script, si sostituisce se e' cambiata e si aggiunge se manca; le altre voci, per
  esempio la riserva dei subagent in PreToolUse, restano come sono.
- il permesso di lanciare `pulisci-scratchpad.py` senza chiedere, in `<radice>/rules/template.rules`,
  che e' il formato `prefix_rule` con cui Codex ammette un comando. Il file e' interamente
  generato: si riscrive se il contenuto e' diverso, e non tocca `default.rules`, dove Codex
  registra le approvazioni date in sessione.

Codex esegue un hook nuovo o cambiato solo dopo che una persona lo ha approvato con `/hooks`, e
l'approvazione e' legata al testo del comando: il comando qui e' stabile, quindi si approva una
volta per radice e un aggiornamento dello script non la fa decadere.

    python codex-account.py --radice <CODEX_HOME> --script <CODEX_HOME>/hooks/codex-fine-sessione.ps1 [--verifica]
    python codex-account.py --autotest
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile

NOME_SCRIPT = "codex-fine-sessione.ps1"
REGOLE = """# generato da codex-account.py (template, pacchetto agenti-terminale): non modificare, si rigenera
# Il permesso che Claude Code ha in settings.json di account e di progetto: pulire lo scratchpad
# della propria sessione. Il perimetro lo controlla lo strumento, che accetta solo percorsi dentro
# uno scratchpad sotto <temporanei>/claude o <temporanei>/codex.
prefix_rule(pattern=["python", ".claude/templates/tools/pulisci-scratchpad.py"], decision="allow")
prefix_rule(pattern=["python3", ".claude/templates/tools/pulisci-scratchpad.py"], decision="allow")
"""


def comando(script: Path, radice: Path) -> str:
    s, r = script.as_posix(), radice.as_posix()
    return f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{s}" -Radice "{r}"'


# Codex 0.172 riduce a 3 secondi il timeout di un hook SessionEnd e lo segnala in /hooks come
# problema: si scrive il limite che vale davvero, e lo script esce in meno di mezzo secondo.
TIMEOUT_FINE = 3


def voce_wipe(script: Path, radice: Path) -> dict:
    return {"hooks": [{"type": "command", "command": comando(script, radice), "timeout": TIMEOUT_FINE,
                       "statusMessage": "Wipe di fine sessione, dopo l'uscita"}]}


def unisci(dati: dict, script: Path, radice: Path) -> dict:
    dati = json.loads(json.dumps(dati or {}))
    hooks = dati.setdefault("hooks", {})
    gruppi = hooks.get("SessionEnd") or []
    nostri = [g for g in gruppi if any(NOME_SCRIPT in str(h.get("command", "")) for h in g.get("hooks") or [])]
    altri = [g for g in gruppi if g not in nostri]
    hooks["SessionEnd"] = altri + [voce_wipe(script, radice)]
    return dati


def applica(radice: Path, script: Path, verifica: bool) -> list[str]:
    azioni = []
    f = radice / "hooks.json"
    try:
        presenti = json.loads(f.read_text(encoding="utf-8-sig")) if f.is_file() else {}
    except ValueError:
        return [f"hooks.json non e' JSON valido, lasciato com'e': {f}"]
    voluti = unisci(presenti, script, radice)
    if voluti != presenti:
        azioni.append("hooks.json: hook SessionEnd del wipe " + ("da scrivere" if verifica else "scritto"))
        if not verifica:
            f.write_text(json.dumps(voluti, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    r = radice / "rules" / "template.rules"
    if not r.is_file() or r.read_text(encoding="utf-8") != REGOLE:
        azioni.append("rules/template.rules " + ("da scrivere" if verifica else "scritto"))
        if not verifica:
            r.parent.mkdir(parents=True, exist_ok=True)
            r.write_text(REGOLE, encoding="utf-8", newline="\n")
    return azioni


def autotest() -> int:
    esiti = []

    def caso(nome, ok, dettaglio=""):
        esiti.append(bool(ok))
        print(("ok    " if ok else "ROSSO ") + nome + ("" if ok else "  " + str(dettaglio)))

    with tempfile.TemporaryDirectory(prefix="codex-account-prova-") as tmp:
        radice = Path(tmp) / ".codex-account9"
        radice.mkdir()
        riserva = {"matcher": "^(.*spawn_agent|Agent)$", "hooks": [{"type": "command", "command": "python riserva-agenti.py hook"}]}
        (radice / "hooks.json").write_text(json.dumps({"hooks": {"PreToolUse": [riserva]}}), encoding="utf-8")
        (radice / "rules").mkdir()
        (radice / "rules" / "default.rules").write_text('prefix_rule(pattern=["git"], decision="allow")\n', encoding="utf-8")
        script = radice / "hooks" / NOME_SCRIPT
        caso("la verifica trova da fare e non scrive", applica(radice, script, True) and not (radice / "rules" / "template.rules").exists())
        caso("la prima corsa scrive", len(applica(radice, script, False)) == 2)
        scritto = json.loads((radice / "hooks.json").read_text(encoding="utf-8"))
        caso("il timeout dell'hook SessionEnd non supera i 3 secondi di Codex",
             all(h.get("timeout", 0) <= 3 for g in scritto["hooks"]["SessionEnd"] for h in g["hooks"]))
        foto = {p.name: p.read_bytes() for p in radice.rglob("*") if p.is_file()}
        caso("la seconda corsa non cambia niente", applica(radice, script, False) == [] and
             foto == {p.name: p.read_bytes() for p in radice.rglob("*") if p.is_file()})
        d = json.loads((radice / "hooks.json").read_text(encoding="utf-8"))
        caso("la riserva dei subagent resta", d["hooks"]["PreToolUse"] == [riserva])
        caso("c'e' una sola voce del wipe", len(d["hooks"]["SessionEnd"]) == 1 and NOME_SCRIPT in d["hooks"]["SessionEnd"][0]["hooks"][0]["command"])
        caso("default.rules, dove Codex registra le approvazioni, non si tocca",
             (radice / "rules" / "default.rules").read_text(encoding="utf-8").startswith("prefix_rule(pattern=[\"git\"]"))
        # un comando vecchio del wipe si sostituisce invece di sommarsi
        d["hooks"]["SessionEnd"][0]["hooks"][0]["command"] = "powershell -File vecchio/" + NOME_SCRIPT
        (radice / "hooks.json").write_text(json.dumps(d), encoding="utf-8")
        applica(radice, script, False)
        d = json.loads((radice / "hooks.json").read_text(encoding="utf-8"))
        caso("un wipe registrato con un comando vecchio si sostituisce", len(d["hooks"]["SessionEnd"]) == 1 and "vecchio" not in json.dumps(d))
        caso("il comando passa la radice in modo esplicito", radice.as_posix() in d["hooks"]["SessionEnd"][0]["hooks"][0]["command"])
    print("codex-account: %d prove, %d fallite" % (len(esiti), esiti.count(False)))
    return 1 if esiti.count(False) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radice", type=Path)
    ap.add_argument("--script", type=Path)
    ap.add_argument("--verifica", action="store_true")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args(argv)
    if a.autotest:
        return autotest()
    if not a.radice or not a.script:
        ap.error("servono --radice e --script")
    for riga in applica(a.radice, a.script, a.verifica):
        print(riga)
    return 0


if __name__ == "__main__":
    sys.exit(main())
