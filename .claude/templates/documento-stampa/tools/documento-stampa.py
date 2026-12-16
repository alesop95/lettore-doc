#!/usr/bin/env python3
"""Dal Markdown al documento A4 in PDF, con il design system del progetto.

    python .claude/templates/documento-stampa/tools/documento-stampa.py file.md [altri.md]
    python .claude/templates/documento-stampa/tools/documento-stampa.py file.md --tema <cartella>
    python .claude/templates/documento-stampa/tools/documento-stampa.py --controlla file.md
    python .claude/templates/documento-stampa/tools/documento-stampa.py --autotest

È il generatore dei documenti da leggere, stampare o firmare: relazioni, note per la direzione,
autorizzazioni, nomine, moduli. Le pagine di analisi del codice hanno il loro generatore,
`analisi-codice/tools/documento-genera.py`, e non passano di qui.

Lo strumento non contiene colori, caratteri né marchi: usa i nomi neutri --ds-* e li riceve dal
tema, cioè dalla cartella del design system dichiarata dal progetto in `_notes/.tema.txt` (la
stessa convenzione di documento-genera.py) o passata con --tema. Dal tema prende `styles.css`,
il ponte `documento-ponte.css`, che traduce i token del design system nei nomi --ds-*, e il
logo `documento-logo.svg` se c'è. Senza tema il documento esce lo stesso, neutro, e lo dichiara.

Un file che contiene la riga `<!-- modulo -->` è un modulo: ogni titolo di primo livello apre
una pagina, `[ ]` diventa una casella da spuntare e un blocco `<div class="firma">` con un
`<div>` per campo diventa la riga delle firme. Il frontmatter facoltativo dà `titolo`,
`etichetta` e `piede`.

Il PDF lo stampa un browser senza finestra: chrome-headless-shell di Playwright se installato,
altrimenti Edge o Chrome. Serve il pacchetto Python `markdown`.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PONTE = "documento-ponte.css"
LOGO = "documento-logo.svg"

STILE = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; background: #fff; color: var(--ds-ink, #111); font-family: var(--ds-font-sans, system-ui, sans-serif); font-size: 10pt; line-height: 1.36; }
.filetto { position: fixed; top: 0; left: 0; right: 0; height: 20px; background: var(--ds-rule, var(--ds-accent, #444)); }
.testa { position: fixed; top: 13mm; left: 16mm; right: 16mm; display: flex; justify-content: space-between; align-items: center; }
.testa img { width: 42mm; }
.testa .marchio { font-family: var(--ds-font-serif, Georgia, serif); font-size: 16pt; }
.timbro { text-align: right; font-size: 8.5pt; line-height: 1.35; }
.etichetta { text-transform: uppercase; letter-spacing: .2em; font-size: 8pt; color: var(--ds-accent, #444); }
.piede { position: fixed; left: 16mm; right: 16mm; bottom: 9mm; border-top: 1px solid var(--ds-hairline, #ccc); padding-top: 2.5mm; display: flex; justify-content: space-between; font-size: 8pt; }
table.pagina { width: 100%; border-collapse: collapse; margin: 0; }
table.pagina > thead > tr > td { height: 36mm; padding: 0; border: 0; }
table.pagina > tfoot > tr > td { height: 20mm; padding: 0; border: 0; }
table.pagina > tbody > tr > td { padding: 0 16mm; border: 0; }
h1 { font-family: var(--ds-font-serif, Georgia, serif); font-weight: 300; font-size: 24pt; line-height: 1.08; margin: 0 0 5mm; color: var(--ds-ink-title, inherit); }
.modulo h1 { break-before: page; }
.modulo h1:first-of-type { break-before: auto; }
h2 { font-size: 13pt; font-weight: 500; margin: 7mm 0 2.5mm; break-after: avoid; }
h3 { font-size: 10.5pt; font-weight: 500; margin: 5mm 0 2mm; break-after: avoid; }
p, li { margin: 0 0 2.6mm; }
ul, ol { padding-left: 5mm; margin: 0 0 3mm; }
strong { font-weight: 500; }
a { color: var(--ds-accent, inherit); }
table.dati { width: 100%; border-collapse: collapse; margin: 3mm 0 4mm; }
table.dati th, table.dati td { text-align: left; vertical-align: top; font-size: 8.7pt; line-height: 1.28; padding: 2mm 1.7mm; border-bottom: 1px solid var(--ds-hairline, #ccc); overflow-wrap: break-word; }
table.dati th { font-weight: 500; background: var(--ds-surface-sunken, #f4f4f4); }
table.dati td:first-child { font-weight: 500; }
table.dati tr { break-inside: avoid; }
code { font-family: Consolas, 'Courier New', monospace; font-size: .88em; }
pre { background: var(--ds-surface-sunken, #f4f4f4); border: 1px solid var(--ds-hairline, #ccc); padding: 2.4mm 3mm; white-space: pre-wrap; break-inside: avoid; }
.firma { display: flex; gap: 10mm; margin-top: 16mm; break-inside: avoid; }
.firma div { flex: 1; border-top: 1px solid var(--ds-ink, #111); padding-top: 1.5mm; font-size: 8pt; }
.casella { display: inline-block; width: 3.6mm; height: 3.6mm; border: 1px solid var(--ds-ink, #111); margin-right: 1.5mm; vertical-align: -0.6mm; }
"""


