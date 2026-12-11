<#
.SYNOPSIS
  Azzera gli store di sessione di Codex CLI, preservando le credenziali.

.DESCRIPTION
  Codex non partiziona le sessioni per progetto: la cartella di lavoro sta
  DENTRO il file di rollout, non nel nome di una cartella. Una logica di
  preservazione basata sui nomi delle cartelle, presa da un altro agente, qui
  non corrisponderebbe a nulla, preserverebbe l'insieme vuoto e cancellerebbe
  tutto senza emettere errori. Per questo la selezione avviene leggendo la
  cartella di lavoro dentro ogni rollout, e per questo esistono le tre guardie.

  Gli store di questa macchina sono CINQUE, non tre, e i due che si dimenticano
  sono gli ultimi:
    1-3) le radici <PROFILO_UTENTE>\.codex-account<N>
      4) <PROFILO_UTENTE>\.codex, radice di default usata dall'app desktop
      5) <PROFILO_UTENTE>\Documents\Codex, dati delle attivita' fuori progetto,
         che sta FUORI da ogni CODEX_HOME e non e' isolato per account

  Le sessioni non si rimuovono cancellando file: sono indicizzate da
  thread_history_1.sqlite e state_5.sqlite, e togliere i file da sotto l'indice
  lo disallinea. Si usa il comando supportato `codex delete <uuid> --force`.

  Cosa NON viene mai toccato: auth.json, config.toml, skills\, plugins\.
  Il login sopravvive a ogni modo di esecuzione.

.PARAMETER Account
  Numeri delle radici da pulire. Default: 1, 2, 3.

.PARAMETER Lista
  SOLA LETTURA. Elenca le sessioni presenti con la loro cartella di lavoro,
  marcate KEEP o WIPE, e non rimuove nulla. Funziona anche a segnaposto non
  sostituito: e' il comando con cui si SCOPRE che cosa configurare.

.PARAMETER DryRun
  Stampa ogni rimozione che verrebbe fatta, senza farne nessuna.

.PARAMETER SoloTemporanei
  Pulisce immagini generate, visualizzazioni e file temporanei degli account.
  Conserva conversazioni, database e attivita' fuori progetto. Combinabile con -DryRun.

.PARAMETER Tutto
  Azzera anche i database di stato e sessions\, ignorando la preservazione,
  ma solo nelle radici dove nessun thread e' vivo e nessun demone app-server e' in
  esecuzione: un database SQLite cancellato sotto un processo che lo tiene aperto
  puo' restare incoerente. Dove non si puo', lo dice e salta.

  SESSIONI VIVE, dal 2026-10-09. Una sessione e' viva se il suo file in
  thread-writer-locks\<id>.lock e' bloccato da un processo: verificato su questa
  macchina, con un file bloccato per ogni sessione interattiva aperta e i file
  .coordination.lock liberi. Le sessioni vive non si toccano mai, con o senza
  -Tutto; tutte le altre si cancellano. E' la stessa regola del wipe di Claude
  Code, su direttiva del proprietario del 2026-10-08: in locale resta l'impianto,
  non le tracce delle sessioni.

.PARAMETER IncludiDefault
  Include anche <PROFILO_UTENTE>\.codex, la radice dell'app desktop. Esclusa per
  default perche' pulirla slogga dall'app e ne cancella lo stato; va fatto ad
  app chiusa.

.PARAMETER GiorniAttivita
  Giorni di dati da conservare in Documents\Codex. Default 0, cioe' tutto.

.PARAMETER Deroga
  Forza l'esecuzione quando la terza guardia rifiuta. Da usare solo se si vuole
  davvero un account in cui nulla e' preservato.

.EXAMPLE
  .\scripts\Pulisci-Codex.ps1 -Lista
.EXAMPLE
  .\scripts\Pulisci-Codex.ps1 -DryRun
.EXAMPLE
  .\scripts\Pulisci-Codex.ps1 -Account 1

.NOTES
  Scheda di riferimento: docs\10_CODEX_CLI_E_WORKSPACE_OPENAI.md, sezione 4.
  Invocato automaticamente da Avvia-Codex.ps1 all'uscita della sessione.
