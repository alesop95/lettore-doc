#!/usr/bin/env python3
"""Ponte degli hook di progetto: Codex esegue gli stessi hook che Claude Code legge da `.claude/settings.json`.

Dal 2026-11-30, su direttiva del proprietario: ogni automazione del template deve comportarsi in
modo identico con Claude Code e con Codex. Claude Code legge gli hook di progetto da
`.claude/settings.json` e da `.claude/settings.local.json`; Codex 0.169 ha hook propri, con gli
stessi nomi di evento per la parte comune, ma li legge da `.codex/hooks.json` e chiede a una persona
di approvarli, con un'approvazione legata al testo del comando. Tradurre ogni hook di Claude in un
hook di Codex avrebbe due difetti: due elenchi da tenere uguali a mano, e una nuova approvazione a
ogni hook aggiunto. Per questo `.codex/hooks.json`, generato da `codex-parita.py`, contiene un solo
comando per evento, sempre lo stesso, che chiama questo ponte; il ponte rilegge a ogni scatto gli
hook di Claude per quell'evento e li esegue come li eseguirebbe Claude Code. La fonte resta una.

Che cosa fa il ponte per ciascun evento:

- `SessionStart`: crea lo scratchpad della sessione, che Codex non assegna, in
  `<temporanei>/codex/<progetto>/<sessione>/scratchpad`, e lo dichiara all'agente come fa Claude
  Code; poi esegue gli hook di Claude il cui `matcher` corrisponde alla sorgente
  (`startup`, `resume`, `clear`, `compact`; `fork` di Codex vale `resume`) e consegna a Codex la
  loro uscita come contesto aggiuntivo, come fa Claude Code. È anche la ripresa dopo un
  azzeramento o una compattazione, che in Codex scatta con la sorgente `clear` o `compact`.
- `PreToolUse`: applica i divieti di `permissions.deny` (Bash per prefisso di comando, Read, Edit
  e Write per percorso) a ogni chiamata di Codex, poi esegue gli hook `PreToolUse` di Claude con il
  nome dello strumento tradotto (shell diventa Bash, apply_patch Edit, spawn_agent Agent). Un
  diniego arriva a Codex come JSON sullo standard output, con uscita 0: su Windows l'uscita 2 si
  perde nella shell con cui Codex lancia il comando (prova dal vero del 2026-11-17, riserva-agenti).
- `PostToolUse`, `UserPromptSubmit`, `Stop`, `SubagentStart`, `SubagentStop`, `PreCompact`,
  `SessionEnd`: esegue gli hook di Claude dello stesso evento.

Limite dichiarato dei divieti: il ponte riconosce un percorso o un comando vietato quando compare
nel testo della chiamata. Un comando che costruisce il percorso a tempo di esecuzione, per esempio
concatenando stringhe, non si riconosce. È lo stesso limite che Claude Code dichiara per le regole
Read applicate ai comandi di shell; la protezione forte dei dati resta il fatto che non stiano nel
perimetro di lavoro.

Un ponte che si rompe non deve fermare il client: ogni errore si scrive sullo standard error e il
ponte esce con 0, che per Codex vuol dire «lascia passare».

    python .claude/templates/tools/codex-ponte.py <Evento>      (lo chiama Codex, JSON su stdin)
    python .claude/templates/tools/codex-ponte.py --autotest
"""

from __future__ import annotations

import concurrent.futures
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

EVENTI = ("SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse",
          "PreCompact", "Stop", "SubagentStart", "SubagentStop")
# Eventi la cui uscita Claude Code consegna al modello come contesto aggiuntivo.
CON_CONTESTO = ("SessionStart", "UserPromptSubmit", "PostToolUse", "SubagentStart")
SORGENTI = {"fork": "resume"}
TIMEOUT_PREDEFINITO = 60
WINDOWS = os.name == "nt"


# --- radice e configurazione --------------------------------------------------------------------

