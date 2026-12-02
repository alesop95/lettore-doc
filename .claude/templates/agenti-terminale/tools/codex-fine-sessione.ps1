<#
.SYNOPSIS
  Wipe di fine sessione di Codex, agganciato all'hook SessionEnd dell'account: vale anche
  per le sessioni avviate senza il wrapper.

.DESCRIPTION
  Dal 2026-11-30, su richiesta del proprietario: il wipe di Codex deve essere identico a
  quello di Claude Code, che parte dall'hook SessionEnd di account a ogni chiusura. Fino a
  quel giorno lo faceva solo Avvia-Codex.ps1 dopo l'uscita, quindi una sessione lanciata con
  `codex` nudo lasciava tutto fino alla pulizia successiva.

  L'hook SessionEnd di Codex esiste (da codex-cli 0.155.1) ma scatta mentre la sessione e'
  ancora aperta, e `codex delete` su di essa fallisce: misurato il 2026-09-22 e scritto in
  Avvia-Codex.ps1. Per questo l'hook non pulisce da se'. Legge l'id della sessione
  dall'input, crea un processo indipendente con Win32_Process.Create, che non appartiene
  all'albero dell'hook e sopravvive alla sua chiusura, ed esce subito. Il processo
  indipendente attende che Codex rilasci il lock della sessione e lancia Pulisci-Codex.ps1
  sulla radice, che a quel punto trova la sessione chiusa e la toglie, con lo scratchpad.

  Se la sessione l'ha avviata il wrapper, che pulisce da se' all'uscita, la variabile
  AGENTI_PULIZIA_DAL_WRAPPER e' impostata e l'hook non fa niente: due pulizie concorrenti
  sullo stesso indice SQLite sono il modo di renderlo incoerente.

  Limite dichiarato: `codex exec` non fa scattare SessionEnd. Le sessioni non interattive
  restano fino alla chiusura successiva di una sessione interattiva o del wrapper, che le
  toglie perche' Pulisci-Codex.ps1 -Tutto toglie ogni sessione non viva.

.PARAMETER Radice
  La radice dell'account, cioe' CODEX_HOME. L'hook la passa in modo esplicito.

.PARAMETER Attendi
  Interno: il PID di Codex da attendere. Lo passa l'hook al processo indipendente.

.PARAMETER Pulizia
  Lo script di pulizia da lanciare. Per difetto Pulisci-Codex.ps1 accanto a questo file.
  Le prove passano uno script finto.

.PARAMETER PidCodex
  Solo per le prove: il PID da attendere invece di quello cercato fra gli antenati.

.PARAMETER Sessione
  Interno: l'id della sessione che sta chiudendo, dall'input dell'hook. Il processo
  indipendente attende che Codex rilasci thread-writer-locks\<id>.lock.

.NOTES
  Codex 0.172 riduce a 3 secondi il timeout di un hook SessionEnd. Il 2026-12-01 la prima
  versione impiegava 2,25 secondi soltanto per risalire l'albero dei processi con CIM, e con la
  creazione del processo indipendente superava il limite: Codex la uccideva prima che
  scrivesse una riga, e nessuna pulizia partiva. Da allora l'hook non cerca il processo di
  Codex: legge l'id della sessione dall'input e lascia al processo indipendente l'attesa sul
  lock della sessione, che e' lo stesso segnale con cui Pulisci-Codex.ps1 riconosce una
  sessione viva. La risalita resta come riserva per un input senza id.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)] [string]$Radice,
  [int]$Attendi = 0,
  [string]$Sessione = '',
  [string]$Pulizia,
  [int]$PidCodex = 0,
  [int]$AttesaMassimaOre = 24
)

$ErrorActionPreference = 'Continue'
if (-not $Pulizia) { $Pulizia = Join-Path $PSScriptRoot 'Pulisci-Codex.ps1' }
$registro = Join-Path $Radice 'hooks\codex-fine-sessione.log'

function Annota([string]$testo) {
  try {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $registro) | Out-Null
    Add-Content -LiteralPath $registro -Value ("{0}  {1}" -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'), $testo) -Encoding UTF8
  }
  catch { }
}

function Lock-Tenuto([string]$file) {
  # Come Get-ThreadVivi di Pulisci-Codex.ps1: aprire riesce comunque, e' il Lock() su un byte
  # a fallire quando un altro processo lo tiene. Un file assente non e' tenuto da nessuno.
  if (-not (Test-Path -LiteralPath $file)) { return $false }
  $fs = $null
  try {
    $fs = [IO.File]::Open($file, 'Open', 'ReadWrite', 'ReadWrite')
    try { $fs.Lock(0, 1); $fs.Unlock(0, 1); return $false } catch { return $true }
  }
  catch { return $true }
  finally { if ($fs) { $fs.Close() } }
}

