# Collaborazione persistente fra persone, agenti e sessioni

Questa capacità è del progetto. Una sessione può scrivere una consegna anche se non esiste un agente destinatario attivo. Chi apre dopo con Claude Code o Codex la trova attraverso la normale verifica di ripresa. Non occorrono lo stesso account, il vecchio identificativo di sessione o uno store personale. Senza un processo attivo nessuno elabora la consegna: rimane registrata fino alla lettura e riconciliazione.

## Fonte e trasporto

La CLI canonica è `.claude/templates/tools/consegne-progetto.py`; il registro versionabile vive in `.claude/memory/consegne`. Ogni consegna, incarico, ricevuta, subentro e rilascio è un file JSON separato, con UUID, data UTC e schema `project-handoff-1`. Non si sovrascrivono gli eventi precedenti. Il testo contiene soltanto informazioni pubblicabili; valori reali, log originari, dati cliente, credenziali e allegati sensibili restano nel livello privato autorizzato, richiamato senza copiarne il contenuto.

La posta di `agenti-terminale` serve per avvertire le sessioni presenti, non conserva la sola copia della conoscenza. Prima si scrive nel progetto; poi, se il destinatario è registrato ed è autorizzato, si notifica il riferimento. L'assenza del destinatario non blocca il deposito né autorizza una registrazione fittizia. Invio, lettura, riconciliazione, controllo operativo e completamento dell'attività sono cinque fatti diversi.

Nella stessa cartella di progetto i file sono già visibili ai due agenti. Su computer o cloni diversi devono essere trasferiti codice e registro con commit/push/pull autorizzati dall'utente, oppure con una consegna verificata approvata. La CLI non li trasferisce e non apre la rete. `_notes` è normalmente ignorato da Git: una copia del Word o un clone del repository non comprendono automaticamente allegati privati, inventari e prove. Prima del lavoro dipendente il ricevente verifica versione, impronte, accessi e disponibilità dei riferimenti. Una fonte privata non consegnata rimane mancante, non viene sostituita da un riassunto inventato. La memoria di branch diverse si interpreta con la skill alberi-di-lavoro; non si fonde alla cieca per uniformare lo stato.

## Deposito di una consegna

Preparare un JSON con `titolo`, `sintesi`, `file` e `prossimi_passi`. `file` è una lista non vuota di percorsi relativi di file esistenti: codice, stato e indice delle prove pertinenti. La CLI ne calcola le impronte e registra commit e branch locali quando disponibili. Un lavoro non committato è riconoscibile tramite le impronte dei file, ma la consegna non ne pubblica il contenuto.

```json
{
  "titolo": "Componente pronto per il riesame",
  "sintesi": "Implementazione locale verificata; collaudo operativo ancora aperto.",
  "file": [".claude/memory/progress.md", "src/component.py"],
  "prossimi_passi": ["Leggere le prove indicate nel registro", "Concordare la prossima modifica"]
}
```

```powershell
python .claude/templates/tools/consegne-progetto.py deposita --file <json-preparato>
python .claude/templates/tools/consegne-progetto.py elenca
```

Il deposito restituisce identificativo, percorso e SHA-256 della consegna. L'elenco separa consegne pendenti, incarichi aperti, conflitti ed errori. Le differenze fra impronte dichiarate e file correnti sono visibili per le consegne ancora da riconciliare. Un file mutato o assente richiede riesame; non si rigenera la vecchia versione sopra il lavoro nuovo.

## Presa in carico e subentro

```powershell
python .claude/templates/tools/consegne-progetto.py prendi --attivita TASK-A --operatore collaboratore-a --percorsi src/component.py tests/test_component.py
python .claude/templates/tools/consegne-progetto.py subentra --id <id-incarico> --operatore collaboratore-b --nota .claude/memory/progress.md
python .claude/templates/tools/consegne-progetto.py rilascia --id <id-incarico> --operatore collaboratore-b --nota .claude/memory/progress.md
```

