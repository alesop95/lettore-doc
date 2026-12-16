#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Dal contenuto alla pagina: il pezzo mancante della pipeline documentale (ADR-010).

Perché esiste
-------------
`documento-estrai.py` scioglie l'incollatura fra testo e grafica nella sola direzione che si può
fare senza perdere niente, cioè dalla pagina al contenuto. Questo strumento fa la direzione
opposta, ed è il pezzo che mancava: finché c'era solo l'estrattore, un documento si poteva
leggere ma non riprodurre, quindi la separazione restava dichiarata e non dimostrata.

La prova della separazione
--------------------------
ADR-010 dice che la prova di correttezza è il confronto fra la pagina rigenerata e quella di
partenza. Confrontare due file HTML byte per byte però non prova quasi niente: due pagine
possono differire per uno spazio e dire la stessa cosa, o coincidere per caso su un documento
povero. La prova che questo strumento adotta è più forte ed è un giro chiuso: si genera la
pagina dal contenuto, si riestrae il contenuto dalla pagina generata, e i due contenuti devono
coincidere carattere per carattere. Se il giro chiude, nessuna informazione del contenuto è
andata persa nella grafica e nessuna grafica si è travestita da contenuto. L'autotest lo esegue
su un contenuto costruito che usa tutte le convenzioni, e il comando `--giro` lo esegue su un
contenuto vero.

La grafica non sta qui dentro
-----------------------------
Il generatore non contiene il design system e non ne contiene nemmeno un pezzo: lo riceve come
cartella e vi si collega. È il vincolo che tutta questa pipeline esiste per attuare, e il modo
più facile di violarlo è incollare qualche regola di stile "solo per far vedere il risultato".
Per difetto la pagina rimanda al foglio di stile del tema, e pesa pochi kilobyte; con
`--incorpora` il foglio e i caratteri finiscono dentro il file, e quella è la forma da
consegnare a chi non ha la cartella del tema. Le forme e i colori dei segni accanto agli
occhielli li assegna il generatore, prendendoli dal tema, perché sono decorazione e non
contenuto: chi scrive un documento non decide il colore di un quadratino.

Il tema non si cabla
--------------------
Il percorso del tema è un percorso reale di questa macchina, quindi non sta in un file
tracciato, come vuole `data-separation.md`. Si dichiara in `_notes/.tema.txt`, ignorato da git,
oppure si passa con `--tema`. Senza tema il generatore produce lo stesso la pagina, segnalando
che è senza grafica: una pagina senza stile è un esito, una pagina con lo stile inventato no.

    python tools/documento-genera.py _notes/documenti/registro-trattamenti.md
    python tools/documento-genera.py <contenuto> --uscita <pagina.html> --incorpora
    python tools/documento-genera.py <contenuto> --giro      prova il giro chiuso e non scrive
    python tools/documento-genera.py --autotest
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html as _html
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

PROGETTO = Path(__file__).resolve().parent.parent
# Il tema lo dichiara il progetto da cui si lancia, anche quando lo strumento vive in un pacchetto
# del template; se la cartella corrente non lo dichiara vale quello accanto allo strumento.
DICHIARAZIONE_TEMA = next((p for p in (Path.cwd() / "_notes" / ".tema.txt", PROGETTO / "_notes" / ".tema.txt")
                           if p.exists()), PROGETTO / "_notes" / ".tema.txt")


def tema_comune():
    """Senza _notes/.tema.txt vale la regola comune del template: stile del progetto, identità
    git (posta aziendale o personale), predefinito della macchina. Vive in templates/tools."""
    for cartella in (Path(__file__).resolve().parents[2] / "tools", PROGETTO / ".claude" / "templates" / "tools"):
        if (cartella / "tema_progetto.py").exists():
            sys.path.insert(0, str(cartella))
            from tema_progetto import tema_del_progetto
            return tema_del_progetto()[0]
    return None


def tema_dichiarato(dichiarazione=DICHIARAZIONE_TEMA):
    """Il percorso del tema, dal file che lo dichiara. None se non è dichiarato."""
    try:
        for riga in dichiarazione.read_text(encoding="utf-8-sig").splitlines():
            riga = riga.strip()
            if riga and not riga.startswith("#"):
                return Path(riga)
    except OSError:
        pass
    return None


def frontmatter(contenuto):
    """Separa il frontmatter dal corpo. Torna (campi, righe del corpo)."""
    righe = contenuto.splitlines()
    campi = {}
    if righe and righe[0].strip() == "---":
        for n, riga in enumerate(righe[1:], 1):
            if riga.strip() == "---":
                return campi, righe[n + 1:]
            chiave, _, valore = riga.partition(":")
            if valore:
                campi[chiave.strip()] = valore.strip()
    return campi, righe