def radice_progetto() -> Path:
    for cartella in (Path.cwd(), *Path.cwd().parents):
        if (cartella / ".claude").is_dir():
            return cartella
    return Path.cwd()


# La scelta del tema è una sola regola per tutti i generatori del template: vive in
# templates/tools/tema_progetto.py, e qui si importa invece di essere ripetuta.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from tema_progetto import tema_del_progetto  # noqa: E402


def tema_dichiarato(esplicito: str | None) -> tuple[Path | None, str]:
    return tema_del_progetto(esplicito)


def fogli_del_tema(tema: Path | None) -> str:
    if not tema:
        return ""
    collegamenti = []
    for nome in ("styles.css", PONTE):
        if (tema / nome).exists():
            collegamenti.append(f"<link rel='stylesheet' href='{(tema / nome).as_uri()}'>")
    return "".join(collegamenti)


def logo(tema: Path | None, marchio: str) -> str:
    if tema and (tema / LOGO).exists():
        dati = base64.b64encode((tema / LOGO).read_bytes()).decode("ascii")
        return f"<img alt='{marchio}' src='data:image/svg+xml;base64,{dati}'>"
    return f"<span class='marchio'>{marchio}</span>"


def frontmatter(testo: str) -> tuple[dict, str]:
    if not testo.startswith("---\n"):
        return {}, testo
    fine = testo.find("\n---", 4)
    if fine < 0:
        return {}, testo
    campi = {}
    for riga in testo[4:fine].splitlines():
        chiave, _, valore = riga.partition(":")
        if valore:
            campi[chiave.strip()] = valore.strip()
    return campi, testo[fine + 4:].lstrip("\n")


def html(sorgente: Path, tema: Path | None) -> str:
    import markdown

    campi, testo = frontmatter(sorgente.read_text(encoding="utf-8"))
    modulo = "<!-- modulo -->" in testo
    corpo = markdown.markdown(testo, extensions=["tables", "fenced_code", "sane_lists", "md_in_html", "footnotes"])
    corpo = corpo.replace("[ ]", "<span class='casella'></span>").replace("<table>", "<table class='dati'>")
    marchio = campi.get("marchio", "")
    etichetta = campi.get("etichetta", "Modulo" if modulo else "Documento")
    sotto = campi.get("data", datetime.date.today().strftime("%d/%m/%Y"))
    piede = campi.get("piede", "")
    titolo = campi.get("titolo", sorgente.stem)
    avviso = "" if tema else "<!-- nessun tema dichiarato: documento neutro -->"
    return (f"<!doctype html><html lang='it'><head><meta charset='utf-8'><base href='{sorgente.resolve().parent.as_uri()}/'>"
            f"<title>{titolo}</title>{fogli_del_tema(tema)}<style>{STILE}</style>{avviso}</head>"
            f"<body class='{'modulo' if modulo else 'documento'}'>"
            f"<div class='filetto'></div><div class='testa'>{logo(tema, marchio)}<div class='timbro'><span class='etichetta'>{etichetta}</span><br>{sotto}</div></div>"
            f"<div class='piede'><span>{piede}</span><span>{campi.get('sito', '')}</span></div>"
            f"<table class='pagina'><thead><tr><td></td></tr></thead><tbody><tr><td>{corpo}</td></tr></tbody><tfoot><tr><td></td></tr></tfoot></table>"
            "</body></html>")


def browser() -> str | None:
    radice = Path.home() / "AppData" / "Local" / "ms-playwright"
    # chrome-headless-shell non tenta l'accesso a Windows con password vuota che msedge e chrome
    # fanno su un profilo nuovo: sei lanci di fila bloccano l'account (misurato il 2026-12-02).
    candidati = sorted(radice.glob("chromium_headless_shell-*/chrome-headless-shell-win64/chrome-headless-shell.exe"))
    candidati += [Path(p) for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                                     r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                                     r"C:\Program Files\Google\Chrome\Application\chrome.exe")]
    for candidato in candidati:
        if candidato.exists():
            return str(candidato)
    for nome in ("msedge", "google-chrome", "chromium", "chromium-browser"):
        if shutil.which(nome):
            return shutil.which(nome)
    return None


def aspetta_file(percorso: Path, secondi: float) -> None:
    """Il lanciatore del browser restituisce il controllo prima che il PDF sia scritto."""
    scadenza, ultima = time.monotonic() + secondi, -1
    while time.monotonic() < scadenza:
        if percorso.exists():
            dimensione = percorso.stat().st_size
            if dimensione > 0 and dimensione == ultima:
                return
            ultima = dimensione
        time.sleep(1)


