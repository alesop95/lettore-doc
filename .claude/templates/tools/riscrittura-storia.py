#!/usr/bin/env python3
"""Toglie righe note da tutta la storia di un repository, con copia, verifica, pubblicazione e ancore.

Perché esiste. Quando il template toglie un dato da un file che propaga, la correzione arriva
nei file correnti dei progetti ma non nella loro storia: il 2026-12-03 un nome di repository,
un dominio e una vecchia regola con caselle di posta, tolti dal template settimane prima,
stavano ancora nella storia di molti repository, quasi tutti pubblici, dove nessun controllo
sui file correnti li vede (L-010 di un progetto istanziato). La sanatura di
due di quei repository, fatta a mano, ha mostrato il secondo problema: riscrivere la storia
cambia l'hash di ogni commit, e tutte le ancore delle schede (`last-verified-commit`) restano
agganciate a commit che non sono più antenati di HEAD, con `verifica-schede` che ferma `chiudi`
(L-011). Questo strumento fa le due cose insieme, un repository per volta e in modo ripetibile.

Che cosa fa. `prepara` lavora solo su copie: fa una copia mirror del repository nella cartella
di backup, ne fa una seconda e la riscrive con git-filter-repo, con le sostituzioni di un file
privato nel formato di `--replace-text` (`testo==>sostituto` oppure `regex:...==>...`), applicate
ai contenuti e ai messaggi di commit. Poi verifica che nella copia riscritta non resti nessuna
occorrenza, che il numero di commit e l'insieme di rami e tag siano invariati, e che la punta di
ogni ramo sia identica all'originale. L'ultima verifica è quella che conta: la sanatura serve
quando i file correnti sono già puliti, quindi una punta che cambia vuol dire che una
sostituzione tocca contenuto legittimo, per esempio un dominio nudo che il progetto cita a
ragione. Le sostituzioni vanno ancorate al contesto esatto della riga. Confrontare la punta con
le sostituzioni applicate a mano non basta, perché passa per costruzione anche con una regola
troppo larga: lo ha mostrato l'autotest alla prima stesura. Quando la punta deve cambiare di
proposito si dichiara con `--consenti-punta`, e allora ogni file cambiato deve coincidere con il
vecchio contenuto a cui si applicano le stesse sostituzioni. `pubblica`, che lancia il
proprietario, controlla che il repository e il remoto non siano cambiati dalla preparazione,
spinge con forza i soli rami e tag che il remoto già ha, riallinea la cartella di lavoro, toglie
gli oggetti vecchi, verifica sul remoto e rimappa le ancore delle schede con la commit-map; con
`--committa-ancore` committa e spinge quel solo cambiamento. Se una corsa si interrompe a metà,
per esempio per un timeout di rete dopo la spinta, rilanciarla riparte dal punto raggiunto: un
HEAD già uguale alla punta riscritta è uno stato previsto, non una divergenza (L-014 di un
progetto istanziato). I comandi di rete si ritentano tre volte prima di fermarsi. `rimuovi`
elenca le copie verificate che hanno almeno il numero di giorni dato e, con `--applica`, le
toglie; lo lancia il proprietario quando il promemoria lo dice. Lo strumento non installa avvii
automatici e non programma niente da sé (L-013).

Regole per percorso. Lo stesso dato può dover sparire da una parte del repository e restare in
un'altra: un documento che lo contiene di diritto, oppure file arrivati da un altro progetto in
cui un nome non deve stare mentre nelle pagine proprie resta. Nel file delle sostituzioni una
riga `esente:<schema>` sottrae a ogni regola i percorsi che corrispondono, e una riga
`in:<schema>[|<schema>...]::<regola>` applica quella regola soltanto lì. Gli schemi sono quelli
di fnmatch sul percorso con le barre in avanti, e `*` attraversa anche le cartelle. Le regole
senza `in:` valgono anche per i messaggi di commit; quelle con `in:` no, perché un messaggio non
ha percorso. La riscrittura passa dal `--file-info-callback` di git-filter-repo, che vede insieme
percorso e contenuto, e chiama la stessa funzione `applica` con cui la verifica riconta i residui
e confronta le punte: riscrittura e verifica non possono divergere. Anche i nomi dei file passano
dalle regole globali, perché `--replace-text` non li tocca e un nome che porta il dato lo
ripubblica in ogni diff; un percorso esente non si rinomina.

Che cosa non fa. Non tocca un repository con modifiche tracciate aperte, con uno stash o con più
alberi di lavoro: il lavoro di un'altra sessione non si riscrive. Non vede i file binari, come
non li vede `--replace-text`. Non riscrive i cloni altrui: chi ne ha uno deve riclonare. Le copie
mirror contengono proprio ciò che si toglie, quindi la cartella di backup va scelta fuori dalle
cartelle sincronizzate. Il file delle sostituzioni contiene i valori reali e vive nel livello
privato del progetto che lancia la sanatura, mai in un file tracciato.

Uso:
  python riscrittura-storia.py prepara --repo <repo> [--repo <repo> ...] --sostituzioni <file-privato> --backup <cartella>
  python riscrittura-storia.py pubblica --repo <repo> --backup <cartella> [--committa-ancore]
  python riscrittura-storia.py ancore --repo <repo> --mappa <cartella>/<nome-repo>/commit-map
  python riscrittura-storia.py rimuovi --backup <cartella> [--giorni 30] [--applica]
  python riscrittura-storia.py --autotest

Codici: 0 riuscito, 1 riscontri o verifica fallita, 2 uso scorretto o prerequisito mancante.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CAMPI_ANCORA = ("last-verified-commit", "generated-from-commit", "last-verified")
RIGA_ANCORA = re.compile(r"^(\s*(?:%s)\s*:\s*)([0-9a-f]{7,40})(\s*)$" % "|".join(CAMPI_ANCORA))
RIGA_RIFERIMENTO = re.compile(r"(Commit di riferimento:\s*)([0-9a-f]{7,40})")
MESSAGGIO_ANCORE = "Ancore delle schede rimappate dopo la sanatura della storia"


class Fermo(Exception):
    """Condizione che ferma un repository senza toccarlo."""


def git(cartella, *args, controlla=True, ingresso=None):
    p = subprocess.run(["git", "-C", str(cartella), *args], capture_output=True, input=ingresso)
    if controlla and p.returncode != 0:
        raise Fermo("git %s: %s" % (" ".join(args[:3]), p.stderr.decode("utf-8", "replace").strip()[:300]))
    return p.stdout.decode("utf-8", "replace").strip()


def git_rete(cartella, *args, tentativi=3, attesa=10):
    """Un comando che parla con il remoto: un errore transitorio non deve fermare la corsa."""
    for n in range(1, tentativi + 1):
        try:
            return git(cartella, *args)
        except Fermo:
            if n == tentativi:
                raise
            time.sleep(attesa)


class Regole:
    """Le regole di un file di sostituzioni: ciascuna con gli schemi dei percorsi a cui si limita
    (None se vale ovunque), più gli schemi dei percorsi esenti da tutte."""

    def __init__(self):
        self.regole = []   # (tipo, sinistra, destra, schemi o None)
        self.esenti = []
        self._cache = {}

    def per(self, percorso):
        """Le regole che valgono per un percorso; None è un messaggio di commit."""
        if percorso in self._cache:
            return self._cache[percorso]
        if percorso is None:
            scelte = [r for r in self.regole if r[3] is None]
        elif any(fnmatch.fnmatchcase(percorso, s) for s in self.esenti):
            scelte = []
        else:
            scelte = [r for r in self.regole if r[3] is None or any(fnmatch.fnmatchcase(percorso, s) for s in r[3])]
        self._cache[percorso] = scelte
        return scelte


def leggi_sostituzioni(percorso):
    regole = Regole()
    for n, riga in enumerate(Path(percorso).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not riga.strip() or riga.lstrip().startswith("#"):
            continue
        if riga.startswith("esente:"):
            regole.esenti.append(riga[7:].strip())
            continue
        schemi = None
        if riga.startswith("in:"):
            testa, sep, riga = riga[3:].partition("::")
            if not sep or not testa.strip():
                raise Fermo("riga %d: la forma è in:<schema>[|<schema>]::<regola>" % n)
            schemi = [s.strip() for s in testa.split("|") if s.strip()]
        sinistra, freccia, destra = riga.partition("==>")
        if not freccia:
            destra = "***REMOVED***"
        if sinistra.startswith("glob:"):
            raise Fermo("riga %d: le regole glob: non sono gestite dalla verifica" % n)
        if sinistra.startswith("regex:"):
            regole.regole.append(("regex", re.compile(sinistra[6:].encode("utf-8")), destra.encode("utf-8"), schemi))
        else:
            if sinistra.startswith("literal:"):
                sinistra = sinistra[8:]
            regole.regole.append(("testo", sinistra.encode("utf-8"), destra.encode("utf-8"), schemi))
    if not regole.regole:
        raise Fermo("file delle sostituzioni vuoto")
    return regole


def applica(regole, dati, percorso=None):
    """Le sostituzioni che valgono per il percorso; percorso None è un messaggio di commit.
    È la stessa funzione che il callback di git-filter-repo chiama durante la riscrittura."""
    # git-filter-repo salta i blob che hanno un byte nullo nei primi 8 KiB: la verifica fa lo stesso.
    if b"\0" in dati[:8192]:
        return dati
    for tipo, sinistra, destra, _ in regole.per(percorso):
        dati = sinistra.sub(destra, dati) if tipo == "regex" else dati.replace(sinistra, destra)
    return dati


MARCA_MESSAGGIO = b"\0MESSAGGIO"


def conta_residui(cartella, regole):
    """Occorrenze del lato sinistro in tutti i diff e i messaggi raggiungibili da un riferimento,
    ciascuna contata con le sole regole che valgono per il percorso del diff in cui sta."""
    cmd = ["git", "-C", str(cartella), "-c", "core.quotepath=off", "log", "--all", "-p", "--no-color",
           "--no-textconv", "--no-ext-diff", "--no-renames", "--format=%x00MESSAGGIO%n%B"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    totale, attive = 0, regole.per(None)
    for riga in p.stdout:
        if riga.startswith(MARCA_MESSAGGIO):
            attive = regole.per(None)
            continue
        if riga.startswith(b"diff --git "):
            nome = riga.rstrip(b"\r\n").split(b" b/", 1)[-1].decode("utf-8", "surrogateescape")
            attive = regole.per(nome)
        for tipo, sinistra, _, _ in attive:
            totale += len(sinistra.findall(riga)) if tipo == "regex" else riga.count(sinistra)
    p.wait()
    if p.returncode != 0:
        raise Fermo("git log non leggibile in %s" % cartella)
    return totale


CARICA = r'''
g = globals()
if "_rs_regole" not in g:
    import importlib.util
    s = importlib.util.spec_from_file_location("riscrittura_storia", %(strumento)r)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    g["_rs_applica"], g["_rs_rinomina"], g["_rs_regole"] = m.applica, m.rinomina, m.leggi_sostituzioni(%(sostituzioni)r)
'''

# I contenuti: il callback riceve il nome originale e lo usa per scegliere le regole, come la verifica.
CALLBACK = CARICA + r'''
if mode == b"160000":
    return (filename, mode, blob_id)
prima = value.get_contents_by_identifier(blob_id)
dopo = g["_rs_applica"](g["_rs_regole"], prima, filename.decode("utf-8", "surrogateescape"))
if dopo == prima:
    return (filename, mode, blob_id)
return (filename, mode, value.insert_file_with_contents(dopo))
'''

# I nomi: --file-info-callback non e' chiamato sulle cancellazioni e non si combina con
# --filename-callback, quindi un file rinominato li' e poi cancellato sopravviveva con il nome
# nuovo. Il callback del commit vede ogni modifica, cancellazioni comprese, e gira dopo i contenuti.
CALLBACK_NOMI = CARICA + r'''
for c in commit.file_changes:
    if c.filename:
        c.filename = g["_rs_rinomina"](g["_rs_regole"], c.filename.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
'''


def rinomina(regole, nome):
    """Il nome di un file dopo le regole globali: --replace-text non tocca i nomi, e un nome che
    porta il dato lo ripubblica in ogni diff. Un percorso esente resta com'è."""
    if any(fnmatch.fnmatchcase(nome, s) for s in regole.esenti):
        return nome
    return applica(regole, nome.encode("utf-8", "surrogateescape"), None).decode("utf-8", "surrogateescape")


