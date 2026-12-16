# documento-stampa

<!-- readme-summary: Dal Markdown al documento A4 in PDF con il design system del progetto, moduli da firmare compresi; astratto, senza valori di marca -->

Il generatore dei documenti da leggere, stampare o firmare: relazioni, note per la direzione, autorizzazioni, nomine, moduli. Dal Markdown al PDF A4, con il design system del progetto. Le pagine di analisi del codice, a tutta larghezza e per livelli, hanno il loro generatore in `analisi-codice/tools/documento-genera.py`: un progetto usa quello per il codice e questo per tutto il resto, e non tiene copie proprie di nessuno dei due.

## Perché è astratto

Lo strumento non contiene colori, caratteri né marchi. Il foglio di stampa usa i nomi neutri `--ds-*` (inchiostro, accento, filetto, superfici, caratteri), gli stessi del foglio documento di `analisi-codice`, e li riceve dal tema, cioè dal design system scelto come descritto più sotto. Dal tema arrivano `styles.css`, il ponte `documento-ponte.css` che traduce i token del design system nei nomi neutri, e il logo `documento-logo.svg` se il design system lo fornisce. I valori restano nel design system, che vive nel magazzino della macchina e non in un repository.

## Quale strumento per quale documento

| Che cosa si produce | Strumento | Da dove |
|---|---|---|
| Analisi del codice per livelli: architettura, occorrenze, difetti, pagine a tutta larghezza con sezioni richiudibili | `documento-genera.py` | `analisi-codice/tools/` del template |
| Relazione, nota per la direzione, report, procedura da stampare | `documento-stampa.py` | questo pacchetto |
| Nomina, autorizzazione, modulo da firmare (un modulo per pagina, caselle, firme) | `documento-stampa.py` con `<!-- modulo -->` | questo pacchetto |
| Questionario o foglio ricevuto da un cliente o da un fornitore, in Word o Excel | il progetto che lo compila, sul file ricevuto | fuori dal template: il formato è di chi lo manda |

Un progetto non tiene copie proprie di questi strumenti: una modifica utile risale al template e torna con l'allineamento.

## Aziendale e privato: quale design system

La regola sta in un solo posto, `templates/tools/tema_progetto.py`, e la usano sia questo strumento sia `analisi-codice/tools/documento-genera.py`: il design system lo decide il progetto, il formato lo decide il tipo di documento, e le due scelte si combinano (un'analisi del codice di un progetto personale esce per livelli e con il design personale). `python .claude/templates/tools/tema_progetto.py` dice quale tema prende la cartella corrente e perché. Sulla macchina convivono più design system, per esempio uno aziendale e uno personale, tutti nel magazzino della macchina (`~/.design-systems`, oppure la cartella in `DESIGN_SYSTEMS_DEPOSITO`). Nessuno sta in un repository e nessun nome sta nello strumento. Il tema si sceglie in quest'ordine, e il primo che risponde vince:

1. `--tema <cartella>` sulla riga di comando;
2. `_notes/.tema.txt` del progetto, privato, con il percorso della cartella (le righe che cominciano con `#` sono commenti);
3. `.claude/craft-stile.json` del progetto, `{"design_system": "<nome>"}`, cercato nel magazzino;
4. `~/.craft-apps/stili-per-identita.json`, che assegna uno stile al dominio della posta dell'identità git del repository: la posta aziendale dà il design aziendale, quella personale il design personale, senza che il progetto dichiari niente;
5. il predefinito della macchina, il nome scritto in `<magazzino>/predefinito.txt`, di solito quello personale;
6. nessuno: il documento esce neutro e lo dice.

Lo strumento stampa da dove ha preso il tema. I valori di un design system aziendale non entrano mai in un repository personale né nel template, e viceversa: il progetto dichiara il nome, i valori restano nel magazzino. Un design system che vuole impaginare documenti fornisce `documento-ponte.css`, che traduce i suoi token nei nomi neutri `--ds-*`, e se vuole il logo in testata `documento-logo.svg`.

## Uso

```
python .claude/templates/documento-stampa/tools/documento-stampa.py documento.md
python .claude/templates/documento-stampa/tools/documento-stampa.py documento.md --uscita "<percorso>.pdf"
python .claude/templates/documento-stampa/tools/documento-stampa.py --controlla documento.md
python .claude/templates/documento-stampa/tools/documento-stampa.py --autotest
```

Il frontmatter facoltativo dà `titolo`, `marchio` (il nome al posto del logo se il tema non lo fornisce), `etichetta` e `data` del timbro in testata, `piede` e `sito` del piede di pagina. Una riga `<!-- modulo -->` fa del file un modulo: ogni titolo di primo livello apre una pagina, `[ ]` diventa una casella e `<div class="firma"><div>Campo</div>...</div>` la riga delle firme.

La stampa la fa un browser senza finestra: chrome-headless-shell di Playwright se c'è, perché Edge e Chrome su un profilo nuovo tentano un accesso a Windows che dopo sei lanci blocca l'account; altrimenti Edge o Chrome. Il PDF si guarda pagina per pagina prima di consegnarlo.
