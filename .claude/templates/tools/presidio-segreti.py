#!/usr/bin/env python3
"""Presidio dei segreti: gitleaks più regole per forma sulla prosa, prima di ogni commit.

Perché esiste. Il 2026-12-04, sull'intera storia di trentotto repository di un proprietario,
gitleaks e uno scanner scritto a mano per forma hanno trovato insiemi diversi, e nessuno dei due
bastava da solo: gitleaks riconosce chiavi e token con un formato riconoscibile, ma non una
credenziale scritta in prosa nella forma «si accede con utente e password», che era proprio il
caso che aveva portato una credenziale di un servizio in un repository pubblico. Il presidio li
combina: le regole di gitleaks, le regole per forma di questo file e un elenco locale di eccezioni
accertate (docs/filone-cybersecurity-censimento.md, famiglia dei segreti nei repository).

    python presidio-segreti.py --stage          file in stage: lo lancia chiudi fra stage e commit
    python presidio-segreti.py --storia         tutta la storia raggiungibile, a richiesta
    python presidio-segreti.py --programma      solo la presenza di gitleaks (chiudi -SoloControlli)
    python presidio-segreti.py --autotest
    python presidio-segreti.py --impronta REGOLA VALORE   riga da aggiungere alle eccezioni

Regole di uso, tutte vincolanti. Esce con 1 su un riscontro e con 2 se gitleaks manca: un presidio
che salta in silenzio quando il programma non c'è promette una protezione che non dà. La
configurazione di gitleaks è quella del progetto, `.gitleaks.toml` nella radice se esiste, mai
una globale: le variabili GITLEAKS_CONFIG e GITLEAKS_CONFIG_TOML si tolgono dall'ambiente, perché
su una postazione con progetti di contesti diversi farebbero leggere a un progetto le regole di un
altro. gitleaks gira con --redact e scrive il rapporto in `_notes/sicurezza/`, livello privato, e
nessun valore trovato compare nell'uscita: si stampano regola, file, riga e impronta.

Le eccezioni stanno nel livello privato. Per gitleaks, `_notes/sicurezza/gitleaksignore`, nel
formato nativo (un Fingerprint per riga, quello che il rapporto riporta). Per le regole per forma,
`_notes/sicurezza/segreti-eccezioni.txt`, una impronta per riga con un commento dopo #: l'impronta
è lo sha256 di regola e valore, quindi resta valida se la riga si sposta e non rivela il valore.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PRIVATO = Path("_notes") / "sicurezza"
ECCEZIONI = PRIVATO / "segreti-eccezioni.txt"
IGNORA_GITLEAKS = PRIVATO / "gitleaksignore"

PAROLA_SEGRETO = (r"(?:password|passwd|pwd|passphrase|parola\s+d['\u2019]ordine|client[_\s-]?secret"
                  r"|secret|segreto|token|api[_\s-]?key|chiave\s+api)")
VALORE = r"[\"'`]?(?P<v>[^\s\"'`,;<>()\[\]{}]{%d,})"
REGOLE = (
    # password: Abc123!  /  token = ...  /  la password è Abc123
    ("assegnazione", re.compile(r"(?i)\b" + PAROLA_SEGRETO + r"\b[\"'`]?\s*(?::|=>?|\bè\b|\be'|\bis\b|\bvale\b)\s*"
                                + VALORE % 6)),
    # si accede con utente admin e password Abc123
    ("coppia-in-prosa", re.compile(r"(?i)\b(?:utente|user(?:name)?|login)\s+[\"'`]?[^\s\"'`,;]{3,}[\"'`]?\s+"
                                   r"(?:e|and|con|with|/)\s+(?:la\s+|password\s*:\s*)?(?:password|pwd|parola\s+d['\u2019]ordine)\s+"
                                   + VALORE % 4)),
    # https://utente:segreto@host
    ("url-con-credenziali", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s:/@]+:(?P<v>[^\s@/]{3,})@")),
)
SEGNAPOSTO = re.compile(r"(?i)^[<$%{*]|^(x+|\*+|\.+)$|esempio|example|placeholder|segnaposto|changeme|"
                        r"redacted|dummy|fake|finto|your[_-]|tuo[_-]|xxx|\.\.\.|getenv|environ|process\.env|"
                        r"^(none|null|true|false|undefined)$")


IDENTIFICATORE = re.compile(r"^(?:[A-Za-z_$][A-Za-z_$]*(?:[.-][A-Za-z_$][A-Za-z_$]*)*|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"
                            r"|[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+)$")


def e_valore_vero(v: str, regola: str, tra_apici: bool = True) -> bool:
    """Una parola italiana o inglese tutta minuscola è prosa, non un segreto: si chiede una cifra, un
    simbolo o maiuscole e minuscole insieme. Il costo dichiarato è che una password fatta di sole
    lettere minuscole sfugge; la coprono le regole di gitleaks per entropia quando è lunga."""
    v = v.rstrip(".:")
    if len(v) < 3 or SEGNAPOSTO.search(v):
        return False
    if regola == "url-con-credenziali":
        # PASSWORD, [PASSWORD]: un segnaposto scritto in maiuscolo dentro un indirizzo di esempio.
        return not re.match(r"^[\[<$%{]|^[A-Z_]+$", v)
    v = v.rstrip("!?")
    # Un valore senza apici fatto di sole lettere e trattini bassi è il nome di una variabile, come
    # password = readPassword o E2E_PASSWORD: misurato il 2026-12-09 sulla storia di un progetto
    # applicativo, erano la metà dei riscontri, tutti falsi.
    if not tra_apici and IDENTIFICATORE.match(v):
        return False
    return bool(re.search(r"[0-9]", v) or re.search(r"[^A-Za-z0-9]", v) or (v != v.lower() and v != v.upper()))


def impronta(regola: str, valore: str) -> str:
    return hashlib.sha256((regola + "\0" + valore.rstrip(".:")).encode("utf-8")).hexdigest()[:16]


def eccezioni(radice: Path) -> set[str]:
    f = radice / ECCEZIONI
    if not f.is_file():
        return set()
    return {r.split("#", 1)[0].strip() for r in f.read_text(encoding="utf-8").splitlines() if r.split("#", 1)[0].strip()}


def trova_gitleaks(esplicito: str | None = None) -> str | None:
    if esplicito:
        return esplicito if Path(esplicito).is_file() else None
    p = shutil.which("gitleaks")
    if p:
        return p
    # winget mette il collegamento qui, e un terminale aperto prima dell'installazione non lo vede.
    locale = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "gitleaks.exe"
    return str(locale) if os.environ.get("LOCALAPPDATA") and locale.is_file() else None


def righe_aggiunte(radice: Path, storia: bool):
    """(file, riga) per ogni riga aggiunta: in stage, oppure in tutta la storia raggiungibile."""
    base = ["git", "-C", str(radice), "-c", "core.quotepath=off"]
    cmd = base + (["log", "--all", "-p", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--format=%x00%h"]
                  if storia else ["diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--no-textconv"])
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise SystemExit("presidio-segreti: git non leggibile in %s" % radice)
    nome, commit = None, ""
    for grezza in p.stdout.split(b"\n"):
        riga = grezza.decode("utf-8", "replace")
        if riga.startswith("\0"):
            commit = riga[1:]
        elif riga.startswith("+++ "):
            nome = None if riga == "+++ /dev/null" else riga[6:] if riga.startswith("+++ b/") else riga[4:]
        elif riga.startswith("+") and nome:
            yield (nome + ("@" + commit if commit else "")), riga[1:]


def forme(radice: Path, storia: bool) -> list[tuple[str, str, str]]:
    accettate = eccezioni(radice)
    trovati = []
    for dove, testo in righe_aggiunte(radice, storia):
        for regola, espr in REGOLE:
            for m in espr.finditer(testo):
                v = m.group("v")
                tra_apici = m.start("v") > 0 and testo[m.start("v") - 1] in "\"'`"
                if e_valore_vero(v, regola, tra_apici) and impronta(regola, v) not in accettate:
                    trovati.append((regola, dove, impronta(regola, v)))
    return trovati


def gitleaks(radice: Path, storia: bool, programma: str) -> tuple[int, list[dict]]:
    PRIV = radice / PRIVATO
    PRIV.mkdir(parents=True, exist_ok=True)
    rapporto = PRIV / ("gitleaks-storia.json" if storia else "gitleaks-stage.json")
    cmd = [programma, "git", "--no-banner", "--redact", "--log-level", "error",
           "--report-format", "json", "--report-path", str(rapporto)]
    if not storia:
        cmd += ["--pre-commit", "--staged"]
    if (radice / ".gitleaks.toml").is_file():
        cmd += ["--config", str(radice / ".gitleaks.toml")]
    # Senza un file di eccezioni si punta comunque al livello privato, così gitleaks non legge un
    # .gitleaksignore della cartella corrente che appartiene a un altro progetto.
    cmd += ["--gitleaks-ignore-path", str(radice / IGNORA_GITLEAKS if (radice / IGNORA_GITLEAKS).is_file() else PRIV)]
    cmd.append(str(radice))
    ambiente = {k: v for k, v in os.environ.items() if k not in ("GITLEAKS_CONFIG", "GITLEAKS_CONFIG_TOML")}
    p = subprocess.run(cmd, capture_output=True, env=ambiente, cwd=str(radice))
    if p.returncode not in (0, 1):
        raise SystemExit("presidio-segreti: gitleaks ha risposto %d: %s" % (
            p.returncode, p.stderr.decode("utf-8", "replace").strip()[:300]))
    try:
        dati = json.loads(rapporto.read_text(encoding="utf-8") or "[]")
    except (OSError, ValueError):
        dati = []
    return p.returncode, dati


def esegui(radice: Path, storia: bool, programma_esplicito: str | None = None) -> int:
    programma = trova_gitleaks(programma_esplicito)
    if not programma:
        print("presidio-segreti: gitleaks non trovato. Installarlo (Windows: winget install Gitleaks.Gitleaks;"
              " macOS: brew install gitleaks; Linux: il pacchetto della distribuzione o il rilascio su GitHub)"
              " e riaprire il terminale. Senza il programma il commit si ferma.")
        return 2
    _, dati = gitleaks(radice, storia, programma)
    for d in dati:
        print("   gitleaks  %s  %s:%s  impronta %s" % (d.get("RuleID"), d.get("File"), d.get("StartLine"),
                                                     d.get("Fingerprint")))
    trovati = forme(radice, storia)
    for regola, dove, imp in trovati:
        print("   forma     %s  %s  impronta %s" % (regola, dove, imp))
    totale = len(dati) + len(trovati)
    if totale:
        print("presidio-segreti: %d riscontri. Se il valore è vero: toglierlo, ruotarlo e, se era già stato"
              " spinto, pianificare la riscrittura della storia. Se è un falso positivo accertato: aggiungere"
              " l'impronta a %s (forma) o a %s (gitleaks)." % (totale, ECCEZIONI.as_posix(), IGNORA_GITLEAKS.as_posix()))
        return 1
    print("presidio-segreti: nessun segreto %s (gitleaks e regole per forma)" % ("nella storia" if storia else "in stage"))
    return 0


def autotest() -> int:
    import random
    import string
    programma = trova_gitleaks()
    if not programma:
        print("autotest: gitleaks non trovato")
        return 2
    r = random.Random(7)
    # I valori di prova si compongono qui e non stanno scritti nel file, che altrimenti farebbe
    # scattare gitleaks sul template stesso.
    pat = "gh" + "p_" + "".join(r.choice(string.ascii_letters + string.digits) for _ in range(36))
    pw = "Pr0va" + "-" + "".join(r.choice(string.ascii_letters + string.digits) for _ in range(8))
    errori = []
    with tempfile.TemporaryDirectory() as t:
        radice = Path(t)

        def g(*a):
            subprocess.run(["git", "-C", t, *a], check=True, capture_output=True)
        g("init", "-q")
        g("config", "user.name", "prova")
        g("config", "user.email", "prova@example.invalid")
        (radice / "codice.py").write_text("TOKEN = '%s'\n" % pat, encoding="utf-8")
        (radice / "note.md").write_text(
            "Si accede con utente amministratore e password %s.\npassword: %s\npassword: <segnaposto>\n"
            "la password è segreta\nusa il token = os.environ\npassword = readPassword\nPASSWORD: E2E_PASSWORD\n" %(pw, pw + "x"), encoding="utf-8")
        g("add", "-A")
        _, dati = gitleaks(radice, False, programma)
        if not dati:
            errori.append("gitleaks non ha visto il token in stage")
        f = forme(radice, False)
        attese = [("assegnazione", "codice.py"), ("assegnazione", "note.md"), ("coppia-in-prosa", "note.md")]
        if sorted((x[0], x[1]) for x in f) != attese:
            errori.append("regole per forma: attese %s, avute %s" % (attese, sorted((x[0], x[1]) for x in f)))
        if esegui(radice, False) != 1:
            errori.append("con riscontri l'uscita non è 1")
        (radice / ECCEZIONI).write_text("".join("%s  # prova\n" % x[2] for x in f), encoding="utf-8")
        (radice / IGNORA_GITLEAKS).write_text("".join("%s\n" % d["Fingerprint"] for d in dati), encoding="utf-8")
        if esegui(radice, False) != 0:
            errori.append("le eccezioni accertate non hanno tolto i riscontri")
        if esegui(radice, False, str(radice / "manca.exe")) != 2:
            errori.append("gitleaks assente non dà 2")
        g("commit", "-q", "-m", "prova")
        (radice / ECCEZIONI).unlink()
        if not any(x[0] == "coppia-in-prosa" for x in forme(radice, True)):
            errori.append("la storia non è stata letta")
        for d in json.loads((radice / PRIVATO / "gitleaks-stage.json").read_text(encoding="utf-8") or "[]"):
            if pat in json.dumps(d):
                errori.append("il rapporto contiene il valore: --redact non ha funzionato")
    for e in errori:
        print("autotest: " + e)
    if not errori:
        print("autotest: gitleaks in stage, tre forme, due segnaposto e due nomi di variabile, eccezioni, programma assente, storia, rapporto senza valori")
    return 1 if errori else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--autotest"]:
        return autotest()
    if argv[:1] == ["--impronta"] and len(argv) == 3:
        print("%s  # %s" % (impronta(argv[1], argv[2]), argv[1]))
        return 0
    radice = Path(argv[argv.index("--radice") + 1]) if "--radice" in argv else Path.cwd()
    if "--programma" in argv:
        p = trova_gitleaks()
        print("presidio-segreti: gitleaks %s" % ("presente" if p else "ASSENTE: winget install Gitleaks.Gitleaks"))
        return 0 if p else 2
    if "--stage" in argv or "--storia" in argv:
        return esegui(radice.resolve(), "--storia" in argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