def inline(s):
    """I segni di riga: prima si protegge la marcatura HTML, poi si applicano i nostri."""
    s = _html.escape(s, quote=False)
    # Il codice inline si mette da parte prima dei link e dell'enfasi: un `[...]` o un `*` dentro
    # il codice, frequenti nei domini Odoo, verrebbe altrimenti preso per un link o un corsivo.
    codici = []

    def accantona(m):
        codici.append(m.group(1))
        return "\x00%d\x00" % (len(codici) - 1)

    s = re.sub(r"`(.+?)`", accantona, s)
    s = re.sub(r"\[([^\]]+?)\]\(([^)\s]+?)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\[(.+?)\]\{\.vuoto\}", r'<span class="vuoto">\1</span>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: '<span class="cod">%s</span>' % codici[int(m.group(1))], s)
    return s


# Diagrammi Mermaid, dal 15/12/2026 (ADR-124 di un progetto istanziato). Un blocco ```mermaid del
# contenuto diventa nella pagina una figura con il disegno, un SVG dentro un'immagine, e nascosta
# accanto la sua fonte. L'SVG sta in un'immagine e non nel corpo della pagina perche' il foglio
# della pagina lo raggiungeva: la prima prova dal vivo ha mostrato i nodi in maiuscolo spaziato e
# tagliati, perche' Mermaid usa la classe `label` che il foglio del documento usa per gli occhielli,
# e le note di una sequenza uscite dal riquadro, perche' ereditavano il corpo del testo. Dentro
# un'immagine il disegno e' isolato: niente foglio, niente id in comune fra due diagrammi.
# il disegno serve a chi legge, la fonte all'estrattore, che la rimette nel contenuto e fa chiudere
# il giro. Il giro pero' non dice niente del disegno, che potrebbe essere vuoto o mostrare altro:
# per questo giro() confronta anche ogni etichetta della fonte con il testo dell'SVG, e
# un'etichetta che manca dal disegno fa fallire il giro. Prima di questa modifica il blocco
# diventava una fila di paragrafi e il giro non chiudeva (L-124 dello stesso progetto).

def configurazione_diagrammi():
    """Il tema dei diagrammi, dalla chiave `tema_diagrammi` di analisi-codice.json nella cartella
    da cui si lancia. None se non e' dichiarato: allora vale il tema di Mermaid, senza colori propri."""
    conf = Path.cwd() / "analisi-codice.json"
    if conf.is_file():
        dichiarato = json.loads(conf.read_text(encoding="utf-8")).get("tema_diagrammi")
        if dichiarato:
            percorso = Path.cwd() / dichiarato
            if not percorso.is_file():
                raise RuntimeError("tema dei diagrammi dichiarato ma assente: %s" % percorso)
            return percorso
    return None


def renderer():
    """render-diagrams.mjs: nel progetto da cui si lancia, accanto allo strumento o nel template."""
    for cand in (Path.cwd() / "tools" / "render-diagrams.mjs", PROGETTO / "tools" / "render-diagrams.mjs",
                 Path(__file__).resolve().parents[2] / "tools" / "render-diagrams.mjs",
                 PROGETTO / ".claude" / "templates" / "tools" / "render-diagrams.mjs"):
        if cand.is_file():
            return cand
    raise RuntimeError("render-diagrams.mjs non trovato: un diagramma non si rende senza")


def rendi_mermaid(sorgente):
    """Dalla fonte Mermaid all'SVG, con render-diagrams.mjs e chrome-headless-shell. Il risultato
    si tiene in una cache temporanea per fonte e tema, perche' ogni resa avvia un browser e il
    controllo del giro e la pagina rendono lo stesso diagramma due volte."""
    tema = configurazione_diagrammi()
    testo_tema = tema.read_text(encoding="utf-8") if tema else ""
    chiave = hashlib.sha256((sorgente + "\0" + testo_tema).encode("utf-8")).hexdigest()[:24]
    cache = Path(tempfile.gettempdir()) / "documento-genera-mermaid" / ("%s.svg" % chiave)
    if cache.is_file():
        return cache.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as cartella:
        (Path(cartella) / "diagramma.mmd").write_text(sorgente, encoding="utf-8")
        comando = ["node", str(renderer()), cartella, "--sfondo", "transparent"]
        if tema:
            comando += ["--config", str(tema)]
        r = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", errors="replace")
        uscita = Path(cartella) / "diagramma.svg"
        if r.returncode or not uscita.is_file():
            raise RuntimeError("diagramma non reso: %s" % (r.stdout + r.stderr).strip()[-300:])
        svg = uscita.read_text(encoding="utf-8")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(svg, encoding="utf-8")
    return svg


def svg_per_immagine(svg):
    """L'SVG pronto per stare in un'immagine, con larghezza e altezza in pixel dal viewBox. Mermaid
    scrive width="100%": in un'immagine una larghezza in percentuale non da' una misura propria, e
    il browser ripiega su 300 pixel."""
    svg = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", svg).strip()
    apertura = re.match(r"<svg\b[^>]*>", svg)
    scatola = re.search(r'viewBox="[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)"', apertura.group(0)) if apertura else None
    if not scatola:
        raise RuntimeError("il disegno non ha un viewBox: non so quanto e' grande")
    larghezza, altezza = (str(round(float(x))) for x in scatola.groups())
    tag = re.sub(r'\s(?:width|height)="[^"]*"', "", apertura.group(0))
    tag = re.sub(r'\sstyle="[^"]*"', "", tag)
    tag = tag[:-1] + ' width="%s" height="%s">' % (larghezza, altezza)
    return tag + svg[apertura.end():], larghezza, altezza


def figura(sorgente, svg):
    """La figura nella pagina: il disegno come immagine, con il testo alternativo fatto delle
    etichette, e la fonte nascosta che l'estrattore rimette nel contenuto."""
    svg, larghezza, altezza = svg_per_immagine(svg)
    alt = "Diagramma: " + "; ".join(etichette_mermaid(sorgente))
    dati = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return ('<figure class="diagramma"><img alt="%s" width="%s" height="%s" src="data:image/svg+xml;base64,%s">'
            '<pre class="mermaid-fonte" hidden>%s</pre></figure>'
            % (_html.escape(alt, quote=True), larghezza, altezza, dati, _html.escape(sorgente, quote=False)))


# Le forme dei nodi di un flowchart, con l'apertura piu' lunga prima, cosi' che [[ non si legga come [.
FORME = [("[[", "]]"), ("[(", ")]"), ("([", "])"), ("((", "))"), ("{{", "}}"), ("[/", "/]"),
         ("[\\", "\\]"), ("[/", "\\]"), ("[\\", "/]"), ("[", "]"), ("(", ")"), ("{", "}"), (">", "]")]
NODO = re.compile(r"(?<![\w-])\w+\s*(?:%s)" % "|".join(
    re.escape(a) + r"(.+?)" + re.escape(c) for a, c in FORME))
SEQUENZA_BLOCCHI = re.compile(r"^(?:alt|else|opt|loop|par|and|critical|option|break)\s+(.+)$")
SEQUENZA_MESSAGGIO = re.compile(r"^[^:]+?(?:-->>|->>|-->|->|--x|-x|--\)|-\))[+-]?[^:]*:\s*(.+)$")
SEQUENZA_NOTA = re.compile(r"^note\s+(?:left of|right of|over)\s+[^:]+:\s*(.+)$", re.I)
SEQUENZA_PARTECIPANTE = re.compile(r"^(?:participant|actor)\s+(\S+)(?:\s+as\s+(.+))?$")
FLUSSO_SALTA = ("style ", "classDef ", "class ", "linkStyle ", "click ", "direction ", "end")


def _pulita(etichetta):
    e = etichetta.strip()
    if len(e) >= 2 and e[0] == e[-1] == '"':
        e = e[1:-1]
    return re.sub(r"\*\*|`", "", e).strip()


def etichette_mermaid(sorgente):
    """Le etichette che un diagramma deve mostrare, lette dalla fonte. Copre flowchart e
    sequenceDiagram; per gli altri tipi legge le sole forme dei nodi."""
    righe = [r.strip() for r in sorgente.splitlines()]
    righe = [r for r in righe if r and not r.startswith("%%")]
    if not righe:
        return []
    tipo, corpo, fuori = righe[0].split()[0], righe[1:], []
    for r in corpo:
        if tipo == "sequenceDiagram":
            m = SEQUENZA_PARTECIPANTE.match(r)
            if m:
                fuori.append(m.group(2) or m.group(1))
                continue
            for schema in (SEQUENZA_NOTA, SEQUENZA_BLOCCHI, SEQUENZA_MESSAGGIO):
                m = schema.match(r)
                if m:
                    fuori.append(m.group(1))
                    break
            continue
        if r.startswith(FLUSSO_SALTA):
            continue
        titolo = re.match(r"^subgraph\s+\w+\s*\[(.+)\]$", r) or re.match(r"^subgraph\s+(.+)$", r)
        if titolo:
            fuori.append(titolo.group(1))
            continue
        for m in NODO.finditer(r):
            fuori.append(next(g for g in m.groups() if g is not None))
        fuori += re.findall(r"\|([^|]+)\|", r)
    return [e for e in (_pulita(x) for x in fuori) if e]


def _compatto(s):
    s = re.sub(r"<br\s*/?>", "", s, flags=re.I)
    s = _html.unescape(re.sub(r"(?s)<[^>]+>", "", s))
    return re.sub(r"\s+", "", s)


def etichette_mancanti(diagrammi):
    """Per ogni diagramma, le etichette della fonte che il testo del disegno non contiene. Il
    confronto toglie gli spazi, perche' Mermaid va a capo dentro i nodi lunghi, e ignora fogli
    di stile, titoli e descrizioni dell'SVG, che non si vedono."""
    problemi = []
    for n, (sorgente, svg) in enumerate(diagrammi, 1):
        etichette = etichette_mermaid(sorgente)
        if not etichette:
            problemi.append("diagramma %d: nessuna etichetta riconosciuta nella fonte, quindi niente "
                            "da confrontare con il disegno" % n)
            continue
        disegno = _compatto(re.sub(r"(?s)<(style|title|desc)\b.*?</\1>", "", svg))
        for e in etichette:
            if _compatto(e) not in disegno:
                problemi.append("diagramma %d: l'etichetta «%s» non compare nel disegno" % (n, e))
    return problemi


def blocchi(righe):
    """Il corpo come elenco di blocchi, nell'ordine in cui compaiono."""
    fuori = []
    i = 0
    while i < len(righe):
        riga = righe[i]
        nudo = riga.strip()
        if not nudo:
            i += 1
            continue

        if nudo.startswith("```"):
            linguaggio = nudo[3:].strip() or "senza linguaggio"
            dentro, i = [], i + 1
            while i < len(righe) and righe[i].strip() != "```":
                dentro.append(righe[i])
                i += 1
            if i >= len(righe):
                raise ValueError("blocco recintato «%s» aperto e mai chiuso" % linguaggio)
            i += 1
            if linguaggio != "mermaid":
                raise ValueError("blocco recintato «%s» non supportato: la pagina rende solo i "
                                 "diagrammi ```mermaid" % linguaggio)
            fuori.append({"tipo": "diagramma", "sorgente": "\n".join(dentro)})
            continue

        titolo = re.match(r"^(#{1,3})\s+(.*?)(?:\s*\{occhiello=\"(.*?)\"\})?$", nudo)
        if titolo:
            fuori.append({"tipo": "titolo", "livello": len(titolo.group(1)),
                          "testo": titolo.group(2).strip(), "occhiello": titolo.group(3) or ""})
            i += 1
            continue

        if nudo.startswith("> [!riquadro]"):
            dentro, i = [], i + 1
            while i < len(righe) and righe[i].lstrip().startswith(">"):
                pezzo = righe[i].lstrip()[1:].strip()
                if pezzo:
                    dentro.append(pezzo)
                i += 1
            fuori.append({"tipo": "riquadro", "righe": dentro})
            continue

        if nudo.startswith(">"):
            fuori.append({"tipo": "sommario", "testo": nudo[1:].strip()})
            i += 1
            continue

        if nudo == "::: schede":
            schede, corrente, i = [], [], i + 1
            while i < len(righe) and righe[i].strip() != ":::":
                voce = righe[i].strip()
                if voce == "---":
                    if corrente:
                        schede.append(corrente)
                    corrente = []
                elif voce:
                    chiave, _, valore = voce.partition(":")
                    corrente.append((chiave.strip(), valore.strip()))
                i += 1
            if corrente:
                schede.append(corrente)
            fuori.append({"tipo": "schede", "schede": schede})
            i += 1
            continue

        fuori.append({"tipo": "paragrafo", "testo": nudo})
        i += 1
    return fuori


def tabella_html(schede):
    """Le schede tornano tabella. Uno Stato precede il campo che segue, dentro la sua cella."""
    colonne = []
    for scheda in schede:
        for chiave, _ in scheda:
            if chiave != "Stato" and chiave not in colonne:
                colonne.append(chiave)
    if not colonne:
        return ""

    fuori = ["<table>", "<thead><tr>"]
    fuori += ["<th>%s</th>" % inline(c) for c in colonne]
    fuori += ["</tr></thead>", "<tbody>"]
    for scheda in schede:
        celle, sospeso = {}, None
        for chiave, valore in scheda:
            if chiave == "Stato":
                sospeso = valore
                continue
            testo = inline(valore)
            if sospeso:
                marca = '<span class="vuoto">%s</span>' % inline(sospeso)
                testo = (marca + " " + testo).strip()
                sospeso = None
            celle[chiave] = testo
        fuori.append("<tr>" + "".join("<td>%s</td>" % celle.get(c, "") for c in colonne) + "</tr>")
    fuori += ["</tbody>", "</table>"]
    return "\n".join(fuori)


def forme_del_tema(tema):
    """I nomi delle forme dei segni, letti dal tema. Elenco vuoto se il tema non le dichiara."""
    if not tema:
        return []
    dati = Path(tema) / "assets" / "pin" / "pin-data.js"
    try:
        testo = dati.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return re.findall(r'"([a-z0-9-]+)":\s*\{\s*viewBox', testo)


def segno(tema, forme, n):
    """Il segno accanto a un occhiello: decorazione, assegnata qui e non da chi scrive."""
    if not forme:
        return ""
    nome = forme[n % len(forme)]
    dati = (Path(tema) / "assets" / "pin" / "pin-data.js").read_text(
        encoding="utf-8", errors="replace")
    pezzo = re.search(r'"%s":\s*\{\s*viewBox:\s*"(.*?)",\s*body:\s*"(.*?)"\s*\}'
                      % re.escape(nome), dati, re.S)
    if not pezzo:
        return ""
    corpo = pezzo.group(2).replace('\\"', '"')
    return '<svg class="pin" viewBox="%s" aria-hidden="true">%s</svg>' % (pezzo.group(1), corpo)


def foglio_unito(radice):
    """Il foglio del tema con i suoi import risolti, come un testo solo."""
    pezzi = []
    for riga in (radice / "styles.css").read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r'@import\s+"(.*?)";', riga.strip())
        if m:
            try:
                pezzi.append((radice / m.group(1)).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
        else:
            pezzi.append(riga)
    return "\n".join(pezzi)


def famiglie_in_uso(css):
    """Le famiglie di caratteri che il foglio usa davvero, risolvendo le variabili.

    Serve perché incorporare tutto è la scelta sbagliata che sembra prudente. Il tema dichiara
    quindici file per 2,2 MB, che in base64 diventano oltre tre; la pagina di partenza, scritta a
    mano, ne portava tre. Le famiglie però non compaiono per nome nelle dichiarazioni d'uso ma
    attraverso variabili, quindi un confronto per nome non trova niente e farebbe concludere che
    nessun carattere serve: le variabili si risolvono prima di confrontare.
    """
    variabili = dict(re.findall(r"(--[\w-]+)\s*:\s*([^;}]+)", css))
    senza_facce = re.sub(r"@font-face\s*\{.*?\}", "", css, flags=re.S)
    usate = set()
    for dichiarazione in re.findall(r"font-family\s*:\s*([^;}]+)", senza_facce):
        for _ in range(4):  # una variabile puo' puntare a un'altra variabile
            dichiarazione = re.sub(r"var\(\s*(--[\w-]+)\s*\)",
                                   lambda m: variabili.get(m.group(1), ""), dichiarazione)
        # Solo la famiglia primaria, cioe' la prima della pila: le successive sono ripieghi, ed
        # esistono precisamente per non doverle spedire. Tenerle raddoppiava il peso, perche' il
        # ripiego dichiarato per la famiglia variabile e' un'altra famiglia del tema, con cinque
        # pesi statici propri.
        for nome in dichiarazione.split(","):
            nome = nome.strip().strip("\"'")
            if nome and not nome.startswith("var("):
                usate.add(nome)
                break
    return usate


def facce_da_tenere(css, usate):
    """I file dei caratteri da incorporare: solo le famiglie in uso, e la variabile batte le statiche."""
    facce = []
    for blocco in re.findall(r"@font-face\s*\{(.*?)\}", css, flags=re.S):
        famiglia = re.search(r'font-family\s*:\s*["\']?([^;"\']+)', blocco)
        file = re.findall(r'url\(["\']?([^"\')]+\.ttf)', blocco)
        if famiglia and file and famiglia.group(1).strip() in usate:
            facce.append((famiglia.group(1).strip(), file[0]))
    con_variabile = {f for f, n in facce if "Variable" in n}
    return [(f, n) for f, n in facce if "Variable" in n or f not in con_variabile]


# Il ponte fra i token di un design system e i nomi neutri --ds-* del foglio documento. Vive
# nella cartella del tema, cioe' nel layer privato, perche' nomina i token di quel sistema: il
# foglio documento resta lo stesso per ogni design system, e piu' design system convivono
# assegnati a progetti diversi senza che nessuno dei loro valori entri in un file tracciato.
PONTE = "documento-ponte.css"


def ponte(radice):
    try:
        return (radice / PONTE).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def foglio_documento():
    """Il foglio che disegna un documento, se il progetto ne ha uno."""
    try:
        return (PROGETTO / "assets" / "documento.css").read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return ""


def stile(tema, incorpora, con_caratteri=False):
    """Il collegamento al foglio di stile, oppure il foglio incorporato.

    I caratteri restano fuori anche dalla pagina autonoma, se non li si chiede: il tema ne
    dichiara 2,2 MB e la pagina deve restare un documento, non un pacchetto di caratteri. Senza
    di essi valgono i ripieghi che il tema stesso dichiara accanto a ogni famiglia, quindi la
    pagina resta corretta di colori, spaziature e geometria e cambia solo il disegno delle
    lettere. Chi deve consegnare la resa tipografica esatta chiede i caratteri e ne paga il peso,
    che il comando dichiara.
    """
    # Il foglio del documento e quello del tema sono due cose diverse e servono entrambe. Il tema
    # porta i token, cioe' i valori di marca, e i componenti; non ha e non deve avere regole per
    # gli elementi nudi di un documento, perche' un documento non e' un'interfaccia. Il foglio del
    # documento mappa titoli, paragrafi, occhielli, sommari, riquadri e tabelle su quei token, e
    # tiene il valore come ripiego: senza tema la pagina resta corretta, con il tema i valori di
    # marca prevalgono. Il 09/11/2026 la prima pagina generata e' uscita con gli stili di difetto
    # del navigatore proprio perche' questo foglio mancava e il solo tema non disegna niente.
    documento = PROGETTO / "assets" / "documento.css"
    if not tema:
        if documento.is_file():
            return ("<!-- nessun tema dichiarato: valgono i ripieghi del foglio documento. -->\n"
                    + ('<link rel="stylesheet" href="%s">' % documento.as_uri()
                       if not incorpora
                       else "<style>\n%s\n</style>"
                            % documento.read_text(encoding="utf-8", errors="replace")))
        return ("<!-- nessun tema dichiarato e nessun foglio documento: pagina senza grafica. "
                "Si dichiara in _notes/.tema.txt oppure con --tema. -->")
    radice = Path(tema)
    if not incorpora:
        collegamenti = ['<link rel="stylesheet" href="%s">' % (radice / "styles.css").as_uri()]
        if (radice / PONTE).is_file():
            collegamenti.append('<link rel="stylesheet" href="%s">' % (radice / PONTE).as_uri())
        if documento.is_file():
            collegamenti.append('<link rel="stylesheet" href="%s">' % documento.as_uri())
        return "\n".join(collegamenti)

    css = foglio_unito(radice) + chr(10) + ponte(radice)
    if not con_caratteri:
        css = re.sub(r"@font-face\s*\{.*?\}", "", css, flags=re.S)
        return "<style>\n%s\n%s\n</style>" % (css, foglio_documento())

    # Lo stesso file compare due volte nello stesso src, con due dichiarazioni di formato, perche'
    # un carattere variabile offre al navigatore la via con le variazioni e quella senza. Finche'
    # sono riferimenti costa due righe; incorporati costano due volte il carattere, ed e' il
    # milione di byte che separava la misura attesa da quella osservata. Si tiene il primo.
    css = re.sub(r'url\((["\']?)([^"\')]+\.ttf)\1\)(\s*format\([^)]*\))\s*,\s*'
                 r'url\((["\']?)\2\4\)\s*format\([^)]*\)',
                 lambda m: 'url(%s%s%s)%s' % (m.group(1), m.group(2), m.group(1), m.group(3)), css)

    tenuti = {n for _, n in facce_da_tenere(css, famiglie_in_uso(css))}

    def sostituisci(m):
        riferimento = m.group(1)
        if riferimento not in tenuti:
            return "url()"
        percorso = radice / "tokens" / riferimento
        if not percorso.is_file():
            percorso = radice / riferimento.replace("../", "")
        try:
            dati = base64.b64encode(percorso.read_bytes()).decode("ascii")
        except OSError:
            return m.group(0)
        return 'url("data:font/ttf;base64,%s")' % dati

    css = re.sub(r'url\(["\']?([^"\')]+\.ttf)["\']?\)', sostituisci, css)
    return "<style>\n%s\n%s\n</style>" % (css, foglio_documento())


# Sezioni e sottosezioni comprimibili. Il DOM generato resta quello statico, che l'estrattore
# legge per il giro chiuso: lo script sta nella testa, che l'estrattore taglia, e raggruppa a
# runtime il contenuto sotto ogni h2 e ogni h3 figli diretti di una sezione. L'occhiello che
# precede un titolo resta fuori dal corpo del titolo precedente, perche' appartiene al successivo.
# Lo stile entra dallo script e non da un <style>, perche' una pagina senza tema non ne ha.
# Il disegno e' quello del componente Accordion del design system di lavoro: interruttore piu'/meno a
# destra del titolo, mai una freccia, icona di 24px, filo del token --filo fra le righe, apertura animata
# sulle righe della griglia in 420ms con cubic-bezier(.2,.6,.2,1). I pulsanti seguono la regola
# del sistema per le etichette: maiuscolo con spaziatura .2em, raggio zero, nessuna ombra.
PIEGHE = r"""<script>
document.addEventListener('DOMContentLoaded',function(){
var main=document.querySelector('main');if(!main)return;
var css=document.createElement('style');css.textContent=
'.piega{cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:24px}'+
'.piega::after{content:"";flex:0 0 24px;height:24px;background:linear-gradient(currentColor,currentColor) center/16px 2px no-repeat,linear-gradient(currentColor,currentColor) center/2px 16px no-repeat}'+
'.piega[aria-expanded="true"]::after{background:linear-gradient(currentColor,currentColor) center/16px 2px no-repeat}'+
'.piega:focus-visible{outline:2px solid currentColor;outline-offset:4px}'+
'h3.piega{border-top:1px solid var(--filo,#8AA7CC);padding-top:24px}'+
'main>section{transition:padding 420ms cubic-bezier(.2,.6,.2,1)}'+
'td{overflow-wrap:anywhere}'+
'main>section:has(>.piega-corpo.chiuso){padding:20px 0}'+
'main>section:has(>.piega-corpo.chiuso)>.eyebrow{margin-bottom:4px}'+
'main>section:has(>.piega-corpo.chiuso)>.eyebrow .label{font-size:12px}'+
'main>section:has(>.piega-corpo.chiuso)>h2{font-size:28px}'+
'.piega-dentro h3.piega+.piega-corpo.chiuso{margin-bottom:0}.piega-dentro>h3.piega{padding-top:16px;margin-top:16px}'+
'.piega-corpo{display:grid;grid-template-rows:1fr;transition:grid-template-rows 420ms cubic-bezier(.2,.6,.2,1)}'+
'.piega-corpo.chiuso{grid-template-rows:0fr}.piega-dentro{overflow:hidden;min-height:0}'+
'.piega-dentro>:first-child{margin-top:24px}.piega-dentro>p+p{margin-top:16px}'+
'.piega-dentro>h3{margin-top:40px}.piega-dentro>table+p{margin-top:24px}'+
'.pieghe-comandi{display:flex;gap:16px;padding:24px var(--gutter,24px) 0}'+
'.pieghe-comandi button{font:inherit;font-size:12px;font-weight:500;text-transform:uppercase;letter-spacing:.2em;background:none;border:1px solid currentColor;border-radius:0;padding:12px 24px;cursor:pointer;color:inherit}'+
'@media (prefers-reduced-motion:reduce){.piega-corpo{transition:none}}'+
'@media print{.piega-corpo.chiuso{grid-template-rows:1fr}.piega::after,.pieghe-comandi{display:none}}';
document.head.appendChild(css);
var titoli=[];
function imposta(t,aperto){t[1].classList.toggle('chiuso',!aperto);t[0].setAttribute('aria-expanded',aperto?'true':'false')}
function piega(h,nodi){if(!nodi.length)return null;var c=document.createElement('div');c.className='piega-corpo';
var d=document.createElement('div');d.className='piega-dentro';c.appendChild(d);
h.parentNode.insertBefore(c,nodi[0]);nodi.forEach(function(n){d.appendChild(n)});
var testo=document.createElement('span');while(h.firstChild)testo.appendChild(h.firstChild);h.appendChild(testo);
h.classList.add('piega');h.setAttribute('role','button');h.setAttribute('tabindex','0');h.setAttribute('aria-expanded','true');
var t=[h,c];function cambia(){imposta(t,c.classList.contains('chiuso'))}
h.addEventListener('click',cambia);
h.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();cambia()}});
titoli.push(t);return d}
function eyebrowDi(n){return n&&n.classList&&n.classList.contains('eyebrow')}
function figliDopo(h,stop){var out=[],n=h.nextElementSibling;
while(n&&!stop(n)){if(eyebrowDi(n)&&n.nextElementSibling&&stop(n.nextElementSibling))break;out.push(n);n=n.nextElementSibling}return out}
function sottolivelli(cont){Array.prototype.slice.call(cont.children).forEach(function(h){
if(h.tagName==='H3')piega(h,figliDopo(h,function(n){return n.tagName==='H3'||n.tagName==='H2'}))})}
main.querySelectorAll(':scope > section').forEach(function(s){
var h2=s.querySelector(':scope > h2');
if(h2){var c=piega(h2,figliDopo(h2,function(){return false}));if(c)sottolivelli(c)}else sottolivelli(s)});
if(!titoli.length)return;
titoli.forEach(function(t){t[1].style.transition='none';imposta(t,false)});
requestAnimationFrame(function(){requestAnimationFrame(function(){titoli.forEach(function(t){t[1].style.transition=''})})});
var bar=document.createElement('div');bar.className='pieghe-comandi';
[['Espandi tutto',false],['Comprimi tutto',true]].forEach(function(v){var b=document.createElement('button');b.type='button';b.textContent=v[0];
b.addEventListener('click',function(){titoli.forEach(function(t){imposta(t,!v[1])})});bar.appendChild(b)});
main.parentNode.insertBefore(bar,main)});
</script>"""


def genera(contenuto, tema=None, incorpora=False, con_caratteri=False, rendi=None, diagrammi=None):
    """Dal contenuto alla pagina. Deterministico: stesso ingresso, stessa uscita.

    `rendi` trasforma la fonte di un diagramma in SVG, per difetto con render-diagrams.mjs;
    `diagrammi`, se e' un elenco, riceve le coppie (fonte, SVG) per il controllo delle etichette."""
    campi, righe = frontmatter(contenuto)
    disegnati = diagrammi if diagrammi is not None else []
    forme = forme_del_tema(tema)

    testa = ["<!doctype html>", '<html lang="it">', "<head>", '<meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             "<title>%s</title>" % _html.escape(campi.get("titolo", "Documento")),
             stile(tema, incorpora, con_caratteri), PIEGHE, "</head>", "<body>"]

    if campi.get("etichette"):
        testa.append('<div class="utility">' + "".join(
            '<span class="label muta">%s</span>' % inline(e.strip())
            for e in campi["etichette"].split("|")) + "</div>")
    if campi.get("intestazione"):
        pezzi = [p.strip() for p in campi["intestazione"].split("|")]
        testa.append('<div class="nav">' + "".join(
            '<span class="%s">%s</span>' % ("marchio" if n == 0 else "label muta", inline(p))
            for n, p in enumerate(pezzi)) + "</div>")

    # La testata: occhiello, titolo e sommario del documento, non di una sezione. Sta fuori da
    # <main> perche' l'estrattore legge le sezioni e la testata separatamente, e perche' non e'
    # contenuto di una sezione. Il titolo del documento vive qui come h1, quindi i titoli di
    # sezione sono h2, esattamente come nella pagina scritta a mano.
    testata = []
    if campi.get("occhiello") or campi.get("sommario"):
        testata.append('<header class="testata">')
        if campi.get("occhiello"):
            testata.append('<span class="eyebrow">%s<span class="label">%s</span></span>'
                           % (segno(tema, forme, 0), inline(campi["occhiello"])))
        testata.append("<h1>%s</h1>" % _html.escape(campi.get("titolo", "")))
        if campi.get("sommario"):
            testata.append('<p class="standfirst">%s</p>' % inline(campi["sommario"]))
        testata.append("</header>")

    corpo = testata + ["<main>"]
    aperta = False
    quante = 0
    for blocco in blocchi(righe):
        if blocco["tipo"] == "titolo" and blocco["livello"] <= 2:
            if aperta:
                corpo.append("</section>")
            corpo.append("<section>")
            aperta = True
            if blocco["occhiello"]:
                corpo.append('<div class="eyebrow">%s<span class="label">%s</span></div>'
                             % (segno(tema, forme, quante), inline(blocco["occhiello"])))
            quante += 1
            # Sempre h2: il titolo del documento e' nella testata, i titoli di sezione gli
            # stanno sotto. L'estrattore rende h2 come primo livello nella prima sezione e come
            # secondo nelle altre, quindi il giro chiude per entrambi.
            corpo.append("<h2>%s</h2>" % inline(blocco["testo"]))
            continue
        if not aperta:
            corpo.append("<section>")
            aperta = True
        if blocco["tipo"] == "titolo":
            if blocco["occhiello"]:
                corpo.append('<div class="eyebrow">%s<span class="label">%s</span></div>'
                             % (segno(tema, forme, quante), inline(blocco["occhiello"])))
                quante += 1
            corpo.append("<h3>%s</h3>" % inline(blocco["testo"]))
        elif blocco["tipo"] == "sommario":
            corpo.append('<p class="standfirst">%s</p>' % inline(blocco["testo"]))
        elif blocco["tipo"] == "riquadro":
            dentro = []
            for n, riga in enumerate(blocco["righe"]):
                forte = re.match(r"^\*\*(.*)\*\*$", riga)
                if forte and n == 0:
                    dentro.append("<h3>%s</h3>" % inline(forte.group(1)))
                else:
                    dentro.append("<p>%s</p>" % inline(riga))
            corpo.append('<div class="riquadro">%s</div>' % "".join(dentro))
        elif blocco["tipo"] == "schede":
            corpo.append(tabella_html(blocco["schede"]))
        elif blocco["tipo"] == "diagramma":
            svg = (rendi or rendi_mermaid)(blocco["sorgente"])
            disegnati.append((blocco["sorgente"], svg))
            corpo.append(figura(blocco["sorgente"], svg))
        else:
            corpo.append("<p>%s</p>" % inline(blocco["testo"]))

    if aperta:
        corpo.append("</section>")
    corpo.append("</main>")
    return "\n".join(testa + corpo + ["</body>", "</html>", ""])


def estrattore():
    """L'estrattore, caricato per percorso perché il suo nome contiene un trattino."""
    percorso = PROGETTO / "tools" / "documento-estrai.py"
    spec = importlib.util.spec_from_file_location("documento_estrai", percorso)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def giro(contenuto, tema=None, rendi=None):
    """Il giro chiuso: contenuto, pagina, contenuto. Torna (chiude, riestratto, problemi del disegno).

    Con dei diagrammi il giro chiude solo se anche ogni etichetta della fonte compare nel disegno."""
    diagrammi = []
    pagina = genera(contenuto, tema=tema, rendi=rendi, diagrammi=diagrammi)
    riestratto, _ = estrattore().converti(pagina)
    disegno = etichette_mancanti(diagrammi)
    return riestratto.strip() == contenuto.strip() and not disegno, riestratto, disegno


PROVA = """---
titolo: Documento di prova
intestazione: Marchio | Revisione 0
etichette: Etichetta
---

# Titolo primo {occhiello="Occhiello"}

> Sommario della prova.

Un paragrafo con *corsivo*, `codice` e **grassetto**.

## Titolo secondo

> [!riquadro]
> **Titolo del riquadro**
>
> Corpo del riquadro.

::: schede
Stato: Lacuna dichiarata
Campo A: uno
Campo B: due
---
Campo A: tre
Campo B: quattro
:::
"""


def autotest():
    """Prove del giro chiuso e dei singoli segni. Nessun file reale, nessuna scrittura."""
    prove = fallite = 0

    def prova(nome, condizione):
        nonlocal prove, fallite
        prove += 1
        if not condizione:
            fallite += 1
            print(f"  FALLITA: {nome}")

    pagina = genera(PROVA)
    prova("la pagina comincia con il tipo di documento", pagina.startswith("<!doctype html>"))
    prova("il titolo del frontmatter diventa il titolo della pagina",
          "<title>Documento di prova</title>" in pagina)
    prova("senza tema la pagina lo dichiara invece di inventare lo stile",
          "nessun tema dichiarato" in pagina and "<style>" not in pagina)
    prova("due titoli di primo livello aprono due sezioni", pagina.count("<section>") == 2)
    prova("l'occhiello precede il titolo di sezione",
          pagina.index('class="eyebrow"') < pagina.index("<h2>"))
    prova("senza testata non si emette un h1 vuoto", "<h1>" not in pagina)
    prova("il sommario e' uno standfirst", 'class="standfirst"' in pagina)
    prova("il riquadro diventa un riquadro", 'class="riquadro"' in pagina)
    prova("le schede tornano tabella", "<table>" in pagina and pagina.count("<tr>") == 3)
    prova("lo stato precede il campo che segue dentro la sua cella",
          '<td><span class="vuoto">Lacuna dichiarata</span> uno</td>' in pagina)
    prova("il corsivo e' corsivo", "<em>corsivo</em>" in pagina)
    prova("il codice e' codice", '<span class="cod">codice</span>' in pagina)
    prova("il grassetto non diventa due corsivi", "<strong>grassetto</strong>" in pagina)
    prova("lo script delle pieghe sta nella testa, fuori dal corpo",
          pagina.index("piega-corpo") < pagina.index("</head>") < pagina.index("<main>"))
    prova("l'interruttore e' piu'/meno come nel componente Accordion, non una freccia",
          "rotate(" not in PIEGHE and "420ms" in PIEGHE)
    prova("all'apertura le sezioni sono chiuse, senza animazione",
          "imposta(t,false)})" in PIEGHE)

    chiude, riestratto, _ = giro(PROVA)
    prova("IL GIRO CHIUDE: contenuto, pagina, contenuto", chiude)
    if not chiude:
        for a, b in zip(PROVA.strip().splitlines(), riestratto.strip().splitlines()):
            if a != b:
                print("    atteso:  %r" % a)
                print("    ottenuto: %r" % b)
                break

    prova("la generazione e' deterministica", genera(PROVA) == genera(PROVA))
    prova("un contenuto senza frontmatter non fa cadere nulla",
          genera("# Solo un titolo\n\nUn paragrafo.\n").count("<section>") == 1)
    prova("un ampersand nel testo non rompe la pagina",
          "&amp;" in genera("# T\n\nUno &amp; due.\n") or "&amp;" in genera("# T\n\nUno & due.\n"))

    # Il ponte del tema: un tema temporaneo, tolto alla fine, con un token e il suo ponte.
    import tempfile
    with tempfile.TemporaryDirectory() as cartella:
        tema = Path(cartella)
        (tema / "styles.css").write_text(":root{--x-ink:#123456}", encoding="utf-8")
        prova("senza ponte il tema funziona lo stesso", "styles.css" in stile(str(tema), False))
        (tema / PONTE).write_text(":root{--ds-ink:var(--x-ink)}", encoding="utf-8")
        collegata, incorporata = stile(str(tema), False), stile(str(tema), True)
        prova("il ponte si collega fra il tema e il foglio documento",
              collegata.index("styles.css") < collegata.index(PONTE))
        prova("il ponte entra nella pagina incorporata dopo i token del tema",
              incorporata.index("--x-ink:#123456") < incorporata.index("--ds-ink:var(--x-ink)"))
    prova("il foglio documento non nomina i token di nessun design system",
          not re.search(r"--(?!ds-)[a-z]{2}-[a-z]", re.sub(r"--(ink|viola|filo|incavo|campo|spento|errore|ok|gutter|titoli|pin|sans|serif|filetto)\b", "", foglio_documento())))

    # Diagrammi Mermaid: un renderer finto, perche' l'autotest gira a ogni chiusura e non deve
    # dipendere da node, dal browser e dalla rete. La resa vera si prova con --giro su un contenuto.
    def finto(sorgente):
        return ('<?xml version="1.0"?><svg id="my-svg" width="100%" style="max-width: 200px;" '
                'viewBox="-8 -8 200.4 99.6"><style>#my-svg .label{}</style><g><text>Inizio</text>'
                '<text>Fine &amp; dopo</text><text>sì</text></g></svg>')
    con_diagramma = PROVA + "\n```mermaid\nflowchart TD\n  A[Inizio] -->|sì| B[Fine & dopo]\n```\n"
    disegnati = []
    pagina_d = genera(con_diagramma, rendi=finto, diagrammi=disegnati)
    immagine = re.search(r'<figure class="diagramma"><img alt="([^"]*)" width="(\d+)" height="(\d+)" '
                         r'src="data:image/svg\+xml;base64,([^"]+)">', pagina_d)
    prova("il blocco mermaid diventa una figura con il disegno come immagine", immagine is not None)
    disegno = base64.b64decode(immagine.group(4)).decode("utf-8") if immagine else ""
    prova("il disegno non sta nel corpo della pagina, dove il foglio lo raggiungerebbe",
          "<svg" not in pagina_d.split("<main>")[1])
    prova("la misura dell'immagine viene dal viewBox, non dalla percentuale di Mermaid",
          immagine is not None and immagine.group(2, 3) == ("200", "100")
          and 'width="200" height="100"' in disegno and "100%" not in disegno and "max-width" not in disegno)
    prova("la dichiarazione XML non entra nel disegno", disegno.startswith("<svg"))
    prova("il testo alternativo elenca le etichette",
          immagine is not None and immagine.group(1) == "Diagramma: Inizio; Fine &amp; dopo; sì")
    prova("la fonte resta nascosta accanto al disegno",
          '<pre class="mermaid-fonte" hidden>flowchart TD\n  A[Inizio] --&gt;|sì| B[Fine &amp; dopo]</pre>'
          in pagina_d)
    chiude_d, riestratto_d, disegno_d = giro(con_diagramma, rendi=finto)
    prova("IL GIRO CHIUDE anche con un diagramma", chiude_d)
    if not chiude_d:
        print("    disegno: %s" % disegno_d)
        print("    riestratto: %r" % riestratto_d[-200:])
    def senza_fine(s):
        return finto(s).replace("Fine &amp; dopo", "Altro")
    chiude_m, _, disegno_m = giro(con_diagramma, rendi=senza_fine)
    prova("un'etichetta assente dal disegno fa fallire il giro",
          not chiude_m and any("Fine & dopo" in p for p in disegno_m))
    prova("un diagramma senza etichette riconosciute non passa in silenzio",
          etichette_mancanti([("flowchart TD\n  A --> B", "<svg></svg>")]) != [])
    prova("due diagrammi diventano due figure",
          genera(con_diagramma + "\n```mermaid\nflowchart LR\n  C[Inizio]\n```\n", rendi=finto)
          .count('<figure class="diagramma">') == 2)
    prova("le etichette di una sequenza: partecipanti, messaggi, note e blocchi",
          etichette_mermaid("sequenceDiagram\n  participant U as Utente\n  participant S\n"
                            "  U->>S: chiede la pagina\n  Note over S: legge le regole\n"
                            "  alt permesso negato\n  S-->>U: errore\n  end")
          == ["Utente", "S", "chiede la pagina", "legge le regole", "permesso negato", "errore"])
    prova("le forme dei nodi, la doppia parentesi prima della singola, e le etichette degli archi",
          etichette_mermaid('flowchart TD\n  A[["Sub"]] --> B((Cerchio))\n  B -->|no| C{Scelta}\n'
                            '  style A fill:#fff\n  subgraph S [Gruppo]\n  end')
          == ["Sub", "Cerchio", "Scelta", "no", "Gruppo"])
    for recinto in ("```python\nx = 1\n```\n", "```mermaid\nflowchart TD\n"):
        try:
            genera("# T\n\n" + recinto, rendi=finto)
            prova("un blocco recintato non supportato o non chiuso si rifiuta: %r" % recinto[:12], False)
        except ValueError:
            prova("un blocco recintato non supportato o non chiuso si rifiuta", True)

    print(f"documento-genera: {prove} prove, {fallite} fallite.")
    return 1 if fallite else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("contenuto", nargs="?", help="il file Markdown da cui generare la pagina")
    ap.add_argument("--uscita", help="dove scrivere la pagina; per difetto accanto al contenuto")
    ap.add_argument("--tema", help="la cartella del design system")
    ap.add_argument("--incorpora", action="store_true",
                    help="mette il foglio di stile dentro la pagina, senza i caratteri")
    ap.add_argument("--con-caratteri", action="store_true", dest="con_caratteri",
                    help="con --incorpora, incorpora anche i caratteri delle famiglie in uso")
    ap.add_argument("--giro", action="store_true",
                    help="prova il giro chiuso su questo contenuto e non scrive niente")
    ap.add_argument("--autotest", action="store_true")
    argomenti = ap.parse_args(argv)

    if argomenti.autotest:
        return autotest()
    if not argomenti.contenuto:
        ap.error("serve il file del contenuto, oppure --autotest")

    sorgente = Path(argomenti.contenuto)
    try:
        contenuto = sorgente.read_text(encoding="utf-8-sig")
    except OSError as errore:
        print("documento-genera: contenuto illeggibile: %s" % errore)
        return 2

    tema = Path(argomenti.tema) if argomenti.tema else (tema_dichiarato() or tema_comune())
    if tema and not Path(tema).is_dir():
        print("documento-genera: tema dichiarato ma non raggiungibile: %s" % tema)
        return 2

    if argomenti.giro:
        try:
            chiude, riestratto, disegno = giro(contenuto, tema=tema)
        except (RuntimeError, ValueError) as errore:
            print("documento-genera: %s" % errore)
            return 2
        if chiude:
            print("documento-genera: il giro chiude, il contenuto torna identico.")
            return 0
        if disegno:
            print("documento-genera: il giro NON chiude, il disegno non mostra la fonte:")
            for problema in disegno:
                print("  " + problema)
            return 1
        print("documento-genera: il giro NON chiude. Prima differenza:")
        atteso = contenuto.strip().splitlines()
        ottenuto = riestratto.strip().splitlines()
        for n in range(max(len(atteso), len(ottenuto))):
            a = atteso[n] if n < len(atteso) else "(manca)"
            b = ottenuto[n] if n < len(ottenuto) else "(manca)"
            if a != b:
                print("  riga %d" % (n + 1))
                print("    atteso:   %s" % a[:160])
                print("    ottenuto: %s" % b[:160])
                break
        return 1

    try:
        pagina = genera(contenuto, tema=tema, incorpora=argomenti.incorpora,
                        con_caratteri=argomenti.con_caratteri)
    except (RuntimeError, ValueError) as errore:
        print("documento-genera: %s" % errore)
        return 2
    destinazione = Path(argomenti.uscita) if argomenti.uscita else sorgente.with_suffix(".html")
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    destinazione.write_text(pagina, encoding="utf-8")
    print("documento-genera: scritta %s (%d byte, tema %s)"
          % (destinazione, len(pagina.encode("utf-8")), tema or "nessuno"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