def radice_progetto(cwd: str | None) -> Path:
    """La cartella che contiene `.claude/settings.json` o `.git`, risalendo da cwd."""
    partenza = Path(cwd or os.getcwd()).resolve()
    # Ci si ferma prima del profilo utente: ~/.claude/settings.json e' la configurazione di account
    # di Claude Code, non quella di un progetto, e un ponte che la prendesse per tale eseguirebbe
    # in Codex gli hook di account in ogni cartella senza progetto (osservato il 2026-11-30).
    casa = Path.home().resolve()
    for d in (partenza, *partenza.parents):
        if d == casa:
            break
        if (d / ".claude" / "settings.json").is_file() or (d / ".git").exists():
            return d
    return partenza


def leggi_impostazioni(radice: Path) -> list[dict]:
    """settings.json e settings.local.json del progetto, nell'ordine in cui Claude Code li fonde."""
    fuori = []
    for nome in ("settings.json", "settings.local.json"):
        f = radice / ".claude" / nome
        if f.is_file():
            try:
                fuori.append(json.loads(f.read_text(encoding="utf-8-sig")))
            except ValueError as e:
                print(f"codex-ponte: {f} non e' JSON valido, ignorato: {e}", file=sys.stderr)
    return fuori


def hook_di(impostazioni: list[dict], evento: str) -> list[tuple[str, dict]]:
    """Le coppie (matcher, hook) di un evento, da tutti i file di impostazioni."""
    fuori = []
    for s in impostazioni:
        for gruppo in (s.get("hooks") or {}).get(evento) or []:
            matcher = gruppo.get("matcher") or ""
            for h in gruppo.get("hooks") or []:
                if h.get("type", "command") == "command" and h.get("command"):
                    fuori.append((matcher, h))
    return fuori


def divieti(impostazioni: list[dict]) -> list[str]:
    fuori = []
    for s in impostazioni:
        fuori += [str(v) for v in ((s.get("permissions") or {}).get("deny") or [])]
    return fuori


def corrisponde(matcher: str, valore: str) -> bool:
    if matcher in ("", "*"):
        return True
    try:
        return re.fullmatch(matcher, valore) is not None
    except re.error:
        return matcher == valore


# --- nomi degli strumenti -----------------------------------------------------------------------

def nome_claude(nome_codex: str) -> str:
    """Il nome con cui Claude Code chiamerebbe lo strumento che Codex sta per usare."""
    n = str(nome_codex or "")
    b = n.lower()
    if b.endswith("spawn_agent"):
        return "Agent"
    if b.endswith("apply_patch"):
        return "Edit"
    if any(b.endswith(s) for s in ("shell", "exec_command", "unified_exec", "local_shell", "shell_command")):
        return "Bash"
    if b.endswith("read_file") or b.endswith("view_image"):
        return "Read"
    return n


def testi(valore) -> list[str]:
    """Tutte le stringhe dentro l'ingresso di uno strumento, in profondità."""
    if isinstance(valore, str):
        return [valore]
    if isinstance(valore, list):
        if valore and all(isinstance(x, str) for x in valore):
            return [" ".join(valore), *valore]
        return [t for x in valore for t in testi(x)]
    if isinstance(valore, dict):
        return [t for x in valore.values() for t in testi(x)]
    return []


def comando_di(ingresso) -> str:
    if isinstance(ingresso, dict):
        for chiave in ("command", "cmd"):
            v = ingresso.get(chiave)
            if isinstance(v, list):
                return " ".join(str(x) for x in v)
            if isinstance(v, str):
                return v
    return ""


# --- divieti ------------------------------------------------------------------------------------

RE_REGOLA = re.compile(r"^(\w+)\((.*)\)$", re.S)


def segmenti(comando: str) -> list[str]:
    parti = re.split(r"&&|\|\||[;|\n]|\s-Command\s+|\s-c\s+", comando)
    fuori = []
    for p in parti:
        p = p.strip().lstrip("&").strip().strip("'\"").strip()
        if p:
            fuori.append(p)
    return fuori


