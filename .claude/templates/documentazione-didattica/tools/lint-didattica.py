# -*- coding: utf-8 -*-
"""
Segnala quando i fatti hanno superato le spiegazioni.

## Perché esiste

Questo progetto tiene due registri paralleli con scopi diversi. `memory/progress.md` registra
**che cosa è accaduto e quando**, in ordine cronologico inverso. `context/studio-didattico-master.md`
registra **perché una scelta è migliore di un'altra**, come racconto evolutivo, e ogni sua voce
rimanda a una scheda `refactor-NN` che entra nel dettaglio.

Il 7 settembre 2026 lo stakeholder ha segnalato che il primo teneva il passo e il secondo no: sei
passi di lavoro registrati come fatti, e il racconto fermo alla voce precedente. La ragione per cui
capita è strutturale e va detta, perché non è pigrizia: **ogni singolo passo sembra troppo piccolo
per meritare una voce, e la somma di sei passi piccoli non lo è.** La decisione di scrivere la
voce si prende sempre sul passo, mai sulla somma, quindi si rimanda sempre.

Un controllo automatico non scrive la voce. Fa l'unica cosa che serve: **rende visibile il
divario** nel momento in cui si apre, invece di lasciarlo scoprire a chi legge fra sei mesi e non
trova il perché di niente.

## Che cosa controlla

Tre cose, tutte meccaniche.

**La didattica dichiarata.** Ogni voce di work-log dal 2026-09-08 in avanti deve portare una riga
`**Didattica:**` che rimanda alla voce del racconto e alla scheda, oppure che dice `nessuna` con la
ragione. Il silenzio è l'unica cosa non ammessa: dichiarare che un passo non ha prodotto una lezione
è una risposta legittima, dimenticarsene no. Il numero di commit di scarto fra i due registri resta
stampato, ma come informazione e non come difetto, perché una voce di work-log senza voce di master
è il caso NORMALE.

La prima versione contava invece le date **scritte nel testo** del racconto, e rispondeva
"2027-06-09": una data futura, la scadenza delle conferme citata nella prosa di una voce.
Confondeva il contenuto con la paternità, ed è un errore istruttivo perché sembrava funzionare, con
una data ben formata e realmente la più recente. Solo che rispondeva a un'altra domanda. **Un
segnale che si trova nel testo non è per questo un segnale sul testo.**

**Le schede orfane.** Una scheda `refactor-NN` che nessuna voce del racconto cita è irraggiungibile:
esiste ma nessuno la trova, perché l'unico indice di quelle schede è narrativo.

**I rimandi rotti.** Una voce che rimanda a una scheda inesistente promette un dettaglio che non c'è.

## Che cosa NON controlla

Se una voce sia scritta bene, se spieghi davvero il perché, se la scheda sia autoconsistente come
richiesto. Sono giudizi, e nessuno strumento li sostituisce. Questo controlla soltanto che le due
serie di documenti **esistano nella stessa quantità e si citino a vicenda**.

**Le promesse non mantenute.** Aggiunto il 2026-10-05. Una riga `**Didattica:**` può dire
"nessuna scheda nuova" e insieme promettere una scheda futura, legata a una soglia o a un momento
migliore. Il controllo sulla dichiarazione la considera in regola, e qui stava la sua cecità: in un
progetto istanziato quattro schede promesse sono rimaste da scrivere per dieci giorni mentre
questo strumento rispondeva "allineati", e una delle soglie era stata spostata dalla stessa voce
che la faceva scattare. Ora una promessa apre un debito, e il debito si chiude soltanto in due modi,
entrambi dichiarati dove vive il caso. Il primo è una scheda che la mantiene, e che lo scrive con
`<!-- promessa-mantenuta: 2026-09-29 (4) -->`. Il secondo è una voce del registro dei pendenti che
la rimanda, con `<!-- promessa-registrata: 2026-09-28 -->`. Una semplice citazione della data non
basta: la data di una voce di work-log compare in molti documenti per altre ragioni, e chiuderebbe
per caso una promessa mai mantenuta, che è esattamente il falso "allineato" da cui il controllo è
nato.

## Uso

    python tools/lint-didattica.py
    python tools/lint-didattica.py --racconto docs/didattica/RACCONTO.md --schede docs/didattica
    python tools/lint-didattica.py --self-test

Esce con codice diverso da zero se c'è un divario, un rimando rotto o una promessa aperta, così si
può mettere in una verifica automatica.

Dove questo progetto tiene il racconto, le schede, il work-log e il registro dei pendenti, con
quale prefisso nomina le schede e da quale data pretende la didattica dichiarata, si scrive in
`tools/didattica.json` accanto allo strumento, e ogni chiave si può sovrascrivere con l'argomento
omonimo. Nel sorgente non si tocca niente, perché la passata di allineamento riporta gli strumenti
del pacchetto come stanno nel template e una modifica al codice tornerebbe indietro.
"""
import glob
import io
import json
import os
import re
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CONFIG = os.path.join("tools", "didattica.json")