#>
[CmdletBinding()]
param(
  # Vuoto = scoperta automatica delle radici presenti. Un elenco fisso qui
  # significherebbe che una quarta radice creata domani resta fuori dalla
  # pulizia senza che nulla lo segnali.
  [int[]]$Account,
  [switch]$Lista,
  [switch]$DryRun,
  [switch]$Tutto,
  [switch]$SoloTemporanei,
  [switch]$IncludiDefault,
  [int]$GiorniAttivita = 0,
  [string[]]$Prefissi,
  [switch]$Deroga,
  # Interno, lo passa Avvia-Codex.ps1 quando Codex e' uscito con un codice diverso da
  # zero: le sessioni scritte da quell'istante in poi vanno in quarantena prima di sparire.
  [datetime]$CrashDa = [datetime]::MinValue,
  # Solo per le prove: una radice di quarantena finta.
  [string]$QuarantenaProva
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# =============================================================================
#  CONFIGURAZIONE SPECIFICA DELLA MACCHINA
#
#  Prefissi delle cartelle di lavoro da PRESERVARE. Una sessione la cui cartella
#  di lavoro comincia per uno di questi non viene rimossa.
#
#  Il segnaposto e' deliberatamente non funzionante. NON inventare questi valori:
#  si leggono, con `.\scripts\Pulisci-Codex.ps1 -Lista`, che funziona anche ora.
#  Sono specifici della macchina, uno per ogni radice su cui vivono i progetti.
#  Su Windows hanno la forma 'X:\' o 'Y:\'; su un'altra macchina sarebbero altri,
#  e un insieme sbagliato non produce un errore ma un magazzino vuoto.
# =============================================================================
#  Dal 2026-10-09 l'insieme e' VUOTO per scelta dichiarata, come nel wipe di
#  Claude Code: la memoria di un progetto vive nel progetto, e una sessione che
#  sopravvive nella radice e' memoria fuori dal progetto che nessuno rileggera'.
#  Fino ad allora conteneva le due radici di disco, compilate il 2026-09-21. Chi vuole
#  conservare qualcosa compila i prefissi e mette $nienteDaPreservare a $false.
$prefissiDaPreservare = @()
$nienteDaPreservare = $true

# Override a riga di comando, con -Prefissi. Serve per un uso occasionale su un
# insieme diverso, e soprattutto per poter COLLAUDARE la terza guardia: senza di
# esso l'unico modo di provarla sarebbe modificare il file, che e' il momento in
# cui una guardia smette di essere provata e diventa una dichiarazione.
if ($Prefissi -and $Prefissi.Count -gt 0) { $prefissiDaPreservare = $Prefissi }

$attivitaRoot = Join-Path $env:USERPROFILE 'Documents\Codex'
$logFile = Join-Path $env:USERPROFILE 'Documents\Codex\pulisci-codex.log'

# --- utilita' ---------------------------------------------------------------

function Scrivi($testo, $colore) {
  Write-Host $testo -ForegroundColor $colore
  if ($SoloTemporanei) { return }
  try { Add-Content -LiteralPath $logFile -Value ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $testo) -ErrorAction SilentlyContinue } catch { }
}

function Stop-Pulizia($motivo) {
  Scrivi "INTERROTTO: $motivo" 'Red'
  Scrivi 'Nessuna rimozione eseguita.' 'Red'
  exit 1
}

function Test-Configurato {
  if (-not $prefissiDaPreservare) { return $false }
  foreach ($p in $prefissiDaPreservare) {
    if ($p -and $p -notlike '*KEEP_PREFIXES*') { return $true }
  }
  return $false
}

function Test-Preservare($cartella) {
  if (-not $cartella) { return $true }   # ignoto = si preserva, mai si rimuove
  foreach ($p in $prefissiDaPreservare) {
    if ($p -and $p -notlike '*KEEP_PREFIXES*' -and $cartella.StartsWith($p, 'OrdinalIgnoreCase')) { return $true }
  }
  return $false
}

# Legge la cartella di lavoro dentro un rollout. Il campo `cwd` compare nei primi
# record di metadati; si leggono poche righe invece del file intero perche' un
# rollout lungo pesa e la risposta sta sempre in testa.
function Get-CartellaLavoro($file) {
  try {
    $righe = Get-Content -LiteralPath $file -TotalCount 40 -ErrorAction Stop
  }
  catch { return $null }
  foreach ($riga in $righe) {
    if ($riga -notmatch '"cwd"') { continue }
    try {
      $o = $riga | ConvertFrom-Json -ErrorAction Stop
    }
    catch { continue }
    $trovato = Find-Cwd $o
    if ($trovato) { return $trovato }
  }
  return $null
}

function Find-Cwd($nodo) {
  if ($null -eq $nodo) { return $null }
  if ($nodo -is [string]) { return $null }
  if ($nodo -is [System.Collections.IEnumerable]) {
    foreach ($v in $nodo) { $r = Find-Cwd $v; if ($r) { return $r } }
    return $null
  }
  if ($nodo.PSObject -and $nodo.PSObject.Properties) {
    foreach ($p in $nodo.PSObject.Properties) {
      if ($p.Name -eq 'cwd' -and $p.Value -is [string] -and $p.Value) { return $p.Value }
      if ($p.Value -and -not ($p.Value -is [string])) { $r = Find-Cwd $p.Value; if ($r) { return $r } }
    }
  }
  return $null
}

