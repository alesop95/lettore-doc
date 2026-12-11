#!/usr/bin/env node
/*
 * merge-claude-settings.js — fonde l'hook SessionEnd, autoMemoryEnabled e il
 * permesso di pulire lo scratchpad dentro il settings.json di un account Claude
 * Code, PRESERVANDO tutto il resto.
 *
 * Il permesso (dal 2026-11-30) autorizza il solo strumento pulisci-scratchpad.py,
 * che controlla da se' di agire dentro una cartella scratchpad sotto
 * <temporanei>/claude/: la regola artefatti-temporanei.md chiede a ogni sessione
 * di togliere i propri temporanei, e senza permesso il classificatore della
 * modalita' auto rifiutava la cancellazione. Si aggiungono le voci mancanti a
 * permissions.allow, senza togliere ne' riordinare quelle presenti.
 *
 * Uso: node merge-claude-settings.js <percorso-settings.json> <percorso-script-wipe> [<percorso-posta-hook.py>]
 *
 * Con il terzo argomento (dal 2026-12-07) iscrive ogni sessione alla cassetta fra sessioni
 * all'apertura e la congeda alla chiusura, qualunque sia il modo in cui la sessione parte:
 * prima l'iscrizione la faceva solo il comando di avvio da terminale, e una sessione aperta
 * dall'estensione di VS Code restava fuori. L'hook di posta si riconosce dal nome del file e
 * si sostituisce, gli altri hook di apertura dell'utente restano.
 *
 * Si riceve il PERCORSO dello script, non il comando gia' composto: PowerShell
 * 5.1 mangia le virgolette annidate quando passa un argomento a un eseguibile
 * nativo, e l'hook finirebbe registrato con il percorso non quotato. Il comando
 * lo compone questo file, dove le virgolette sono al sicuro.
 *
 * Perche' Node e non PowerShell, come per scrub-claude-json.js del template:
 * ConvertFrom-Json di PowerShell 5.1 tratta le chiavi JSON come
 * case-insensitive e va in errore su file che contengano chiavi che
 * differiscono solo per maiuscole. JSON.parse ha la stessa semantica che
 * applica Claude Code al proprio file, quindi e' la scelta corretta.
 *
 * La scrittura e' difensiva: si valida il JSON prodotto, si scrive su un
 * temporaneo, lo si rilegge da disco, e solo allora si sostituisce l'originale.
 * Qualunque anomalia annulla tutto senza lasciare residui.
 *
 * Non tocca mai .credentials.json.
 */
'use strict';

const fs = require('fs');
const path = require('path');

function fallisci(messaggio) {
  console.error('ERRORE: ' + messaggio);
  process.exit(1);
}

const percorso = process.argv[2];
const percorsoWipe = process.argv[3];
const percorsoPosta = process.argv[4] || '';

if (!percorso || !percorsoWipe) {
  fallisci('uso: node merge-claude-settings.js <settings.json> <percorso-script-wipe>');
}

const comandoHook =
  'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + percorsoWipe + '"';

let impostazioni = {};
if (fs.existsSync(percorso)) {
  let grezzo;
  try {
    grezzo = fs.readFileSync(percorso, 'utf8');
  } catch (e) {
    fallisci('impossibile leggere ' + percorso + ': ' + e.message);
  }
  if (grezzo.trim() !== '') {
    try {
      impostazioni = JSON.parse(grezzo);
    } catch (e) {
      // Non si sovrascrive un file che non si e' riusciti a interpretare:
      // conterrebbe configurazione che andrebbe persa senza preavviso.
      fallisci(percorso + ' esiste ma non e\' JSON valido. Non lo sovrascrivo. ' + e.message);
    }
  }
}

if (impostazioni === null || typeof impostazioni !== 'object' || Array.isArray(impostazioni)) {
  fallisci(percorso + ' non contiene un oggetto JSON.');
}

const chiaviPrima = Object.keys(impostazioni).sort();

impostazioni.autoMemoryEnabled = false;

if (!impostazioni.hooks || typeof impostazioni.hooks !== 'object' || Array.isArray(impostazioni.hooks)) {
  impostazioni.hooks = {};
}
impostazioni.hooks.SessionEnd = [
  { hooks: [{ type: 'command', command: comandoHook }] }
];
if (percorsoPosta) {
  const posta = (azione) => 'python "' + percorsoPosta + '" ' + azione;
  const altri = (Array.isArray(impostazioni.hooks.SessionStart) ? impostazioni.hooks.SessionStart : [])
    .filter((g) => !JSON.stringify(g).includes('posta-hook.py'));
  impostazioni.hooks.SessionStart = altri.concat([
    { matcher: 'startup|resume', hooks: [{ type: 'command', command: posta('apertura') }] }
  ]);
  // Il congedo precede il wipe: il wipe legge la cassetta per sapere quali sessioni sono vive.
  impostazioni.hooks.SessionEnd = [
    { hooks: [{ type: 'command', command: posta('chiusura') }, { type: 'command', command: comandoHook }] }
  ];
}

