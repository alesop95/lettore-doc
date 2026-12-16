#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Il ciclo di una ricerca sul codice: cartella, mappa, controlli, pagine, indice, Desktop.

Ogni ricerca vive in `ricerche/<nome>/`:
  ricerca.json   titolo, domanda, data di apertura, termini da mappare
  analisi.md     l'analisi scritta, tecnica e operativa, con i link a file, riga e commit
  mappa.md       generata da dove-usato.py: ogni occorrenza dei termini nell'istanza
  mappa.json     la stessa mappa come dati
  *.html         le pagine, con il design system del progetto, generate e mai scritte a mano

`genera` non pubblica una pagina che non passa i controlli delle regole di progetto: trattini,
accenti, segni del testo generato, un paragrafo di prosa per riga, giro chiuso fra testo e pagina.
Poi rigenera `ricerche/indice.html` e, se `analisi-codice.json` dichiara `cartella_desktop`, una
cartella sul Desktop con un collegamento numerato per pagina.

Si lancia dalla radice del progetto. Gli strumenti di controllo si cercano prima in `tools/` del
progetto, poi accanto a questo file e nei pacchetti del template, così lo stesso file funziona
copiato nel progetto o lanciato dal template.

    python tools/ricerca.py nuova <nome> --titolo "..." --domanda "..." --termini a,b,c
    python tools/ricerca.py mappa <nome>
    python tools/ricerca.py genera <nome>          controlli, pagine, indice, Desktop
    python tools/ricerca.py genera --tutte
    python tools/ricerca.py controlla <nome>       solo i controlli
    python tools/ricerca.py deriva <nome>          le righe citate sono ancora quelle del codice?
    python tools/ricerca.py deriva --tutte --repo . --verso albero
    python tools/ricerca.py autotest

`deriva` (dal 15/12/2026, C-345 di un progetto istanziato) confronta le righe citate da ogni link
con le stesse righe in un'altra versione del codice: per difetto il commit del manifesto nel clone,
con `--repo` e `--verso` un altro repository e un'altra revisione, dove `albero` vuol dire i file
come stanno sul disco. Ogni intervallo risulta uguale, spostato o cambiato; esce con 1 se uno e'
cambiato o sparito, perche' allora l'analisi descrive un codice che non c'e' piu'.

Una riga cambiata di proposito, per esempio da una correzione che l'analisi non puo' ancora citare
perche' il suo commit non esiste, si dichiara in `ricerca.json` sotto `deriva_dichiarata`, con la
chiave del link, `file#Lda` o `file#Lda-La`, e il motivo come valore. La deriva dichiarata si stampa
a parte e non fa uscire con 1; una dichiarazione che non corrisponde piu' a nessuna riga cambiata
invece si', perche' un'eccezione dimenticata smette di dire il vero.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

PROGETTO = Path.cwd()
RICERCHE = PROGETTO / "ricerche"
QUI = Path(__file__).resolve().parent
_conf = PROGETTO / "analisi-codice.json"
CONF = json.loads(_conf.read_text(encoding="utf-8")) if _conf.exists() else {}
SISTEMA = CONF.get("sistema", PROGETTO.name)
ETICHETTE = [x for x in (CONF.get("organizzazione"), CONF.get("descrizione")) if x]
CARTELLA_DESKTOP = CONF.get("cartella_desktop")
PAGINE = ("analisi", "mappa")


def trova(nome):
    """Uno strumento: nel progetto, accanto a questo file, o in un pacchetto del template."""
    for cand in [PROGETTO / "tools" / nome, QUI / nome, *sorted(QUI.parent.parent.glob(f"*/tools/{nome}"))]:
        if cand.is_file():
            return cand
    sys.exit(f"ricerca: strumento {nome} non trovato né nel progetto né nel template")