Gli operatori sono alias di ruolo, non nomi personali o account di accesso. Il registro è coordinamento, non autenticazione o controllo degli accessi al filesystem. Prima di subentrare si documenta nella nota l'accordo o l'autorizzazione, l'esame del lavoro lasciato e ciò che resta aperto. Il comando registra il passaggio; non può verificare da solo che la dichiarazione di autorizzazione sia vera. La sessione precedente spenta non rende libero un incarico. Il rilascio indica che i percorsi tornano disponibili, non che il requisito o il deploy siano completati: esiti e prove stanno nella nota.

Un percorso di directory riserva anche i discendenti; due incarichi sovrapposti sono rifiutati sullo stesso workspace. Le mutazioni usano un lock locale in `_notes/consegne-progetto.lock`. Se resta dopo un crash il programma si ferma: verificare i processi e le scritture prima di rimuovere soltanto quel lock, senza cancellare il registro. Non c'è scadenza automatica dell'incarico o del lock.

Fra cloni distinti il lock locale non è distribuito. Occorre condividere le prese in carico prima di modificare gli stessi percorsi; se due incarichi incompatibili vengono uniti, l'elenco li segnala e non sceglie chi ha ragione. I passaggi di subentro/rilascio sono collegati all'impronta dello stato precedente: due transizioni concorrenti rimangono un conflitto da risolvere, non vince l'orologio più recente. Nessuno strumento impedisce a una persona con accesso ai file di modificarli direttamente; la disciplina del repository e la revisione restano necessarie.

## Lettura e riconciliazione alla ripresa

`verifica-ripresa.py` segnala le consegne pendenti e gli incarichi aperti prima del lavoro dipendente, sia all'apertura ordinaria sia dopo clear/compattazione. Le istruzioni canoniche di Claude e Codex prescrivono la stessa lettura. L'avviso mostra al massimo venti riferimenti, poi rimanda all'elenco completo. Non esegue il testo ricevuto. Un registro corrotto, un helper mancante con consegne presenti o un conflitto non diventano un controllo verde; gli hook conservano l'avviso pur restituendo zero, come gli altri controlli di apertura.

Chi riceve legge consegna, codice e prove, riconcilia la memoria e registra soltanto dopo:

```powershell
python .claude/templates/tools/consegne-progetto.py riconcilia --id <id-consegna> --sha256 <impronta-letta> --nota .claude/memory/progress.md
```

Il comando richiede l'impronta esatta del contenuto e una nota esistente non vuota. Una consegna modificata torna pendente; la vecchia ricevuta non vale per il nuovo contenuto. La CLI può verificare riferimenti e impronte, non che una persona abbia davvero compreso le prove: nessun comando produce automaticamente un giudizio di efficacia o accettazione. `riconcilia` non esegue test, installazioni o comandi operativi e non chiude gli incarichi.

## Esiti e rimozione

CLI: zero se l'operazione richiesta riesce o l'elenco non ha consegne pendenti né errori; uno per consegne pendenti; due per errori o conflitti. Un elenco con incarichi aperti ma nessuna consegna pendente può uscire zero: gli incarichi sono mostrati separatamente e non attestano lavoro completato. La verifica di ripresa mantiene anche tutti gli esiti precedenti relativi a Git, memoria e template.

Solo Python standard; nessun servizio, installazione, token aggiuntivo di server MCP o canale esterno. Il wipe degli account non deve toccare la cartella di progetto. Per ritirare la capacità si rimuove l'aggancio di apertura e lo strumento tramite una modifica revisionata; si conserva il registro come storia del progetto e si riconciliano gli incarichi ancora aperti. La distribuzione ai progetti rimane il lotto ufficiale del template dopo commit/push manuali, con ricevuta dei conflitti; non si dichiara che tutti i progetti siano già aggiornati.

Le prove automatiche verificano due processi indipendenti, trasferimento del registro a un secondo percorso, persistenza senza posta di sessione, collisioni locali, trasferimenti di incarichi, ricevute invalidate e contenuti ostili trattati come dati. Non sostituiscono il riscontro di una collaborazione reale né l'approvazione degli hook nel client.


Il limite di 128 KiB riguarda ciascun record della consegna e non il documento di riconciliazione referenziato: anche un registro storico lungo può essere indicato come nota, purché esistente e non vuoto. La nota viene improntata, non copiata nel record.
