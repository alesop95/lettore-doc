# La chat non è memoria: i casi che hanno prodotto le prescrizioni

> Riferimento esteso della regola `.claude/rules/chat-non-e-memoria.md`, che resta la norma. Questo file non viene caricato all'avvio di una sessione: sta fuori da `.claude/rules/` di proposito, perché la prescrizione si paga in ogni sessione mentre il caso che la giustifica si legge soltanto quando la norma va estesa, discussa o rimessa in discussione. Chi applica la regola legge la regola; chi la cambia legge anche questo.


## Un rimando è a senso unico

Un registro di stato, cioè il documento che elenca che cosa è aperto, rimanda quasi sempre a un documento di dettaglio per il perché di ciascuna voce. Quel rimando funziona in una direzione sola: chi legge il registro raggiunge il dettaglio, ma chi scrive nel dettaglio non passa dal registro. Ne segue un difetto che si produce da sé, senza distrazione e senza fretta: una questione viene decisa e scritta nel documento che le compete, il registro non lo apprende, e continua a dichiararla aperta. La voce non è imprecisa, è falsa, e lo è con l'autorevolezza di un registro, cioè del documento che qualcuno consulta proprio per non dover verificare.

Il caso che ha insegnato la regola è istruttivo per la distanza in gioco più che per l'ampiezza del danno. La decisione era scritta da un mese, sotto un titolo che ne dichiarava la conferma, e il paragrafo di nota immediatamente sotto la voce del registro citava la seduta in cui era stata presa, usandola per chiudere una questione diversa. Non è bastato: la fonte non era lontana né dimenticata, era a un paragrafo di distanza, e il rimando ha continuato a puntare da una parte sola. Nel frattempo il registro elencava quella voce fra quelle che bloccavano altro lavoro.

Ne discendono due prescrizioni. La prima: quando si scrive una decisione, una misura o una chiusura dentro un documento di dettaglio, si aggiorna nello stesso giro l'indice che la elenca, perché quello è l'unico momento in cui si sa che l'indice esiste e che cosa diceva. La seconda, in forma più forte: un registro di stato non delega mai a un altro documento la domanda se una voce sia ancora aperta, delega il dettaglio del perché e tiene per sé lo stato. La distinzione è quella fra un indice e una copia di comodo, e conviene tenerla presente perché una copia che nessuno invalida è il difetto generale di cui questo è un caso particolare.

## Una decisione presa fuori dalla sessione non entra da sé

Il caso è del 2026-11-06 e viene da un progetto istanziato, che lo ha registrato come lezione L-016. Una discussione di squadra, tenuta in un canale fuori dal repository, aveva deciso l'impianto di una pipeline documentale: non forcare due generatori di sito, tenere il sito come ultimo strato e non come fondamenta, rimandare uno strumento di automazione del browser perché una costruzione in modalità rigorosa copriva già il caso. Il giorno dopo il primo strumento di quella pipeline era scritto e committato. Due giorni dopo, una ricerca su tutti i file tracciati per i termini tecnici di quella decisione dava zero riscontri, e il contenuto si è potuto ricostruire soltanto da una cattura di schermo del canale.

La misura che rende il caso istruttivo non è la perdita del perché, che è il danno atteso, ma ciò che ne è seguito. Nell'intervallo l'agente, che non poteva sapere del disegno perché il disegno non era in memoria, aveva prodotto un artefatto costruito nella direzione opposta a quella decisa, rifacendo a mano la cosa che il primo strumento esisteva per disfare. Un lavoro fatto senza il perché non si limita quindi a restare privo di motivazione: si orienta per conto proprio, e la probabilità che si orienti contro la decisione è la stessa che si orienti a favore.

Da qui la forma delle tre prescrizioni nella regola. Scrivere la decisione nel giro in cui arriva è la sola che risolve; le altre due esistono perché quel giro può essere già passato. Il sintomo ha una firma riconoscibile, cioè il commit che annuncia il primo pezzo di qualcosa che nessun documento definisce, e va cercata invece che attesa, perché nessun controllo automatico la segnala. E la regola di non proseguire a intuito è la contromisura minima: dichiarare che il disegno manca costa una domanda, ricostruirlo da sé costa il lavoro fatto nella direzione sbagliata più quello di disfarlo.

Sul contenuto da persistere vale un limite che nasce dalla natura del canale. Si riporta la sostanza tecnica della decisione, senza nomi di persona e senza estratti testuali della conversazione, perché il canale esterno contiene materiale che non appartiene al progetto e perché ciò che serve a chi riprende è la scelta con il suo motivo, non chi l'ha pronunciata.

## Un file dichiarato scritto che sul disco non era cambiato

Il caso è del 2026-10-05, in un progetto istanziato. Per tutta una giornata le voci nuove del registro delle pendenze sono state inserite con uno script che cercava un'ancora e vi accodava il testo; il file aveva fine riga CRLF, l'ancora cercata finiva con il solo LF, la sostituzione non trovava nulla e lo script terminava senza errore. Cinque giri di lavoro hanno dichiarato quel file fra quelli scritti, e i riepiloghi davano per registrate decisioni che sul disco non c'erano; il difetto è emerso soltanto cercando una di quelle voci per un'altra ragione. Da qui le due prescrizioni della regola: l'ancora si verifica una volta sola prima di scrivere e la scrittura fallisce se non c'è, e un file si dichiara scritto solo dopo averne riletto un frammento del contenuto nuovo.

