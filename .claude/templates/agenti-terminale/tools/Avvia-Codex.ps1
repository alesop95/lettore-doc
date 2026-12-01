<#
.SYNOPSIS
  Avvia Codex CLI su una radice di account isolata, e ripulisce all'uscita.

.DESCRIPTION
  Codex tiene tutto il proprio stato persistente sotto la radice indicata da
  CODEX_HOME. Se quella variabile non e' impostata, ricade SILENZIOSAMENTE sulla
  radice di default del profilo utente: il comando riesce, stampa "Successfully
  logged in", e le credenziali finiscono nel posto sbagliato.

  Questo e' il motivo per cui il comando non va digitato a mano. E' successo
  davvero durante l'installazione del 2026-09-21: l'assegnamento della variabile
  con la sintassi di un'altra shell e' fallito, l'errore stampato sembrava una
  riga scollegata, e il login e' andato a buon fine sulla radice di default.

  Lo script imposta la radice, verifica che esista e sia configurata, esegue
  Codex, e al ritorno del processo invoca la pulizia se e' installata.

  NON e' un hook, e la ragione e' misurata, non di gusto. Codex un hook di fine
  sessione CE L'HA, da codex-cli 0.155.1: si chiama SessionEnd, si configura in
  <CODEX_HOME>\hooks.json, scatta davvero, e riceve gia' pronti session_id e
  cwd della sessione. Non basta lo stesso, per due limiti indipendenti e
  ciascuno sufficiente da solo.

  PRIMO. Non scatta su `codex exec`, quindi non copre NULLA del lavoro non
  interattivo. E' il caso del pacchetto lavoro-a-lotti, che invoca esattamente
  quel comando, ed e' anche il caso che produce piu' sessioni da rimuovere: una
  giornata a mano ne lascia tre o quattro, un corpus a lotti ne lascia decine.

  SECONDO. Non puo' rimuovere la sessione che si sta chiudendo. SessionEnd
  scatta "right before a session ends", cioe' quando la sessione e' ancora
  aperta e di proprieta' del processo che la sta chiudendo, e `codex delete` su
  di essa esce con codice 1 e "Error: failed to delete session".

  Verificato il 2026-09-22 nello stesso terminale: la sessione
  01a0c9c7-50ea-7530-84ea-754c1420aba2 non e' stata rimossa dall'hook e lo e'
  stata un secondo dopo dal blocco finally qui sotto. Stesso identificativo,
  stessa radice, stesso comando sotto. Cambia solo il momento.

  Ne segue la regola strutturale: la pulizia deve avvenire quando il processo e'
  GIA' USCITO, e nessun hook interno puo' trovarsi in quel momento. E' il
  motivo per cui questo wrapper esiste e non e' sostituibile.

.PARAMETER Account
  Numero della radice, che corrisponde a <PROFILO_UTENTE>\.codex-account<N>.

.PARAMETER Stato
  Sola lettura: non avvia Codex, stampa lo stato di login e la diagnosi.

.PARAMETER NoPulizia
  Salta la pulizia all'uscita. Da usare quando si vuole conservare la sessione
  per un resume.

.PARAMETER Resto
  Argomenti passati a Codex cosi' come sono.

.EXAMPLE
  .\scripts\Avvia-Codex.ps1 -Account 1
.EXAMPLE
  .\scripts\Avvia-Codex.ps1 -Account 1 -Stato
.EXAMPLE
  .\scripts\Avvia-Codex.ps1 -Account 2 -Resto 'login'

.NOTES
  Scheda di riferimento: docs\10_CODEX_CLI_E_WORKSPACE_OPENAI.md
  Sola lettura sul sistema tranne per cio' che scrive Codex stesso.
