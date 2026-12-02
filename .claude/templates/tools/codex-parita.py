#!/usr/bin/env python3
"""Genera in un progetto i file con cui Codex si comporta come Claude Code, e ne verifica la parità.

Dal 2026-11-30, su direttiva del proprietario: Claude Code e Codex devono comportarsi in modo
identico con il template, in ogni progetto e non solo in quelli che hanno scelto Codex. Claude Code
legge da sé `CLAUDE.md`, `.claude/rules`, `.claude/skills`, `.claude/agents` e gli hook e i divieti
di `.claude/settings.json`; Codex legge `AGENTS.md`, `.agents/skills`, `.codex/agents` e
`.codex/hooks.json`. Questo strumento scrive il secondo insieme a partire dal primo, che resta la
sola fonte, e lo fa in modo idempotente: rilanciato una o più volte porta allo stesso stato e
toglie le copie generate che non hanno più una fonte.

Che cosa genera, con la fonte di ciascuna voce:

- `AGENTS.md`, se manca, da `.claude/templates/AGENTS.md`, e i wrapper `.agents/skills/` dalle
  skill di `.claude/skills/`: lo fa `sync-codex-skills.py`, che questo strumento richiama.
- `.codex/hooks.json`: un comando per ogni evento che gli hook di Claude del progetto usano, più
  `PreToolUse` se il progetto ha `permissions.deny` e `SessionStart` sempre, perché all'avvio il
  ponte crea lo scratchpad della sessione. Il comando è sempre lo stesso,
  `codex-ponte.py <Evento>`, che a ogni scatto rilegge gli hook e i divieti di Claude: così
  l'approvazione che Codex chiede per un hook non decade quando il progetto aggiunge un hook.
- `.codex/agents/<nome>.toml` per ogni `.claude/agents/<nome>.md`: un ruolo di Codex con nome e
  descrizione dell'agente, e istruzioni che rimandano al file canonico invece di copiarlo. Se
  `.claude/instradamento-modelli.json` ha una sezione `codex.agenti`, il modello e lo sforzo di
  ragionamento di quell'agente si scrivono nel ruolo: è l'equivalente in Codex dell'instradamento
  che la mod di Claude Code fa al momento dello spawn.

I file generati portano un marcatore, e un file con lo stesso nome senza marcatore è del progetto:
non si sovrascrive e si segnala come conflitto. Per `.codex/hooks.json`, che è JSON e non ammette
commenti, il marcatore è il manifesto `.codex/codex-parita.json`, che registra l'impronta di ciò che
lo strumento ha scritto.

    python .claude/templates/tools/codex-parita.py --project-root .            scrive
    python .claude/templates/tools/codex-parita.py --project-root . --check    verifica, esce 1 se c'è da fare
    python .claude/templates/tools/codex-parita.py --autotest
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile

QUI = Path(__file__).resolve().parent
MARCATORE_TOML = "# generato da codex-parita.py da {fonte}: non modificare, si rigenera"
MANIFESTO = ".codex/codex-parita.json"
HOOKS = ".codex/hooks.json"
PONTE = ".claude/templates/tools/codex-ponte.py"
# Gli eventi che il ponte sa eseguire, nell'ordine in cui si scrivono.
EVENTI = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PreCompact",
          "Stop", "SubagentStart", "SubagentStop", "SessionEnd")
# Il tempo massimo di Codex per il ponte: copre gli hook di Claude, che girano in parallelo.
# Codex 0.172 riduce a 3 secondi il timeout di SessionEnd: si scrive il limite che vale davvero.
TIMEOUT = {"SessionStart": 180, "PreToolUse": 30, "PostToolUse": 60, "SessionEnd": 3}


def _modulo(nome: str, file: str):
    percorso = QUI / file
    spec = importlib.util.spec_from_file_location(nome, percorso)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def impronta(dati: bytes) -> str:
    return hashlib.sha256(dati.replace(b"\r\n", b"\n")).hexdigest()


def leggi_json(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


# --- hook ---------------------------------------------------------------------------------------

def eventi_usati(radice: Path) -> list[str]:
    # SessionStart c'e' sempre: il ponte vi crea lo scratchpad della sessione, che Codex non assegna
    usati = {"SessionStart"}
    ha_divieti = False
    for nome in ("settings.json", "settings.local.json"):
        s = leggi_json(radice / ".claude" / nome) or {}
        for evento, gruppi in (s.get("hooks") or {}).items():
            if evento in EVENTI and any(g.get("hooks") for g in gruppi or []):
                usati.add(evento)
        if (s.get("permissions") or {}).get("deny"):
            ha_divieti = True
    if ha_divieti:
        usati.add("PreToolUse")
    return [e for e in EVENTI if e in usati]


def hooks_json(eventi: list[str]) -> bytes:
    voci = {}
    for e in eventi:
        voci[e] = [{"hooks": [{
            "type": "command",
            "command": f"python3 {PONTE} {e}",
            "commandWindows": f"python {PONTE} {e}",
            "timeout": TIMEOUT.get(e, 60),
            "statusMessage": "Hook di progetto da .claude/settings.json",
        }]}]
    return (json.dumps({"hooks": voci}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


# --- agenti -------------------------------------------------------------------------------------

def frontmatter(testo: str) -> dict:
    righe = testo.splitlines()
    if not righe or righe[0].strip() != "---":
        return {}
    campi = {}
    for riga in righe[1:]:
        if riga.strip() == "---":
            break
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", riga)
        if m:
            campi[m.group(1)] = m.group(2).strip().strip('"\'')
    return campi


def toml_stringa(s: str) -> str:
    # Le sequenze di escape di una stringa base TOML coincidono con quelle di JSON per ciò che
    # json.dumps produce: virgolette, barra rovesciata, controlli e \\uXXXX.
    return json.dumps(s, ensure_ascii=False)


def instradamento_codex(radice: Path) -> dict:
    d = leggi_json(radice / ".claude" / "instradamento-modelli.json") or {}
    return ((d.get("codex") or {}).get("agenti") or {}) if isinstance(d, dict) else {}


def agente_toml(nome: str, descrizione: str, fonte: str, rotta) -> bytes:
    istruzioni = (
        f"Sei il subagent `{nome}` di questo progetto. Le tue istruzioni canoniche stanno in `{fonte}`, "
        "la stessa definizione che Claude Code carica come subagent: leggilo per intero prima di cominciare e "
        "seguilo come se fosse questo testo. Il campo `tools` del suo frontmatter elenca gli strumenti che "
        "Claude Code ti concede, e qui vale come limite dichiarato: non usarne altri. Le regole del progetto "
        "valgono per te come per l'agente principale, a partire da AGENTS.md."
    )
    righe = [MARCATORE_TOML.format(fonte=fonte),
             f"name = {toml_stringa(nome)}",
             f"description = {toml_stringa(descrizione or ('Subagent di progetto ' + nome))}",
             f"developer_instructions = {toml_stringa(istruzioni)}"]
    if isinstance(rotta, str):
        rotta = {"modello": rotta}
    if isinstance(rotta, dict):
        if rotta.get("modello"):
            righe.append(f"model = {toml_stringa(str(rotta['modello']))}")
        if rotta.get("sforzo"):
            righe.append(f"model_reasoning_effort = {toml_stringa(str(rotta['sforzo']))}")
    return ("\n".join(righe) + "\n").encode("utf-8")


def agenti_attesi(radice: Path) -> dict[str, bytes]:
    cartella = radice / ".claude" / "agents"
    if not cartella.is_dir():
        return {}
    rotte = instradamento_codex(radice)
    fuori = {}
    for f in sorted(cartella.glob("*.md")):
        campi = frontmatter(f.read_text(encoding="utf-8-sig"))
        nome = campi.get("name") or f.stem
        if not re.fullmatch(r"[A-Za-z0-9_-]+", nome):
            continue
        fonte = f".claude/agents/{f.name}"
        fuori[f".codex/agents/{nome}.toml"] = agente_toml(nome, campi.get("description", ""), fonte, rotte.get(nome))
    return fuori


# --- stato complessivo --------------------------------------------------------------------------

def generato(radice: Path, rel: str, manifesto: dict) -> bool:
    f = radice / rel
    if not f.is_file():
        return False
    dati = f.read_bytes()
    if rel.endswith(".toml"):
        return dati.startswith(b"# generato da codex-parita.py")
    return manifesto.get(rel) == impronta(dati)


def piano(radice: Path, ponte_atteso: bool | None = False) -> list[dict]:
    """ponte_atteso: True se la passata sta consegnando il ponte; None se il template da cui
    gira la passata non lo ha, e allora gli hook Codex si saltano invece di segnare un conflitto."""
    """Le voci da scrivere o togliere: {file, esito NUOVO|VECCHIO|RIMOSSO|CONFLITTO, _dati}."""
    manifesto = leggi_json(radice / MANIFESTO) or {}
    attesi: dict[str, bytes] = {}
    eventi = eventi_usati(radice)
    voci = []
    if eventi and (ponte_atteso or (radice / PONTE).is_file()):
        attesi[HOOKS] = hooks_json(eventi)
    elif eventi and ponte_atteso is None:
        pass
    elif eventi:
        # senza il ponte nel progetto un hooks.json farebbe fallire ogni evento: lo porta la passata
        voci.append({"file": HOOKS, "esito": "CONFLITTO",
                     "nota": f"manca {PONTE}: il progetto non riceve gli strumenti del template, si allinea prima"})
    attesi.update(agenti_attesi(radice))
    for rel, dati in attesi.items():
        f = radice / rel
        if not f.is_file():
            voci.append({"file": rel, "esito": "NUOVO", "_dati": dati})
        elif f.read_bytes().replace(b"\r\n", b"\n") == dati:
            continue
        elif generato(radice, rel, manifesto):
            voci.append({"file": rel, "esito": "VECCHIO", "_dati": dati})
        else:
            voci.append({"file": rel, "esito": "CONFLITTO", "nota": "file del progetto, non generato: non sovrascritto"})
    # le copie generate che non hanno più una fonte
    candidati = [HOOKS] + [f".codex/agents/{p.name}" for p in sorted((radice / ".codex" / "agents").glob("*.toml"))] \
        if (radice / ".codex").is_dir() else []
    for rel in candidati:
        if rel not in attesi and generato(radice, rel, manifesto) and not any(v["file"] == rel for v in voci):
            voci.append({"file": rel, "esito": "RIMOSSO"})
    # il manifesto segue i file che lo strumento possiede dopo questa corsa
    nuovo_manifesto = {}
    for rel, dati in attesi.items():
        if not any(v["file"] == rel and v["esito"] == "CONFLITTO" for v in voci) and rel == HOOKS:
            nuovo_manifesto[rel] = impronta(dati)
    if nuovo_manifesto != manifesto:
        dati = (json.dumps(nuovo_manifesto, indent=2, sort_keys=True) + "\n").encode("utf-8") if nuovo_manifesto else None
        if dati is None:
            if (radice / MANIFESTO).is_file():
                voci.append({"file": MANIFESTO, "esito": "RIMOSSO"})
        else:
            voci.append({"file": MANIFESTO, "esito": "VECCHIO" if (radice / MANIFESTO).is_file() else "NUOVO", "_dati": dati})
    return voci


def applica(radice: Path, voci: list[dict]) -> None:
    for v in voci:
        f = radice / v["file"]
        if v["esito"] in ("NUOVO", "VECCHIO"):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(v["_dati"])
        elif v["esito"] == "RIMOSSO" and f.is_file():
            f.unlink()
    # le cartelle rimaste vuote dopo una rimozione, dal basso verso l'alto
    for v in voci:
        if v["esito"] == "RIMOSSO":
            d = (radice / v["file"]).parent
            while d != radice and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent


def voci_skill(radice: Path) -> list[dict]:
    """AGENTS.md e i wrapper .agents/skills che sync-codex-skills.py scriverebbe o toglierebbe.

    Lo strumento che li ha sempre generati gira su una copia in una cartella temporanea, e le voci
    sono la differenza fra la copia e il progetto: così la passata le elenca nel rapporto, che è il
    perimetro con cui chiudi-allineamento committa, invece di trovarle già scritte nell'albero."""
    if not (radice / ".claude" / "skills").is_dir():
        return []
    import contextlib
    import io
    import shutil
    sync = _modulo("sync_codex_skills", "sync-codex-skills.py")
    with tempfile.TemporaryDirectory(prefix="codex-parita-skill-") as tmp:
        copia = Path(tmp)
        shutil.copytree(radice / ".claude" / "skills", copia / ".claude" / "skills")
        for rel in (".claude/PROJECT-SYSTEM.md", ".claude/templates/AGENTS.md", "AGENTS.md"):
            if (radice / rel).is_file():
                (copia / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(radice / rel, copia / rel)
        # un progetto che non ha la copia dei modelli prende il ponte dal template da cui gira lo strumento
        modello = copia / ".claude" / "templates" / "AGENTS.md"
        if not modello.is_file() and (QUI.parent / "AGENTS.md").is_file():
            modello.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(QUI.parent / "AGENTS.md", modello)
        if (radice / ".agents" / "skills").is_dir():
            shutil.copytree(radice / ".agents" / "skills", copia / ".agents" / "skills")
        with contextlib.redirect_stdout(io.StringIO()):
            codice = sync.sincronizza(copia, copia / ".agents" / "skills", False)
        if codice == 2:
            return [{"file": "AGENTS.md", "esito": "CONFLITTO", "nota": "ponte Codex non riparabile"}]

        def elenco(base: Path) -> dict[str, Path]:
            fuori = {p.relative_to(base).as_posix(): p for p in (base / ".agents" / "skills").rglob("*") if p.is_file()}                 if (base / ".agents" / "skills").is_dir() else {}
            if (base / "AGENTS.md").is_file():
                fuori["AGENTS.md"] = base / "AGENTS.md"
            return fuori

        prima, dopo = elenco(radice), elenco(copia)
        voci = []
        for rel, f in sorted(dopo.items()):
            dati = f.read_bytes()
            if rel not in prima:
                voci.append({"file": rel, "esito": "NUOVO", "_dati": dati})
            elif prima[rel].read_bytes() != dati:
                voci.append({"file": rel, "esito": "VECCHIO", "_dati": dati})
        for rel in sorted(set(prima) - set(dopo)):
            voci.append({"file": rel, "esito": "RIMOSSO"})
        return voci


def piano_completo(radice: Path, ponte_atteso: bool | None = False) -> list[dict]:
    """ponte_atteso: la passata sta consegnando il ponte, che quindi conta come presente."""
    return voci_skill(radice) + piano(radice, ponte_atteso)


def esegui(radice: Path, controllo: bool) -> int:
    voci = piano_completo(radice)
    conflitti = [v for v in voci if v["esito"] == "CONFLITTO"]
    azionabili = [v for v in voci if v["esito"] != "CONFLITTO"]
    for v in voci:
        print(f"{v['esito']:9} {v['file']}" + (f"  ({v['nota']})" if v.get("nota") else ""))
    if not controllo:
        applica(radice, azionabili)
    if conflitti:
        return 1
    if controllo and azionabili:
        return 1
    if not voci:
        print("AGENTS.md, skill, hook e agenti Codex allineati a .claude/.")
    return 0


# --- prove --------------------------------------------------------------------------------------

def autotest() -> int:
    esiti = []

    def caso(nome, ok, dettaglio=""):
        esiti.append(bool(ok))
        print(("ok    " if ok else "ROSSO ") + nome + ("" if ok else "  " + str(dettaglio)))

    def fotografia(r: Path) -> dict:
        return {p.relative_to(r).as_posix(): p.read_bytes() for p in sorted(r.rglob("*")) if p.is_file()}

    with tempfile.TemporaryDirectory(prefix="codex-parita-prova-") as tmp:
        r = Path(tmp) / "progetto"
        (r / ".claude" / "agents").mkdir(parents=True)
        (r / ".claude" / "skills" / "riprendi").mkdir(parents=True)
        (r / ".claude" / "templates" / "tools").mkdir(parents=True)
        (r / PONTE).write_text("# ponte\n", encoding="utf-8")
        (r / ".claude" / "PROJECT-SYSTEM.md").write_text("x", encoding="utf-8")
        (r / ".claude" / "templates" / "AGENTS.md").write_text("# Istruzioni per Codex\n", encoding="utf-8")
        (r / ".claude" / "skills" / "riprendi" / "SKILL.md").write_text(
            "---\nname: riprendi\ndescription: Riprende la sessione.\n---\ncorpo\n", encoding="utf-8")
        (r / ".claude" / "settings.json").write_text(json.dumps({
            "permissions": {"deny": ["Read(.env)"]},
            "hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "echo x"}]}]}}),
            encoding="utf-8")
        (r / ".claude" / "agents" / "ricerca-web.md").write_text(
            "---\nname: ricerca-web\ndescription: Cerca \"fonti\" sul web.\ntools: WebFetch\n---\ncorpo\n", encoding="utf-8")
        (r / ".claude" / "instradamento-modelli.json").write_text(json.dumps(
            {"codex": {"agenti": {"ricerca-web": {"modello": "modello-economico", "sforzo": "low"}}}}), encoding="utf-8")

        caso("al primo giro il controllo trova lavoro", esegui(r, True) == 1)
        caso("la prima scrittura riesce", esegui(r, False) == 0)
        prima = fotografia(r)
        caso("la seconda esecuzione non cambia nessun file", esegui(r, False) == 0 and fotografia(r) == prima)
        caso("dopo la scrittura il controllo è verde", esegui(r, True) == 0)
        caso("AGENTS.md nasce anche in un progetto che non aveva Codex", (r / "AGENTS.md").is_file())
        caso("il wrapper della skill esiste", (r / ".agents" / "skills" / "riprendi" / "SKILL.md").is_file())
        h = leggi_json(r / HOOKS) or {}
        caso("hooks.json ha SessionStart e PreToolUse, per l'hook e per i divieti",
             sorted(h.get("hooks", {})) == ["PreToolUse", "SessionStart"], h)
        comando = h["hooks"]["SessionStart"][0]["hooks"][0]
        caso("il comando passa sempre dal ponte, con la forma per Windows",
             comando["command"].endswith("codex-ponte.py SessionStart") and comando["commandWindows"].startswith("python "))
        t = (r / ".codex" / "agents" / "ricerca-web.toml").read_text(encoding="utf-8")
        caso("il ruolo Codex porta nome, descrizione con virgolette e rimando alla fonte",
             'name = "ricerca-web"' in t and '\\"fonti\\"' in t and ".claude/agents/ricerca-web.md" in t, t)
        caso("l'instradamento di Codex arriva nel ruolo", 'model = "modello-economico"' in t and 'model_reasoning_effort = "low"' in t, t)
        try:
            import tomllib
            d = tomllib.loads(t)
            caso("il ruolo è TOML valido con i campi che Codex richiede", d.get("name") and d.get("description") and d.get("developer_instructions"))
        except ImportError:
            caso("tomllib assente: la validità TOML si prova con Python 3.11 o successivo", True)

        # un agente tolto porta via il proprio ruolo; un hook tolto porta via hooks.json
        (r / ".claude" / "agents" / "ricerca-web.md").unlink()
        (r / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
        esegui(r, False)
        h = leggi_json(r / HOOKS) or {}
        caso("le copie generate senza fonte si tolgono, e la cartella vuota con loro",
             not (r / ".codex" / "agents").exists() and sorted(h.get("hooks", {})) == ["SessionStart"], h)
        caso("dopo la rimozione la seconda esecuzione resta ferma", esegui(r, True) == 0)

        # un file del progetto con lo stesso nome non si tocca
        (r / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Read(.env)"]}}), encoding="utf-8")
        (r / HOOKS).unlink()
        (r / MANIFESTO).unlink()
        (r / HOOKS).write_text('{"hooks": {}}\n', encoding="utf-8")
        caso("un hooks.json scritto a mano è un conflitto e resta com'era",
             esegui(r, False) == 1 and (r / HOOKS).read_text(encoding="utf-8") == '{"hooks": {}}\n')
    print("codex-parita: %d prove, %d fallite" % (len(esiti), esiti.count(False)))
    return 1 if esiti.count(False) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project-root", default=".")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args(argv)
    if a.autotest:
        return autotest()
    return esegui(Path(a.project_root).resolve(), a.check)


if __name__ == "__main__":
    sys.exit(main())