PREDEFINITI = {
    "worklog": ".claude/memory/progress.md",
    "racconto": ".claude/context/studio-didattico-master.md",
    "schede": ".claude/context",
    "prefisso": "refactor-",
    "pendenti": ".claude/context/registro-dei-pendenti.md",
    "da-quando": "2026-09-08",
}


def configurazione(radice=".", argv=None, predefiniti=None):
    """Dove questo progetto tiene la didattica: predefiniti, file di configurazione, argomenti.

    I tre valori stavano scritti nel sorgente, e un progetto che tiene il racconto o le schede
    altrove doveva modificare il codice dello strumento; la modifica pero' torna indietro alla
    prima passata di allineamento, che riporta gli strumenti del pacchetto come stanno nel
    template (lezione L-002 di un progetto istanziato, del 2026-11-10). La configurazione vive
    quindi accanto allo strumento, come `tools/roadmap-items.yml` per roadmap.py, e un argomento
    della riga di comando ha l'ultima parola sul file.

    Una chiave che lo strumento non conosce ferma la corsa invece di essere ignorata: una chiave
    scritta male lascerebbe il valore predefinito, cioe' un controllo che gira su percorsi che
    nessuno ha chiesto e che non segnala niente.
    """
    valori = dict(PREDEFINITI if predefiniti is None else predefiniti)
    argv = list(sys.argv[1:] if argv is None else argv)
    percorso = os.path.join(radice, CONFIG)
    for i, voce in enumerate(argv):
        if voce == "--config" and i + 1 < len(argv):
            percorso = argv[i + 1]
    if os.path.isfile(percorso):
        try:
            letto = json.loads(io.open(percorso, encoding="utf-8-sig").read())
        except ValueError as exc:
            raise ValueError("configurazione illeggibile in %s: %s" % (percorso, exc))
        if not isinstance(letto, dict):
            raise ValueError("configurazione non valida in %s: attesa una mappa" % percorso)
        ignote = sorted(set(letto) - set(valori))
        if ignote:
            raise ValueError("chiavi non riconosciute in %s: %s" % (percorso, ", ".join(ignote)))
        valori.update(dict((chiave, str(valore)) for chiave, valore in letto.items()))
    for chiave in list(valori):
        bandiera = "--" + chiave
        for i, voce in enumerate(argv):
            if voce == bandiera and i + 1 < len(argv):
                valori[chiave] = argv[i + 1]
    return valori


try:
    _CONF = configurazione()
except ValueError as _exc:
    raise SystemExit(str(_exc))

WORKLOG = _CONF["worklog"]
MASTER = _CONF["racconto"]
SCHEDE = _CONF["schede"]
PREFISSO = _CONF["prefisso"]
PENDENTI = _CONF["pendenti"]

problemi = []


def date_worklog():
    """Le date delle voci del work-log, dalla più recente alla più vecchia."""
    testo = io.open(WORKLOG, encoding="utf-8").read()
    return re.findall(r"^## (\d{4}-\d{2}-\d{2})", testo, re.MULTILINE)


def voci_master():
    """(numero, titolo) di ogni voce del racconto evolutivo."""
    testo = io.open(MASTER, encoding="utf-8").read()
    return [(int(n), t.strip()) for n, t in re.findall(r"^## (\d+)\.\s+(.*)$", testo, re.MULTILINE)]