#>
# PositionalBinding=$false: ogni argomento non nominato va a Codex. Senza, in
# `codex-account2 resume <id>` la parola 'resume' si legava a -Posta e l'identificativo
# partiva da solo come prompt di una sessione nuova (misurato il 2026-11-24).
[CmdletBinding(PositionalBinding=$false)]
param(
  [Parameter(Mandatory = $true)]
  [ValidateRange(1, 99)]
  [int]$Account,

  [string]$Progetto,

  [switch]$Stato,

  [switch]$NoPulizia,

  [string]$Posta,
  [switch]$NoPosta,

  # Conserva le sessioni invece di azzerarle. Per default la pulizia e' TOTALE,
  # perche' una trascrizione che sopravvive nella radice dell'account e' memoria
  # fuori dal progetto: la memoria di un progetto vive dentro il progetto,
  # versionata. Vedi la sezione "Che cosa si preserva nel wipe" del README.
  [switch]$ConservaSessioni,

  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$Resto
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$radice = Join-Path $env:USERPROFILE ".codex-account$Account"

# --- Guardia 1: la radice esiste ed e' configurata -------------------------
# Senza questa, un numero di account sbagliato creerebbe una radice nuova e
# vuota, e Codex chiederebbe un login che nessuno si aspetta.
if (-not (Test-Path -LiteralPath $radice)) {
  Write-Host "La radice $radice non esiste." -ForegroundColor Red
  Write-Host "Creala e mettici il config.toml di riferimento (scheda 10, sez. 3.4), poi rilancia." -ForegroundColor Yellow
  exit 1
}
$configToml = Join-Path $radice 'config.toml'
if (-not (Test-Path -LiteralPath $configToml)) {
  Write-Host "La radice $radice esiste ma non ha config.toml." -ForegroundColor Red
  Write-Host "Senza di esso Codex gira con i default, non con il perimetro deciso. Vedi scheda 10, sez. 3.4." -ForegroundColor Yellow
  exit 1
}

# --- Guardia 2: codex e' raggiungibile -------------------------------------
$codex = Get-Command codex -ErrorAction SilentlyContinue
if (-not $codex) {
  Write-Host "codex non e' nel PATH. Installalo con: npm install -g @openai/codex" -ForegroundColor Red
  exit 1
}

$env:CODEX_HOME = $radice
Write-Host "CODEX_HOME = $radice" -ForegroundColor Cyan

# --- Modo di sola lettura ---------------------------------------------------
if ($Stato) {
  & codex login status
  & codex doctor --summary
  exit 0
}

# --- Guardia 3: la cartella di lavoro -------------------------------------
# Senza una cartella di lavoro esplicita Codex parte nella home dell'utente, e
# con sandbox_mode = "workspace-write" il perimetro scrivibile diventa l'INTERA
# home. E' molto piu' largo di quanto chiunque intenda, e non lo segnala nessuno.
# C'e' anche un secondo effetto, osservato il 2026-09-21: partendo dalla home,
# Codex scambia la radice di default `~\.codex` per una configurazione di
# progetto, perche' si trova dentro la cartella corrente.
$argomenti = @()
if ($Progetto) {
  if (-not (Test-Path -LiteralPath $Progetto)) {
    Write-Host "La cartella di progetto $Progetto non esiste." -ForegroundColor Red
    exit 1
  }
  $Progetto = (Resolve-Path -LiteralPath $Progetto).Path
  $argomenti += @('-C', $Progetto)
  Write-Host "Progetto    = $Progetto" -ForegroundColor Cyan
}
elseif (-not $Resto -or $Resto.Count -eq 0) {
  Write-Host '' -ForegroundColor Gray
  Write-Host 'ATTENZIONE: nessuna cartella di progetto indicata.' -ForegroundColor Yellow
  Write-Host 'La sessione partirebbe nella home dell''utente, e con sandbox workspace-write' -ForegroundColor Yellow
  Write-Host 'il perimetro scrivibile sarebbe l''intera home. Indica il progetto:' -ForegroundColor Yellow
  Write-Host ("  .\scripts\Avvia-Codex.ps1 -Account {0} -Progetto <percorso>" -f $Account) -ForegroundColor White
  exit 1
}

# Cassetta comune Claude/Codex: perimetro aggiuntivo stretto e visibile.
if ($Progetto -and -not $NoPosta) {
  . (Join-Path $PSScriptRoot 'Posta-Sessioni.ps1')
  $cassetta = Prepara-PostaSessioni 'codex' $Account $Progetto $Posta
  if ($cassetta) { $argomenti += @('--add-dir', $cassetta) }
}

# --- Riserva dei subagent ---------------------------------------------------
# Oltre la soglia scelta del limite del piano la sessione parte senza gli
# strumenti con cui Codex apre altri agenti, cosi' che il resto della finestra
# resti al lavoro in prima persona. E' l'equivalente, per wrapper, della riserva
# che in Claude Code attua la mod instradamento-modelli. La lettura e' quella
# registrata all'uscita dell'ultima sessione; qualunque errore lascia partire
# Codex com'e', perche' un wrapper che non parte e' peggio di una riserva mancata.
$riservaTool = Join-Path $PSScriptRoot 'riserva-agenti.py'
$python = Get-Command python -ErrorAction SilentlyContinue
if ($python -and (Test-Path -LiteralPath $riservaTool)) {
  try {
    $decisione = (& python $riservaTool decidi --radice $radice | Out-String) | ConvertFrom-Json
    if ($decisione.oltre) {
      if ($decisione.nega) {
        $argomenti += @($decisione.argomenti)
        Write-Host ("Riserva: subagent spenti per questa sessione, {0}." -f $decisione.motivo) -ForegroundColor Yellow
      }
      else {
        Write-Host ("Riserva (solo avviso): {0}." -f $decisione.motivo) -ForegroundColor Yellow
      }
    }
  }
  catch { }
}

# --- Segnale di avvio in corso ------------------------------------------------
# Lo si toglie solo nel finally qui sotto. Se la finestra viene uccisa, il finally non
# gira e il segnale resta con il processo morto: Pulisci-Codex.ps1 lo riconosce e copia in
# quarantena le sessioni scritte da quell'istante prima di eliminarle (L-018, 2026-11-24).
$avvioCodex = Get-Date
$segnale = Join-Path $radice ("avvii-in-corso\{0}.json" -f $PID)
try {
  $me = Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -ErrorAction Stop
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $segnale) | Out-Null
  $contenuto = '{{"pid":{0},"procStart":"{1}","avvio":"{2}"}}' -f $PID, $me.CreationDate.ToFileTimeUtc(), $avvioCodex.ToString('yyyy-MM-ddTHH:mm:ss', [Globalization.CultureInfo]::InvariantCulture)
  Set-Content -LiteralPath $segnale -Value $contenuto -Encoding ascii
}
catch { $segnale = $null }