La stessa famiglia di difetti colpisce il fine riga del file riscritto, ed è la lezione L-009 di un progetto istanziato, del 2026-10-21: `sed -i` di Git Bash e `Path.write_text` di Python lo convertono senza nessun errore, e un file creduto CRLF si converte avanti e indietro se lo si giudica a occhio. Prima di riscrivere un file da script si legge quindi il fine riga registrato con `git ls-files --eol`, colonna `i/`, lo script scrive con quello, e `git diff --stat` si confronta con le righe davvero cambiate, perché un diff che tocca tutto il file per tre righe è il segnale.

## Una verifica rimandata che vive in un file volatile

Durante un giro di verifica dal vivo le correzioni scritte restano nell'albero locale fino a una pubblicazione unica, e ciascuna va riguardata dopo. L'elenco di quelle verifiche cresce naturalmente nel file di ripresa, che però non è versionato, si riscrive a ogni giro e non è il documento che qualcuno apre il giorno della verifica: in un progetto istanziato quell'elenco è stato spostato per questa ragione, lezione L-035 del 2026-10-28. La prescrizione che ne deriva sta nella regola e vale anche quando tutto il resto è stato scritto correttamente, perché il difetto non è una dimenticanza ma la scelta del contenitore.

## Un percorso scritto da script che perde caratteri

Il caso è del 2026-11-09, in un progetto istanziato, ed è la lezione L-007 di quel progetto. Scrivendo un file attraverso uno script passato alla shell, un percorso Windows con le barre rovesciate può arrivare sul disco con le sequenze interpretate come escape: le barre doppie diventano singole prima che l'interprete legga la stringa, e poi la barra seguita da b, r, n o da cifre diventa un carattere di controllo o un byte di controllo C1. Nessuno strumento segnala niente e il diff mostra una riga cambiata come le altre, quindi l'errore resta finché qualcuno non legge quei byte. In una sola sessione è successo tre volte su tre file diversi, sempre nel percorso di una cartella di riserva.

La prescrizione nella regola è doppia perché il difetto ha due metà. La prima è di scrittura, e dice di usare le barre in avanti, che Windows accetta e che nessun interprete tratta come escape. La seconda è di verifica, e non si affida a chi scrive: `tools/check-eol.py`, che già percorre i file di testo per le fini riga, cerca anche i caratteri di controllo C0 diversi da tabulazione e interruzioni di riga, il DEL e i C1, e fa fallire la chiusura. La ricerca non passa da `splitlines()`, che spezza anche sulla tabulazione verticale, sull'avanzamento modulo e sui separatori Unicode, cioè proprio su alcuni dei caratteri da trovare, che sparirebbero dal conteggio diventando interruzioni di riga. Verificato su una coppia di file costruiti: quello con due caratteri di controllo li riporta entrambi con la riga e il codice e fa uscire il controllo con codice 1, quello con lo stesso percorso scritto con le barre in avanti passa.

## Testo spostato dalla regola il 2026-11-13

Il proprietario ha chiesto di ridurre i caratteri che ogni sessione carica all'avvio. Questi passaggi stavano nella regola sempre attiva e spiegano o esemplificano una prescrizione senza aggiungerne una: la regola ne conserva la prescrizione, e qui resta il testo com'era.

L'aggiornamento automatico della memoria. Una versione precedente di questa regola chiedeva all'agente di proporre il delta e di applicarlo solo su richiesta; la direttiva d'uso del 2026-09-24 l'ha superata, perché in pratica la richiesta non arrivava a ogni giro e la memoria restava indietro rispetto alla chat, cioè nello stato che questa regola esiste per impedire.

La misura presa da un percorso ignorato. Il 2026-10-28, in un progetto istanziato, un agente ha letto un archivio correttamente ignorato e ne ha scritto indirizzi di posta personali e il nome di una persona dentro il work-log versionato: il `.gitignore` ha funzionato ed è stato aggirato a mano, perché un confine di segretezza espresso sui percorsi non sopravvive alla sintesi.

Il recap a campi fissi. Il caso che l'ha fatta nascere è che quel recap esisteva già, ma solo come istruzione dentro il file di ripresa, che non è versionato: un allineamento o un progetto nuovo non lo avrebbero ereditato.

## Casi spostati dalla regola il 2026-12-16

La regola sempre attiva era arrivata a 174 caratteri dal tetto di 15.000 dopo la sezione sulle consegne indipendenti dalla sessione. Questi casi stavano in linea nella regola; la regola conserva la prescrizione e il rimando.

La decisione presa fuori dalla sessione (L-016). Il 2026-11-06, in un progetto istanziato, l'impianto di un lavoro era stato deciso in una riunione e mai scritto: il lavoro è proseguito a intuito nella direzione contraria a quella decisa. Le misure e l'esito sono nella sezione «Una decisione presa fuori dalla sessione non entra da sé» qui sopra.

L'orario stimato (L-015). In un progetto istanziato un agente che lavorava a lungo scriveva nei registri l'ora che stimava, e la stima sbagliava di decine di minuti senza che niente lo segnalasse: da qui il segnaposto che lo strumento sostituisce con l'orologio del sistema.

Il blocco generato riscritto alla cieca (L-010). In un progetto istanziato un controllo di allineamento che diceva soltanto «rigenerare» ha portato a riscrivere un blocco generato dentro un registro scritto a mano: 340 righe di testo autorato tolte senza errore.