def commit_arretrati():
    """
    Quanti commit hanno toccato il work-log dopo l'ultimo che ha toccato il racconto.

    ## Perché git e non le date scritte nel testo

    La prima versione di questo controllo prendeva il massimo delle date scritte nel racconto, e
    rispondeva "2027-06-09", cioè **una data futura**: la scadenza delle conferme, citata nella
    prosa di una voce. Confondeva il **contenuto** con la **paternità**.

    È un errore istruttivo perché sembrava funzionare: una data c'era, era ben formata, ed era la
    più recente. Solo che rispondeva a un'altra domanda. **Un segnale che si trova nel testo non
    è per questo un segnale sul testo**, e qui la domanda era "quando è stata scritta l'ultima
    voce", che nel testo non è scritta da nessuna parte.

    La risposta vive invece nella storia del repository, che registra la paternità per mestiere.
    """
    ## Perché un intervallo di commit e non `--since` con una data
    ##
    ## La prima versione usava `--since=<data dell'ultimo commit sul racconto>`, e ha segnalato se
    ## stessa: `--since` **include** il commit al confine, quindi il commit che aggiorna entrambi i
    ## registri nello stesso giro veniva contato come successivo a sé stesso. Uno scarto di uno.
    ##
    ## Il rimedio non è spostare la soglia di un secondo, che sarebbe un numero magico appoggiato a
    ## un'assunzione sui tempi. È smettere di usare il tempo: `<hash>..HEAD` chiede al grafo dei
    ## commit "quelli venuti DOPO quel commit", che è la domanda vera e non ha confini ambigui.
    ## **Quando una domanda sull'ordine si può porre al grafo, porla alle date è una scelta
    ## peggiore anche quando funziona.**
    r = subprocess.run(
        ["git", "log", "-1", "--format=%H %cs", "--", MASTER],
        capture_output=True, text=True
    )
    if not r.stdout.strip():
        return None, []
    impronta, quando = r.stdout.strip().split(" ", 1)
    r = subprocess.run(
        ["git", "log", f"{impronta}..HEAD", "--format=%cs %s", "--", WORKLOG],
        capture_output=True, text=True
    )
    righe = [riga for riga in r.stdout.strip().split("\n") if riga.strip()]
    return quando, righe


# ------------------------------------------------------------------ didattica dichiarata
# Ogni voce di work-log dichiara se ha prodotto una lezione, e dove vive.
#
# ### Perché non basta confrontare i due registri
#
# La prima versione contava i commit sul work-log successivi all'ultimo sul racconto, e sarebbe
# diventata **rossa per costruzione**: non ogni passo produce una lezione, quindi una voce di
# work-log senza una voce di master corrispondente è il caso NORMALE, non un difetto. Un controllo
# rosso per costruzione si spegne alla terza volta, e allora non serve nella quarta.
#
# Lo schema giusto è lo stesso già usato due volte in questo progetto per lo stesso genere di
# problema: `// @verifica:` nelle suite di prova e `<!-- ref-assente -->` nella documentazione.
# **L'eccezione si dichiara dove vive il caso**, non in un elenco dentro lo strumento, perché un
# elenco dentro lo strumento è invisibile a chi scrive il caso e sopravvive al caso che lo
# giustificava.
#
# Quindi ogni voce di work-log porta una riga:
#
#     **Didattica:** voce 96 nel master, scheda `refactor-59-...md`
#     **Didattica:** nessuna, passo meccanico senza una lezione da trarre
#
# e questo controllo segnala solo le voci che **non dicono niente**. Il silenzio è l'unica cosa
# che non è ammessa: dichiarare "nessuna" è una risposta legittima e verificabile, dimenticarsene
# no.
#
# ### Perché una data di partenza
#
# Il work-log ha centinaia di voci scritte prima che questa convenzione esistesse, e pretenderle
# tutte marcate renderebbe il controllo inutilizzabile dal primo giorno. Si applica alle voci dal
# 2026-09-08 in avanti, cioè dal giorno dopo la sua introduzione: l'arretrato è un lavoro a sé, e
# un controllo che nasce con centinaia di segnalazioni non lo si guarda mai. La data è quella del
# progetto di origine e vale finché un altro progetto non scrive la propria in `tools/didattica.json`.
DA_QUANDO = _CONF["da-quando"]