const permessiScratchpad = [
  'Bash(python .claude/templates/tools/pulisci-scratchpad.py:*)',
  'Bash(python3 .claude/templates/tools/pulisci-scratchpad.py:*)'
];
if (!impostazioni.permissions || typeof impostazioni.permissions !== 'object' || Array.isArray(impostazioni.permissions)) {
  impostazioni.permissions = {};
}
if (!Array.isArray(impostazioni.permissions.allow)) {
  impostazioni.permissions.allow = [];
}
for (const regola of permessiScratchpad) {
  if (impostazioni.permissions.allow.indexOf(regola) === -1) {
    impostazioni.permissions.allow.push(regola);
  }
}

let prodotto;
try {
  prodotto = JSON.stringify(impostazioni, null, 2) + '\n';
  JSON.parse(prodotto);
} catch (e) {
  fallisci('il JSON prodotto non e\' valido, non scrivo nulla: ' + e.message);
}

// Idempotente per contenuto, dal 2026-11-30: se il file ha gia' esattamente cio' che si
// scriverebbe non si tocca, cosi' l'installatore puo' lanciare la fusione a ogni corsa invece
// di indovinare dalla presenza di una parola se serva.
let grezzoAttuale = null;
try { grezzoAttuale = fs.existsSync(percorso) ? fs.readFileSync(percorso, 'utf8') : null; } catch (e) { grezzoAttuale = null; }
if (grezzoAttuale !== null && grezzoAttuale.split(String.fromCharCode(13)).join('') === prodotto) {
  console.log('invariato: ' + percorso);
  process.exit(0);
}

const temporaneo = percorso + '.tmp-merge';
try {
  fs.mkdirSync(path.dirname(percorso), { recursive: true });
  fs.writeFileSync(temporaneo, prodotto, 'utf8');
  const riletto = JSON.parse(fs.readFileSync(temporaneo, 'utf8'));
  if (riletto.autoMemoryEnabled !== false) {
    throw new Error('autoMemoryEnabled non risulta false dopo la rilettura');
  }
  if (!riletto.hooks || !Array.isArray(riletto.hooks.SessionEnd)) {
    throw new Error('hook SessionEnd non risulta presente dopo la rilettura');
  }
  for (const regola of permessiScratchpad) {
    if (!riletto.permissions || !Array.isArray(riletto.permissions.allow) || riletto.permissions.allow.indexOf(regola) === -1) {
      throw new Error('il permesso ' + regola + ' non risulta presente dopo la rilettura');
    }
  }
  for (const k of chiaviPrima) {
    if (!(k in riletto)) {
      throw new Error('la chiave preesistente "' + k + '" e\' sparita');
    }
  }
  // Su Windows la sostituzione per rinomina fallisce con EPERM o EBUSY quando una sessione aperta
  // di quell'account tiene il file aperto senza consentirne la cancellazione (2026-12-07, account2
  // con sessioni che il proprietario non poteva chiudere). Si riprova qualche volta, poi si scrive
  // il contenuto gia' verificato sul file esistente, che quel tipo di apertura consente, e si rilegge.
  let sostituito = false;
  for (let tentativo = 0; tentativo < 5 && !sostituito; tentativo++) {
    try {
      fs.renameSync(temporaneo, percorso);
      sostituito = true;
    } catch (e) {
      if (e.code !== 'EPERM' && e.code !== 'EBUSY' && e.code !== 'EACCES') throw e;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 300);
    }
  }
  if (!sostituito) {
    fs.copyFileSync(temporaneo, percorso);
    fs.unlinkSync(temporaneo);
    if (fs.readFileSync(percorso, 'utf8') !== prodotto) {
      throw new Error('la scrittura sul posto non ha prodotto il contenuto atteso');
    }
    console.log('nota: file occupato da un altro processo, scritto sul posto invece che per sostituzione');
  }
} catch (e) {
  try { if (fs.existsSync(temporaneo)) fs.unlinkSync(temporaneo); } catch (e2) { /* ignorato */ }
  fallisci('scrittura annullata: ' + e.message);
}

const chiaviDopo = Object.keys(impostazioni).sort();
const aggiunte = chiaviDopo.filter(function (k) { return chiaviPrima.indexOf(k) === -1; });
console.log('ok: ' + percorso);
console.log('    chiavi preservate: ' + (chiaviPrima.length ? chiaviPrima.join(', ') : '(nessuna, file nuovo)'));
if (aggiunte.length) {
  console.log('    chiavi aggiunte:   ' + aggiunte.join(', '));
}