def vieta_comando(prefisso: str, comando: str) -> bool:
    esatto = not prefisso.endswith(":*")
    prefisso = prefisso[:-2] if not esatto else prefisso
    prefisso = " ".join(prefisso.split())
    for s in segmenti(comando):
        s = " ".join(s.split())
        if esatto and s == prefisso:
            return True
        if not esatto and (s == prefisso or s.startswith(prefisso + " ") or (prefisso.endswith(" ") and s.startswith(prefisso))):
            return True
    return False


def glob_a_regex(schema: str) -> str:
    out, i = "", 0
    while i < len(schema):
        if schema.startswith("**/", i):
            out += r"(?:.*/)?"
            i += 3
        elif schema.startswith("**", i):
            out += ".*"
            i += 2
        elif schema[i] == "*":
            out += "[^/]*"
            i += 1
        elif schema[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(schema[i])
            i += 1
    return out


def norm(p: str) -> str:
    p = p.replace("\\", "/")
    return p.lower() if WINDOWS else p


def vieta_percorso(schema: str, percorso: Path, radice: Path) -> bool:
    """Lo schema di una regola Read/Edit/Write di Claude Code applicato a un percorso assoluto."""
    s = schema.strip()
    if s.startswith("//"):
        # assoluto dalla radice del filesystem; su Windows //c/percorso vale c:/percorso
        assoluto = s[1:]
        m = re.match(r"^/([a-zA-Z])/(.*)$", assoluto)
        if WINDOWS and m:
            assoluto = m.group(1) + ":/" + m.group(2)
        return re.fullmatch(glob_a_regex(norm(assoluto)), norm(str(percorso))) is not None
    if s.startswith("~/"):
        schema_assoluto = norm(str(Path.home())) + "/" + norm(s[2:])
        return re.fullmatch(glob_a_regex(schema_assoluto), norm(str(percorso))) is not None
    try:
        rel = norm(str(percorso.resolve().relative_to(radice.resolve())))
    except ValueError:
        return False
    s = norm(s[2:] if s.startswith("./") else s)
    if s.startswith("/"):
        return re.fullmatch(glob_a_regex(s[1:]), rel) is not None
    if "/" not in s.rstrip("/"):
        # come in gitignore: uno schema senza barre vale a qualunque profondità
        return re.fullmatch(r"(?:.*/)?" + glob_a_regex(s) + r"(?:/.*)?", rel) is not None
    return re.fullmatch(glob_a_regex(s) + r"(?:/.*)?", rel) is not None


RE_PERCORSO_PATCH = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$", re.M)


def percorsi_citati(testo: str, cwd: Path) -> list[Path]:
    candidati = set(RE_PERCORSO_PATCH.findall(testo))
    for t in re.split(r"[\s<>|;&()=,]+", testo):
        t = t.strip("'\"`")
        if t and not t.startswith("-") and not re.fullmatch(r"[\w.]+:/*", t):
            candidati.add(t)
    fuori = []
    for c in candidati:
        c = c.strip()
        if not c or len(c) > 400:
            continue
        p = Path(os.path.expanduser(c))
        fuori.append(p if p.is_absolute() else (cwd / p))
    return fuori


def decidi_divieti(regole: list[str], nome: str, ingresso, cwd: Path, radice: Path) -> str:
    """Il motivo del diniego, o una stringa vuota se nessuna regola vieta la chiamata."""
    claude = nome_claude(nome)
    tutto = "\n".join(testi(ingresso))
    comando = comando_di(ingresso)
    percorsi = None
    for regola in regole:
        m = RE_REGOLA.match(regola.strip())
        if not m:
            continue
        tipo, arg = m.group(1), m.group(2)
        if tipo == "Bash":
            if claude == "Bash" and vieta_comando(arg, comando or tutto):
                return f"vietato da permissions.deny di .claude/settings.json: {regola}"
        elif tipo in ("Read", "Edit", "Write"):
            if tipo != "Read" and claude not in ("Edit", "Bash"):
                continue
            if percorsi is None:
                percorsi = percorsi_citati(tutto, cwd)
            for p in percorsi:
                if vieta_percorso(arg, p, radice):
                    return f"vietato da permissions.deny di .claude/settings.json: {regola} ({p})"
        elif tipo == claude and not arg:
            return f"vietato da permissions.deny di .claude/settings.json: {regola}"
    return ""


# --- esecuzione degli hook di Claude ------------------------------------------------------------

def trova_bash() -> str | None:
    """Git Bash su Windows, come Claude Code; mai il bash di WSL in System32."""
    scelto = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if scelto and Path(scelto).is_file():
        return scelto
    if WINDOWS:
        git = shutil.which("git")
        candidati = []
        if git:
            g = Path(git).resolve()
            for su in (g.parent.parent, g.parent.parent.parent):
                candidati.append(su / "bin" / "bash.exe")
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                candidati += [Path(base) / "Git" / "bin" / "bash.exe", Path(base) / "Programs" / "Git" / "bin" / "bash.exe"]
        for c in candidati:
            if c.is_file():
                return str(c)
        b = shutil.which("bash")
        return b if b and "system32" not in b.lower() else None
    return shutil.which("bash") or shutil.which("sh")


def esegui(hook: dict, radice: Path, entrata: dict, bash: str | None) -> tuple[int, str, str]:
    if not bash:
        return 0, "", "codex-ponte: bash non trovato, hook non eseguito: " + hook["command"]
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(radice), CODEX_PONTE="1")
    try:
        r = subprocess.run([bash, "-c", hook["command"]], cwd=str(radice), env=env,
                           input=json.dumps(entrata, ensure_ascii=False).encode("utf-8"),
                           capture_output=True, timeout=float(hook.get("timeout") or TIMEOUT_PREDEFINITO))
    except subprocess.TimeoutExpired:
        return 0, "", "codex-ponte: hook oltre il tempo massimo: " + hook["command"]
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def interpreta(codice: int, uscita: str, errore: str) -> tuple[str | None, str]:
    """(motivo del diniego o None, contesto da consegnare) dall'esito di un hook di Claude."""
    testo = uscita.strip()
    if codice == 2:
        return (errore.strip() or "negato da un hook di progetto"), ""
    if testo.startswith("{"):
        try:
            d = json.loads(testo)
            spec = d.get("hookSpecificOutput") or {}
            if spec.get("permissionDecision") == "deny" or d.get("decision") == "block":
                return (spec.get("permissionDecisionReason") or d.get("reason") or "negato da un hook di progetto"), ""
            return None, str(spec.get("additionalContext") or d.get("systemMessage") or "")
        except ValueError:
            pass
    return None, testo