# --- Esecuzione -------------------------------------------------------------
$codiceCodex = 0
# La pulizia la fa questo wrapper all'uscita: l'hook SessionEnd dell'account, che copre le sessioni
# avviate senza wrapper (codex-fine-sessione.ps1, dal 2026-11-30), la salta quando vede questa
# variabile. Vale anche con -NoPulizia, che e' la scelta di non pulire.
$env:AGENTI_PULIZIA_DAL_WRAPPER = '1'
try {
  $tutti = @($argomenti) + @($Resto | Where-Object { $_ })
  if ($tutti.Count -gt 0) {
    & codex @tutti
  }
  else {
    & codex
  }
  $codiceCodex = $LASTEXITCODE
}
finally {
  if ($segnale) { Remove-Item -LiteralPath $segnale -Force -ErrorAction SilentlyContinue }
  if (Get-Command Congeda-PostaSessioni -ErrorAction SilentlyContinue) { Congeda-PostaSessioni }
  Remove-Item Env:AGENTI_PULIZIA_DAL_WRAPPER -ErrorAction SilentlyContinue
  Remove-Item Env:PROJECT_AGENT_MAILBOX_ROOT,Env:PROJECT_AGENT_MAILBOX_ID,Env:PROJECT_AGENT_MAILBOX_TOOL,Env:PROJECT_TEMPLATE_ROOT -ErrorAction SilentlyContinue
  # Il finally copre anche Ctrl+C e un'uscita per errore, che sono i casi in cui
  # una pulizia messa in coda al blocco try non verrebbe mai eseguita.
  # La lettura dei limiti si registra prima della pulizia, che cancella le
  # sessioni da cui viene.
  if ($python -and (Test-Path -LiteralPath $riservaTool)) {
    try { & python $riservaTool registra --radice $radice | Out-Null } catch { }
  }
  if (-not $NoPulizia) {
    $pulizia = Join-Path $PSScriptRoot 'Pulisci-Codex.ps1'
    if (Test-Path -LiteralPath $pulizia) {
      Write-Host 'Pulizia degli store di sessione...' -ForegroundColor Cyan
      # Un codice di uscita diverso da zero non e' un'uscita ordinata: le sessioni scritte
      # da questo avvio vanno in quarantena prima di sparire. Copiarle in piu' non costa nulla.
      $extraPulizia = @{}
      if ($codiceCodex -ne 0) {
        $extraPulizia['CrashDa'] = $avvioCodex
        Write-Host ("Codex e' uscito con codice {0}: le sessioni di questo avvio vanno in quarantena." -f $codiceCodex) -ForegroundColor Yellow
      }
      if ($ConservaSessioni) { & $pulizia -Account $Account @extraPulizia }
      else { & $pulizia -Account $Account -Tutto @extraPulizia }
    }
    else {
      # Il percorso cercato va STAMPATO, non solo il fatto che manchi: la causa
      # osservata e' una finestra che aveva caricato il profilo prima che gli
      # script cambiassero posizione, e le sue funzioni puntavano alla vecchia.
      # Senza il percorso, il messaggio non distingue "file assente" da
      # "sto guardando nel posto sbagliato", che sono due diagnosi opposte.
      Write-Host ("Pulisci-Codex.ps1 non trovato in: {0}" -f $pulizia) -ForegroundColor DarkYellow
      Write-Host 'Nessuna pulizia eseguita. Se il percorso sopra non e'' quello atteso,' -ForegroundColor DarkYellow
      Write-Host 'questa finestra ha un profilo vecchio: esegui . $PROFILE oppure aprine una nuova.' -ForegroundColor DarkYellow
    }
  }
}