function Get-Sessioni($radice) {
  $dir = Join-Path $radice 'sessions'
  if (-not (Test-Path -LiteralPath $dir)) { return @() }
  $out = @()
  foreach ($f in (Get-ChildItem -LiteralPath $dir -Recurse -File -Filter 'rollout-*.jsonl' -ErrorAction SilentlyContinue)) {
    $id = $null
    if ($f.BaseName -match '([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})') { $id = $Matches[1] }
    $out += [pscustomobject]@{
      Id       = $id
      Cartella = (Get-CartellaLavoro $f.FullName)
      File     = $f.FullName
    }
  }
  return $out
}

# Le sessioni vive di una radice: i file thread-writer-locks\<id>.lock su cui un
# processo tiene un lock. Aprire il file riesce comunque; e' il Lock() su un byte a
# fallire quando un altro processo lo tiene.
function Get-ThreadVivi($radice) {
  $vivi = @{}
  $dir = Join-Path $radice 'thread-writer-locks'
  if (-not (Test-Path -LiteralPath $dir)) { return $vivi }
  foreach ($f in @(Get-ChildItem -LiteralPath $dir -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike '.*' })) {
    $fs = $null
    try {
      $fs = [IO.File]::Open($f.FullName, 'Open', 'ReadWrite', 'ReadWrite')
      try { $fs.Lock(0, 1); $fs.Unlock(0, 1) } catch { $vivi[$f.BaseName] = $true }
    }
    catch { $vivi[$f.BaseName] = $true }
    finally { if ($fs) { $fs.Close() } }
  }
  return $vivi
}

# Il demone app-server di una radice gira dall'eseguibile sotto <radice>\packages,
# quindi si riconosce dal percorso; tiene aperti i database di stato.
function Test-DemoneVivo($radice, [switch]$Stretto) {
  $pref = (Join-Path $radice 'packages') + '\'
  $erroreCim = if ($Stretto) { 'Stop' } else { 'SilentlyContinue' }
  return [bool](@(Get-CimInstance Win32_Process -ErrorAction $erroreCim | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.TrimStart('\', '?').StartsWith($pref, 'OrdinalIgnoreCase')
  }).Count)
}