def voci_worklog_senza_didattica():
    """Le voci del work-log dalla data di partenza che non dichiarano la propria didattica."""
    testo = io.open(WORKLOG, encoding="utf-8").read()
    # Si spezza sui titoli di secondo livello che cominciano con una data.
    pezzi = re.split(r"^(## \d{4}-\d{2}-\d{2}[^\n]*)$", testo, flags=re.MULTILINE)
    mancanti = []
    for i in range(1, len(pezzi), 2):
        titolo, corpo = pezzi[i], pezzi[i + 1] if i + 1 < len(pezzi) else ""
        data = re.match(r"## (\d{4}-\d{2}-\d{2})", titolo).group(1)
        if data < DA_QUANDO:
            continue
        if "**Didattica:**" not in corpo:
            mancanti.append(titolo.replace("## ", "").strip()[:90])
    return mancanti


# ------------------------------------------------------------------ promesse non mantenute
# Le parole con cui una voce promette una scheda futura. L'elenco nasce dalle promesse vere trovate
# nel work-log il 2026-10-05, non da un'ipotesi su come si potrebbe scrivere una promessa. Se ne
# nasce una forma nuova, la si aggiunge qui con l'esempio che l'ha fatta nascere.
# Dal 2026-12-10 anche le forme che in un progetto istanziato sono sfuggite per due mesi, lasciando il
# controllo a dire «allineati» con una cinquantina di promesse aperte e un'intera finestra di lavoro
# senza schede (L-112): «da scrivere», «rimandata», «per ora», «candidata», «resta da», «nessuna
# ancora», «da valutare». Si guarda solo la parte della riga prima di **Al template:**, perché un
# rinvio scritto lì riguarda il template e non la didattica.
PROMESSA = re.compile(
    r"meriter|merita una|scheda futura|materiale di una scheda|nasceranno|si scriver|"
    r"la scheda non si scrive|quando ci sar|argomenti gi|"
    r"da scrivere|rimandat|per ora|candidat|resta da|nessuna ancora|da valutare",
    re.IGNORECASE,
)
DICHIARAZIONE = re.compile(
    r"<!--\s*promessa-(?:mantenuta|registrata):\s*(\d{4}-\d{2}-\d{2})((?:\s*\(\d+\))?)\s*-->"
)


def promesse(testo_worklog):
    """(data, numero o None, titolo) di ogni voce la cui riga **Didattica:** promette una scheda."""
    esito = []
    corrente = None
    for riga in testo_worklog.split("\n"):
        m = re.match(r"^## (\d{4}-\d{2}-\d{2})(?: \((\d+)\))?(.*)$", riga)
        if m:
            titolo = m.group(1) + (f" ({m.group(2)})" if m.group(2) else "") + m.group(3)
            corrente = (m.group(1), m.group(2), titolo.strip()[:90])
            continue
        if corrente and riga.startswith("**Didattica:**") and PROMESSA.search(riga.split("**Al template:**")[0]):
            esito.append(corrente)
    return esito


def dichiarazioni(testi):
    """L'insieme delle voci (data, numero o None) che un documento dichiara mantenute o registrate."""
    esito = set()
    for testo in testi:
        for data, numero in DICHIARAZIONE.findall(testo):
            n = re.search(r"\d+", numero)
            esito.add((data, n.group(0) if n else None))
    return esito


def promesse_aperte(testo_worklog, testi_chiusura):
    chiuse = dichiarazioni(testi_chiusura)
    return [titolo for data, numero, titolo in promesse(testo_worklog) if (data, numero) not in chiuse]