def comando_riscrittura(regole, file_sost, dove):
    """I contenuti e i nomi dei file passano dal callback, che chiama le stesse funzioni della
    verifica; i messaggi da un file con le sole regole senza `in:`."""
    base = [sys.executable, "-m", "git_filter_repo", "--prune-empty", "never",
            "--prune-degenerate", "never", "--force", "--quiet"]
    righe = [r for r in Path(file_sost).read_text(encoding="utf-8-sig").splitlines()
             if r.strip() and not r.lstrip().startswith("#") and not r.startswith(("esente:", "in:"))]
    messaggi = dove / "messaggi.txt"
    messaggi.write_text("\n".join(righe) + "\n", encoding="utf-8")
    valori = {"strumento": Path(__file__).resolve().as_posix(), "sostituzioni": Path(file_sost).resolve().as_posix()}
    return base + ["--commit-callback", CALLBACK_NOMI % valori, "--file-info-callback", CALLBACK % valori,
                   "--replace-message", str(messaggi)], messaggi


def riferimenti(cartella):
    # Solo rami e tag, cioè ciò che si pubblica: git-filter-repo toglie il remoto origin dalla copia
    # riscritta, e in una copia mirror con quel remoto spariscono anche i refs/remotes copiati.
    righe = git(cartella, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/tags").splitlines()
    return {r.split(" ", 1)[1]: r.split(" ", 1)[0] for r in righe if r}


def albero(cartella, rif):
    voci = {}
    for voce in git(cartella, "ls-tree", "-r", "-z", rif).split("\0"):
        if voce:
            meta, nome = voce.split("\t", 1)
            voci[nome] = meta.split()[2]
    return voci


def blob(cartella, oggetto):
    return subprocess.run(["git", "-C", str(cartella), "cat-file", "blob", oggetto], capture_output=True, check=True).stdout


def filter_repo_disponibile():
    p = subprocess.run([sys.executable, "-m", "git_filter_repo", "--version"], capture_output=True)
    return p.returncode == 0


def rimuovi_albero(percorso):
    def sblocca(funzione, voce, _):
        os.chmod(voce, stat.S_IWRITE)
        funzione(voce)
    if Path(percorso).exists():
        shutil.rmtree(percorso, onerror=sblocca)


def scrivi_json(percorso, dati):
    Path(percorso).write_text(json.dumps(dati, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def stato_pulito(repo):
    if git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise Fermo("modifiche tracciate aperte: forse il lavoro di un'altra sessione")
    if git(repo, "stash", "list"):
        raise Fermo("uno stash presente")
    if len(git(repo, "worktree", "list").splitlines()) > 1:
        raise Fermo("più di un albero di lavoro")


def prepara_uno(repo, regole, file_sost, backup, consenti_punta=False):
    repo = Path(repo).resolve()
    if not (repo / ".git").exists():
        raise Fermo("non è un repository git")
    stato_pulito(repo)
    prima = conta_residui(repo, regole)
    if prima == 0:
        return "già pulito, niente da fare"
    remoto = git(repo, "remote", "get-url", "--push", "origin")
    dove = backup / repo.name
    dove.mkdir(parents=True, exist_ok=True)
    mirror, lavoro = dove / "mirror.git", dove / "lavoro.git"
    if (dove / "stato.json").is_file():
        vecchio = json.loads((dove / "stato.json").read_text(encoding="utf-8"))
        if vecchio.get("verificato"):
            raise Fermo("già pubblicato il %s, ma ha di nuovo residui: serve una copia nuova" % vecchio["verificato"])
        # Una copia mirror non si cancella mai da sé: con HEAD cambiato può essere una pubblicazione
        # interrotta, e rifare la copia dalla storia già riscritta distruggerebbe l'unico backup.
        if vecchio.get("head_prima") != git(repo, "rev-parse", "HEAD"):
            raise Fermo("HEAD diverso dalla preparazione precedente: se la pubblicazione si è "
                        "interrotta si rilancia pubblica; altrimenti si sposta a mano %s" % dove)
    if not mirror.exists():
        git(repo, "clone", "-q", "--mirror", str(repo), str(mirror))
    rimuovi_albero(lavoro)
    git(dove, "clone", "-q", "--mirror", str(mirror), str(lavoro))
    comando, messaggi = comando_riscrittura(regole, file_sost, dove)
    p = subprocess.run(comando, cwd=str(lavoro), capture_output=True)
    if messaggi is not None:
        # contiene valori reali: non resta accanto alla copia
        messaggi.unlink()
    if p.returncode != 0:
        raise Fermo("git-filter-repo: " + p.stderr.decode("utf-8", "replace").strip()[:300])

    dopo = conta_residui(lavoro, regole)
    if dopo:
        raise Fermo("dopo la riscrittura restano %d occorrenze" % dopo)
    n_prima = git(mirror, "rev-list", "--branches", "--tags", "--count")
    n_dopo = git(lavoro, "rev-list", "--branches", "--tags", "--count")
    if n_prima != n_dopo:
        raise Fermo("commit %s prima e %s dopo" % (n_prima, n_dopo))
    rif_prima, rif_dopo = riferimenti(mirror), riferimenti(lavoro)
    if set(rif_prima) != set(rif_dopo):
        raise Fermo("l'insieme dei riferimenti è cambiato")
    for rif in (r for r in rif_prima if r.startswith("refs/heads/")):
        a, b = albero(mirror, rif_prima[rif]), albero(lavoro, rif_dopo[rif])
        nomi = {n: rinomina(regole, n) for n in a}
        if set(nomi.values()) != set(b):
            raise Fermo("%s: l'elenco dei file è cambiato oltre le rinomine delle regole" % rif)
        for nome in (n for n in a if a[n] != b[nomi[n]] or nomi[n] != n):
            if not consenti_punta:
                raise Fermo("%s: la punta cambia in %s, quindi una sostituzione tocca contenuto corrente: "
                            "ancorarla meglio, o dichiararlo con --consenti-punta" % (rif, nome))
            if applica(regole, blob(mirror, a[nome]), nome) != blob(lavoro, b[nomi[nome]]):
                raise Fermo("%s: %s cambia oltre le sostituzioni" % (rif, nome))

    mappa = lavoro / "filter-repo" / "commit-map"
    shutil.copyfile(mappa, dove / "commit-map")
    (dove / "sostituzioni.percorso").write_text(str(file_sost), encoding="utf-8")
    scrivi_json(dove / "stato.json", {
        "repo": str(repo), "remoto": remoto, "ramo": git(repo, "symbolic-ref", "--short", "HEAD"),
        "head_prima": git(repo, "rev-parse", "HEAD"), "rif_prima": rif_prima, "rif_dopo": rif_dopo,
        "creato": dt.datetime.now().replace(microsecond=0).isoformat(), "residui_prima": prima,
        "commit": int(n_prima), "verificato": None,
    })
    return "pronto: %d occorrenze tolte, %s commit invariati, punte dei rami %s" % (prima, n_prima, "cambiate solo nelle sostituzioni" if consenti_punta else "identiche")


def cmd_prepara(a):
    if not filter_repo_disponibile():
        print("git-filter-repo non installato: pip install --user git-filter-repo")
        return 2
    regole = leggi_sostituzioni(a.sostituzioni)
    backup = Path(a.backup).resolve()
    backup.mkdir(parents=True, exist_ok=True)
    pronti, esito = [], 0
    for repo in a.repo:
        try:
            msg = prepara_uno(repo, regole, Path(a.sostituzioni).resolve(), backup, a.consenti_punta)
            if msg.startswith("pronto"):
                pronti.append(Path(repo).resolve())
        except Fermo as e:
            msg, esito = "saltato: %s" % e, 1
        print("%s: %s" % (Path(repo).name, msg))
    if pronti:
        # Data e ora nel nome: una seconda preparazione nello stesso giorno, su altri repository,
        # sovrascriveva lo script della prima, ancora da lanciare.
        script = backup / ("pubblica-%s.ps1" % dt.datetime.now().strftime("%Y-%m-%d-%H%M%S"))
        strumento = Path(__file__).resolve()
        righe = ["# Generato da riscrittura-storia.py prepara: un repository per riga, si ferma al primo errore."]
        for r in pronti:
            righe.append('python "%s" pubblica --repo "%s" --backup "%s" --committa-ancore; if ($LASTEXITCODE -ne 0) { Write-Host "Fermato su %s"; exit 1 }' % (strumento, r, backup, r.name))
        scade = (dt.date.today() + dt.timedelta(days=a.giorni)).isoformat()
        righe.append('Write-Host "Copie da togliere dal %s con: python %s rimuovi --backup %s --giorni %d --applica"' % (scade, strumento, backup, a.giorni))
        script.write_text("\r\n".join(righe) + "\r\n", encoding="utf-8-sig")
        print("script di pubblicazione: %s" % script)
    return esito


def remoto_teste(remoto):
    teste = {}
    for riga in git_rete(".", "ls-remote", "--heads", "--tags", remoto).splitlines():
        oggetto, rif = riga.split("\t")
        if not rif.endswith("^{}"):
            teste[rif] = oggetto
    return teste


def carica_mappa(mappa_file):
    """Da un hash vecchio, intero o abbreviato, all'hash nuovo della stessa lunghezza."""
    mappa = {}
    for riga in Path(mappa_file).read_text(encoding="utf-8").splitlines()[1:]:
        parti = riga.split()
        if len(parti) == 2:
            mappa[parti[0]] = parti[1]

    def nuovo(vecchio):
        trovati = [k for k in mappa if k.startswith(vecchio)]
        if len(trovati) != 1:
            return None
        return mappa[trovati[0]][:len(vecchio)]
    return nuovo


def rimappa_impronta(repo, nuovo):
    """Il commit dell'impronta di verifica-ripresa, nel file di ripresa privato.

    Senza questo passo la sessione successiva legge un commit registrato che non è più antenato
    di HEAD e lo dichiara come storia riscritta o ramo cambiato. Il file sta in _notes/, ignorato
    da git, quindi non entra nel commit delle ancore."""
    for nome in ("RESUME-PROMPT.md", "RESUME_PROMPT.md"):
        f = Path(repo) / "_notes" / nome
        if not f.is_file():
            continue
        testo = f.read_bytes().decode("utf-8", "surrogateescape")
        i = testo.find("<!-- impronta-ripresa")
        j = testo.find("-->", i) if i >= 0 else -1
        m = re.search(r"commit: ([0-9a-f]{40})", testo[i:j]) if j > i else None
        n = nuovo(m.group(1)) if m else None
        if n and n != m.group(1):
            a = i + m.start(1)
            f.write_bytes((testo[:a] + n + testo[a + 40:]).encode("utf-8", "surrogateescape"))
            return True
    return False


def rimappa_ancore(repo, mappa_file):
    nuovo = carica_mappa(mappa_file)
    # rglob e non glob: le schede vivono anche in sottocartelle come context/diagrams/, e con
    # glob('*.md') restavano ancorate alla storia vecchia mentre il commit delle ancore si
    # dichiarava completo (L-093 di un progetto istanziato, 2026-12-09).
    candidati = sorted((Path(repo) / ".claude" / "context").rglob("*.md"))
    candidati.append(Path(repo) / ".claude" / "memory" / "index.md")
    cambiati, irrisolti = [], []
    for f in (c for c in candidati if c.is_file()):
        righe = f.read_bytes().decode("utf-8").splitlines(keepends=True)
        mod, dentro = False, False
        for i, riga in enumerate(righe):
            corpo = riga.rstrip("\r\n")
            fine = riga[len(corpo):]
            if i == 0 and corpo.strip() == "---":
                dentro = True
                continue
            if dentro and corpo.strip() == "---":
                dentro = False
                continue
            m = RIGA_ANCORA.match(corpo) if dentro else None
            if m:
                n = nuovo(m.group(2))
                if n and n != m.group(2):
                    righe[i], mod = m.group(1) + n + m.group(3) + fine, True
                elif not n:
                    irrisolti.append("%s: %s" % (f.name, m.group(2)))
            elif f.name == "index.md":
                r = RIGA_RIFERIMENTO.search(corpo)
                if r:
                    n = nuovo(r.group(2))
                    if n and n != r.group(2):
                        righe[i], mod = corpo[:r.start(2)] + n + corpo[r.end(2):] + fine, True
        if mod:
            f.write_bytes("".join(righe).encode("utf-8"))
            cambiati.append(f)
    return cambiati, irrisolti


def cmd_ancore(a):
    cambiati, irrisolti = rimappa_ancore(a.repo, a.mappa)
    for f in cambiati:
        print("rimappata: %s" % f)
    for x in irrisolti:
        print("non nella mappa: %s" % x)
    return 0


def cmd_pubblica(a):
    repo = Path(a.repo).resolve()
    dove = Path(a.backup).resolve() / repo.name
    try:
        s = json.loads((dove / "stato.json").read_text(encoding="utf-8"))
    except OSError:
        print("%s: nessuna preparazione in %s" % (repo.name, dove))
        return 2
    lavoro = dove / "lavoro.git"
    try:
        if s.get("verificato"):
            print("%s: già pubblicato il %s" % (repo.name, s["verificato"]))
            return 0
        stato_pulito(repo)
        testa = git(repo, "rev-parse", "HEAD")
        # Una corsa interrotta dopo il riallineamento lascia HEAD sulla punta riscritta: è uno
        # stato previsto, e la corsa riparte da lì invece di fermarsi (L-014).
        riallineato = testa == s["rif_dopo"].get("refs/heads/" + s["ramo"])
        if testa != s["head_prima"] and not riallineato:
            raise Fermo("HEAD è cambiato dalla preparazione: rifare prepara")
        if riallineato and not lavoro.exists():
            raise Fermo("la copia riscritta non c'è più: verificare a mano")
        remoti = remoto_teste(s["remoto"])
        spinte, contratti = [], []
        for rif, oggetto in remoti.items():
            if rif not in s["rif_prima"]:
                raise Fermo("%s esiste sul remoto ma non in locale" % rif)
            if oggetto == s["rif_dopo"][rif]:
                continue
            # Il remoto indietro rispetto alla copia, cioè un commit locale non ancora spinto, non
            # perde niente: tutto ciò che il remoto ha sta nella copia e viene riscritto con essa
            # (2026-12-09, i commit «Lavoro aperto salvato» fatti senza push prima della sanatura).
            # Si ferma invece se il remoto ha un commit che la copia non contiene.
            if oggetto != s["rif_prima"][rif] and subprocess.run(
                    ["git", "-C", str(dove / "mirror.git"), "merge-base", "--is-ancestor",
                     oggetto, s["rif_prima"][rif]], capture_output=True).returncode != 0:
                raise Fermo("%s sul remoto ha commit che la copia locale non ha: integrare prima" % rif)
            spinte.append("%s:%s" % (rif, rif))
            # Il contratto ferma il push se fra la lettura e la spinta qualcuno ha spinto altro.
            contratti.append("--force-with-lease=%s:%s" % (rif, oggetto))
        if spinte:
            git_rete(lavoro, "push", "-q", *contratti, s["remoto"], *spinte)
        git(repo, "fetch", "-q", "--no-tags", str(lavoro), "+refs/heads/*:refs/sanatura/*")
        for ramo in git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
            if not ramo:
                continue
            if ramo == s["ramo"]:
                if not riallineato:
                    git(repo, "reset", "-q", "--hard", "refs/sanatura/" + ramo)
            else:
                git(repo, "update-ref", "refs/heads/" + ramo, "refs/sanatura/" + ramo)
        git(repo, "fetch", "-q", "--no-tags", str(lavoro), "+refs/tags/*:refs/tags/*")
        # Il riferimento di salvataggio lasciato da un vecchio git filter-branch tiene viva la storia
        # di prima: la copia lo riscrive, il repository deve riceverlo (2026-12-09, in un progetto istanziato).
        if git(lavoro, "for-each-ref", "--format=%(refname)", "refs/original"):
            git(repo, "fetch", "-q", "--no-tags", str(lavoro), "+refs/original/*:refs/original/*")
        for rif in git(repo, "for-each-ref", "--format=%(refname)", "refs/sanatura").splitlines():
            git(repo, "update-ref", "-d", rif)
        git_rete(repo, "fetch", "-q", "--prune", "origin")
        git(repo, "reflog", "expire", "--expire=now", "--all")
        git(repo, "gc", "-q", "--prune=now")
        regole = leggi_sostituzioni_da_stato(dove)
        if regole is not None and conta_residui(repo, regole):
            raise Fermo("la cartella di lavoro ha ancora residui dopo il riallineamento")
        dopo = remoto_teste(s["remoto"])
        for rif in remoti:
            if dopo.get(rif) != s["rif_dopo"][rif]:
                raise Fermo("%s sul remoto non è la punta riscritta" % rif)
    except Fermo as e:
        print("%s: fermato: %s" % (repo.name, e))
        return 1
    s["verificato"] = dt.datetime.now().replace(microsecond=0).isoformat()
    scrivi_json(dove / "stato.json", s)
    rimuovi_albero(lavoro)
    cambiati, irrisolti = rimappa_ancore(repo, dove / "commit-map")
    impronta = rimappa_impronta(repo, carica_mappa(dove / "commit-map"))
    print("%s: pubblicato e verificato sul remoto, %d ancore rimappate%s" % (
        repo.name, len(cambiati), ", impronta di ripresa rimappata" if impronta else ""))
    for x in irrisolti:
        print("   ancora non nella mappa: %s" % x)
    if cambiati and a.committa_ancore:
        rel = [str(f.relative_to(repo)).replace("\\", "/") for f in cambiati]
        git(repo, "add", "--", *rel)
        git(repo, "commit", "-q", "-m", MESSAGGIO_ANCORE, "--", *rel)
        git_rete(repo, "push", "-q", "origin", s["ramo"])
        print("   commit delle ancore spinto: %s" % git(repo, "rev-parse", "--short", "HEAD"))
    elif cambiati:
        print("   ancore modificate e da committare: %s" % ", ".join(f.name for f in cambiati))
    return 0


def leggi_sostituzioni_da_stato(dove):
    # Il file delle sostituzioni non si copia nel backup: si rilegge dove prepara l'ha preso.
    # Se non è più raggiungibile, il controllo dei residui locali si salta e lo dice.
    origine = dove / "sostituzioni.percorso"
    if origine.is_file():
        p = Path(origine.read_text(encoding="utf-8").strip())
        if p.is_file():
            return leggi_sostituzioni(p)
    print("   file delle sostituzioni non raggiungibile: residui locali non ricontati")
    return None


def cmd_rimuovi(a):
    """Le copie verificate e abbastanza vecchie: elencate, e tolte solo con --applica.

    Una copia la cui pubblicazione non è verificata resta sempre, perché è l'unico modo di
    tornare indietro. Vale anche per le copie fatte a mano prima dello strumento, se accanto al
    mirror c'è uno stato.json con creato e verificato."""
    backup = Path(a.backup).resolve()
    adesso, esito = dt.datetime.now(), 0
    for cartella in sorted(p for p in backup.iterdir() if p.is_dir()):
        f = cartella / "stato.json"
        if not f.is_file():
            continue
        s = json.loads(f.read_text(encoding="utf-8"))
        eta = (adesso - dt.datetime.fromisoformat(s["creato"])).days
        if not s.get("verificato"):
            print("resta  %s: pubblicazione non verificata" % cartella.name)
        elif eta < a.giorni:
            print("resta  %s: %d giorni su %d" % (cartella.name, eta, a.giorni))
        elif not a.applica:
            print("da togliere  %s: %d giorni, verificata il %s" % (cartella.name, eta, s["verificato"][:10]))
        else:
            rimuovi_albero(cartella)
            if cartella.exists():
                print("NON tolta  %s" % cartella.name)
                esito = 1
            else:
                print("tolta  %s" % cartella.name)
    if not a.applica:
        print("nessuna copia tolta: aggiungere --applica")
    return esito


def autotest():
    if not filter_repo_disponibile():
        print("autotest: git-filter-repo non installato, prova non eseguita")
        return 1
    base = Path(tempfile.mkdtemp(prefix="sanatura-"))
    try:
        remoto, repo, backup = base / "remoto.git", base / "repo", base / "backup"
        git(base, "init", "-q", "--bare", str(remoto))
        git(base, "init", "-q", "-b", "main", str(repo))
        git(repo, "config", "user.name", "Prova")
        git(repo, "config", "user.email", "prova@example.invalid")
        (repo / "a.txt").write_text("progetto: segreto-uno\nlegittimo: segreto\n", encoding="utf-8")
        git(repo, "add", "a.txt")
        git(repo, "commit", "-q", "-m", "primo con segreto-uno")
        primo = git(repo, "rev-parse", "HEAD")
        ctx = repo / ".claude" / "context"
        ctx.mkdir(parents=True)
        (ctx / "S.md").write_bytes(("---\r\nlast-verified-commit: %s\r\n---\r\ntesto\r\n" % primo[:7]).encode())
        (ctx / "diagrams").mkdir()
        (ctx / "diagrams" / "D.md").write_bytes(("---\nlast-verified-commit: %s\n---\ntesto\n" % primo[:7]).encode())
        (repo / "a.txt").write_text("progetto: anonimo\nlegittimo: segreto\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "secondo")
        (repo / "_notes").mkdir()
        (repo / ".gitignore").write_text("_notes/\n", encoding="utf-8")
        git(repo, "add", ".gitignore")
        git(repo, "commit", "-q", "-m", "ignora note")
        testa = git(repo, "rev-parse", "HEAD")
        (repo / "_notes" / "RESUME-PROMPT.md").write_text("x\n<!-- impronta-ripresa\ncommit: %s\n-->\n" % testa, encoding="utf-8")
        git(repo, "remote", "add", "origin", str(remoto))
        git(repo, "push", "-q", "origin", "main")
        mirror_prima = base / "prima.git"
        git(base, "clone", "-q", "--mirror", str(remoto), str(mirror_prima))
        sost = base / "sost.txt"
        sost.write_text("progetto: segreto-uno==>progetto: anonimo\nsegreto-uno==>anonimo\n", encoding="utf-8")
        regole = leggi_sostituzioni(sost)
        assert conta_residui(repo, regole) == 5, conta_residui(repo, regole)
        ns = argparse.Namespace(repo=[str(repo)], sostituzioni=str(sost), backup=str(backup), giorni=30, consenti_punta=False)
        assert cmd_prepara(ns) == 0
        assert cmd_pubblica(argparse.Namespace(repo=str(repo), backup=str(backup), committa_ancore=True)) == 0
        assert conta_residui(repo, regole) == 0
        assert conta_residui(remoto, regole) == 0
        assert (repo / "a.txt").read_text(encoding="utf-8") == "progetto: anonimo\nlegittimo: segreto\n"
        nuovo_primo = git(repo, "rev-list", "--max-parents=0", "HEAD")
        testo = (ctx / "S.md").read_bytes()
        assert ("last-verified-commit: %s\r\n" % nuovo_primo[:7]).encode() in testo, testo
        sotto = (ctx / "diagrams" / "D.md").read_bytes()
        assert ("last-verified-commit: %s\n" % nuovo_primo[:7]).encode() in sotto, sotto
        assert git(repo, "log", "-1", "--format=%s") == MESSAGGIO_ANCORE
        ripresa = (repo / "_notes" / "RESUME-PROMPT.md").read_text(encoding="utf-8")
        assert ("commit: %s" % git(repo, "rev-parse", "HEAD~1")) in ripresa, ripresa
        assert git(remoto, "rev-parse", "main") == git(repo, "rev-parse", "HEAD")
        assert json.loads((backup / "repo" / "stato.json").read_text(encoding="utf-8"))["verificato"]
        assert prepara_uno(repo, regole, sost, backup) == "già pulito, niente da fare"
        assert cmd_pubblica(argparse.Namespace(repo=str(repo), backup=str(backup), committa_ancore=True)) == 0
        largo = base / "largo.txt"
        largo.write_text("segreto==>x\n", encoding="utf-8")
        try:
            prepara_uno(repo, leggi_sostituzioni(largo), largo, base / "b2")
            raise AssertionError("una sostituzione non ancorata doveva fermare la verifica della punta")
        except Fermo as e:
            assert "la punta cambia" in str(e), e

        # Una corsa interrotta dopo spinta e riallineamento riparte da lì (L-014).
        remoto2, repo2 = base / "remoto2.git", base / "repo2"
        git(base, "clone", "-q", "--bare", str(mirror_prima), str(remoto2))
        git(base, "clone", "-q", "-b", "main", str(remoto2), str(repo2))
        ns2 = argparse.Namespace(repo=[str(repo2)], sostituzioni=str(sost), backup=str(backup), giorni=30, consenti_punta=False)
        assert cmd_prepara(ns2) == 0
        s2 = json.loads((backup / "repo2" / "stato.json").read_text(encoding="utf-8"))
        git(backup / "repo2" / "lavoro.git", "push", "-q", "--force", str(remoto2), "refs/heads/main:refs/heads/main")
        git(repo2, "fetch", "-q", str(backup / "repo2" / "lavoro.git"), "+refs/heads/main:refs/sanatura/main")
        git(repo2, "reset", "-q", "--hard", "refs/sanatura/main")
        assert git(repo2, "rev-parse", "HEAD") == s2["rif_dopo"]["refs/heads/main"]
        try:
            prepara_uno(repo2, regole, sost, backup)
            raise AssertionError("prepara su una pubblicazione interrotta doveva fermarsi")
        except Fermo as e:
            assert "HEAD diverso" in str(e), e
        assert git(backup / "repo2" / "mirror.git", "rev-parse", "refs/heads/main") == s2["rif_prima"]["refs/heads/main"]
        assert cmd_pubblica(argparse.Namespace(repo=str(repo2), backup=str(backup), committa_ancore=False)) == 0
        assert conta_residui(repo2, regole) == 0
        assert not git(repo2, "for-each-ref", "refs/sanatura")

        # Regole per percorso: un file esente conserva il dato in tutta la storia, una regola `in:`
        # tocca solo la sua cartella, e i messaggi seguono le sole regole globali.
        repo3 = base / "repo3"
        git(base, "init", "-q", "-b", "main", str(repo3))
        git(repo3, "config", "user.name", "Prova")
        git(repo3, "config", "user.email", "prova@example.invalid")
        git(repo3, "config", "core.autocrlf", "false")
        for rel, testo in (("a.txt", "ditta: Ditta Uno\n"), ("cv/main.tex", "Ditta Uno\n"),
                           ("pagine/p.md", "Prodotto\n"), ("sistema/s.md", "Prodotto\n"),
                           ("vecchio/Ditta Uno.txt", "x\n")):
            (repo3 / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo3 / rel).write_bytes(testo.encode("utf-8"))
        git(repo3, "add", "-A")
        git(repo3, "commit", "-q", "-m", "aggiunta Ditta Uno")
        (repo3 / "a.txt").write_bytes(b"ditta: Ente\n")
        (repo3 / "sistema/s.md").write_bytes(b"Servizio\n")
        (repo3 / "vecchio/Ditta Uno.txt").unlink()
        git(repo3, "add", "-A")
        git(repo3, "commit", "-q", "-m", "pulito")
        git(base, "init", "-q", "--bare", str(base / "remoto3.git"))
        git(repo3, "remote", "add", "origin", str(base / "remoto3.git"))
        sost3 = base / "sost3.txt"
        sost3.write_text("esente:cv/*\nDitta Uno==>Ente\nin:sistema/*::Prodotto==>Servizio\n", encoding="utf-8")
        regole3 = leggi_sostituzioni(sost3)
        assert applica(regole3, b"Ditta Uno", "cv/main.tex") == b"Ditta Uno"
        assert applica(regole3, b"Prodotto", "pagine/p.md") == b"Prodotto"
        assert applica(regole3, b"Prodotto", "sistema/s.md") == b"Servizio"
        assert applica(regole3, b"Prodotto Ditta Uno", None) == b"Prodotto Ente"
        # a.txt nel primo commit, il suo diff nel secondo, s.md nei due commit, il messaggio (5),
        # più il nome del file nelle intestazioni dei due diff che lo aggiungono e lo tolgono (6)
        assert conta_residui(repo3, regole3) == 11, conta_residui(repo3, regole3)
        esito3 = prepara_uno(repo3, regole3, sost3, base / "b3")
        assert esito3.startswith("pronto"), esito3
        lavoro3 = base / "b3" / "repo3" / "lavoro.git"
        assert conta_residui(lavoro3, regole3) == 0
        assert not (base / "b3" / "repo3" / "messaggi.txt").exists()
        radice3 = git(lavoro3, "rev-list", "--max-parents=0", "main")
        assert blob(lavoro3, "%s:cv/main.tex" % radice3) == b"Ditta Uno\n"
        assert blob(lavoro3, "%s:pagine/p.md" % radice3) == b"Prodotto\n"
        assert blob(lavoro3, "%s:sistema/s.md" % radice3) == b"Servizio\n"
        assert blob(lavoro3, "%s:a.txt" % radice3) == b"ditta: Ente\n"
        assert git(lavoro3, "log", "-1", "--format=%s", radice3) == "aggiunta Ente"
        # il nome di file che porta il dato si rinomina con le stesse regole
        assert blob(lavoro3, "%s:vecchio/Ente.txt" % radice3) == b"x\n"

        # rimuovi: senza --applica non tocca niente, con --giorni 0 e --applica toglie le verificate.
        assert cmd_rimuovi(argparse.Namespace(backup=str(backup), giorni=0, applica=False)) == 0
        assert (backup / "repo").exists()
        assert cmd_rimuovi(argparse.Namespace(backup=str(backup), giorni=0, applica=True)) == 0
        assert not (backup / "repo").exists() and not (backup / "repo2").exists()
    except (AssertionError, Fermo) as e:
        print("autotest fallito: %r" % (e,))
        return 1
    finally:
        rimuovi_albero(base)
    print("autotest: riscrittura, regole per percorso, verifica, pubblicazione, ripresa, ancore, ripetizione e rimozione corrette")
    return 0


def main():
    if "--autotest" in sys.argv[1:]:
        return autotest()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepara")
    p.add_argument("--repo", action="append", required=True)
    p.add_argument("--sostituzioni", required=True)
    p.add_argument("--backup", required=True)
    p.add_argument("--giorni", type=int, default=30)
    p.add_argument("--consenti-punta", action="store_true")
    p = sub.add_parser("pubblica")
    p.add_argument("--repo", required=True)
    p.add_argument("--backup", required=True)
    p.add_argument("--committa-ancore", action="store_true")
    p = sub.add_parser("ancore")
    p.add_argument("--repo", required=True)
    p.add_argument("--mappa", required=True)
    p = sub.add_parser("rimuovi")
    p.add_argument("--backup", required=True)
    p.add_argument("--giorni", type=int, default=30)
    p.add_argument("--applica", action="store_true")
    a = ap.parse_args()
    try:
        return {"prepara": cmd_prepara, "pubblica": cmd_pubblica, "ancore": cmd_ancore,
                "rimuovi": cmd_rimuovi}[a.cmd](a)
    except Fermo as e:
        print("fermato: %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
