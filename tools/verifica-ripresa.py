#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dice, alla riapertura, se fra l'ultima sessione e questa si è perso qualcosa.

Perché esiste
-------------
La procedura di ripresa del sistema parte da `_notes/RESUME-PROMPT.md`, oppure dal nome storico
`_notes/RESUME_PROMPT.md`, che l'agente aggiorna
alla fine di ogni sessione con lo stato raggiunto. Quella procedura presuppone una cosa che non
sempre è vera: che la sessione precedente sia arrivata alla fine. Una sessione che cade a metà,
per un crash, per una compattazione andata male o semplicemente perché la finestra è stata
chiusa, lascia il progetto in uno stato che il file di ripresa non descrive, e la sessione
successiva riparte da una fotografia che non sa di essere vecchia.

Il danno non è la perdita del lavoro, che sta su disco e in git. È più sottile: la sessione nuova
legge il file di ripresa, lo prende per lo stato corrente, e costruisce sopra una premessa falsa.
Nessuno se ne accorge, perché un file di ripresa vecchio ha esattamente lo stesso aspetto di uno
aggiornato.

Che cosa rende meccanica la scoperta
-------------------------------------
Una impronta. A fine sessione si registra nel file di ripresa lo stato di git in quel momento,
cioè il commit, la forma esatta dell'albero di lavoro e il momento della registrazione. Alla
riapertura si riprende quell'impronta e la si confronta con lo stato reale. Se coincidono, la
sessione precedente si è chiusa dopo aver scritto, e il file di ripresa descrive davvero il
presente. Se divergono, fra la registrazione e adesso è successo qualcosa che il file non
racconta, e questo programma dice che cosa: quali commit sono comparsi, quali file sono cambiati,
quali documenti di memoria sono rimasti indietro.

Si appoggia a git e non ai tempi di modifica dei file, che sopravvivono male a un clone, a una
copia e a un checkout, e che su una macchina con l'orologio storto mentono senza dirlo.

Dove il progetto usa più alberi di lavoro, confronta anche la memoria di questo albero con quella
degli altri: la memoria versionata vale per la branch su cui è scritta, e un albero aperto su una
branch indietro ne riceve una ben formata e vecchia. Segnala ogni altro albero la cui branch abbia
cambiato `.claude/memory/` dopo essersi separata da questa, o vi abbia modifiche non committate,
e ne nomina il percorso: è da lì che la memoria si legge (norma `skills/alberi-di-lavoro/RIFERIMENTO.md`).

Che cosa non può sapere, e va detto invece di lasciarlo intuire
---------------------------------------------------------------
Non può sapere se il lavoro fatto nella sessione caduta fosse giusto: legge fatti, non giudizi.
Non può sapere se una decisione presa in chat sia stata scritta, perché una decisione non scritta
non lascia traccia su disco, ed è esattamente il buco che la regola `chat-non-e-memoria.md` esiste
per prevenire a monte invece di rilevare a valle. E non può ricostruire ciò che non è mai stato
salvato. Ciò che fa è più modesto e utile: dice dove guardare, in ordine di probabilità, quando
qualcosa non torna.

Uso
---
    python tools/verifica-ripresa.py                confronta e riporta
    python tools/verifica-ripresa.py --registra     scrive l'impronta, a fine sessione
    python tools/verifica-ripresa.py --breve        una riga di esito
    python tools/verifica-ripresa.py --hook         come --breve, ma esce sempre con zero
    python tools/verifica-ripresa.py --self-test

Da riga di comando o in CI esce con codice diverso da zero quando trova una divergenza. Verso
un hook il codice di uscita non dice niente: Claude Code tratta come errore qualunque uscita
diversa da zero, scarta lo standard output e mostra una riga di fallimento senza contenuto,
quindi l'avviso sparirebbe proprio quando c'è. Un hook chiama perciò lo strumento con --hook,
oppure attraverso i wrapper di hooks-starter, che leggono il codice e tornano sempre zero.
"""

import argparse
import importlib.util
from pathlib import Path
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RIPRESA = os.path.join("_notes", "RESUME-PROMPT.md")
RIPRESA_COMPAT = os.path.join("_notes", "RESUME_PROMPT.md")
INDICE = os.path.join(".claude", "memory", "index.md")
PROGRESSO = os.path.join(".claude", "memory", "progress.md")
CONTESTO = os.path.join(".claude", "context")

APERTURA = "<!-- impronta-ripresa"
CHIUSURA = "-->"

# I documenti la cui arretratezza vale segnalare, con il perché in chiaro: non sono tutti i file
# della memoria, sono quelli che una sessione che si chiude bene tocca sempre.
SORVEGLIATI = [
    (INDICE, "lo snapshot che la procedura di ripresa legge per primo"),
    (PROGRESSO, "il work-log, dove la sessione registra che cosa ha fatto"),
]


# I percorsi i cui commit non rendono vecchia un'ancora di memoria. La ragione è strutturale e
# non di comodità: il commit che scrive l'ancora non può contenere il proprio hash, quindi
# l'ancora aggiornata nello stesso commit che chiude il giro resta sempre indietro di uno. Se fra
# l'ancora e HEAD ci sono soltanto commit di memoria, skill, strumenti o appunti, lo stato che
# l'ancora fotografa è ancora il presente, e segnalarlo come divergenza sarebbe il falso
# positivo che insegna a ignorare il controllo.
NON_SPOSTANO_ANCORA = (".claude/memory/", ".claude/skills/", "tools/", "_notes/")


# I documenti di stato nascono da un modello che porta segnaposti fra parentesi angolari, e un
# impianto appena fatto li lascia dove sono: in un progetto istanziato lo snapshot, la feature
# attiva e il file di ripresa sono rimasti con <branch>, <hash> e <YYYY-MM-DD> per una giornata
# intera di lavoro sostanziale, con ogni altro controllo verde, e il proprietario se ne e' accorto
# solo preparando la chiusura (lezione L-003, del 2026-11-10). Il controllo che manca non e' sulla
# qualita' del contenuto ma sulla sua esistenza: un documento ancora scheletro dice a chi riprende
# cose che nessuno ha mai scritto.
# Ogni voce porta il documento, il modello da cui nasce e il ruolo che la segnalazione cita.
STATO_CON_SEGNAPOSTI = [
    (INDICE, os.path.join(".claude", "templates", "memory", "index.md"),
     "lo snapshot che la procedura di ripresa legge per primo"),
    (os.path.join(CONTESTO, "current-work.md"),
     os.path.join(".claude", "templates", "context", "current-work.md"),
     "la scheda della feature attiva"),
]

# Le parentesi angolari in un Markdown non sono quasi mai un segnaposto: marcano un tag HTML, un
# collegamento automatico, e nella prosa di un appunto un valore generico come <percorso> o <prj>
# che chi scrive mette di proposito. Cercarle tutte produce un controllo rosso su documenti sani,
# cioe' il rosso permanente che si impara a ignorare. Conta quindi un segnaposto solo se e' lo
# stesso che il modello di quel documento porta: allora il documento e' ancora lo scheletro da cui
# e' nato, che e' la cosa da vedere, e non c'e' niente da indovinare.
RE_ANGOLARI = re.compile(r"<([^<>\n]{1,60})>")


def _prosa(testo):
    """Il testo senza i blocchi recintati, i commenti HTML e i frammenti fra apici inversi."""
    righe = []
    recinto = None
    for riga in testo.split("\n"):
        spoglia = riga.strip()
        if recinto:
            if spoglia.startswith(recinto):
                recinto = None
            continue
        if spoglia.startswith("```") or spoglia.startswith("~~~"):
            recinto = spoglia[:3]
            continue
        if riga.startswith("    ") or riga.startswith("\t"):
            continue
        righe.append(riga)
    testo = "\n".join(righe)
    testo = re.sub(r"<!--.*?-->", " ", testo, flags=re.DOTALL)
    testo = re.sub(r"`[^`\n]*`", " ", testo)
    return testo


def segnaposti(testo, modello):
    """I segnaposti del modello che il documento porta ancora nella propria prosa."""
    dal_modello = set(RE_ANGOLARI.findall(modello or ""))
    if not dal_modello:
        return []
    trovati = []
    for grezzo in RE_ANGOLARI.findall(_prosa(testo)):
        if grezzo in dal_modello and "<" + grezzo + ">" not in trovati:
            trovati.append("<" + grezzo + ">")
    return trovati


class Errore(Exception):
    """Un guasto che l'utente deve leggere."""