# --- secondo tempo: il processo indipendente --------------------------------
if ($Attendi -gt 0 -or $Sessione) {
  $limite = (Get-Date).AddHours($AttesaMassimaOre)
  if ($Attendi -gt 0) {
    # Wait-Process accetta al massimo 32767 secondi: si attende a blocchi di un'ora.
    while ((Get-Process -Id $Attendi -ErrorAction SilentlyContinue) -and (Get-Date) -lt $limite) {
      try { Wait-Process -Id $Attendi -Timeout 3600 -ErrorAction SilentlyContinue } catch { Start-Sleep -Seconds 5 }
    }
    $vivo = [bool](Get-Process -Id $Attendi -ErrorAction SilentlyContinue)
    $chi = "Codex $Attendi"
  }
  else {
    # SessionEnd scatta prima che Codex rilasci il lock: qualche secondo di margine anche se
    # il lock risulta gia' libero, poi si attende che lo sia.
    $lock = Join-Path $Radice ("thread-writer-locks\{0}.lock" -f $Sessione)
    Start-Sleep -Seconds 3
    while ((Lock-Tenuto $lock) -and (Get-Date) -lt $limite) { Start-Sleep -Seconds 2 }
    $vivo = Lock-Tenuto $lock
    $chi = "la sessione $Sessione"
  }
  if ($vivo) { Annota "$chi ancora aperta dopo $AttesaMassimaOre ore: pulizia rinunciata"; exit 0 }
  $n = ([IO.Path]::GetFileName($Radice.TrimEnd('\', '/')) -replace '\D', '')
  Annota "$chi uscita: pulizia di $Radice"
  try {
    if ($n) { & $Pulizia -Account ([int]$n) -Tutto *>> $registro }
    else { & $Pulizia -Tutto *>> $registro }
    Annota "pulizia conclusa"
  }
  catch { Annota ("pulizia fallita: " + $_.Exception.Message) }
  exit 0
}

# --- primo tempo: l'hook -----------------------------------------------------
$ingresso = ''
try { $ingresso = [Console]::In.ReadToEnd() } catch { }
if ($env:AGENTI_PULIZIA_DAL_WRAPPER) { exit 0 }
$idSessione = ''
if ($ingresso -match '"session_id"\s*:\s*"([0-9A-Za-z-]{8,})"') { $idSessione = $Matches[1] }

function Trova-Codex {
  # Si risale l'albero dei processi fino al primo codex: l'hook e' figlio della shell che
  # Codex usa per i comandi, che e' figlia di Codex.
  $corrente = $PID
  for ($i = 0; $i -lt 12 -and $corrente; $i++) {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$corrente" -ErrorAction SilentlyContinue
    if (-not $p) { return 0 }
    if ($p.ProcessId -ne $PID -and $p.Name -like 'codex*.exe') { return [int]$p.ProcessId }
    $corrente = [int]$p.ParentProcessId
  }
  return 0
}

$base = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Radice "{1}" -Pulizia "{2}" -AttesaMassimaOre {3}' -f $PSCommandPath, $Radice, $Pulizia, $AttesaMassimaOre
if ($PidCodex -gt 0) { $riga = $base + " -Attendi $PidCodex"; $chi = "Codex $PidCodex" }
elseif ($idSessione) { $riga = $base + " -Sessione $idSessione"; $chi = "la sessione $idSessione" }
else {
  $bersaglio = Trova-Codex
  if (-not $bersaglio) { Annota 'input senza session_id e processo di Codex non trovato fra gli antenati: pulizia non programmata'; exit 0 }
  $riga = $base + " -Attendi $bersaglio"; $chi = "Codex $bersaglio"
}
# La riga si scrive prima di creare il processo: se Codex uccide l'hook allo scadere dei
# 3 secondi, il registro dice almeno fin dove era arrivato.
Annota "pulizia programmata dopo l'uscita di $chi"
try {
  $esito = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $riga }
  if ($esito.ReturnValue -ne 0) { Annota ("creazione del processo di pulizia fallita, esito {0}" -f $esito.ReturnValue) }
}
catch { Annota ("pulizia non programmata: " + $_.Exception.Message) }
exit 0