def self_test():
    casi = []

    def prova(nome, ok, dettaglio=""):
        casi.append((nome, bool(ok), dettaglio))

    log = ("## 2026-10-01 (4) - Una voce\n\n**Didattica:** nessuna scheda nuova. Meriterà una scheda alla quinta.\n\n"
           "## 2026-09-28 - Un'altra\n\n**Didattica:** le schede nasceranno dalle correzioni.\n\n"
           "## 2026-09-08 (4) - Nessuna promessa\n\n**Didattica:** nessuna voce nuova, sono applicazioni di principi già scritti.\n")
    p = [(d, n) for d, n, _ in promesse(log)]
    prova("riconosce una promessa con soglia", ("2026-10-01", "4") in p, str(p))
    prova("riconosce una promessa in una voce senza numero", ("2026-09-28", None) in p, str(p))
    prova("negativo: una voce che non promette non apre debiti", len(p) == 2, str(p))
    # Le forme che sono sfuggite per due mesi in un progetto istanziato (L-112 del 2026-12-10):
    # «da scrivere», «rimandata», «nessuna per ora», «candidata», «resta da scrivere», «nessuna
    # ancora», «da valutare». E il negativo che le accompagna: un «per ora» dopo **Al template:**
    # parla del template, non della didattica.
    forme = ["da scrivere, su richiesta", "rimandata alla scheda di fine giro", "nessuna per ora",
             "candidata per una lezione a sé", "la riga del registro; resta da scrivere la lezione",
             "nessuna ancora, la causa non è nota", "da valutare alla chiusura"]
    log2 = "".join(f"## 2026-12-0{i + 1} ({i + 1}) - Forma\n\n**Didattica:** {f}.\n\n" for i, f in enumerate(forme))
    log2 += "## 2026-12-09 (9) - Template\n\n**Didattica:** nessuna. **Al template:** nulla per ora, da valutare.\n"
    p2 = [(d, n) for d, n, _ in promesse(log2)]
    prova("riconosce le forme recenti di promessa", len([x for x in p2 if x[1] != "9"]) == len(forme), str(p2))
    prova("negativo: un rinvio scritto dopo Al template non è una promessa didattica", ("2026-12-09", "9") not in p2, str(p2))
    aperte = promesse_aperte(log, [])
    prova("senza dichiarazioni le promesse restano aperte", len(aperte) == 2, str(aperte))
    aperte = promesse_aperte(log, ["<!-- promessa-mantenuta: 2026-10-01 (4) -->",
                                   "<!-- promessa-registrata: 2026-09-28 -->"])
    prova("una dichiarazione per voce le chiude", aperte == [], str(aperte))
    aperte = promesse_aperte(log, ["Fonti: le voci 2026-10-01 (4) e 2026-09-28 del work-log."])
    prova("una citazione della data non basta a chiudere", len(aperte) == 2, str(aperte))
    aperte = promesse_aperte(log, ["<!-- promessa-mantenuta: 2026-10-01 (3) -->"])
    prova("il numero della voce conta", len(aperte) == 2, str(aperte))

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        prova("senza file di configurazione valgono i predefiniti",
              configurazione(tmp, argv=[]) == PREDEFINITI, "")
        os.makedirs(os.path.join(tmp, "tools"))
        conf = os.path.join(tmp, CONFIG)
        io.open(conf, "w", encoding="utf-8").write(
            '{"racconto": "docs/didattica/RACCONTO.md", "schede": "docs/didattica",'
            ' "da-quando": "2026-11-10"}')
        letta = configurazione(tmp, argv=[])
        prova("il file di configurazione sposta racconto e schede",
              letta["racconto"] == "docs/didattica/RACCONTO.md" and letta["schede"] == "docs/didattica",
              str(letta))
        prova("cio' che il file non dice resta predefinito",
              letta["worklog"] == PREDEFINITI["worklog"] and letta["prefisso"] == PREDEFINITI["prefisso"],
              str(letta))
        prova("la data da cui vale la regola si legge dal file",
              letta["da-quando"] == "2026-11-10", str(letta))
        con_argomenti = configurazione(tmp, argv=["--racconto", "altro.md"])
        prova("un argomento ha l'ultima parola sul file",
              con_argomenti["racconto"] == "altro.md", str(con_argomenti))
        io.open(conf, "w", encoding="utf-8").write('{"raconto": "docs/x.md"}')
        try:
            configurazione(tmp, argv=[])
            prova("una chiave sconosciuta ferma la corsa", False, "nessun errore sollevato")
        except ValueError as exc:
            prova("una chiave sconosciuta ferma la corsa", "raconto" in str(exc), str(exc))

    falliti = sum(0 if ok else 1 for _, ok, _ in casi)
    for nome, ok, dettaglio in casi:
        print(f"  {nome.ljust(58)}  {'ok' if ok else 'FALLITO'}{('  ' + dettaglio[:120]) if not ok else ''}")
    print(f"\n{len(casi)} prove, {falliti} fallite.")
    return 1 if falliti else 0


if "--self-test" in sys.argv[1:]:
    raise SystemExit(self_test())

_testi_chiusura = [io.open(p, encoding="utf-8").read() for p in
                   glob.glob(os.path.join(SCHEDE, PREFISSO + "*.md")) + [MASTER, PENDENTI]
                   if os.path.exists(p)]