def genera(sorgente: Path, tema: Path | None, motore: str, uscita: Path | None = None) -> Path:
    uscita = uscita or sorgente.with_suffix(".pdf")
    with tempfile.TemporaryDirectory(prefix="documento-stampa-", ignore_cleanup_errors=True) as cartella:
        pagina = Path(cartella) / "pagina.html"
        pagina.write_text(html(sorgente, tema), encoding="utf-8")
        provvisorio = Path(cartella) / "uscita.pdf"
        subprocess.run([motore, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
                        f"--user-data-dir={Path(cartella) / 'profilo'}", f"--print-to-pdf={provvisorio}", pagina.as_uri()],
                       check=True, capture_output=True, timeout=120)
        aspetta_file(provvisorio, secondi=90)
        if not provvisorio.exists() or provvisorio.stat().st_size < 2000:
            raise RuntimeError(f"il browser non ha prodotto il PDF di {sorgente}")
        shutil.copyfile(provvisorio, uscita)
    return uscita


def autotest() -> int:
    prove = fallite = 0

    def prova(nome, condizione):
        nonlocal prove, fallite
        prove += 1
        if not condizione:
            fallite += 1
            print("  FALLITA:", nome)

    with tempfile.TemporaryDirectory() as cartella:
        md = Path(cartella) / "prova.md"
        md.write_text("---\ntitolo: Prova\netichetta: Prova\n---\n<!-- modulo -->\n\n# Uno\n\n[ ] scelta\n\n"
                      "<div class=\"firma\"><div>Data</div><div>Firma</div></div>\n\n# Due\n\n| a | b |\n|---|---|\n| 1 | 2 |\n",
                      encoding="utf-8")
        neutro = html(md, None)
        prova("senza tema il documento si dichiara neutro", "nessun tema dichiarato" in neutro)
        prova("nessun colore di marca nel foglio", not re.search(r"#[0-9A-Fa-f]{6}", STILE.replace("#ccc", "").replace("#111", "").replace("#444", "").replace("#f4f4f4", "")))
        prova("un modulo ha la classe modulo", "class='modulo'" in neutro)
        prova("la casella diventa un riquadro", "class='casella'" in neutro)
        prova("la tabella prende la classe dei dati", "table class='dati'" in neutro)
        prova("il titolo viene dal frontmatter", "<title>Prova</title>" in neutro)
        tema = Path(cartella) / "tema"
        tema.mkdir()
        (tema / "styles.css").write_text(":root{--x:1}", encoding="utf-8")
        (tema / PONTE).write_text(":root{--ds-accent:red}", encoding="utf-8")
        (tema / LOGO).write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        con_tema = html(md, tema)
        prova("il foglio del tema precede il ponte", con_tema.index("styles.css") < con_tema.index(PONTE))
        prova("il logo del tema entra nella testata", "data:image/svg+xml;base64" in con_tema)
    prova("la scelta del tema viene dal modulo comune", tema_dichiarato("x")[1] == "--tema")
    print(f"documento-stampa: {prove - fallite}/{prove} prove superate")
    return 1 if fallite else 0


def main() -> int:
    # Un percorso con caratteri fuori dalla codifica della console (per esempio un'emoji nel nome
    # di una cartella) non deve far fallire la stampa dopo che il PDF e' gia' scritto.
    sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("file", nargs="*", help="file Markdown; il PDF nasce accanto, con lo stesso nome")
    p.add_argument("--tema", help="cartella del design system; per difetto la scelta del progetto (vedi tema_dichiarato)")
    p.add_argument("--uscita", help="percorso del PDF, solo con un file")
    p.add_argument("--controlla", action="store_true", help="esce con 1 se un PDF manca o è più vecchio del suo Markdown")
    p.add_argument("--autotest", action="store_true")
    a = p.parse_args()
    if a.autotest:
        return autotest()
    sorgenti = [Path(f).resolve() for f in a.file]
    if not sorgenti:
        p.error("serve almeno un file Markdown")
    if a.controlla:
        vecchi = [s for s in sorgenti if not s.with_suffix(".pdf").exists() or s.with_suffix(".pdf").stat().st_mtime < s.stat().st_mtime]
        for s in vecchi:
            print("PDF da rigenerare:", s.with_suffix(".pdf").name)
        return 1 if vecchi else 0
    motore = browser()
    if not motore:
        print("Nessun browser senza finestra trovato: impossibile stampare in PDF.", file=sys.stderr)
        return 2
    tema, origine = tema_dichiarato(a.tema)
    if tema:
        print(f"tema: {tema.name} (da {origine})")
    else:
        print("Nessun tema: né --tema, né _notes/.tema.txt, né craft-stile.json, né identità o predefinito della macchina. Documento neutro.")
    for sorgente in sorgenti:
        uscita = genera(sorgente, tema, motore, Path(a.uscita) if a.uscita and len(sorgenti) == 1 else None)
        print(f"scritto {uscita} ({uscita.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
