---
paths:
  - ".claude/templates/**"
  - ".claude/skills/**"
  - ".claude/agents/**"
  - ".claude/settings*.json"
  - ".claude/rules/**"
  - "tools/**"
  - "AGENTS.md"
  - ".agents/**"
  - ".codex/**"
---

# Parità fra Claude Code e Codex, e idempotenza

> Regola condizionale: si carica quando l'agente tocca una funzionalità del sistema, cioè strumenti, skill, agenti, hook, regole o modelli. Il principio, con il controllo di parità del 2026-11-30 che lo ha prodotto, sta nella sezione 25 di `.claude/PROJECT-SYSTEM.md`; la matrice è `.claude/templates/parita-client.json`.

Claude Code e Codex si comportano in modo identico con il template, in ogni progetto e per ogni funzionalità, lezione, modifica, automazione e lettura di apertura. Codex non è una scelta del progetto: la passata porta in ogni progetto `AGENTS.md`, `.agents/skills`, `.codex/hooks.json` e `.codex/agents`, generati da `codex-parita.py` a partire da `.claude/`, che resta la sola fonte. I file generati non si modificano a mano: si modifica la fonte e si rigenera. <!-- ref-assente -->

Nessuna funzionalità entra nel template senza la versione per entrambi i client e una prova per ciascuno. Chi aggiunge uno strumento, un hook, una skill, un agente o un comportamento scrive nello stesso commit la riga della matrice con il meccanismo in Claude Code, quello in Codex e le due prove in `test-parita.py`. Dove Codex non ha un meccanismo equivalente si scrive un wrapper, si mette `wrapper` a `true` e se ne dichiara il limite nel campo `limite`, invece di lasciare la riga senza la parte di Codex. Nessuna lezione si recepisce senza `--parita`, che nomina la riga che la attua in entrambi i client oppure dice `nessuna: <motivo>` quando la lezione non tocca il comportamento di un client.

Ogni installatore e ogni passata sono idempotenti: rilanciati portano allo stato del template corrente, confrontando per contenuto e non per presenza, senza duplicare e senza lasciare copie vecchie. Un installatore o una passata nuovi arrivano con la prova di doppia esecuzione, in cui la seconda corsa non cambia nessun file e una copia resa vecchia si riallinea senza `-Forza`. Un file in cui il client tiene il proprio stato si scrive solo se manca, e l'eccezione si dichiara.

Il presidio è `verifica-parita.py --esegui`, che `chiudi` lancia a ogni commit del template e che si ferma su una riga incompleta, su una prova assente o rossa, su uno strumento non coperto e su una lezione senza parità; nei progetti `chiudi` lancia `codex-parita.py --check`. Le verifiche che richiedono il client acceso, come l'approvazione degli hook in Codex, stanno nel piano di test e non si dichiarano fatte finché non si sono viste.