def ponte(evento: str, entrata: dict, bash: str | None = None, esegui_hook=esegui) -> dict | None:
    """La risposta da scrivere per Codex, o None se non c'è niente da dire."""
    radice = radice_progetto(entrata.get("cwd"))
    impostazioni = leggi_impostazioni(radice)
    nome = str(entrata.get("tool_name") or "")
    if evento == "PreToolUse":
        motivo = decidi_divieti(divieti(impostazioni), nome, entrata.get("tool_input"),
                                Path(entrata.get("cwd") or radice), radice)
        if motivo:
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": motivo}}
    valore = ""
    if evento == "SessionStart":
        valore = SORGENTI.get(str(entrata.get("source") or "startup"), str(entrata.get("source") or "startup"))
    elif evento in ("PreToolUse", "PostToolUse"):
        valore = nome_claude(nome)
    scelti = [h for m, h in hook_di(impostazioni, evento) if corrisponde(m, valore)]
    contesti = []
    if evento == "SessionStart":
        try:
            riga = scratchpad(entrata, radice)
        except OSError as e:
            riga = ""
            print(f"codex-ponte: scratchpad non creato: {e}", file=sys.stderr)
        if riga:
            contesti.append(riga)
        if valore in ("startup", "resume"):
            iscrizione = posta(entrata, radice)
            if iscrizione:
                contesti.append(iscrizione)
    if not scelti:
        return {"hookSpecificOutput": {"hookEventName": evento, "additionalContext": contesti[0]}} if contesti else None
    adattata = dict(entrata, hook_event_name=evento, cwd=str(entrata.get("cwd") or radice))
    if evento == "SessionStart":
        adattata["source"] = valore
    if evento in ("PreToolUse", "PostToolUse"):
        adattata["tool_name"] = valore
        if valore == "Bash":
            adattata["tool_input"] = {"command": comando_di(entrata.get("tool_input")) or "\n".join(testi(entrata.get("tool_input")))}
    bash = bash if bash is not None else trova_bash()
    # Claude Code esegue in parallelo gli hook di uno stesso evento: si fa lo stesso.
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(scelti))) as pool:
        esiti = list(pool.map(lambda h: esegui_hook(h, radice, adattata, bash), scelti))
    for codice, uscita, errore in esiti:
        if errore.strip():
            sys.stderr.write(errore)
        motivo, contesto = interpreta(codice, uscita, errore)
        if motivo and evento == "PreToolUse":
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": motivo}}
        if contesto:
            contesti.append(contesto)
    if contesti and evento in CON_CONTESTO:
        return {"hookSpecificOutput": {"hookEventName": evento, "additionalContext": "\n\n".join(contesti)}}
    return None