# --- quarantena dopo un crash, dal 2026-11-24 ----------------------------------
# Il 2026-11-24 Windows Terminal ha chiuso insieme tutte le schede (L-018 di un progetto
# istanziato). Le sessioni Codex sono sopravvissute solo perche' nessuna pulizia e' partita
# dopo: la prima uscita ordinaria di un'altra sessione Codex dello stesso account le avrebbe
# cancellate con -Tutto, come residui di sessioni non vive. Da allora Avvia-Codex.ps1
# scrive <radice>\avvii-in-corso\<pid>.json all'avvio e lo toglie solo nel proprio
# finally: un segnale rimasto con il processo morto e' un avvio finito senza uscita
# ordinata, e le sessioni scritte da quel momento si copiano in quarantena prima che la
# pulizia le elimini. La quarantena e' la stessa del wipe di Claude Code,
# %USERPROFILE%\quarantena-sessioni\<data>\<ora>-codex-account<N>\, con il percorso relativo
# alla radice conservato; ogni chiusura canonica del wipe di Claude toglie le date scadute.
$quarRoot = if ($QuarantenaProva) { $QuarantenaProva.TrimEnd('\', '/') } else { Join-Path $env:USERPROFILE 'quarantena-sessioni' }
$adessoQ = Get-Date

# Gli avvii finiti senza uscita ordinata: { soglia = istante di avvio piu' vecchio, file = segnali }.
function Get-AvviiOrfani($radice) {
  $dir = Join-Path $radice 'avvii-in-corso'
  $esito = [pscustomobject]@{ Soglia = [datetime]::MaxValue; File = @() }
  if (-not (Test-Path -LiteralPath $dir)) { return $esito }
  foreach ($f in @(Get-ChildItem -LiteralPath $dir -Filter '*.json' -File -ErrorAction SilentlyContinue)) {
    $m = $null
    try { $m = (Get-Content -LiteralPath $f.FullName -Raw) | ConvertFrom-Json } catch { }
    # Con StrictMode una proprieta' assente e' un errore: si leggono per nome.
    $campo = { param($n) if ($m -and $m.PSObject.Properties[$n]) { [string]$m.PSObject.Properties[$n].Value } else { '' } }
    $vivo = $false
    $pidM = & $campo 'pid'
    if ($pidM -match '^\d+$') {
      $p = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f [int]$pidM) -ErrorAction SilentlyContinue
      if ($p -and [string]$p.CreationDate.ToFileTimeUtc() -eq (& $campo 'procStart')) { $vivo = $true }
    }
    if ($vivo) { continue }
    $avvio = $f.LastWriteTime
    $avvioM = & $campo 'avvio'
    if ($avvioM) { try { $avvio = [datetime]::Parse($avvioM, [Globalization.CultureInfo]::InvariantCulture) } catch { } }
    if ($avvio -lt $esito.Soglia) { $esito.Soglia = $avvio }
    $esito.File += $f.FullName
  }
  return $esito
}

function Copy-InQuarantena($radice, $nome, $file) {
  $rel = $file.Substring($radice.TrimEnd('\').Length).TrimStart('\')
  $dest = Join-Path $quarRoot ('{0}\{1}-{2}\{3}' -f $adessoQ.ToString('yyyy-MM-dd'), $adessoQ.ToString('HHmmss'), $nome.TrimStart('.'), $rel)
  if ($DryRun) { Scrivi "    [dry-run] in quarantena: $file" 'DarkGray'; return }
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
  Copy-Item -LiteralPath $file -Destination $dest -Force
  $leggimi = Join-Path $quarRoot 'LEGGIMI.txt'
  if (-not (Test-Path -LiteralPath $leggimi)) {
    Set-Content -LiteralPath $leggimi -Encoding utf8 -Value @(
      'Quarantena delle sessioni di Claude Code e di Codex, scritta da session-end-wipe.ps1 e da Pulisci-Codex.ps1.',
      'Qui finiscono le trascrizioni che il wipe avrebbe cancellato dopo una chiusura non canonica (crash del terminale, finestra chiusa).',
      'Ogni cartella <ora>-<account> riproduce la home dell''account: una sessione si riapre con Riapri-Sessione.ps1 del pacchetto agenti-terminale.',
      'Le cartelle di data piu'' vecchie di 14 giorni le toglie la prima chiusura canonica successiva.')
  }
  Scrivi "    in quarantena: $dest" 'Yellow'
}

function Remove-Percorso($percorso, $etichetta) {
  if (-not (Test-Path -LiteralPath $percorso)) { return }
  if ($DryRun) { Scrivi "    [dry-run] rimuoverei $etichetta : $percorso" 'DarkGray'; return }
  Remove-Item -LiteralPath $percorso -Recurse -Force -ErrorAction SilentlyContinue
  Scrivi "    rimosso $etichetta" 'DarkGray'
}

# La guardia sta accanto a questo script quando l'installatore lo copia in <CODEX_HOME>\hooks per
# l'hook SessionEnd; nel template sta in .claude\templates\tools. Si cerca prima accanto.
$guardiaPerimetro = Join-Path $PSScriptRoot 'wipe-temporanei-perimetro.ps1'
if (-not (Test-Path -LiteralPath $guardiaPerimetro)) { $guardiaPerimetro = Join-Path $PSScriptRoot '..\..\tools\wipe-temporanei-perimetro.ps1' }
. $guardiaPerimetro

function Remove-TemporaneoCodex($percorso, $radice) {
  if (-not (Test-Path -LiteralPath $percorso)) { return }
  try {
    if (-not (Test-TemporaneoLocale $percorso $radice)) {
      Scrivi "    saltato, percorso con collegamenti o fuori radice: $percorso" 'Yellow'
      return
    }
    if ($DryRun) { Scrivi "    [dry-run] rimuoverei temporaneo: $percorso" 'DarkGray'; return }
    Remove-Item -LiteralPath $percorso -Recurse -Force -ErrorAction Stop
    Scrivi "    rimosso temporaneo: $percorso" 'DarkGray'
  }
  catch {
    Scrivi "    temporaneo non rimosso: $percorso ($($_.Exception.Message))" 'Yellow'
    $script:temporaneiFalliti++
  }
}

function Clear-TemporaneiCodex($r) {
  $radice = $r.Percorso
  $vivi = Get-ThreadVivi $radice
  try { $demone = Test-DemoneVivo $radice -Stretto }
  catch {
    Scrivi "    temporanei rimandati: rilevamento processi non disponibile ($($_.Exception.Message))" 'Yellow'
    $script:temporaneiFalliti++
    return
  }
  # La radice desktop non ha necessariamente un demone in packages.
  $desktopAperto = $r.Nome -eq '.codex (app desktop)' -and (Get-Process -Name Codex -ErrorAction SilentlyContinue)
  if ($desktopAperto) { Scrivi '    temporanei desktop rimandati: Codex in esecuzione' 'Yellow'; return }
  $ferma = -not ($vivi.Count -or $demone)
  $immagini = Join-Path $radice 'generated_images'
  $store = Get-Item -LiteralPath $immagini -Force -ErrorAction SilentlyContinue
  $account = Get-Item -LiteralPath $radice -Force
  if ($store -and $store.PSIsContainer -and -not (($store.Attributes -bor $account.Attributes) -band [IO.FileAttributes]::ReparsePoint)) {
    foreach ($item in Get-ChildItem -LiteralPath $immagini -Force) {
      $id = [guid]::Empty
      $thread = $item.PSIsContainer -and [guid]::TryParseExact($item.Name, 'D', [ref]$id)
      if ($ferma -or ($thread -and -not $vivi.ContainsKey($item.Name))) {
        Remove-TemporaneoCodex $item.FullName $radice
      }
      else { Scrivi "    temporaneo in uso o con sessione incerta: $($item.FullName)" 'DarkGray' }
    }
    if (-not $DryRun -and -not (Get-ChildItem -LiteralPath $immagini -Force)) {
      try { [IO.Directory]::Delete($immagini, $false) }
      catch [IO.IOException] { Scrivi "    cartella immagini non svuotata: $immagini" 'Yellow' }
    }
  }
  elseif ($store) { Scrivi "    saltato store immagini non ordinario: $immagini" 'Yellow' }
  if ($ferma) {
    foreach ($nome in 'tmp', 'visualizations') { Remove-TemporaneoCodex (Join-Path $radice $nome) $radice }
  }
  else { Scrivi '    temporanei comuni rimandati: account in uso' 'DarkGray' }
}

$script:temporaneiFalliti = 0

# --- radici da trattare -----------------------------------------------------

# Scoperta automatica: si enumerano le radici realmente presenti nel profilo.
if (-not $Account -or $Account.Count -eq 0) {
  $Account = @(Get-ChildItem -LiteralPath $env:USERPROFILE -Directory -Filter '.codex-account*' -ErrorAction SilentlyContinue |
    ForEach-Object { if ($_.Name -match '(\d+)$') { [int]$Matches[1] } } | Sort-Object -Unique)
  if (-not $Account -or $Account.Count -eq 0) { $Account = @(1, 2, 3) }
}

$radici = @()
foreach ($n in $Account) {
  $radici += [pscustomobject]@{ Nome = ".codex-account$n"; Percorso = (Join-Path $env:USERPROFILE ".codex-account$n") }
}
if ($IncludiDefault) {
  $radici += [pscustomobject]@{ Nome = '.codex (app desktop)'; Percorso = (Join-Path $env:USERPROFILE '.codex') }
}

Scrivi '' 'Gray'
Scrivi '=== Pulisci-Codex ===' 'Cyan'
if ($Lista) { Scrivi 'Modo: SOLA LETTURA. Nessuna rimozione.' 'Yellow' }
elseif ($DryRun) { Scrivi 'Modo: A VUOTO. Nessuna rimozione.' 'Yellow' }

# --- raccolta e GUARDIE -----------------------------------------------------

$tutteLeSessioni = @()
$radiciValide = @()

foreach ($r in $radici) {
  # GUARDIA 1: la radice esiste e assomiglia a una radice di Codex.
  # Senza questa, un segnaposto non sostituito o un percorso sbagliato si
  # tradurrebbero in rimozioni altrove.
  if (-not (Test-Path -LiteralPath $r.Percorso)) {
    Scrivi ("  {0}: inesistente, saltata" -f $r.Nome) 'DarkGray'
    continue
  }
  $paiaRadice = (Test-Path -LiteralPath (Join-Path $r.Percorso 'config.toml')) -or (Test-Path -LiteralPath (Join-Path $r.Percorso 'sessions'))
  if (-not $paiaRadice) {
    Scrivi ("  {0}: non sembra una radice Codex (manca config.toml e sessions\), saltata" -f $r.Nome) 'Yellow'
    continue
  }
  $radiciValide += $r
  if ($SoloTemporanei) { continue }
  $vivi = Get-ThreadVivi $r.Percorso
  foreach ($s in (Get-Sessioni $r.Percorso)) {
    $tutteLeSessioni += [pscustomobject]@{
      Radice   = $r.Nome
      Percorso = $r.Percorso
      Id       = $s.Id
      Cartella = $s.Cartella
      File     = $s.File
      Viva     = [bool]($s.Id -and $vivi.ContainsKey($s.Id))
    }
  }
}

if ($radiciValide.Count -eq 0) { Stop-Pulizia 'nessuna radice Codex valida fra quelle indicate.' }

if ($SoloTemporanei) {
  if ($Lista) { $DryRun = $true }
  foreach ($r in $radiciValide) {
    Scrivi ("--- {0}" -f $r.Nome) 'Cyan'
    Clear-TemporaneiCodex $r
  }
  if ($script:temporaneiFalliti) { exit 1 }
  exit 0
}

$configurato = Test-Configurato

# --- modo SOLA LETTURA ------------------------------------------------------

if ($Lista) {
  Scrivi '' 'Gray'
  Scrivi ("Sessioni presenti: {0}" -f $tutteLeSessioni.Count) 'White'
  if ($tutteLeSessioni.Count -eq 0) {
    Scrivi '  (nessuna)' 'DarkGray'
  }
  else {
    foreach ($s in $tutteLeSessioni) {
      $tag = 'WIPE'
      if ($s.Viva) { $tag = 'VIVA' }
      elseif ((Get-AvviiOrfani $s.Percorso).Soglia -le (Get-Item -LiteralPath $s.File).LastWriteTime) { $tag = 'QUAR' }
      elseif (-not $nienteDaPreservare -and (Test-Preservare $s.Cartella)) { $tag = 'KEEP' }
      $c = $s.Cartella
      if (-not $c) { $c = '(cartella di lavoro non determinata -> preservata per prudenza)' }
      Scrivi ("  [{0}] {1}  {2}" -f $tag, $s.Radice, $c) 'White'
    }
  }
  Scrivi '' 'Gray'
  if ($nienteDaPreservare) {
    Scrivi 'nessun prefisso preservato, per scelta dichiarata: si conservano solo le sessioni VIVE.' 'White'
  }
  elseif ($configurato) {
    Scrivi ("prefissi attuali: {0}" -f ($prefissiDaPreservare -join '  ')) 'White'
  }
  else {
    Scrivi 'prefissiDaPreservare NON e'' ancora compilato: finche'' resta cosi'' lo script' 'Yellow'
    Scrivi 'rifiuta di rimuovere. Scegli i prefissi dalle cartelle di lavoro qui sopra,' 'Yellow'
    Scrivi 'uno per ogni radice di sviluppo da preservare, e sostituiscili nello script.' 'Yellow'
  }
  Scrivi '' 'Gray'
  Scrivi ("Dati attivita' fuori progetto: {0}" -f $attivitaRoot) 'White'
  if (Test-Path -LiteralPath $attivitaRoot) {
    $g = @(Get-ChildItem -LiteralPath $attivitaRoot -Directory -ErrorAction SilentlyContinue)
    Scrivi ("  {0} cartelle per data" -f $g.Count) 'DarkGray'
  }
  else { Scrivi '  (inesistente)' 'DarkGray' }
  exit 0
}

# GUARDIA 2: i prefissi non sono piu' il segnaposto.
# Un insieme vuoto significherebbe non preservare niente.
if (-not $configurato -and -not $Tutto -and -not $nienteDaPreservare) {
  Stop-Pulizia 'i prefissi da preservare sono ancora il segnaposto. Esegui con -Lista per scoprire quali impostare, oppure usa -Tutto se vuoi davvero non preservare nulla.'
}

# GUARDIA 3: se esistono sessioni e NESSUNA corrisponde ai prefissi, la
# configurazione appartiene a un'altra macchina. E' il caso che non somiglia a
# un errore: lo script farebbe esattamente cio' che gli e' stato chiesto,
# cancellando tutto, senza emettere alcun avviso.
if ($configurato -and -not $nienteDaPreservare -and -not $Tutto -and $tutteLeSessioni.Count -gt 0) {
  $corrispondenti = @($tutteLeSessioni | Where-Object { Test-Preservare $_.Cartella })
  if ($corrispondenti.Count -eq 0) {
    if (-not $Deroga) {
      Stop-Pulizia 'esistono sessioni ma nessuna corrisponde ai prefissi configurati: la configurazione sembra di un''altra macchina. Verifica con -Lista, oppure forza con -Deroga se vuoi davvero non preservare nulla.'
    }
    Scrivi 'ATTENZIONE: nessuna sessione corrisponde ai prefissi, si procede per -Deroga.' 'Yellow'
  }
}

# --- rimozione --------------------------------------------------------------

foreach ($r in $radiciValide) {
  Scrivi '' 'Gray'
  Scrivi ("--- {0}" -f $r.Nome) 'Cyan'

  $sessioniRadice = @($tutteLeSessioni | Where-Object { $_.Percorso -eq $r.Percorso })
  $vive = @($sessioniRadice | Where-Object { $_.Viva })
  $daRimuovere = @($sessioniRadice | Where-Object { -not $_.Viva -and ($Tutto -or $nienteDaPreservare -or -not (Test-Preservare $_.Cartella)) })
  Scrivi ("  sessioni: {0} totali, {1} vive conservate, {2} da rimuovere" -f $sessioniRadice.Count, $vive.Count, $daRimuovere.Count) 'White'
  foreach ($v in $vive) { Scrivi ("    viva, non si tocca: {0}  {1}" -f $v.Id, $v.Cartella) 'DarkGray' }

  # Prima di eliminare: le sessioni di un avvio finito male vanno in quarantena. Si copia
  # il rollout e non lo si sposta, perche' l'eliminazione resta a `codex delete`, che tiene
  # allineati gli indici; per riprenderla il file si rimette al suo posto (Riapri-Sessione.ps1).
  $orfani = Get-AvviiOrfani $r.Percorso
  $soglia = $orfani.Soglia
  if ($CrashDa -ne [datetime]::MinValue -and $CrashDa -lt $soglia) { $soglia = $CrashDa }
  if ($soglia -ne [datetime]::MaxValue) {
    $daSalvare = @($sessioniRadice | Where-Object { -not $_.Viva -and (Get-Item -LiteralPath $_.File).LastWriteTime -ge $soglia })
    Scrivi ("  uscita non ordinata dal {0}: {1} sessioni scritte da allora vanno in quarantena" -f $soglia.ToString('yyyy-MM-dd HH:mm'), $daSalvare.Count) 'Yellow'
    foreach ($s in $daSalvare) { Copy-InQuarantena $r.Percorso $r.Nome $s.File }
    if (-not $DryRun) { foreach ($f in $orfani.File) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue } }
  }

  # Le sessioni si rimuovono con il comando supportato, non cancellando file:
  # sono indicizzate da thread_history_1.sqlite e state_5.sqlite.
  $env:CODEX_HOME = $r.Percorso
  foreach ($s in $daRimuovere) {
    if (-not $s.Id) {
      Scrivi ("    saltata, identificativo non ricavabile: {0}" -f $s.File) 'Yellow'
      continue
    }
    if ($DryRun) { Scrivi ("    [dry-run] codex delete {0} --force" -f $s.Id) 'DarkGray'; continue }
    # Con ErrorActionPreference a Stop, in Windows PowerShell 5.1 una riga di stderr di un comando
    # nativo rediretta con 2>&1 diventa un errore che ferma lo script: il 2026-11-19 un solo
    # "failed to delete session" ha interrotto la pulizia di tutte le radici dopo la seconda
    # sessione. L'esito si legge dal codice di uscita, e un fallimento si dice e non ferma le altre.
    $precedente = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $uscita = (& codex delete $s.Id --force 2>&1 | Out-String).Trim()
    $codice = $LASTEXITCODE
    $ErrorActionPreference = $precedente
    if ($codice -ne 0) {
      # Il 2026-12-01 codex 0.172 ha risposto "failed to delete session" su sette sessioni il cui
      # rollout, misurato poco dopo, non c'era piu'. Il codice di uscita da solo non dice se la
      # sessione resta: lo dice il file, e solo se il file c'e' ancora l'errore e' vero.
      if (-not (Test-Path -LiteralPath $s.File)) {
        Scrivi ("    eliminata sessione {0} (codex delete ha risposto con un errore, ma il file non c'e' piu')" -f $s.Id) 'DarkGray'
        continue
      }
      $prima = ($uscita -split "`r?`n" | Where-Object { $_ -match '\S' } | Select-Object -First 1)
      Scrivi ("    non eliminata {0} (uscita {1}): {2}" -f $s.Id, $codice, $prima) 'Yellow'
      continue
    }
    Scrivi ("    eliminata sessione {0}" -f $s.Id) 'DarkGray'
  }

  Clear-TemporaneiCodex $r

  # Store effimeri, sempre.
  Remove-Percorso (Join-Path $r.Percorso 'history.jsonl') 'history.jsonl'
  Remove-Percorso (Join-Path $r.Percorso 'log') 'log\'

  # Database di stato: solo in modo totale, perche' rimuoverli disallineerebbe
  # l'indice delle sessioni che si e' scelto di preservare.
  $inUso = @()
  if ($vive.Count -gt 0) { $inUso += ('{0} sessioni vive' -f $vive.Count) }
  if ($Tutto -and (Test-DemoneVivo $r.Percorso)) { $inUso += 'il demone app-server e'' in esecuzione' }
  if ($Tutto -and $inUso) {
    Scrivi ("  database di stato e sessions\ non toccati: {0}. Si azzerano a radice ferma." -f ($inUso -join ', ')) 'Yellow'
  }
  elseif ($Tutto) {
    foreach ($db in @('state_5', 'logs_2', 'goals_1', 'memories_1', 'memories_v2_1', 'queue_1', 'thread_history_1')) {
      foreach ($est in @('.sqlite', '.sqlite-shm', '.sqlite-wal')) {
        Remove-Percorso (Join-Path $r.Percorso ($db + $est)) ($db + $est)
      }
    }
    Remove-Percorso (Join-Path $r.Percorso 'sessions') 'sessions\'
  }

  # Verifica che cio' che deve sopravvivere sia sopravvissuto. Un wipe che porta
  # via le credenziali e' indistinguibile da uno corretto finche' non si riapre
  # la sessione successiva.
  if (-not $DryRun) {
    foreach ($tenere in @('auth.json', 'config.toml')) {
      $p = Join-Path $r.Percorso $tenere
      if (-not (Test-Path -LiteralPath $p)) {
        if ($tenere -eq 'auth.json') { Scrivi ("    nota: {0} non presente (radice non autenticata)" -f $tenere) 'DarkGray' }
        else { Scrivi ("    ANOMALIA: {0} non c'e' piu'" -f $tenere) 'Red' }
      }
    }
  }
}
$env:CODEX_HOME = $null

# --- scratchpad delle sessioni Codex, dal 2026-11-30 ----------------------------
# Codex non assegna uno scratchpad: lo crea il ponte degli hook di progetto all'avvio, in
# <temporanei>\codex\<progetto>\<sessione>\scratchpad, come Claude Code fa in Temp\claude. Si
# toglie quello di ogni sessione che non e' viva in nessuna radice, comprese quelle non indicate
# con -Account: una sessione aperta su un altro account non si tocca.
$radiceScratch = Join-Path ([IO.Path]::GetTempPath()) 'codex'
# Solo sul profilo vero: le prove girano con un USERPROFILE finto e non devono toccare gli scratchpad
# delle sessioni vere, che starebbero sotto i temporanei veri e sembrerebbero tutte chiuse.
$profiloVero = [IO.Path]::GetFullPath($env:USERPROFILE).TrimEnd('\') -eq [IO.Path]::GetFullPath([Environment]::GetFolderPath('UserProfile')).TrimEnd('\')
if ($profiloVero -and -not $QuarantenaProva -and (Test-Path -LiteralPath $radiceScratch)) {
  Scrivi '' 'Gray'
  Scrivi ("--- scratchpad di Codex: {0}" -f $radiceScratch) 'Cyan'
  $viviOvunque = @{}
  $tutteLeRadici = @(Get-ChildItem -LiteralPath $env:USERPROFILE -Directory -Force -ErrorAction SilentlyContinue |
      Where-Object { $_.Name -like '.codex-account*' -or $_.Name -eq '.codex' })
  foreach ($rr in $tutteLeRadici) { foreach ($k in (Get-ThreadVivi $rr.FullName).Keys) { $viviOvunque[$k] = $true } }
  foreach ($prog in @(Get-ChildItem -LiteralPath $radiceScratch -Directory -Force -ErrorAction SilentlyContinue)) {
    foreach ($ses in @(Get-ChildItem -LiteralPath $prog.FullName -Directory -Force -ErrorAction SilentlyContinue)) {
      if ($viviOvunque.ContainsKey($ses.Name)) { Scrivi ("    viva, non si tocca: {0}" -f $ses.FullName) 'DarkGray'; continue }
      Remove-TemporaneoCodex $ses.FullName $radiceScratch
    }
    if (-not $DryRun -and -not (Get-ChildItem -LiteralPath $prog.FullName -Force -ErrorAction SilentlyContinue)) {
      Remove-Item -LiteralPath $prog.FullName -Force -ErrorAction SilentlyContinue
    }
  }
}

# --- quinto store: dati delle attivita' fuori progetto -----------------------
# Sta FUORI da ogni CODEX_HOME e non e' isolato per account: tutte le radici e
# l'app desktop vi scrivono nello stesso posto. Una pulizia limitata alle radici
# lo lascia intatto, ed e' il motivo per cui e' trattato qui esplicitamente.

Scrivi '' 'Gray'
Scrivi ("--- attivita' fuori progetto: {0}" -f $attivitaRoot) 'Cyan'
if (-not (Test-Path -LiteralPath $attivitaRoot)) {
  Scrivi '  (inesistente)' 'DarkGray'
}
else {
  $soglia = (Get-Date).Date.AddDays(-$GiorniAttivita)
  $cartelle = @(Get-ChildItem -LiteralPath $attivitaRoot -Directory -ErrorAction SilentlyContinue)
  $rimosse = 0
  foreach ($c in $cartelle) {
    # Due accorgimenti che PowerShell 5.1 pretende e che falliscono solo a tempo
    # di esecuzione, cioe' durante una pulizia vera: il provider dev'essere
    # InvariantCulture e non $null, e la variabile passata per riferimento
    # dev'essere gia' tipizzata [datetime], altrimenti l'overload non si risolve.
    [datetime]$data = [datetime]::MinValue
    if ([datetime]::TryParseExact($c.Name, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$data)) {
      if ($GiorniAttivita -gt 0 -and $data -ge $soglia) { continue }
    }
    Remove-Percorso $c.FullName ("attivita' " + $c.Name)
    $rimosse++
  }
  Scrivi ("  {0} cartelle per data, {1} trattate" -f $cartelle.Count, $rimosse) 'White'
}

Scrivi '' 'Gray'
Scrivi 'Fatto.' 'Green'
Scrivi '' 'Gray'