aperte = promesse_aperte(io.open(WORKLOG, encoding="utf-8").read(), _testi_chiusura)
print(f"promesse di schede non mantenute né registrate: {len(aperte)}")
if aperte:
    problemi.append(
        f"{len(aperte)} voci di work-log promettono una scheda che nessuna scheda dichiara di mantenere "
        f"(`<!-- promessa-mantenuta: DATA (N) -->`) e nessun pendente dichiara di rimandare "
        f"(`<!-- promessa-registrata: DATA (N) -->`): " + "; ".join(aperte)
    )

date_fatti = date_worklog()
quando_master, arretrati = commit_arretrati()
senza_didattica = voci_worklog_senza_didattica()

if not date_fatti:
    problemi.append("nessuna voce trovata nel work-log: il formato dei titoli è cambiato?")
print(f"ultima voce di work-log:            {max(date_fatti) if date_fatti else '?'}")
print(f"ultimo commit sul racconto:         {quando_master or '?'}")
print(f"commit sul work-log dopo di quello: {len(arretrati)} (informativo, non un difetto)")
print(f"voci dal {DA_QUANDO} senza didattica dichiarata: {len(senza_didattica)}")

if senza_didattica:
    problemi.append(
        f"{len(senza_didattica)} voci di work-log non dichiarano la propria didattica. Ognuna deve "
        f"portare una riga `**Didattica:**` che rimanda alla voce del master e alla scheda, oppure "
        f"che dice `nessuna` con la ragione: "
        + "; ".join(senza_didattica)
    )

# ------------------------------------------------------------------ schede orfane e rimandi rotti
# Le schede vere hanno un numero nel nome. L'indice generato da `tools/indice-refactor.py` si
# chiama `refactor-indice.md` e combaciava con il modello, quindi veniva segnalato come scheda
# orfana: un file generato non e' una scheda e non puo' essere citato dal racconto, perche' il
# racconto cita argomenti e quello e' un elenco. Corretto il 2026-09-21, ed e' il caso generale
# **di un controllo che riconosce i propri bersagli dal nome**: basta che nasca un file con un
# nome compatibile perche' il controllo produca un difetto che non esiste.
schede = sorted(
    os.path.basename(p) for p in glob.glob(os.path.join(SCHEDE, PREFISSO + "*.md"))
    if re.match(re.escape(PREFISSO) + r"\d+-", os.path.basename(p))
)
# Il racconto puo' non esistere ancora: in un progetto appena adottato la prima voce nasce con
# la prima scelta non ovvia. Senza il file il controllo non e' giudicabile e lo dichiara, invece
# di fermarsi con un'eccezione che nessuno legge come un esito (osservato il 2026-10-16).
if not os.path.exists(MASTER):
    print(f"NON GIUDICABILE: manca {MASTER}, il racconto del perché delle scelte.")
    print("Si crea con la skill studio-didattico alla prima scelta di qualità non ovvia.")
    sys.exit(2)
testo_master = io.open(MASTER, encoding="utf-8").read()

orfane = [s for s in schede if s not in testo_master]
citate = set(re.findall(r"(" + re.escape(PREFISSO) + r"\d+[a-z0-9-]*\.md)", testo_master))
rotte = sorted(c for c in citate if not os.path.exists(os.path.join(SCHEDE, c)))

print(f"schede refactor sul disco:     {len(schede)}")
print(f"schede citate dal racconto:    {len(citate)}")

if orfane:
    problemi.append(
        f"{len(orfane)} schede che nessuna voce del racconto cita, quindi irraggiungibili "
        f"(l'unico indice di quelle schede è narrativo): " + ", ".join(orfane)
    )
if rotte:
    problemi.append(
        f"{len(rotte)} rimandi a schede inesistenti, cioè un dettaglio promesso e assente: "
        + ", ".join(rotte)
    )

# ------------------------------------------------------------------ esito
voci = voci_master()
print(f"voci nel racconto evolutivo:   {len(voci)} (l'ultima è la {voci[-1][0] if voci else '?'})")

if problemi:
    print("\nDA SISTEMARE:")
    for p in problemi:
        print(f"  - {p}")
    raise SystemExit(f"\n{len(problemi)} problemi.")
print("\nfatti e spiegazioni allineati")