def posta(entrata: dict, radice: Path) -> str:
    """Iscrive la sessione Codex alla cassetta fra sessioni, come l'hook di account fa per Claude Code.

    Dal 2026-12-07: una sessione aperta da VS Code non passa dal comando di avvio e restava fuori
    dalla cassetta. Lo strumento e' lo stesso per i due client; il congedo in Codex non passa da
    SessionEnd, che richiederebbe una nuova approvazione degli hook in ogni progetto, ma dalla fine
    del processo, che la pulizia della cassetta riconosce dal PID."""
    strumento = radice / ".claude" / "templates" / "agenti-terminale" / "tools" / "posta-hook.py"
    if not strumento.is_file():
        return ""
    try:
        import importlib.util
        s = importlib.util.spec_from_file_location("posta_hook", strumento)
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m.apertura(dict(entrata, cwd=str(entrata.get("cwd") or radice)), m.radice_posta(),
                          env=dict(os.environ, CODEX_PONTE="1"))
    except Exception as e:  # noqa: BLE001 - la cassetta e' accessoria, il ponte non si ferma
        print(f"codex-ponte: cassetta non disponibile: {e}", file=sys.stderr)
        return ""


def scratchpad(entrata: dict, radice: Path) -> str:
    """Crea lo scratchpad della sessione e restituisce la riga che lo dichiara all'agente."""
    sessione = re.sub(r"[^A-Za-z0-9_-]", "", str(entrata.get("session_id") or ""))
    if not sessione:
        return ""
    progetto = re.sub(r"[^A-Za-z0-9_-]", "-", radice.name) or "progetto"
    sp = Path(tempfile.gettempdir()) / "codex" / progetto / sessione / "scratchpad"
    sp.mkdir(parents=True, exist_ok=True)
    return (f"Scratchpad di questa sessione: {sp}. Usalo per ogni file temporaneo (risultati intermedi, "
            "script, uscite che non appartengono al progetto) invece di /tmp o di cartelle del progetto, e "
            "togli cio' che hai prodotto appena il lavoro che lo ha prodotto e' finito, con "
            f"`python .claude/templates/tools/pulisci-scratchpad.py <percorso dentro {sp}>`, che accetta solo "
            "percorsi di uno scratchpad. Il wipe di fine sessione dell'account toglie la cartella dopo l'uscita.")


# --- prove --------------------------------------------------------------------------------------