def individua_ripresa(radice=None):
    """Il nome corrente o quello storico, senza imporre un rename a un progetto esistente."""
    base = radice or "."
    for relativo in (RIPRESA, RIPRESA_COMPAT):
        if os.path.isfile(os.path.join(base, relativo)):
            return relativo
    return RIPRESA


def git(*argomenti, radice=None):
    """Esegue git e ritorna l'uscita, oppure solleva con il messaggio del comando."""
    try:
        p = subprocess.run(["git"] + list(argomenti), cwd=radice, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise Errore("git non è sul PATH: questo controllo legge lo stato da git e non dai "
                     "tempi di modifica dei file, che mentono dopo un clone o una copia")
    if p.returncode != 0:
        raise Errore("git " + " ".join(argomenti) + " è fallito: " + (p.stderr or "").strip()[:200])
    return p.stdout


def impronta_corrente(radice=None, ora=None):
    """Lo stato di git adesso, nella forma che si confronta.

    L'albero di lavoro si riduce a un digest invece di essere conservato per esteso: interessa
    sapere se sia cambiato, non che cosa contenesse, e un elenco lungo dentro un file di ripresa
    lo renderebbe illeggibile. L'elenco vero si ottiene con `git status` quando serve.
    """
    commit = git("rev-parse", "HEAD", radice=radice).strip()
    stato = git("status", "--porcelain", radice=radice)
    # Il file di ripresa si esclude, ed è la riga più importante di questa funzione. È il file
    # che `--registra` scrive: contarlo significherebbe fotografare un albero che la fotografia
    # stessa sta per cambiare, e la corsa successiva troverebbe una divergenza prodotta da noi.
    # Nel sistema di progetto `_notes/` è ignorato da git e il caso non si presenta, ma quella è
    # una convenzione del progetto ospite: un programma corretto solo finché una convenzione
    # altrui regge è un programma che aspetta di sbagliare.
    nostri = tuple(p.replace(os.sep, "/") for p in (RIPRESA, RIPRESA_COMPAT))
    righe = [r for r in stato.splitlines()
             if r.strip() and not any(p in r.replace("\\", "/") for p in nostri)]
    digest = hashlib.sha256("\n".join(sorted(righe)).encode("utf-8")).hexdigest()[:16]
    return {
        "commit": commit,
        "albero": digest,
        "modificati": len([r for r in righe if not r.startswith("??")]),
        "non_tracciati": len([r for r in righe if r.startswith("??")]),
        "scritto": ora or time.strftime("%Y-%m-%d %H:%M"),
    }


def blocco(impronta):
    """L'impronta come commento HTML, che il rendering non mostra e md-unwrap non tocca."""
    r = [APERTURA]
    for chiave in ("commit", "albero", "modificati", "non_tracciati", "scritto"):
        r.append("%s: %s" % (chiave, impronta[chiave]))
    r.append(CHIUSURA)
    return "\n".join(r)


def leggi_impronta(testo):
    """L'impronta registrata, oppure None se non ce n'e' una."""
    i = testo.find(APERTURA)
    if i < 0:
        return None
    j = testo.find(CHIUSURA, i)
    if j < 0:
        return None
    d = {}
    for riga in testo[i + len(APERTURA):j].splitlines():
        m = re.match(r"\s*([a-z_]+):\s*(.*)$", riga)
        if m:
            d[m.group(1)] = m.group(2).strip()
    for chiave in ("commit", "albero"):
        if chiave not in d:
            return None
    for chiave in ("modificati", "non_tracciati"):
        try:
            d[chiave] = int(d.get(chiave, 0))
        except ValueError:
            d[chiave] = 0
    return d


def registra(radice=None, ora=None):
    """Scrive l'impronta nel file di ripresa, sostituendo quella precedente."""
    ripresa = individua_ripresa(radice)
    percorso = os.path.join(radice or ".", ripresa)
    if not os.path.isfile(percorso):
        raise Errore("non trovo " + RIPRESA + " né " + RIPRESA_COMPAT +
                     ": il file di ripresa si istanzia dal template "
                     "omonimo, e senza di esso non c'e' dove registrare l'impronta")
    testo = io.open(percorso, encoding="utf-8", errors="replace").read()
    nuovo = blocco(impronta_corrente(radice=radice, ora=ora))
    i = testo.find(APERTURA)
    if i >= 0:
        j = testo.find(CHIUSURA, i)
        testo = testo[:i] + nuovo + testo[j + len(CHIUSURA):]
    else:
        # In coda e non in testa: il file di ripresa si legge dall'alto, e un blocco tecnico
        # in prima riga sposterebbe in basso la cosa per cui il file esiste.
        testo = testo.rstrip("\n") + "\n\n" + nuovo + "\n"
    io.open(percorso, "w", encoding="utf-8", newline="\n").write(testo)
    return percorso


# Quante righe in testa a un documento contano come intestazione. Un'ancora dichiarata sta nel
# front matter o nel blocco di stato iniziale: oltre quel punto comincia il corpo, e nel corpo
# la stessa etichetta compare come prosa.
RIGHE_INTESTAZIONE = 40


def commit_dichiarato(percorso):
    """L'hash che un documento di memoria dichiara come proprio riferimento, se lo dichiara.

    L'ancora si cerca SOLO nell'intestazione, e la ragione è un falso positivo osservato alla
    prima corsa su un progetto reale: un work-log lungo cita l'etichetta dentro una voce datata
    (`last-verified-commit: 8fededb`, fra apici inversi, mentre racconta di averla aggiornata),
    e una ricerca su tutto il file la prendeva per la dichiarazione del documento. Il risultato
    era una divergenza segnalata su un documento che non dichiara nessuna ancora.

    E' la stessa classe di difetto del controllo che segnalava i file meglio documentati perche'
    il commento che spiegava una regola ne conteneva il nome: **un controllo che cerca testo
    trova anche il testo che parla di quel testo.** Qui costa piu' del solito, perche' un falso
    positivo in un controllo di ripresa insegna a ignorarlo, ed e' il modo in cui un presidio
    muore: e' scritto nella skill che questo strumento serve, tre paragrafi sopra.
    """
    if not os.path.isfile(percorso):
        return None
    with io.open(percorso, encoding="utf-8", errors="replace") as f:
        testa = "".join(next(f, "") for _ in range(RIGHE_INTESTAZIONE))
    m = re.search(r"(?:Commit di riferimento|last-verified(?:-commit)?|generated-from-commit)\s*:?\s*"
                  r"([0-9a-f]{7,40}|PENDING-FIRST-COMMIT)", testa)
    return m.group(1) if m else None


def ancora_solo_indietro_di_memoria(dichiarato, radice=None):
    """Vero se l'ancora è un antenato di HEAD e i commit dopo di essa toccano solo percorsi che
    non la spostano. Falso, cioè divergenza, in ogni altro caso: anche quando l'ancora non si
    risolve, perché un dubbio in un controllo di ripresa si riporta invece di assolverlo."""
    try:
        git("merge-base", "--is-ancestor", dichiarato, "HEAD", radice=radice)
        toccati = git("diff", "--name-only", dichiarato + "..HEAD", radice=radice).split()
    except Errore:
        return False
    return all(t.startswith(NON_SPOSTANO_ANCORA) for t in toccati)


def ancora_del_commit_di_chiusura(documento, dichiarato, radice=None):
    """Vero se l'ancora è il commit da cui parte la chiusura che ha scritto il documento.

    Uno snapshot scritto nel commit che chiude un giro non può nominare quel commit, perché il
    suo hash nasce dopo: dichiara il commit di partenza. Quando quella chiusura contiene codice,
    la tolleranza di `ancora_solo_indietro_di_memoria` non basta e ogni chiusura di un passo di
    codice risultava una divergenza, anche con la memoria scritta per intero (osservato il
    2026-10-16). Qui l'ancora vale se è il genitore dell'ultimo commit che ha toccato il
    documento e se dopo quel commit sono arrivati solo percorsi che non spostano l'ancora. Un
    commit di codice successivo torna a essere una divergenza.
    """
    rel = documento.replace(os.sep, "/")
    try:
        ultimo = git("log", "-1", "--format=%H", "--", rel, radice=radice).strip()
        if not ultimo:
            return False
        genitori = git("rev-list", "--parents", "-n", "1", ultimo, radice=radice).split()[1:]
        pieno = git("rev-parse", "--verify", dichiarato + "^{commit}", radice=radice).strip()
        toccati = git("diff", "--name-only", ultimo + "..HEAD", radice=radice).split()
    except Errore:
        return False
    return pieno in genitori and all(x.startswith(NON_SPOSTANO_ANCORA) for x in toccati)


def schede_indietro(radice=None):
    """Le schede di contesto il cui commit di verifica non è fra gli antenati di HEAD.

    Non duplica `sync-context`, che confronta i file coperti e propone il delta: qui interessa il
    solo fatto che una scheda sia ancorata a un commit che non c'e' più, cioè il sintomo di una
    riscrittura della storia o di una scheda copiata da un altro ramo.
    """
    cartella = os.path.join(radice or ".", CONTESTO)
    if not os.path.isdir(cartella):
        return []
    fuori = []
    for nome in sorted(os.listdir(cartella)):
        if not nome.endswith(".md"):
            continue
        h = commit_dichiarato(os.path.join(cartella, nome))
        if not h or h == "PENDING-FIRST-COMMIT":
            continue
        try:
            git("merge-base", "--is-ancestor", h, "HEAD", radice=radice)
        except Errore:
            fuori.append((nome, h))
    return fuori


def _normalizza(percorso):
    return os.path.normcase(os.path.normpath(os.path.abspath(percorso)))


def alberi_con_memoria_avanti(radice=None):
    """Gli altri alberi di lavoro che portano nella memoria qualcosa che questo albero non ha.

    La memoria versionata vale per la branch su cui è scritta, non per il progetto: un albero
    aperto su una branch indietro riceve uno snapshot e un registro delle decisioni ben formati e
    vecchi, e nulla al loro interno lo dice (norma `skills/alberi-di-lavoro/RIFERIMENTO.md`). Per ogni altro albero
    si guarda che cosa la sua branch ha cambiato sotto `.claude/memory/` dal punto in cui si è
    separata da HEAD, con la notazione a tre punti, e se vi sono modifiche non committate alla
    memoria. Ritorna una lista di (percorso, branch, file avanti, file non committati).

    Un git senza `worktree list --porcelain`, o un repository con un albero solo, non producono
    niente: l'assenza di altri alberi non è una divergenza.
    """
    try:
        elenco = git("worktree", "list", "--porcelain", radice=radice)
        qui = _normalizza(git("rev-parse", "--show-toplevel", radice=radice).strip())
    except Errore:
        return []
    voci, voce = [], {}
    for riga in elenco.splitlines() + [""]:
        if not riga.strip():
            if voce:
                voci.append(voce)
            voce = {}
            continue
        chiave, _sep, valore = riga.partition(" ")
        voce[chiave] = valore
    memoria = os.path.dirname(INDICE).replace(os.sep, "/")
    avanti = []
    for v in voci:
        percorso = v.get("worktree")
        if not percorso or "bare" in v or "prunable" in v or not os.path.isdir(percorso):
            continue
        if _normalizza(percorso) == qui or not v.get("HEAD"):
            continue
        branch = v.get("branch", "").replace("refs/heads/", "") or "(detached " + v["HEAD"][:9] + ")"
        try:
            file_avanti = git("diff", "--name-only", "HEAD..." + v["HEAD"], "--", memoria,
                              radice=radice).split()
        except Errore:
            file_avanti = []
        try:
            sporchi = [r[3:] for r in git("status", "--porcelain", "--", memoria,
                                          radice=percorso).splitlines() if r.strip()]
        except Errore:
            sporchi = []
        if file_avanti or sporchi:
            avanti.append((percorso, branch, file_avanti, sporchi))
    return avanti


def confronta(radice=None):
    """Il confronto completo. Ritorna (divergenze, note), entrambe liste di stringhe."""
    divergenze = []
    note = []

    ripresa = individua_ripresa(radice)
    percorso = os.path.join(radice or ".", ripresa)
    adesso = impronta_corrente(radice=radice)

    if not os.path.isfile(percorso):
        divergenze.append(
            "non esiste " + RIPRESA + " né " + RIPRESA_COMPAT +
            ": la procedura di ripresa non ha da dove partire. Si "
            "istanzia dal template omonimo, e si registra l'impronta a fine sessione.")
        return divergenze, note

    vecchia = leggi_impronta(io.open(percorso, encoding="utf-8", errors="replace").read())
    if vecchia is None:
        note.append(
            "il file di ripresa non porta ancora un'impronta: questa è la prima corsa, e finché "
            "non se ne registra una non c'e' niente da confrontare. Si registra a fine sessione "
            "con --registra.")
    else:
        if vecchia["commit"] != adesso["commit"]:
            try:
                nuovi = git("log", "--oneline", "--no-decorate",
                            vecchia["commit"] + ".." + adesso["commit"], radice=radice).strip()
            except Errore:
                nuovi = ""
            if nuovi:
                divergenze.append(
                    "sono comparsi commit dopo l'ultima registrazione, quindi la sessione che li "
                    "ha prodotti non ha aggiornato il file di ripresa:\n    "
                    + "\n    ".join(nuovi.splitlines()))
            else:
                divergenze.append(
                    "il commit registrato (" + vecchia["commit"][:9] + ") non è un antenato di "
                    "HEAD (" + adesso["commit"][:9] + "): il ramo è cambiato, oppure la storia è "
                    "stata riscritta dopo l'ultima registrazione.")
        if vecchia["albero"] != adesso["albero"]:
            divergenze.append(
                "l'albero di lavoro non è quello registrato: allora %d modificati e %d non "
                "tracciati, adesso %d e %d. Il dettaglio si vede con `git status --short`."
                % (vecchia.get("modificati", 0), vecchia.get("non_tracciati", 0),
                   adesso["modificati"], adesso["non_tracciati"]))
        if vecchia.get("scritto"):
            note.append("ultima registrazione: " + str(vecchia["scritto"]))

    # I documenti di memoria che una sessione chiusa bene avrebbe toccato.
    for documento, ruolo in SORVEGLIATI:
        p = os.path.join(radice or ".", documento)
        if not os.path.isfile(p):
            note.append("manca " + documento + ", che è " + ruolo)
            continue
        dichiarato = commit_dichiarato(p)
        if dichiarato and dichiarato != "PENDING-FIRST-COMMIT" \
                and not adesso["commit"].startswith(dichiarato):
            if ancora_solo_indietro_di_memoria(dichiarato, radice=radice):
                note.append(
                    documento + " dichiara " + dichiarato + " e HEAD è " + adesso["commit"][:9]
                    + ", ma i commit in mezzo toccano solo memoria, skill, strumenti o appunti: "
                    "l'ancora fotografa ancora il presente.")
                continue
            if ancora_del_commit_di_chiusura(documento, dichiarato, radice=radice):
                note.append(
                    documento + " dichiara " + dichiarato + ", il commit da cui parte la "
                    "chiusura che lo ha scritto, e dopo quella chiusura non è arrivato codice: "
                    "l'ancora fotografa ancora il presente.")
                continue
            divergenze.append(
                documento + " dichiara il commit " + dichiarato + " mentre HEAD è "
                + adesso["commit"][:9] + ": " + ruolo + ", quindi lo stato che la sessione nuova "
                "legge per primo è più vecchio del codice.")

    # I documenti di stato rimasti allo stato di scheletro, con la ragione in STATO_CON_SEGNAPOSTI.
    sorvegliati_scheletro = [(ripresa, os.path.join(".claude", "templates", "_notes", "RESUME-PROMPT.md"),
                              "il file da cui riparte la sessione nuova")]
    sorvegliati_scheletro += STATO_CON_SEGNAPOSTI
    for documento, modello, ruolo in sorvegliati_scheletro:
        p = os.path.join(radice or ".", documento)
        m = os.path.join(radice or ".", modello)
        if not os.path.isfile(p) or not os.path.isfile(m):
            continue
        rimasti = segnaposti(io.open(p, encoding="utf-8", errors="replace").read(),
                             io.open(m, encoding="utf-8", errors="replace").read())
        if rimasti:
            divergenze.append(
                documento + " porta ancora " + str(len(rimasti)) + " segnaposti del modello ("
                + ", ".join(rimasti[:5]) + "): " + ruolo + ", quindi chi riprende legge uno "
                "scheletro al posto dello stato.")

    for nome, h in schede_indietro(radice=radice):
        divergenze.append(
            "la scheda context/" + nome + " è ancorata al commit " + h + ", che in questo "
            "repository non esiste o non è antenato di HEAD: viene da un altro ramo, o da una storia riscritta.")

    # Gli altri alberi di lavoro: la memoria di questo albero può essere la verità di un'altra
    # branch, ed è la sola divergenza che nessun file di questo albero può rivelare.
    for percorso, branch, file_avanti, sporchi in alberi_con_memoria_avanti(radice=radice):
        dettagli = []
        if file_avanti:
            dettagli.append("committate sulla sua branch e assenti qui: " + ", ".join(file_avanti))
        if sporchi:
            dettagli.append("non committate: " + ", ".join(sporchi))
        divergenze.append(
            "l'albero " + percorso + " (branch " + branch + ") ha una memoria più avanti di "
            "questa, con modifiche " + "; ".join(dettagli) + ". La memoria valida si legge da "
            "quell'albero per percorso assoluto e non si copia né si fonde qui "
            "(regola alberi-di-lavoro.md).")

    if adesso["modificati"] or adesso["non_tracciati"]:
        note.append("nell'albero di lavoro ci sono %d file modificati e %d non tracciati: se non "
                    "li ha lasciati di proposito l'ultima sessione, sono il lavoro che quella "
                    "sessione stava facendo quando è caduta."
                    % (adesso["modificati"], adesso["non_tracciati"]))

    for nome, titolo in note_parcheggiate(radice):
        note.append("debito di memoria aperto: _notes/" + nome + (" («" + titolo + "»)" if titolo else "") +
                    " è una voce parcheggiata che aspetta di entrare nel registro a cui appartiene; "
                    "si incolla lì e poi si cancella la nota.")

    consegnati = consegna_in_sospeso(radice)
    if consegnati:
        note.append("la passata di allineamento del template ha consegnato qui %d file che aspettano "
                    "`chiudi-allineamento`: non sono lavoro di questa sessione e `chiudi` si ferma se "
                    "finiscono nel suo commit. Si chiudono dal template, non da qui." % consegnati)

    return divergenze, note


def consegna_in_sospeso(radice=None):
    """Quanti file dell'elenco lasciato dalla passata risultano ancora modificati in questo albero.

    L'elenco lo scrive `allinea-dal-template.py` nella cartella di git del progetto e lo legge
    anche `verifica-milestone.py`, che ferma `chiudi`. Qui serve solo a dirlo all'apertura della
    sessione, prima che qualcuno scambi quei file per lavoro lasciato a metà."""
    base = radice or "."
    try:
        r = subprocess.run(["git", "-C", base, "rev-parse", "--git-path", "allineamento-in-sospeso.json"],
                           capture_output=True)
        if r.returncode != 0:
            return 0
        percorso = r.stdout.decode("utf-8").strip()
        if not os.path.isabs(percorso):
            percorso = os.path.join(base, percorso)
        if not os.path.isfile(percorso):
            return 0
        with io.open(percorso, encoding="utf-8-sig") as f:
            voci = [v for v in json.load(f).get("file", []) if isinstance(v, str) and v]
        s = subprocess.run(["git", "-C", base, "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                           capture_output=True)
        sporchi = [x[3:].decode("utf-8", "replace") for x in s.stdout.split(b"\0") if len(x) > 3]
    except (OSError, ValueError, AttributeError):
        return 0
    cartelle = tuple(v for v in voci if v.endswith("/"))
    return sum(1 for p in sporchi if p in voci or (cartelle and p.startswith(cartelle)))


TETTO_TESTA_RIPRESA = 6000


def sorgente_da_stdin():
    """Il campo `source` che Claude Code passa a un hook SessionStart, oppure stringa vuota."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return ""
        dati = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace") or "{}")
        return str(dati.get("source", "")) if isinstance(dati, dict) else ""
    except (ValueError, OSError):
        return ""


def dopo_azzeramento(radice, sorgente):
    """Il testo da iniettare in una sessione nata da `/clear` o da una compattazione.

    Dal 2026-11-12, su richiesta del proprietario. Dopo `/clear` la conversazione riparte vuota
    nella stessa finestra, e fino a quel giorno ripartiva senza sapere che cosa stava facendo:
    l'hook di apertura diceva soltanto se il file di ripresa era attendibile. La documentazione
    degli hook dichiara che SessionStart scatta anche con `source` uguale a `clear` e `compact`,
    e che ciò che l'hook stampa entra nel contesto prima del primo prompt, fino a 10.000
    caratteri. Qui si stampa la testa del file di ripresa, cioè la sezione più recente fino alla
    prima linea orizzontale, entro un tetto, con l'istruzione di riprendere da lì. All'avvio
    ordinario non stampa niente: lì la procedura è la skill riprendi, che prima verifica."""
    if sorgente not in ("clear", "compact"):
        return ""
    base = radice or "."
    percorso = next((os.path.join(base, r) for r in (RIPRESA, RIPRESA_COMPAT)
                     if os.path.isfile(os.path.join(base, r))), None)
    if not percorso:
        return ""
    with io.open(percorso, encoding="utf-8-sig", errors="replace") as f:
        testo = f.read()
    testa = re.split(r"(?m)^---[ 	]*$", testo, maxsplit=1)[0].strip()
    tagliata = len(testa) > TETTO_TESTA_RIPRESA
    if tagliata:
        testa = testa[:TETTO_TESTA_RIPRESA].rsplit("\n", 1)[0]
    motivo = "un /clear" if sorgente == "clear" else "una compattazione"
    relativo = os.path.relpath(percorso, base).replace(os.sep, "/")
    righe = ["=== Ripresa dopo " + motivo + " ===",
             "ISTRUZIONE PER L'AGENTE: questa conversazione nasce da " + motivo + " dentro una sessione",
             "già aperta. Lo stato del lavoro è qui sotto, dalla testa di " + relativo + ": riprendi da lì",
             "senza chiedere all'utente di ripeterlo. Se la riga di verifica dice che il file non descrive",
             "lo stato corrente, dillo prima di proseguire. Il resto del file è cronologia e si apre solo se serve.",
             "", testa]
    if tagliata:
        righe.append("[testa tagliata a %d caratteri: il seguito sta nel file]" % TETTO_TESTA_RIPRESA)
    return "\n".join(righe) + "\n"


def note_parcheggiate(radice=None):
    """Le note `_notes/PENDENTE-*`, cioè voci di registro scritte fuori dal registro.

    Dal 2026-11-12 (L-006 di un progetto istanziato): una voce di work-log parcheggiata sotto
    `_notes/` perché un'altra sessione aveva il registro aperto è rimasta fuori per due giorni,
    dopo che quella sessione aveva committato anche i file a cui la voce apparteneva. Nessun
    controllo guardava le note parcheggiate. Ritorna (nome, prima riga non vuota)."""
    cartella = os.path.join(radice or ".", "_notes")
    esito = []
    if not os.path.isdir(cartella):
        return esito
    for nome in sorted(os.listdir(cartella)):
        percorso = os.path.join(cartella, nome)
        if not nome.startswith("PENDENTE-") or not os.path.isfile(percorso):
            continue
        titolo = ""
        try:
            for riga in io.open(percorso, encoding="utf-8", errors="replace"):
                if riga.strip():
                    titolo = riga.strip().lstrip("# ").strip()[:80]
                    break
        except OSError:
            pass
        esito.append((nome, titolo))
    return esito


# ------------------------------------------------------------------------------------------
# Le prove, contro repository veri creati al volo e poi cancellati. Non usano la rete e non
# toccano il repository ospite, perché una prova che scrive dove vive il codice è una prova
# che prima o poi cancella qualcosa.
# ------------------------------------------------------------------------------------------

def self_test():
    import shutil
    import tempfile
    esiti = []

    def prova(nome, condizione, dettaglio=""):
        esiti.append((nome, bool(condizione), dettaglio))

    def repo():
        d = tempfile.mkdtemp(prefix="verifica-ripresa-")
        git("init", "-q", radice=d)
        git("config", "user.email", "prova@esempio.invalid", radice=d)
        git("config", "user.name", "Prova", radice=d)
        os.makedirs(os.path.join(d, "_notes"), exist_ok=True)
        os.makedirs(os.path.join(d, ".claude", "memory"))
        os.makedirs(os.path.join(d, ".claude", "context"))
        io.open(os.path.join(d, RIPRESA), "w", encoding="utf-8").write("# Resume prompt\n")
        io.open(os.path.join(d, "codice.txt"), "w", encoding="utf-8").write("uno\n")
        git("add", "-A", radice=d)
        git("commit", "-q", "-m", "primo", radice=d)
        return d

    # I segnaposti del modello rimasti in un documento di stato (lezione L-003).
    modello = ("- Data: <YYYY-MM-DD>\n- Branch / commit: <branch> / <hash>\n"
               "- Dove siamo: <una o due frasi sul punto raggiunto>\n")
    scheletro = "- Data: <YYYY-MM-DD>\n- Branch / commit: <branch> / <hash>\n"
    prova("uno stato rimasto scheletro si vede", segnaposti(scheletro, modello) ==
          ["<YYYY-MM-DD>", "<branch>", "<hash>"], str(segnaposti(scheletro, modello)))
    scritto = "- Data: 2026-11-10\n- Branch / commit: main / 9eaff2b\n- Dove siamo: fatto.\n"
    prova("uno stato scritto non segnala niente", segnaposti(scritto, modello) == [],
          str(segnaposti(scritto, modello)))
    prova("un valore generico che il modello non porta non e' un segnaposto",
          segnaposti("si lancia con --risolto <percorso> su <prj>.\n", modello) == [], "")
    prova("un esempio dentro un blocco recintato non conta",
          segnaposti("testo\n\n```\nData: <YYYY-MM-DD>\n```\n", modello) == [], "")
    prova("un esempio fra apici inversi non conta",
          segnaposti("si scrive `Data: <YYYY-MM-DD>` nel modello.\n", modello) == [], "")
    prova("senza modello non si segnala niente", segnaposti(scheletro, "") == [], "")

    tmp = None
    try:
        # Sessione chiusa bene: si registra e subito dopo non diverge niente.
        tmp = repo()
        registra(radice=tmp)
        div, note = confronta(radice=tmp)
        prova("dopo una registrazione pulita non diverge niente", div == [], str(div))
        testo = io.open(os.path.join(tmp, RIPRESA), encoding="utf-8").read()
        prova("l'impronta finisce nel file di ripresa", APERTURA in testo, "")
        prova("l'impronta sta in coda e non in testa",
              testo.index("# Resume prompt") < testo.index(APERTURA), "")
        prova("l'impronta è un commento, quindi non si vede nel rendering",
              testo.strip().endswith(CHIUSURA), "")

        # Il difetto che questa prova pianta: registrare scrive nel file di ripresa, e se quel
        # file entra nell'impronta la registrazione invalida se stessa. Vale anche dove il file
        # sia tracciato, cioè dove la convenzione del progetto ospite non regga.
        git("add", "-A", radice=tmp)
        git("commit", "-q", "-m", "il file di ripresa entra in git", radice=tmp)
        registra(radice=tmp)
        div, _n = confronta(radice=tmp)
        prova("negativo: registrare non invalida se stesso nemmeno con il file di ripresa tracciato",
              div == [], str(div))

        # Il caso che il programma esiste per cogliere: un commit dopo la registrazione.
        io.open(os.path.join(tmp, "codice.txt"), "a", encoding="utf-8").write("due\n")
        git("add", "-A", radice=tmp)
        git("commit", "-q", "-m", "lavoro della sessione caduta", radice=tmp)
        div, note = confronta(radice=tmp)
        prova("un commit dopo la registrazione si vede", any("commit dopo" in d for d in div),
              str(div))
        prova("il commit perduto si nomina, non si conta soltanto",
              any("lavoro della sessione caduta" in d for d in div), str(div))

        # Un file lasciato a metà nell'albero di lavoro.
        registra(radice=tmp)
        io.open(os.path.join(tmp, "a-meta.txt"), "w", encoding="utf-8").write("interrotto\n")
        div, note = confronta(radice=tmp)
        prova("un file comparso dopo la registrazione si vede",
              any("albero di lavoro non è quello registrato" in d for d in div), str(div))
        prova("negativo: non pretende di sapere che cosa contenga",
              not any("interrotto" in d for d in div), str(div))

        # Lo snapshot della memoria rimasto indietro.
        io.open(os.path.join(tmp, INDICE), "w", encoding="utf-8").write(
            "Commit di riferimento: 0123456\n")
        div, note = confronta(radice=tmp)
        prova("uno snapshot di memoria arretrato si segnala",
              any("index.md dichiara il commit" in d for d in div), str(div))

        # L'ancora scritta nel commit che chiude il giro: resta indietro di uno per costruzione.
        ancora = git("rev-parse", "--short", "HEAD", radice=tmp).strip()
        io.open(os.path.join(tmp, INDICE), "w", encoding="utf-8").write(
            "Commit di riferimento: " + ancora + "\n")
        os.makedirs(os.path.join(tmp, "tools"), exist_ok=True)
        io.open(os.path.join(tmp, "tools", "strumento.py"), "w", encoding="utf-8").write("x\n")
        git("add", INDICE, "tools/strumento.py", radice=tmp)
        git("commit", "-q", "-m", "chiusura del giro con ancora", radice=tmp)
        div, note = confronta(radice=tmp)
        prova("negativo: l'ancora indietro solo di commit di memoria e strumenti non diverge",
              not any("index.md dichiara il commit" in d for d in div), str(div))
        prova("l'ancora indietro solo di memoria lo dice fra le note",
              any("fotografa ancora il presente" in n for n in note), str(note))

        # Il caso che la tolleranza non deve assolvere: un commit di codice dopo l'ancora.
        io.open(os.path.join(tmp, "codice.txt"), "a", encoding="utf-8").write("tre\n")
        git("add", "codice.txt", radice=tmp)
        git("commit", "-q", "-m", "codice dopo l'ancora", radice=tmp)
        div, note = confronta(radice=tmp)
        prova("un commit di codice dopo l'ancora torna a essere una divergenza",
              any("index.md dichiara il commit" in d for d in div), str(div))

        # La chiusura di un passo di codice: snapshot e codice nello stesso commit, con l'ancora
        # al commit di partenza. Non è una divergenza, ed è il caso ordinario di ogni chiusura.
        partenza = git("rev-parse", "--short", "HEAD", radice=tmp).strip()
        io.open(os.path.join(tmp, INDICE), "w", encoding="utf-8").write(
            "Commit di riferimento: " + partenza + "\n")
        io.open(os.path.join(tmp, "codice.txt"), "a", encoding="utf-8").write("quattro\n")
        git("add", INDICE, "codice.txt", radice=tmp)
        git("commit", "-q", "-m", "chiusura di un passo di codice", radice=tmp)
        div, note = confronta(radice=tmp)
        prova("negativo: lo snapshot scritto nella chiusura di codice non diverge",
              not any("index.md dichiara il commit" in d for d in div), str(div))
        prova("lo snapshot della chiusura di codice lo dice fra le note",
              any("commit da cui parte la chiusura" in n for n in note), str(note))

        # E un commit di codice dopo quella chiusura torna a essere una divergenza.
        io.open(os.path.join(tmp, "codice.txt"), "a", encoding="utf-8").write("cinque\n")
        git("add", "codice.txt", radice=tmp)
        git("commit", "-q", "-m", "codice dopo la chiusura", radice=tmp)
        div, note = confronta(radice=tmp)
        prova("un commit di codice dopo la chiusura con snapshot diverge di nuovo",
              any("index.md dichiara il commit" in d for d in div), str(div))

        # Una scheda ancorata a un commit che non esiste.
        io.open(os.path.join(tmp, CONTESTO, "STACK.md"), "w", encoding="utf-8").write(
            "---\nlast-verified-commit: deadbee\n---\n")
        div, note = confronta(radice=tmp)
        prova("una scheda ancorata a un commit inesistente si segnala",
              any("STACK.md" in d and "non esiste" in d for d in div), str(div))

        # E il caso in cui il segnaposto del greenfield non va scambiato per un difetto.
        io.open(os.path.join(tmp, CONTESTO, "STACK.md"), "w", encoding="utf-8").write(
            "---\nlast-verified-commit: PENDING-FIRST-COMMIT\n---\n")
        div, note = confronta(radice=tmp)
        prova("negativo: il segnaposto del greenfield non è una divergenza",
              not any("STACK.md" in d for d in div), str(div))

        shutil.rmtree(tmp, ignore_errors=True)

        # Il tranello dei worktree: un secondo albero su una branch che ha fatto avanzare la
        # memoria. Da qui, cioè dalla branch indietro, la memoria locale è ben formata e vecchia.
        tmp = repo()
        altro = tempfile.mkdtemp(prefix="verifica-ripresa-albero-")
        albero = os.path.join(altro, "avanti")
        git("worktree", "add", "-q", "-b", "avanti", albero, radice=tmp)
        prova("negativo: un secondo albero senza memoria diversa non è una divergenza",
              not any("memoria più avanti" in d for d in confronta(radice=tmp)[0]), "")
        os.makedirs(os.path.join(albero, ".claude", "memory"), exist_ok=True)
        io.open(os.path.join(albero, ".claude", "memory", "decisions.md"), "w",
                encoding="utf-8").write("## ADR-001\n")
        git("add", "-A", radice=albero)
        git("commit", "-q", "-m", "decisione presa nell'altro albero", radice=albero)
        div, _n = confronta(radice=tmp)
        prova("la memoria più avanti in un altro albero si segnala",
              any("memoria più avanti" in d and "decisions.md" in d for d in div), str(div))
        prova("la segnalazione nomina il percorso dell'albero autorevole",
              any(albero in d or albero.replace("\\", "/") in d for d in div), str(div))
        div, _n = confronta(radice=albero)
        prova("negativo: dall'albero più avanti non si segnala niente",
              not any("memoria più avanti" in d for d in div), str(div))
        io.open(os.path.join(albero, ".claude", "memory", "decisions.md"), "a",
                encoding="utf-8").write("## ADR-002\n")
        git("merge", "-q", "avanti", radice=tmp)
        div, _n = confronta(radice=tmp)
        prova("dopo la fusione resta segnalata la sola memoria non committata dell'altro albero",
              any("non committate: .claude/memory/decisions.md" in d for d in div)
              and not any("assenti qui" in d for d in div), str(div))
        git("worktree", "remove", "--force", albero, radice=tmp)
        shutil.rmtree(altro, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)

        # Un repository senza file di ripresa: lo dice invece di fallire.
        tmp = repo()
        os.remove(os.path.join(tmp, RIPRESA))
        div, note = confronta(radice=tmp)
        prova("senza file di ripresa lo dichiara come divergenza",
              any("non esiste" in d and "RESUME-PROMPT" in d for d in div), str(div))

        # Un file di ripresa senza impronta: è la prima corsa, non un difetto.
        io.open(os.path.join(tmp, RIPRESA), "w", encoding="utf-8").write("# Resume prompt\n")
        div, note = confronta(radice=tmp)
        prova("negativo: la prima corsa non è una divergenza", div == [], str(div))
        prova("la prima corsa lo dice fra le note",
              any("prima corsa" in n for n in note), str(note))

        # La lettura dell'impronta regge una riga sporca invece di rompersi.
        d = leggi_impronta(APERTURA + "\ncommit: abc123\nalbero: xyz\nspazzatura\n" + CHIUSURA)
        prova("l'impronta si legge anche con una riga che non le appartiene",
              d and d["commit"] == "abc123", str(d))
        prova("negativo: un'impronta senza i campi che servono non si legge a metà",
              leggi_impronta(APERTURA + "\ncommit: abc\n" + CHIUSURA) is None, "")

        # Una voce parcheggiata fuori dal registro è un debito che la ripresa deve nominare.
        div, note = confronta(radice=tmp)
        prova("negativo: senza note parcheggiate non si segnala nessun debito",
              not any("debito di memoria" in n for n in note), str(note))
        io.open(os.path.join(tmp, "_notes", "PENDENTE-voce-worklog.md"), "w", encoding="utf-8").write(
            "\n# Voce del 10 novembre\n\ntesto\n")
        io.open(os.path.join(tmp, "_notes", "appunti-PENDENTE.md"), "w", encoding="utf-8").write("altro\n")
        div, note = confronta(radice=tmp)
        debiti = [n for n in note if "debito di memoria" in n]
        prova("una nota parcheggiata si segnala con nome e titolo",
              len(debiti) == 1 and "PENDENTE-voce-worklog.md" in debiti[0] and "Voce del 10 novembre" in debiti[0],
              str(note))
    finally:
        if tmp:
            import shutil as _s
            _s.rmtree(tmp, ignore_errors=True)

    # --- ripresa dopo /clear o compattazione
    d = repo()
    try:
        os.makedirs(os.path.join(d, "_notes"), exist_ok=True)
        with io.open(os.path.join(d, RIPRESA), "w", encoding="utf-8", newline="\n") as f:
            f.write("## Stato di oggi\n\nlavoro in corso sul modulo X\n\n---\n\n## Cronologia vecchia\n\nnon deve comparire\n")
        uscita = dopo_azzeramento(d, "clear")
        prova("dopo /clear la testa del file di ripresa entra nel contesto",
              "lavoro in corso sul modulo X" in uscita and "ISTRUZIONE PER L'AGENTE" in uscita, uscita)
        prova("dopo /clear la cronologia sotto la linea resta fuori", "non deve comparire" not in uscita, uscita)
        prova("dopo una compattazione vale lo stesso", "lavoro in corso sul modulo X" in dopo_azzeramento(d, "compact"))
        prova("negativo: all'avvio ordinario non stampa niente", dopo_azzeramento(d, "startup") == "" and dopo_azzeramento(d, "") == "")
        with io.open(os.path.join(d, RIPRESA), "w", encoding="utf-8", newline="\n") as f:
            f.write("## Testa lunga\n\n" + ("riga di stato\n" * 2000))
        lunga = dopo_azzeramento(d, "clear")
        prova("una testa oltre il tetto viene tagliata e lo dichiara",
              len(lunga) < TETTO_TESTA_RIPRESA + 1000 and "testa tagliata" in lunga, str(len(lunga)))
        os.remove(os.path.join(d, RIPRESA))
        prova("senza file di ripresa non stampa niente", dopo_azzeramento(d, "clear") == "")
    finally:
        shutil.rmtree(d, ignore_errors=True)

    larghezza = max(len(n) for n, _, _ in esiti)
    falliti = 0
    for nome, ok, dettaglio in esiti:
        if not ok:
            falliti += 1
        print("  %s  %s%s" % (nome.ljust(larghezza), "ok" if ok else "FALLITO",
                              ("  " + dettaglio[:160]) if (dettaglio and not ok) else ""))
    print("")
    print("%d prove, %d fallite." % (len(esiti), falliti))
    return 1 if falliti else 0



def segnala_consegne(radice=None):
    """Le consegne sono del progetto, non della sessione che le ha prodotte."""
    base = Path(radice or ".").resolve()
    candidati = [Path(__file__).with_name("consegne-progetto.py"), base / ".claude/templates/tools/consegne-progetto.py"]
    helper = next((p for p in candidati if p.is_file()), None)
    if helper is None:
        if (base / ".claude/memory/consegne").exists():
            print("consegne: helper mancante, registro non verificato")
            return True
        return False
    try:
        spec = importlib.util.spec_from_file_location("consegne_progetto", helper)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        righe, pendenti = modulo.opening(base)
        for riga in righe:
            print(riga)
        return pendenti
    except Exception as exc:
        print("consegne: controllo non eseguito (%s)" % type(exc).__name__)
        return True


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--registra", action="store_true",
                   help="scrive l'impronta nel file di ripresa; si fa a fine sessione")
    p.add_argument("--breve", action="store_true", help="una riga di esito, per un hook")
    p.add_argument("--hook", action="store_true",
                   help="come --breve, ma esce sempre con zero: vedi la nota in fondo")
    p.add_argument("--radice", help="radice del repository; per difetto la cartella corrente")
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--dopo-azzeramento", action="store_true",
                   help="hook SessionStart: se la sessione nasce da /clear o da una compattazione, stampa la testa del file di ripresa")
    p.add_argument("--sorgente", help="con --dopo-azzeramento: il valore di source, invece di leggerlo da stdin")
    a = p.parse_args()

    if a.self_test:
        return self_test()

    if a.dopo_azzeramento:
        segnala_consegne(a.radice)
        testo = dopo_azzeramento(a.radice, a.sorgente if a.sorgente is not None else sorgente_da_stdin())
        if testo:
            sys.stdout.write(testo)
        return 0

    if a.hook:
        a.breve = True

    consegne_pendenti = segnala_consegne(a.radice) if not a.registra else False

    if not a.registra:
        base = Path(a.radice or ".").resolve()
        candidati = [Path(__file__).with_name("stato-template.py"), base / ".claude/templates/tools/stato-template.py"]
        helper = next((p for p in candidati if p.is_file()), None)
        if helper:
            try:
                spec = importlib.util.spec_from_file_location("stato_template", helper)
                modulo = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(modulo)
                print(modulo.stato(base)["messaggio"])
                if (base / ".claude/ultimo-allineamento.md").is_file():
                    print("Ultima consegna: leggere .claude/ultimo-allineamento.md")
            except Exception as exc:
                print("template: confronto non eseguito (%s)" % type(exc).__name__)

    try:
        if a.registra:
            dove = registra(radice=a.radice)
            print("impronta registrata in " + dove)
            return 0

        divergenze, note = confronta(radice=a.radice)
        if a.breve:
            if divergenze:
                print("ripresa: %d divergenze fra il file di ripresa e lo stato reale" % len(divergenze))
            else:
                print("ripresa: il file di ripresa descrive lo stato corrente")
            return 1 if divergenze or consegne_pendenti else 0

        if divergenze:
            print("Fra l'ultima registrazione e adesso è successo qualcosa che il file di")
            print("ripresa non racconta. In ordine, che cosa guardare:")
            print("")
            for i, d in enumerate(divergenze, 1):
                print("  %d. %s" % (i, d))
            print("")
        else:
            print("Il file di ripresa descrive lo stato corrente: nessuna divergenza.")
            print("")
        if note:
            for n in note:
                print("  nota: " + n)
            print("")
        print("Questo controllo legge fatti di git e non giudizi: non sa se il lavoro fatto fosse")
        print("giusto, e soprattutto non sa se una decisione presa a voce sia stata scritta, che")
        print("è il buco che la regola sulla persistenza previene a monte invece di rilevare qui.")
        return 1 if divergenze or consegne_pendenti else 0
    except Errore as e:
        sys.stderr.write(str(e) + "\n")
        return 2


if __name__ == "__main__":
    # Il codice di uscita dice a una persona, o a CI, se il file di ripresa e' divergente,
    # e resta quello. Verso un hook SessionStart non dice niente: Claude Code tratta
    # qualunque valore diverso da zero come un errore, scarta lo standard output e mostra
    # una riga di fallimento senza contenuto, cosi' che proprio l'avviso di divergenza,
    # cioe' il solo caso in cui questo controllo ha qualcosa da dire, sia il caso in cui
    # la sessione non lo legge. Con --hook l'esito resta nella riga di testo e l'uscita
    # e' sempre zero.
    _codice = main()
    sys.exit(0 if "--hook" in sys.argv else _codice)