def nomi_riservati():
    """Nomi che una pagina non deve contenere, perché le pagine si condividono con chi mantiene
    l'istanza (direttiva del 30/11/2026): gli autori e i committer dei sorgenti con storia
    completa, letti da git, e l'elenco privato `_notes/nomi-riservati.txt`, un nome per riga,
    con persone, aziende e account che non vanno nominati. Il file sta nel livello privato
    perché l'elenco stesso è un dato riservato."""
    nomi = set()
    for nome in CONF.get("sorgenti", {}).get("storia_completa", []):
        repo = PROGETTO / "sorgenti" / nome
        if (repo / ".git").exists():
            r = subprocess.run(["git", "-C", str(repo), "log", "--format=%an%n%cn"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            nomi |= {x.strip() for x in r.stdout.splitlines()}
    # Un nome preceduto da ! nell'elenco privato è un'eccezione: un autore git che coincide con
    # l'organizzazione analizzata o con un servizio, come GitHub per i merge fatti dal web.
    eccezioni = {"github"}
    privato = PROGETTO / "_notes" / "nomi-riservati.txt"
    if privato.exists():
        for x in privato.read_text(encoding="utf-8").splitlines():
            x = x.split("#")[0].strip()
            if x.startswith("!"):
                eccezioni.add(x[1:].strip().lower())
            elif x:
                nomi.add(x)
    return sorted(n for n in nomi if len(n) >= 3 and n.lower() not in eccezioni)


def nomi_presenti(percorso, nomi):
    """Righe di un file in cui compare un nome riservato, a parole intere e senza maiuscole."""
    problemi = []
    righe = percorso.read_text(encoding="utf-8").splitlines()
    for nome in nomi:
        schema = re.compile(r"(?<![\w.@/-])" + re.escape(nome) + r"(?![\w@/-])", re.IGNORECASE)
        for n, riga in enumerate(righe, 1):
            if schema.search(riga):
                problemi.append(f"{percorso.name}:{n}: nome riservato «{nome}»")
                break
    return problemi


def py(strumento, *argomenti):
    return subprocess.run([sys.executable, str(trova(strumento)), *map(str, argomenti)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=PROGETTO)


def prosa_su_una_riga(percorso):
    """Righe di prosa spezzate: due righe consecutive non vuote fuori dalle strutture del generatore.

    Un blocco recintato, cioe' un diagramma Mermaid dal 15/12/2026, e' codice e non prosa."""
    righe = percorso.read_text(encoding="utf-8").splitlines()
    errori, dentro, recinto, i = [], False, False, 0
    if righe and righe[0] == "---":
        i = righe.index("---", 1) + 1
    precedente = ""
    for n in range(i, len(righe)):
        r = righe[n].strip()
        if r.startswith("```"):
            recinto = not recinto
            precedente = ""
            continue
        if recinto:
            continue
        if r.startswith(":::"):
            dentro = r != ":::" or not dentro
            if r == ":::":
                dentro = False
            precedente = ""
            continue
        if dentro or not r or r.startswith(("#", ">")):
            precedente = "" if not r or r.startswith("#") else r
            continue
        if precedente and not precedente.startswith(">"):
            errori.append(f"{percorso.name}:{n + 1}: paragrafo spezzato su più righe")
        precedente = r
    return errori


def link_rotti(percorso):
    """Ogni link a GitHub di un sorgente scaricato: file presente, righe dentro il file, commit noto.

    Il link si verifica sul clone locale, che è allo stesso commit del manifesto: un link a un
    commit diverso da quello del manifesto si segnala, perché la riga citata potrebbe non essere
    quella che il lettore vede."""
    sorgenti = json.loads((PROGETTO / "sorgenti" / "manifest.json").read_text(encoding="utf-8"))["sorgenti"]
    per_repo = {i["repo"].lower(): (n, i) for n, i in sorgenti.items() if i.get("accessibile")}
    # L-130: un link a un sorgente che il manifesto dichiara non accessibile non si salta in silenzio,
    # perche' allora nessun link di quel repository verrebbe verificato e il controllo direbbe verde.
    chiusi = {i["repo"].lower() for i in sorgenti.values() if not i.get("accessibile")}
    testo = percorso.read_text(encoding="utf-8")
    errori = []
    non_verificati = {}
    for repo, sha, file, da, a in re.findall(LINK_BLOB, testo):
        voce = per_repo.get(repo.lower())
        if not voce:
            if repo.lower() in chiusi:
                non_verificati[repo] = non_verificati.get(repo, 0) + 1
            continue
        nome, info = voce
        if not info["commit"].startswith(sha):
            errori.append(f"{percorso.name}: {repo}/{file} punta a {sha[:8]}, il manifesto è a {info['commit'][:8]}")
            continue
        locale = PROGETTO / "sorgenti" / nome / file
        if not locale.is_file():
            errori.append(f"{percorso.name}: {repo}/{file} non esiste")
            continue
        n = len(locale.read_text(encoding="utf-8", errors="replace").splitlines())
        for riga in (da, a):
            if riga and int(riga) > n:
                errori.append(f"{percorso.name}: {repo}/{file}#L{riga} oltre la fine del file ({n} righe)")
    for repo, sha in re.findall(r"https://github\.com/([\w.-]+/[\w.-]+)/commit/([0-9a-f]{7,40})", testo):
        voce = per_repo.get(repo.lower())
        if not voce:
            if repo.lower() in chiusi:
                non_verificati[repo] = non_verificati.get(repo, 0) + 1
            continue
        r = subprocess.run(["git", "-C", str(PROGETTO / "sorgenti" / voce[0]), "cat-file", "-e", f"{sha}^{{commit}}"],
                           capture_output=True)
        if r.returncode:
            errori.append(f"{percorso.name}: commit {sha[:8]} assente in {repo}")
    for repo, n in non_verificati.items():
        errori.append(f"{percorso.name}: {n} link a {repo} non verificabili, il manifesto dice il sorgente "
                      f"non accessibile; si aggiorna con sorgenti.py")
    return errori


LINK_BLOB = r"https://github\.com/([\w.-]+/[\w.-]+)/blob/([0-9a-f]{7,40})/([^#)\s]+)(?:#L(\d+)(?:-L(\d+))?)?"


def _righe(cartella, revisione, file):
    """Le righe di un file a una revisione, o sul disco se la revisione e' `albero`. None se manca."""
    if revisione == "albero":
        f = Path(cartella) / file
        return f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else None
    r = subprocess.run(["git", "-C", str(cartella), "show", f"{revisione}:{file}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.splitlines() if r.returncode == 0 else None


def deriva_testo(testo, cartella, verso):
    """Per ogni intervallo citato, le righe al commit del link confrontate con `verso`.

    Torna una lista di (file, da, a, commit, stato, posizioni): stato e' uguale, spostato,
    cambiato, assente (il file non c'e' piu' in `verso`) o ignoto (commit o righe non leggibili).
    Un blocco che ricorre identico piu' volte resta uguale se una delle ricorrenze e' al suo posto."""
    esiti, visti = [], set()
    for _repo, sha, file, da, a in re.findall(LINK_BLOB, testo):
        if not da or (sha, file, da, a) in visti:
            continue
        visti.add((sha, file, da, a))
        inizio, fine = int(da), int(a or da)
        prima, dopo = _righe(cartella, sha, file), _righe(cartella, verso, file)
        blocco = prima[inizio - 1:fine] if prima else []
        if not blocco or len(blocco) != fine - inizio + 1:
            esiti.append((file, inizio, fine, sha, "ignoto", []))
            continue
        if dopo is None:
            esiti.append((file, inizio, fine, sha, "assente", []))
            continue
        pos = [i + 1 for i in range(len(dopo) - len(blocco) + 1) if dopo[i:i + len(blocco)] == blocco]
        stato = "uguale" if inizio in pos else ("spostato" if pos else "cambiato")
        esiti.append((file, inizio, fine, sha, stato, pos))
    return esiti


def chiave_intervallo(file, da, a):
    """La chiave con cui `deriva_dichiarata` nomina un intervallo citato."""
    return f"{file}#L{da}" + (f"-L{a}" if a != da else "")


def applica_dichiarate(esiti, dichiarate):
    """Gli esiti con la deriva dichiarata marcata come tale, e le dichiarazioni rimaste senza deriva."""
    usate, risultato = set(), []
    for file, da, a, sha, stato, pos in esiti:
        chiave = chiave_intervallo(file, da, a)
        if stato in ("cambiato", "assente", "ignoto") and chiave in dichiarate:
            usate.add(chiave)
            stato = "dichiarato"
        risultato.append((file, da, a, sha, stato, pos))
    return risultato, sorted(set(dichiarate) - usate)


def deriva(cartella, repo=None, verso=None):
    """Stampa la deriva di una ricerca e torna il numero di intervalli cambiati o spariti."""
    testo = (cartella / "analisi.md").read_text(encoding="utf-8")
    scheda = cartella / "ricerca.json"
    dichiarate = (json.loads(scheda.read_text(encoding="utf-8")).get("deriva_dichiarata", {})
                  if scheda.exists() else {})
    if repo is None:
        sorgenti = json.loads((PROGETTO / "sorgenti" / "manifest.json").read_text(encoding="utf-8"))["sorgenti"]
        nome, info = next(((n, i) for n, i in sorgenti.items() if i.get("accessibile")), (None, None))
        if not nome:
            sys.exit("ricerca: nessun sorgente accessibile nel manifesto, deriva non misurabile")
        repo, verso = PROGETTO / "sorgenti" / nome, verso or info["commit"]
    esiti, superflue = applica_dichiarate(deriva_testo(testo, repo, verso or "HEAD"), dichiarate)
    conta = {}
    for file, da, a, sha, stato, pos in esiti:
        conta[stato] = conta.get(stato, 0) + 1
        if stato != "uguale":
            dove = f" ora a {', '.join(map(str, pos))}" if stato == "spostato" else ""
            if stato == "dichiarato":
                dove = f": {dichiarate[chiave_intervallo(file, da, a)]}"
            print(f"  {stato:9} {chiave_intervallo(file, da, a)} (link a {sha[:8]}){dove}")
    for chiave in superflue:
        print(f"  superflua {chiave}: dichiarata in ricerca.json, ma la riga non e' piu' in deriva; togliere la voce")
    gravi = conta.get("cambiato", 0) + conta.get("assente", 0) + conta.get("ignoto", 0) + len(superflue)
    print(f"{cartella.name}: {len(esiti)} intervalli, " + ", ".join(f"{n} {s}" for s, n in sorted(conta.items()))
          + (f"; da rileggere {gravi}" if gravi else "; l'analisi descrive ancora il codice"))
    return gravi


def autotest():
    """Prove della deriva su un repository costruito, e del link non verificabile. Nessun file reale."""
    import tempfile
    prove = fallite = 0

    def prova(nome, condizione):
        nonlocal prove, fallite
        prove += 1
        if not condizione:
            fallite += 1
            print(f"  FALLITA: {nome}")

    with tempfile.TemporaryDirectory() as d:
        # Senza gli hook della macchina: un hook globale di commit girerebbe anche qui.
        g = ["git", "-C", d, "-c", "user.name=prova", "-c", "user.email=prova@example.invalid",
             "-c", "core.hooksPath=" + str(Path(d, ".git", "senza-hook"))]
        subprocess.run(["git", "init", "-q", d], check=True)
        Path(d, "a.txt").write_text("uno\ndue\ntre\nquattro\n", encoding="utf-8")
        Path(d, "b.txt").write_text("solo\n", encoding="utf-8")
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-q", "-m", "primo"], check=True)
        primo = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        Path(d, "a.txt").write_text("zero\nuno\ndue\nTRE\nquattro\n", encoding="utf-8")
        Path(d, "b.txt").unlink()
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-q", "-m", "secondo"], check=True)
        # Identità sintetica della fixture locale, non una fonte da censire.
        repo_finto = "/".join(("x", "y"))
        base = f"https://github.com/{repo_finto}/blob/{primo}/"
        testo = (f"[a]({base}a.txt#L1-L2) [a]({base}a.txt#L3) [a]({base}a.txt#L4) "
                 f"[b]({base}b.txt#L1) [a]({base}a.txt#L9) [a]({base}a.txt#L1-L2)")
        stati = {(f, da, a): s for f, da, a, _sha, s, _pos in deriva_testo(testo, d, "HEAD")}
        prova("righe spostate da una riga aggiunta sopra", stati.get(("a.txt", 1, 2)) == "spostato")
        prova("riga cambiata", stati.get(("a.txt", 3, 3)) == "cambiato")
        prova("una riga rimasta identica ma scesa di posto si riconosce spostata", stati.get(("a.txt", 4, 4)) == "spostato")
        prova("file sparito", stati.get(("b.txt", 1, 1)) == "assente")
        prova("riga oltre la fine del file citato", stati.get(("a.txt", 9, 9)) == "ignoto")
        prova("un intervallo citato due volte si conta una volta", len(stati) == 5)
        prova("confronto con se stesso: tutto uguale, tranne la riga che non esiste",
              [s for *_x, s, _p in deriva_testo(testo, d, primo)].count("uguale") == 4)
        Path(d, "a.txt").write_text("uno\ndue\ntre\nquattro\n", encoding="utf-8")
        segnati, superflue = applica_dichiarate(deriva_testo(testo, d, "HEAD"),
                                                {"a.txt#L3": "corretta dopo", "a.txt#L1-L2": "spostata"})
        prova("la riga cambiata e dichiarata non e' piu' grave",
              dict(((f, da), s) for f, da, _a, _sha, s, _p in segnati).get(("a.txt", 3)) == "dichiarato")
        prova("una dichiarazione su righe solo spostate resta superflua", superflue == ["a.txt#L1-L2"])
        prova("l'albero sul disco si legge senza commit",
              dict(((f, da), s) for f, da, _a, _sha, s, _p in deriva_testo(testo, d, "albero")).get(("a.txt", 3)) == "uguale")

    print(f"ricerca: {prove} prove, {fallite} fallite.")
    return 1 if fallite else 0


def componi(cartella):
    """La pagina della ricerca: l'analisi con la mappa come macro-sezione, prima delle Note.

    Analisi e mappa restano due sorgenti, perché una si scrive e l'altra si genera, ma diventano
    una pagina sola: chi legge un difetto trova nella stessa pagina tutti i punti in cui compare
    l'oggetto. Il file composto è temporaneo e nascosto, e si cancella dopo l'uso."""
    testo = (cartella / "analisi.md").read_text(encoding="utf-8")
    mappa = cartella / "mappa.md"
    if mappa.exists():
        blocco = mappa.read_text(encoding="utf-8").strip() + "\n\n"
        m = re.search(r"^## Note\b", testo, re.M)
        testo = testo[:m.start()] + blocco + testo[m.start():] if m else testo.rstrip("\n") + "\n\n" + blocco
    composta = cartella / ".pagina.md"
    composta.write_text(testo, encoding="utf-8")
    return composta


def impatti_mancanti(cartella):
    conf = json.loads((cartella / "ricerca.json").read_text(encoding="utf-8"))
    mancano = [t for t in conf.get("termini", []) if not conf.get("impatti", {}).get(t)]
    return [f"ricerca.json: impatto operativo da scrivere per {', '.join(mancano)}"] if mancano else []


def controlla(cartella):
    """Esegue tutti i controlli sui .md della ricerca e sulla pagina composta. Torna i problemi."""
    problemi = impatti_mancanti(cartella)
    nomi = nomi_riservati()
    for f in [cartella / "ricerca.json"] + [cartella / f"{n}.md" for n in PAGINE]:
        if f.exists():
            problemi += nomi_presenti(f, nomi)
    for nome in PAGINE:
        md = cartella / f"{nome}.md"
        if not md.exists():
            continue
        problemi += prosa_su_una_riga(md)
        problemi += link_rotti(md)
        for strumento in ("fix-dashes.py", "fix-accents.py"):
            r = py(strumento, "--check", md)
            if re.search(r"\b[1-9]\d* da modificare", r.stdout):
                problemi.append(f"{md.name}: {strumento} segnala da modificare")
        if nome == "analisi":
            r = py("lint-prosa.py", md)
            segni = [riga for riga in r.stdout.splitlines() if re.search(r":\d+\s+P\d", riga)]
            problemi += [f"{md.name}: anti-slop {riga.split(md.name)[-1].strip()}" for riga in segni]
    if (cartella / "analisi.md").exists():
        composta = componi(cartella)
        r = py("documento-genera.py", composta, "--giro")
        composta.unlink()
        if "il giro chiude" not in r.stdout:
            problemi.append(f"pagina: il giro fra testo e pagina non chiude: {(r.stdout + r.stderr).strip()[-200:]}")
    return problemi


def desktop():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                       capture_output=True, text=True)
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def pagina(cartella, conf=None):
    """La pagina della ricerca porta il titolo, così il file si condivide con un nome che dice che cosa è.
    Dal 30/11/2026: prima si chiamava analisi.html in ogni cartella."""
    conf = conf or json.loads((cartella / "ricerca.json").read_text(encoding="utf-8"))
    nome = re.sub(r'[<>:"/\\|?*]', "", conf.get("titolo") or cartella.name).strip() or cartella.name
    return cartella / f"{nome}.html"


def collegamento(cartella, nome, bersaglio):
    (cartella / f"{nome}.url").write_text(f"[InternetShortcut]\nURL={bersaglio.as_uri()}\n", encoding="utf-8")


def indice():
    """ricerche/indice.md e .html, poi la cartella sul Desktop con un collegamento per pagina."""
    voci = []
    for c in sorted(p for p in RICERCHE.iterdir() if (p / "ricerca.json").exists()):
        conf = json.loads((c / "ricerca.json").read_text(encoding="utf-8"))
        voci.append((c, conf))
    righe = ["---", f"titolo: Analisi del codice {SISTEMA}",
             f"intestazione: Indice delle ricerche | {date.today():%d/%m/%Y}",
             "etichette: " + " | ".join(ETICHETTE + ["Una cartella per ricerca"]), "---", "",
             f'# Analisi del codice {SISTEMA} {{occhiello="Indice delle ricerche"}}', "",
             f"> {len(voci)} ricerche. Ognuna è una pagina con l'analisi scritta e, come sezione, la mappa generata di tutti i punti in cui compaiono gli oggetti coinvolti.", "",
             "::: schede"]
    for i, (c, conf) in enumerate(voci):
        if i:
            righe.append("---")
        righe += [f"Ricerca: [{conf['titolo']}]({quote(c.name)}/{quote(pagina(c, conf).name)})",
                  f"Domanda: {conf.get('domanda', '')}",
                  f"Aperta: {conf.get('aperta', '')}",
                  f"Termini mappati: {len(conf.get('termini', []))}"]
    righe += [":::", ""]
    md = RICERCHE / "indice.md"
    md.write_text("\n".join(righe), encoding="utf-8")
    py("documento-genera.py", md, "--uscita", RICERCHE / "indice.html", "--incorpora", "--con-caratteri")

    if not CARTELLA_DESKTOP:
        return
    d = desktop()
    if not d:
        print("ricerca: cartella Desktop non trovata, collegamenti non aggiornati")
        return
    cart = d / CARTELLA_DESKTOP
    cart.mkdir(exist_ok=True)
    for vecchio in cart.glob("*.url"):
        vecchio.unlink()
    collegamento(cart, "00 - Indice delle ricerche", RICERCHE / "indice.html")
    for n, (c, conf) in enumerate(voci, 1):
        if pagina(c, conf).exists():
            collegamento(cart, f"{n:02d} - {conf['titolo']}", pagina(c, conf))
    print(f"ricerca: indice e collegamenti aggiornati in {cart}")


def genera(cartella):
    problemi = controlla(cartella)
    if problemi:
        print("\n".join(problemi))
        sys.exit(f"ricerca: {len(problemi)} problemi in {cartella.name}, pagine non generate")
    composta = componi(cartella)
    r = py("documento-genera.py", composta, "--uscita", pagina(cartella), "--incorpora", "--con-caratteri")
    composta.unlink()
    print(r.stdout.strip() or r.stderr.strip())
    # Il nome analisi.html è superato dal 30/11/2026: la copia vecchia si toglie, come la mappa sotto.
    if pagina(cartella).name != "analisi.html":
        (cartella / "analisi.html").unlink(missing_ok=True)
    # La mappa era una pagina a sé fino al 26/11/2026: la copia vecchia si toglie, perché un
    # collegamento rimasto a una pagina superata mostra dati che la ricerca non aggiorna più.
    (cartella / "mappa.html").unlink(missing_ok=True)
    for cache in (PROGETTO / "tools").glob("__pycache__"):
        for f in cache.iterdir():
            f.unlink()
        cache.rmdir()


def nuova(nome, titolo, domanda, termini):
    c = RICERCHE / nome
    c.mkdir(parents=True, exist_ok=False)
    (c / "ricerca.json").write_text(json.dumps(
        {"titolo": titolo, "domanda": domanda, "aperta": date.today().isoformat(), "termini": termini},
        indent=2, ensure_ascii=False), encoding="utf-8")
    (c / "analisi.md").write_text(
        f"---\ntitolo: {titolo}\nintestazione: Analisi del codice {SISTEMA} | {date.today():%d/%m/%Y}\n"
        f"etichette: {' | '.join(ETICHETTE + ['Analisi su codice'])}\n---\n\n"
        f'# {titolo} {{occhiello="Analisi del codice di produzione"}}\n\n> {domanda}\n', encoding="utf-8")
    print(f"ricerca: creata {c}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("azione", choices=["nuova", "mappa", "genera", "controlla", "deriva", "autotest"])
    ap.add_argument("nome", nargs="?")
    ap.add_argument("--titolo")
    ap.add_argument("--domanda", default="")
    ap.add_argument("--termini", default="")
    ap.add_argument("--tutte", action="store_true")
    ap.add_argument("--repo", help="con deriva: il repository in cui leggere le righe, per difetto il clone")
    ap.add_argument("--verso", help="con deriva: la revisione con cui confrontare, oppure albero")
    a = ap.parse_args()

    if a.azione == "autotest":
        sys.exit(autotest())
    if a.azione == "deriva":
        cartelle = sorted(p for p in RICERCHE.iterdir() if (p / "analisi.md").exists()) if a.tutte else [RICERCHE / a.nome]
        gravi = sum(deriva(c, Path(a.repo) if a.repo else None, a.verso) for c in cartelle)
        sys.exit(1 if gravi else 0)
    if a.azione == "nuova":
        nuova(a.nome, a.titolo or a.nome, a.domanda, [t for t in a.termini.split(",") if t])
        return
    cartelle = sorted(p for p in RICERCHE.iterdir() if (p / "ricerca.json").exists()) if a.tutte else [RICERCHE / a.nome]
    for c in cartelle:
        if a.azione == "mappa":
            r = py("dove-usato.py", "--ricerca", c)
            print(r.stdout.strip(), r.stderr.strip(), sep="\n")
        elif a.azione == "controlla":
            problemi = controlla(c)
            print("\n".join(problemi) or f"{c.name}: nessun problema")
        else:
            genera(c)
    if a.azione == "genera":
        indice()


if __name__ == "__main__":
    main()
