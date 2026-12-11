#!/usr/bin/env python3
"""Iscrive e congeda la sessione nella cassetta comune dagli hook di sessione, per entrambi i client.

Perche' esiste. Fino al 2026-12-07 una sessione si iscriveva alla cassetta solo se partiva dai
comandi di avvio da terminale (Avvia-Claude.ps1, Avvia-Codex.ps1, attraverso Posta-Sessioni.ps1).
Una sessione aperta dall'estensione di VS Code, di Claude Code o di Codex, non passa da li' e
restava fuori senza che niente lo dicesse: quel giorno una sessione Codex aperta da VS Code su un
progetto non risultava fra i partecipanti, e un'altra sessione non ha potuto consegnarle lavoro.
L'hook di apertura sessione parte in ogni caso; in Codex lo esegue il ponte (codex-ponte.py).

    python posta-hook.py apertura      (hook SessionStart, JSON dell'evento su stdin)
    python posta-hook.py chiusura      (hook SessionEnd)
    python posta-hook.py --autotest

Regole. Se il comando di avvio ha gia' iscritto la sessione (PROJECT_AGENT_MAILBOX_ID nell'ambiente)
non fa niente. Fuori da un progetto del template non scrive niente, come il comando di avvio. Il
nome del partecipante si ricava dall'identificativo della sessione, quindi una ripresa o una
compattazione non creano un secondo partecipante. Il PID registrato e' quello del processo del
client, cercato risalendo i processi padre; se non si trova si registra senza PID, e la voce la
chiude il congedo all'uscita o la scopa per eta'. Non fallisce mai: la cassetta e' un servizio
accessorio, e un hook che si rompe non deve fermare la sessione.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
CLIENT = {"claude": ("claude.exe", "claude", "node.exe", "node"), "codex": ("codex.exe", "codex")}


def cassetta():
    s = importlib.util.spec_from_file_location("posta_sessioni", QUI / "posta-sessioni.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def radice_posta() -> Path:
    if os.environ.get("PROJECT_AGENT_MAILBOX_ROOT"):
        return Path(os.environ["PROJECT_AGENT_MAILBOX_ROOT"])
    base = os.environ.get("ProgramData") or os.environ.get("PROGRAMDATA") or "/var/tmp"
    return Path(base) / "agenti-posta"


def agente() -> str:
    return "codex" if os.environ.get("CODEX_PONTE") == "1" else "claude"


def account(env=os.environ) -> str:
    for var in ("CODEX_HOME", "CLAUDE_CONFIG_DIR"):
        m = re.search(r"account(\d+)", Path(env.get(var, "")).name)
        if m:
            return m.group(1)
    return "0"


def nome_partecipante(ag: str, acc: str, sessione: str) -> str:
    impronta = hashlib.sha256(sessione.encode("utf-8")).hexdigest()[:32]
    return "%s-account%s-%s" % (ag, acc, impronta)


def processi() -> dict[int, tuple[int, str]]:
    """PID -> (PID padre, nome dell'eseguibile), senza dipendenze esterne."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class VOCE(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        h = k.CreateToolhelp32Snapshot(2, 0)
        voce, tab = VOCE(), {}
        voce.dwSize = ctypes.sizeof(VOCE)
        ok = k.Process32FirstW(h, ctypes.byref(voce))
        while ok:
            tab[voce.th32ProcessID] = (voce.th32ParentProcessID, voce.szExeFile.lower())
            ok = k.Process32NextW(h, ctypes.byref(voce))
        k.CloseHandle(h)
        return tab
    out = subprocess.run(["ps", "-eo", "pid=,ppid=,comm="], capture_output=True, text=True).stdout
    tab = {}
    for riga in out.splitlines():
        p = riga.split(None, 2)
        if len(p) == 3:
            tab[int(p[0])] = (int(p[1]), Path(p[2]).name.lower())
    return tab


def pid_client(ag: str, tab=None, partenza=None) -> int | None:
    tab = processi() if tab is None else tab
    pid, visti = (os.getpid() if partenza is None else partenza), set()
    while pid in tab and pid not in visti:
        visti.add(pid)
        padre, _ = tab[pid]
        if padre in tab and tab[padre][1] in CLIENT[ag]:
            return padre
        pid = padre
    return None


def evento() -> dict:
    try:
        dati = sys.stdin.read()
        return json.loads(dati) if dati.strip() else {}
    except (ValueError, OSError):
        return {}


def apertura(ev: dict, root: Path, env=os.environ, tab=None) -> str:
    if env.get("PROJECT_AGENT_MAILBOX_ID"):
        return ""
    progetto = Path(ev.get("cwd") or env.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    if not (progetto / ".claude" / "PROJECT-SYSTEM.md").is_file():
        return ""
    sessione = ev.get("session_id") or ""
    if not sessione:
        return ""
    ag = "codex" if env.get("CODEX_PONTE") == "1" else "claude"
    nome = nome_partecipante(ag, account(env), sessione)
    c = cassetta()
    c.congeda(root, None, 168)
    c.pulisci(root)
    c.registra(root, nome, ag, progetto, pid_client(ag, tab))
    return ("Posta fra sessioni: questa sessione e' iscritta alla cassetta %s come %s. Per leggere: "
            "python %s --root \"%s\" leggi --nome %s; per elencare i partecipanti: elenca; per scrivere: invia --da %s."
            % (root, nome, QUI / "posta-sessioni.py", root, nome, nome))


def chiusura(ev: dict, root: Path, env=os.environ) -> None:
    if env.get("PROJECT_AGENT_MAILBOX_ID") or not ev.get("session_id"):
        return
    ag = "codex" if env.get("CODEX_PONTE") == "1" else "claude"
    nome = nome_partecipante(ag, account(env), ev["session_id"])
    if (root / nome).is_dir():
        c = cassetta()
        c.congeda(root, nome)
        c.pulisci(root)


def autotest() -> int:
    casi = rossi = 0

    def caso(nome, ok):
        nonlocal casi, rossi
        casi += 1
        rossi += 0 if ok else 1
        print(("ok    " if ok else "ROSSO ") + nome)

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        root, prog, fuori = d / "posta", d / "progetto", d / "altro"
        (prog / ".claude").mkdir(parents=True)
        (prog / ".claude" / "PROJECT-SYSTEM.md").write_text("x", encoding="utf-8")
        fuori.mkdir()
        env = {"CLAUDE_CONFIG_DIR": str(d / ".claude-account3")}
        tab = {10: (1, "explorer.exe"), 20: (10, "claude.exe"), 30: (20, "bash.exe"), 40: (30, "python.exe")}
        caso("il PID del client si trova risalendo i padri", pid_client("claude", tab, 40) == 20)
        caso("senza client fra i padri non si inventa un PID", pid_client("codex", tab, 40) is None)
        testo = apertura({"session_id": "s1", "cwd": str(prog)}, root, env, tab={})
        nome = nome_partecipante("claude", "3", "s1")
        caso("una sessione aperta senza comando di avvio si iscrive", (root / nome / "partecipante.json").is_file() and nome in testo)
        apertura({"session_id": "s1", "cwd": str(prog), "source": "compact"}, root, env, tab={})
        caso("una ripresa non crea un secondo partecipante", len([p for p in root.iterdir() if p.is_dir()]) == 1)
        envc = dict(env, CODEX_PONTE="1", CODEX_HOME=str(d / ".codex-account2"))
        apertura({"session_id": "s2", "cwd": str(prog)}, root, envc, tab={})
        caso("in Codex, attraverso il ponte, il partecipante e' un agente codex",
             json.loads((root / nome_partecipante("codex", "2", "s2") / "partecipante.json").read_text(encoding="utf-8"))["agente"] == "codex")
        caso("fuori da un progetto del template non si scrive niente",
             apertura({"session_id": "s3", "cwd": str(fuori)}, root, env, tab={}) == "" and not (root / nome_partecipante("claude", "3", "s3")).exists())
        caso("con il comando di avvio gia' passato non si duplica",
             apertura({"session_id": "s4", "cwd": str(prog)}, root, dict(env, PROJECT_AGENT_MAILBOX_ID="x"), tab={}) == "")
        chiusura({"session_id": "s1"}, root, env)
        caso("alla chiusura la sessione esce dalla cassetta", not (root / nome).exists())
    print("\n%d casi superati su %d" % (casi - rossi, casi))
    return 1 if rossi else 0


def main() -> int:
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace")
    if "--autotest" in sys.argv:
        return autotest()
    azione = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        root = radice_posta()
        if azione == "apertura":
            testo = apertura(evento(), root)
            if testo:
                print(testo)
        elif azione == "chiusura":
            chiusura(evento(), root)
    except Exception as e:  # noqa: BLE001 - un hook non ferma mai la sessione
        print("posta-hook: cassetta non disponibile (%s)" % e, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
