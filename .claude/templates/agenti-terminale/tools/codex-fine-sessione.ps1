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
  Avvia-Codex.ps1. Per questo l'hook non pulisce da se'. Trova il processo di Codex da cui
  discende, crea un processo indipendente con Win32_Process.Create, che non appartiene
  all'albero dell'hook e sopravvive alla sua chiusura, ed esce subito. Il processo
  indipendente attende che Codex sia uscito e lancia Pulisci-Codex.ps1 sulla radice, che a
  quel punto trova la sessione chiusa e la toglie, con lo scratchpad della sessione.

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
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)] [string]$Radice,
  [int]$Attendi = 0,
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

# --- secondo tempo: il processo indipendente --------------------------------
if ($Attendi -gt 0) {
  # Wait-Process accetta al massimo 32767 secondi: si attende a blocchi di un'ora.
  $limite = (Get-Date).AddHours($AttesaMassimaOre)
  while ((Get-Process -Id $Attendi -ErrorAction SilentlyContinue) -and (Get-Date) -lt $limite) {
    try { Wait-Process -Id $Attendi -Timeout 3600 -ErrorAction SilentlyContinue } catch { Start-Sleep -Seconds 5 }
  }
  if (Get-Process -Id $Attendi -ErrorAction SilentlyContinue) { Annota "Codex $Attendi ancora vivo dopo $AttesaMassimaOre ore: pulizia rinunciata"; exit 0 }
  $n = ([IO.Path]::GetFileName($Radice.TrimEnd('\', '/')) -replace '\D', '')
  Annota "Codex $Attendi uscito: pulizia di $Radice"
  try {
    if ($n) { & $Pulizia -Account ([int]$n) -Tutto *>> $registro }
    else { & $Pulizia -Tutto *>> $registro }
    Annota "pulizia conclusa"
  }
  catch { Annota ("pulizia fallita: " + $_.Exception.Message) }
  exit 0
}

# --- primo tempo: l'hook -----------------------------------------------------
try { $null = [Console]::In.ReadToEnd() } catch { }
if ($env:AGENTI_PULIZIA_DAL_WRAPPER) { exit 0 }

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

$bersaglio = if ($PidCodex -gt 0) { $PidCodex } else { Trova-Codex }
if (-not $bersaglio) { Annota 'processo di Codex non trovato fra gli antenati: pulizia non programmata'; exit 0 }
$riga = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Radice "{1}" -Attendi {2} -Pulizia "{3}" -AttesaMassimaOre {4}' -f $PSCommandPath, $Radice, $bersaglio, $Pulizia, $AttesaMassimaOre
try {
  $esito = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $riga }
  Annota ("pulizia programmata dopo l'uscita di Codex {0} (processo {1}, esito {2})" -f $bersaglio, $esito.ProcessId, $esito.ReturnValue)
}
catch { Annota ("pulizia non programmata: " + $_.Exception.Message) }
exit 0