def autotest() -> int:
    esiti = []

    def caso(nome, ok, dettaglio=""):
        esiti.append(bool(ok))
        print(("ok    " if ok else "ROSSO ") + nome + ("" if ok else "  " + str(dettaglio)))

    with tempfile.TemporaryDirectory(prefix="codex-ponte-prova-") as tmp:
        r = Path(tmp) / "progetto"
        (r / ".claude").mkdir(parents=True)
        (r / "dati").mkdir()
        (r / ".claude" / "settings.json").write_text(json.dumps({
            "permissions": {"deny": ["Bash(git commit:*)", "Bash(rm -rf:*)", "Read(.env)", "Read(.env.*)",
                                     "Read(dati/**)", "Read(**/*.duckdb)"]},
            "hooks": {
                "SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "echo avvio"}]},
                                 {"matcher": "clear|compact", "hooks": [{"type": "command", "command": "echo ripresa"}]}],
                "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "nega"}]}],
            }}), encoding="utf-8")
        (r / ".claude" / "settings.local.json").write_text(json.dumps({
            "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo locale"}]}]}}), encoding="utf-8")
        chiamati = []

        def finto(h, radice, entrata, bash):
            chiamati.append((h["command"], entrata.get("source"), entrata.get("tool_name"), str(radice)))
            if h["command"] == "nega" and "vietato" in json.dumps(entrata.get("tool_input")):
                return 2, "", "vietato dall'hook"
            return 0, h["command"].replace("echo ", "") + "\n", ""

        sotto = r / "dati"
        out = ponte("SessionStart", {"cwd": str(sotto), "source": "startup"}, "bash", finto)
        ctx = (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
        caso("all'avvio girano gli hook startup e quelli senza matcher, non la ripresa",
             "avvio" in ctx and "locale" in ctx and "ripresa" not in ctx, ctx)
        caso("la radice si trova risalendo dalla cartella di lavoro", chiamati and chiamati[0][3] == str(r.resolve()), chiamati)
        chiamati.clear()
        out = ponte("SessionStart", {"cwd": str(r), "source": "compact"}, "bash", finto)
        ctx = (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
        caso("dopo una compattazione gira la ripresa, come il matcher clear|compact di Claude", "ripresa" in ctx and "avvio" not in ctx, ctx)
        out = ponte("SessionStart", {"cwd": str(r), "source": "fork"}, "bash", finto)
        caso("fork di Codex vale resume e non riapre l'avvio", "avvio" not in json.dumps(out), out)

        def nega(nome, ingresso):
            o = ponte("PreToolUse", {"cwd": str(r), "tool_name": nome, "tool_input": ingresso}, "bash", finto) or {}
            return o.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

        caso("git commit dalla shell di Codex è negato", nega("collaborationshell", {"command": ["git", "commit", "-m", "x"]}))
        caso("git commit dentro una catena è negato", nega("exec_command", {"cmd": "git add . && git commit -m x"}))
        caso("git commit dentro powershell -Command è negato", nega("shell", {"command": ["powershell.exe", "-Command", "git commit -m x"]}))
        caso("git status passa", not nega("shell", {"command": ["git", "status"]}))
        caso("la lettura di .env è negata", nega("shell", {"command": "cat .env"}))
        caso("la lettura di .env.local è negata", nega("shell", {"command": "Get-Content .env.local"}))
        caso("un file sotto dati/ è negato anche per percorso assoluto", nega("shell", {"command": f"type \"{r / 'dati' / 'a.csv'}\""}))
        caso("un .duckdb a qualunque profondità è negato", nega("shell", {"command": "python -c x sotto/cartella/base.duckdb"}))
        caso("una patch su un file vietato è negata", nega("apply_patch", {"input": "*** Begin Patch\n*** Update File: .env\n@@\n-a\n+b\n*** End Patch"}))
        caso("un file qualunque passa", not nega("shell", {"command": "cat README.md"}))
        caso("un hook PreToolUse di Claude che esce con 2 nega anche in Codex", nega("shell", {"command": "echo vietato"}))
        caso("un hook PreToolUse sul Bash non scatta su altri strumenti", not nega("web_search", {"query": "vietato"}))
        sid = "prova-" + os.urandom(4).hex()
        out = ponte("SessionStart", {"cwd": str(r), "source": "startup", "session_id": sid}, "bash", finto)
        sp = Path(tempfile.gettempdir()) / "codex" / "progetto" / sid / "scratchpad"
        ctx = (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
        caso("all'avvio nasce lo scratchpad della sessione e l'agente lo riceve", sp.is_dir() and str(sp) in ctx, ctx[:200])
        pulisci = Path(__file__).with_name("pulisci-scratchpad.py")
        if pulisci.is_file():
            (sp / "temporaneo.txt").write_text("x", encoding="utf-8")
            esito = subprocess.run([sys.executable, str(pulisci), str(sp / "temporaneo.txt")], capture_output=True)
            caso("pulisci-scratchpad accetta lo scratchpad di Codex", esito.returncode == 0 and not (sp / "temporaneo.txt").exists(), esito.stderr)
        shutil.rmtree(sp.parent.parent, ignore_errors=True)
        vuoto = Path(tmp) / "senza-hook"
        vuoto.mkdir()
        out = ponte("SessionStart", {"cwd": str(vuoto), "source": "startup", "session_id": sid}, "bash", finto)
        caso("lo scratchpad si dichiara anche in un progetto senza hook", "Scratchpad" in json.dumps(out))
        # i temporanei stanno sotto il profilo, dove ~/.claude/settings.json e' la configurazione di
        # account: prima della correzione la radice risaliva fin li'
        caso("una cartella senza progetto non prende per suo il profilo utente", radice_progetto(str(vuoto)) == vuoto.resolve(),
             radice_progetto(str(vuoto)))
        shutil.rmtree(Path(tempfile.gettempdir()) / "codex" / "senza-hook", ignore_errors=True)
        caso("i nomi degli strumenti si traducono", nome_claude("collaborationspawn_agent") == "Agent" and nome_claude("apply_patch") == "Edit")
        caso("senza hook né divieti il ponte tace", ponte("Stop", {"cwd": str(r)}, "bash", finto) is None)
        guasto = Path(tmp) / "guasto"
        (guasto / ".claude").mkdir(parents=True)
        (guasto / ".claude" / "settings.json").write_text("{non json", encoding="utf-8")
        caso("un settings.json rotto non rompe il ponte", ponte("SessionStart", {"cwd": str(guasto), "source": "startup"}, "bash", finto) is None)
        caso("un'uscita JSON di Claude porta il suo additionalContext",
             interpreta(0, json.dumps({"hookSpecificOutput": {"additionalContext": "x"}}), "") == (None, "x"))
        b = trova_bash()
        caso("su Windows non si sceglie il bash di WSL", not b or "system32" not in b.lower(), b)
        if b:
            vero = esegui({"command": "echo \"$CLAUDE_PROJECT_DIR\""}, r, {}, b)
            caso("un hook vero riceve CLAUDE_PROJECT_DIR", vero[0] == 0 and Path(vero[1].strip()).name == "progetto", vero)
    print("codex-ponte: %d prove, %d fallite" % (len(esiti), esiti.count(False)))
    return 1 if esiti.count(False) else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--autotest"]:
        return autotest()
    if not argv or argv[0] not in EVENTI:
        print(__doc__)
        return 0
    try:
        grezzo = sys.stdin.buffer.read().decode("utf-8-sig", "replace") if not sys.stdin.isatty() else ""
        entrata = json.loads(grezzo) if grezzo.strip() else {}
        risposta = ponte(argv[0], entrata)
        if risposta:
            # ASCII puro: su Windows lo standard output di Python non e' UTF-8 quando e' una pipe
            sys.stdout.buffer.write(json.dumps(risposta, ensure_ascii=True).encode("ascii"))
    except Exception as e:  # un ponte guasto lascia passare, come un hook guasto in Claude Code
        print(f"codex-ponte: {type(e).__name__}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
