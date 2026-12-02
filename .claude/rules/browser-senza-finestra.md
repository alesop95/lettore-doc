# Browser senza finestra

> Regola nata dalla diagnosi del 2026-12-02: l'account Windows del proprietario si bloccava più volte al giorno, senza che nessuno digitasse una password.

Per stampare HTML in PDF, catturare schermate, rendere diagrammi o pilotare una pagina in automatico non si lancia il Chrome o l'Edge installato nel sistema (`chrome.exe`, `msedge.exe`), né direttamente né attraverso Puppeteer o Playwright con `channel` o `executablePath` che puntano a loro. A ogni avvio su un profilo nuovo, quei due browser provano un accesso a Windows con password vuota per sapere se l'utente ne ha una. Windows conta ogni prova come tentativo fallito, e la policy della macchina blocca l'account dopo sei tentativi in trenta minuti: sei PDF di fila bastano.

Si usa `chrome-headless-shell` di Playwright, che non fa quella prova. Su Windows sta in `%LOCALAPPDATA%\ms-playwright\chromium_headless_shell-<versione>\chrome-headless-shell-win64\chrome-headless-shell.exe`, si sceglie la versione più alta e, se manca, si installa con `npx playwright install chromium-headless-shell`. Accetta gli stessi parametri usati per la stampa, compresi `--print-to-pdf`, `--no-pdf-header-footer`, `--user-data-dir` e `--remote-debugging-port`. Vanno bene anche il Chromium di Playwright e `chromium.launch()` senza `channel`. Lo strumento di riferimento è `tools/render-diagrams.mjs`, che cerca prima `chrome-headless-shell`.

Uno strumento esistente che lancia il browser di sistema si corregge quando lo si tocca. Se `chrome-headless-shell` non è installabile, il ripiego sul browser di sistema si dichiara all'utente insieme al rischio di blocco, invece di prenderlo in silenzio.
