<#
.SYNOPSIS
  Installa o riallinea le radici multi-account di Claude Code, con il wipe di
  fine sessione. Gemello di Installa-Codex.ps1.

.DESCRIPTION
  I due agenti da terminale di questa macchina si installano in modo diverso per
  una ragione tecnica, e la differenza vale la pena conoscerla.

  Claude Code ha un hook SessionEnd: e' un comando registrato nel settings.json
  dell'account che punta a un file, quindi lo script di wipe DEVE esistere come
  copia dentro ogni radice. Codex non ha un hook di ciclo di vita, si avvia da
  un wrapper, e quindi non ha bisogno di copie: i suoi script restano nel
  repository. Da qui l'asimmetria, che senza questo script si traduceva in una
  installazione a mano, lunga e con un passaggio pericoloso.

  FONTE DI VERITA': le copie di riferimento restano nel TEMPLATE, non qui.
  Duplicarle in questo repository creerebbe la divergenza silenziosa che tutto
  il resto del progetto esiste per evitare. Lo script legge dal template e si
  ferma dichiarandolo se non lo trova.

  Cosa NON viene mai toccato: .credentials.json, mcp.json, le chiavi esistenti
  del settings.json diverse da `hooks.SessionEnd` e `autoMemoryEnabled`; in
  `permissions.allow` si aggiungono soltanto le due voci di pulisci-scratchpad.py.

.PARAMETER Account
  Numeri delle radici da installare. Default: 1, 2, 3.

.PARAMETER Template
  Radice del repository template che contiene templates\tools\.

.PARAMETER Prefissi
  Prefissi degli slug da PRESERVARE nel wipe, es. 'X--','Y--'. Se omesso, lo
  script li ricava da una installazione gia' presente su questa macchina; se non
  ne trova, si ferma e spiega come scoprirli. NON vanno indovinati: un insieme
  sbagliato non produce un errore, preserva l'insieme vuoto e cancella tutto.

.PARAMETER IncludiDefault
  Include anche la home di default %USERPROFILE%\.claude, che su questa macchina
  e' coperta dal wipe al pari delle altre.

.PARAMETER Verifica
  Sola lettura: non scrive nulla, stampa il quadro.

.PARAMETER Forza
  Riscrive gli hook gia' presenti dalla copia di riferimento del template.

.EXAMPLE
  .\scripts\Installa-Claude.ps1 -Verifica
.EXAMPLE
  .\scripts\Installa-Claude.ps1 -Prefissi 'X--','Y--'
.EXAMPLE
  .\scripts\Installa-Claude.ps1 -Forza -Template '<percorso-del-template>'

.NOTES
  Riferimento: docs\10_CODEX_CLI_E_WORKSPACE_OPENAI.md (simmetria fra i due
  agenti) e la sezione sull'auto-memory del PROJECT-SYSTEM del template.
#>
[CmdletBinding()]
param(
  [int[]]$Account = @(1, 2, 3),
  [string]$Template,
  [string[]]$Prefissi,

  # Dichiara che NESSUNA trascrizione va preservata. Serve perche' un insieme
  # vuoto e' ambiguo: puo' significare "non preservare niente" oppure "i prefissi
  # non sono stati determinati", e le due cose hanno esiti opposti. La guardia 2
  # rifiuta il secondo caso, e questo interruttore rende il primo una scelta
  # dichiarata invece che un silenzio. E' la scelta corretta per default: le
  # cartelle sotto 'projects' contengono verbali di conversazioni, non memoria di
  # progetto, che vive versionata dentro il progetto.
  [switch]$NienteDaPreservare,

  # Prefissi di PERCORSO per le voci 'projects' di .claude.json, che sono
  # IMPOSTAZIONI e non conversazioni. Se omesso si derivano dagli slug, come
  # prima. Va passato quando si usa -NienteDaPreservare e si vogliono comunque
  # conservare permessi e dialogo di fiducia dei propri progetti.
  [string[]]$PrefissiImpostazioni,

  [switch]$IncludiDefault,
  [switch]$Verifica,
  [switch]$Forza
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Scrivi($testo, $colore) { Write-Host $testo -ForegroundColor $colore }

Scrivi '' 'Gray'

# Il template si DERIVA dalla posizione di questo script, che vive in
# <template>/.claude/templates/agenti-terminale/tools/. Cablare un percorso
# assoluto renderebbe il pacchetto inservibile su un'altra macchina, cioe'
# esattamente cio' che un template non deve essere. Il parametro resta, per i
# casi in cui il template stia altrove.
if (-not $Template) {
  $Template = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..')).Path
}

Scrivi '=== Installa-Claude ===' 'Cyan'
if ($Verifica) { Scrivi 'Modo: SOLA LETTURA, nessuna modifica.' 'Yellow' }

# --- GUARDIA 1: il template esiste e contiene gli strumenti -----------------
$toolsTemplate = Join-Path $Template '.claude\templates\tools'
$srcWipe = Join-Path $toolsTemplate 'session-end-wipe.ps1'
$srcScrub = Join-Path $toolsTemplate 'scrub-claude-json.js'
$srcStato = Join-Path $toolsTemplate 'stato-magazzino.ps1'
$srcPerimetro = Join-Path $toolsTemplate 'wipe-temporanei-perimetro.ps1'
$srcRegolaArtefatti = Join-Path $Template '.claude\rules\artefatti-temporanei.md'
foreach ($f in @($srcWipe, $srcScrub, $srcStato, $srcPerimetro, $srcRegolaArtefatti)) {
  if (-not (Test-Path -LiteralPath $f)) {
    Scrivi "MANCA la copia di riferimento: $f" 'Red'
    Scrivi 'Le copie di riferimento vivono nel template, non in questo repository.' 'Yellow'
    Scrivi 'Clona il template, oppure indica il percorso giusto con -Template. Interrotto.' 'Red'
    exit 1
  }
}
Scrivi ("Template        {0}" -f $Template) 'Green'

# --- GUARDIA 2: i prefissi non si indovinano --------------------------------
# Se non sono stati passati, si leggono da una installazione gia' presente.
if ($NienteDaPreservare) {
  $Prefissi = @()
  Scrivi 'Prefissi        nessuno: NESSUNA trascrizione viene preservata (scelta dichiarata)' 'Green'
  if ($PrefissiImpostazioni -and $PrefissiImpostazioni.Count -gt 0) {
    Scrivi ("Impostazioni    {0}  (voci di .claude.json conservate per questi percorsi)" -f ($PrefissiImpostazioni -join ', ')) 'Green'
  }
  else {
    Scrivi 'Impostazioni    nessuna: anche permessi e dialogo di fiducia verranno rimossi' 'Yellow'
  }
}
elseif (-not $Prefissi -or $Prefissi.Count -eq 0) {
  foreach ($n in $Account) {
    $candidato = Join-Path $env:USERPROFILE ".claude-account$n\hooks\session-end-wipe.ps1"
    if (-not (Test-Path -LiteralPath $candidato)) { continue }
    $riga = Select-String -LiteralPath $candidato -Pattern '^\s*\$keepPrefixes\s*=\s*@\((.*?)\)' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $riga) { continue }
    $dentro = $riga.Matches[0].Groups[1].Value
    if ($dentro -match '<.*>') { continue }
    $trovati = @([regex]::Matches($dentro, "'([^']+)'") | ForEach-Object { $_.Groups[1].Value })
    if ($trovati.Count -gt 0) {
      $Prefissi = $trovati
      Scrivi ("Prefissi        {0}  (letti da .claude-account{1})" -f ($Prefissi -join ', '), $n) 'Green'
      break
    }
  }
}
else {
  Scrivi ("Prefissi        {0}  (passati a riga di comando)" -f ($Prefissi -join ', ')) 'Green'
}

# Dal 2026-11-30 l'installatore converge per contenuto, quindi riscrive il wipe anche quando la
# copia installata esiste. Senza una scelta passata a riga di comando, la scelta resta quella che
# l'installazione precedente aveva compilato: le righe di assegnamento si ereditano tali e quali,
# compresa la scelta di non preservare niente, che dai soli prefissi tra apici non si legge.
$sceltaEsplicita = $NienteDaPreservare -or ($Prefissi -and $Prefissi.Count -gt 0) -or ($PrefissiImpostazioni -and $PrefissiImpostazioni.Count -gt 0)
function Righe-Compilate([string]$installato) {
  $tenute = @{}
  if (-not (Test-Path -LiteralPath $installato)) { return $tenute }
  foreach ($riga in Get-Content -LiteralPath $installato) {
    $t = $riga.TrimStart()
    foreach ($chiave in '$keepPrefixes = ', '$keepPathPrefixes = ', '$allowEmptyKeep = ') {
      if ($t.StartsWith($chiave) -and $riga -notmatch '<KEEP_PREFIXES>|<KEEP_PATH_PREFIXES>' -and -not $tenute.ContainsKey($chiave)) { $tenute[$chiave] = $riga }
    }
  }
  return $tenute
}
$ereditabili = $false
if (-not $sceltaEsplicita -and (-not $Prefissi -or $Prefissi.Count -eq 0)) {
  $ereditabili = $true
  foreach ($n in $Account) {
    $c = Join-Path $env:USERPROFILE ".claude-account$n\hooks\session-end-wipe.ps1"
    if (-not (Righe-Compilate $c).ContainsKey('$keepPrefixes = ')) { $ereditabili = $false }
  }
  if ($ereditabili) { Scrivi 'Prefissi        ereditati dalle installazioni presenti, riga per riga' 'Green' }
}

if (-not $NienteDaPreservare -and -not $ereditabili -and (-not $Prefissi -or $Prefissi.Count -eq 0)) {
  Scrivi '' 'Gray'
  Scrivi 'PREFISSI NON DETERMINATI. Non li invento, e non devi indovinarli tu.' 'Red'
  Scrivi 'Sono specifici della macchina, uno per ogni radice su cui vivono i progetti.' 'Yellow'
  Scrivi 'Su Windows nascono dalla lettera del disco e hanno la forma X-- oppure Y--, con la lettera del disco.' 'Yellow'
  Scrivi 'Si scoprono elencando gli slug presenti in un magazzino gia popolato:' 'Yellow'
  Scrivi '  powershell -File <radice-account>\hooks\session-end-wipe.ps1 -List' 'White'
  Scrivi 'Poi rilancia passandoli con -Prefissi.' 'Yellow'
  exit 1
}

# --- radici da trattare -----------------------------------------------------
$radici = @()
foreach ($n in $Account) {
  $radici += [pscustomobject]@{ Nome = ".claude-account$n"; Percorso = (Join-Path $env:USERPROFILE ".claude-account$n") }
}
if ($IncludiDefault) {
  $radici += [pscustomobject]@{ Nome = '.claude (default)'; Percorso = (Join-Path $env:USERPROFILE '.claude') }
}

$node = Get-Command node -ErrorAction SilentlyContinue
$merge = Join-Path $PSScriptRoot 'merge-claude-settings.js'

$quadro = @()
foreach ($r in $radici) {
  $azioni = @()
  $hooksDir = Join-Path $r.Percorso 'hooks'
  $dstWipe = Join-Path $hooksDir 'session-end-wipe.ps1'
  $dstScrub = Join-Path $hooksDir 'scrub-claude-json.js'
  $dstStato = Join-Path $hooksDir 'stato-magazzino.ps1'
  $dstPostaHook = Join-Path $hooksDir 'posta-hook.py'
  $settings = Join-Path $r.Percorso 'settings.json'

  if (-not (Test-Path -LiteralPath $r.Percorso)) {
    if ($Verifica) { $azioni += 'radice da creare' }
    else { New-Item -ItemType Directory -Path $r.Percorso -Force | Out-Null; $azioni += 'radice creata' }
  }
  if (-not $Verifica -and -not (Test-Path -LiteralPath $hooksDir)) {
    New-Item -ItemType Directory -Path $hooksDir -Force | Out-Null
  }

  # --- lo script di wipe, con i segnaposto sostituiti -----------------------
  # Si compila sempre e si confronta con la copia installata: si riscrive se il contenuto
  # differisce, cioe' quando il template e' cambiato, non solo quando la copia manca.
  $eredita = if ($sceltaEsplicita) { @{} } else { Righe-Compilate $dstWipe }
  # Sostituzione RIGA PER RIGA, non con -replace su tutto il file.
  # Motivo, appurato sul campo: nella stringa di sostituzione di -replace i
  # caratteri `$` sono riferimenti a gruppi di cattura, non testo letterale.
  # Righe che contengono variabili PowerShell, come queste, escono mangiate
  # e il file installato risulta malformato senza che nulla lo segnali.
  $elenco = ($Prefissi | ForEach-Object { "'" + $_ + "'" }) -join ', '
  $righe = Get-Content -LiteralPath $srcWipe
  $nuove = New-Object System.Collections.Generic.List[string]
  foreach ($riga in $righe) {
    $t = $riga.TrimStart()
    if ($t.StartsWith('$base = ') -and $riga.Contains('<CLAUDE_CONFIG_DIR>')) {
      $nuove.Add('$base = ' + [char]39 + $r.Percorso + [char]39 + '   # <-- specifico di questo account')
    }
    elseif ($t.StartsWith('$keepPrefixes = ') -and $riga.Contains('<KEEP_PREFIXES>') -and $eredita.ContainsKey('$keepPrefixes = ')) {
      $nuove.Add($eredita['$keepPrefixes = '])
    }
    elseif ($t.StartsWith('$keepPathPrefixes = ') -and $riga.Contains('<KEEP_PATH_PREFIXES>') -and $eredita.ContainsKey('$keepPathPrefixes = ')) {
      $nuove.Add($eredita['$keepPathPrefixes = '])
    }
    elseif ($t.StartsWith('$allowEmptyKeep = ') -and $eredita.ContainsKey('$allowEmptyKeep = ')) {
      $nuove.Add($eredita['$allowEmptyKeep = '])
    }
    elseif ($t.StartsWith('$keepPrefixes = ') -and $riga.Contains('<KEEP_PREFIXES>')) {
      if ($NienteDaPreservare) {
        $nuove.Add('$keepPrefixes = @()       # nessuna trascrizione si preserva: la memoria di progetto vive nel progetto')
      }
      else {
        $nuove.Add('$keepPrefixes = @(' + $elenco + ')       # dischi con progetti di sviluppo su questa macchina')
      }
    }
    elseif ($t.StartsWith('$keepPathPrefixes = ') -and $riga.Contains('<KEEP_PATH_PREFIXES>')) {
      # Le voci 'projects' di .claude.json sono IMPOSTAZIONI, non conversazioni:
      # si governano a parte, altrimenti svuotare le trascrizioni farebbe
      # ricomparire il dialogo di fiducia a ogni progetto a ogni sessione.
      if ($PrefissiImpostazioni -and $PrefissiImpostazioni.Count -gt 0) {
        $elencoImp = ($PrefissiImpostazioni | ForEach-Object { [char]39 + $_ + [char]39 }) -join ', '
        $nuove.Add('$keepPathPrefixes = @(' + $elencoImp + ')   # permessi e fiducia conservati per questi percorsi')
      }
      elseif ($NienteDaPreservare) {
        $nuove.Add('$keepPathPrefixes = @()   # nulla conservato, nemmeno permessi e dialogo di fiducia')
      }
      else {
        $nuove.Add('$keepPathPrefixes = @($keepPrefixes | ForEach-Object { $_.Substring(0,1) + ' + [char]39 + ':' + [char]39 + ' })')
      }
    }
    elseif ($t.StartsWith('$allowEmptyKeep = ') -and $NienteDaPreservare) {
      # Il template ha gia' la deroga esplicita all'insieme vuoto: si usa quella
      # invece di introdurne una seconda. Copre entrambe le guardie, quella sul
      # segnaposto mai compilato e quella su "nessuno slug corrisponde".
      $nuove.Add('$allowEmptyKeep = $true   # scelta dichiarata: nessuna trascrizione si preserva')
    }
    else { $nuove.Add($riga) }
  }
  $presente = if (Test-Path -LiteralPath $dstWipe) { @(Get-Content -LiteralPath $dstWipe) -join "`n" } else { $null }
  if ($Forza -or $presente -ne ($nuove -join "`n")) {
    if ($Verifica) { $azioni += $(if ($presente) { 'wipe da riallineare' } else { 'wipe da installare' }) }
    else {
      Set-Content -LiteralPath $dstWipe -Value $nuove -Encoding UTF8
      $azioni += $(if ($presente) { 'wipe riallineato' } else { 'wipe installato' })
    }
  }

  # --- il companion, copiato tale e quale ----------------------------------
  function Diverso($src, $dst) { (-not (Test-Path -LiteralPath $dst)) -or ((Get-FileHash -LiteralPath $src).Hash -ne (Get-FileHash -LiteralPath $dst).Hash) }
  $serveScrub = (Diverso $srcScrub $dstScrub) -or $Forza
  if ($serveScrub) {
    if ($Verifica) { $azioni += 'companion da copiare' }
    else { Copy-Item -LiteralPath $srcScrub -Destination $dstScrub -Force; $azioni += 'companion copiato' }
  }

  $dstPerimetro = Join-Path $hooksDir 'wipe-temporanei-perimetro.ps1'
  if ((Diverso $srcPerimetro $dstPerimetro) -or $Forza) {
    if ($Verifica) { $azioni += 'guardia temporanei da copiare' }
    else { Copy-Item -LiteralPath $srcPerimetro -Destination $dstPerimetro -Force; $azioni += 'guardia temporanei copiata' }
  }

  $dstRegolaArtefatti = Join-Path $r.Percorso 'rules\artefatti-temporanei.md'
  $serveRegolaArtefatti = (-not (Test-Path -LiteralPath $dstRegolaArtefatti)) -or
    ((Get-FileHash -LiteralPath $srcRegolaArtefatti).Hash -ne (Get-FileHash -LiteralPath $dstRegolaArtefatti).Hash)
  if ($serveRegolaArtefatti) {
    if ($Verifica) { $azioni += 'regola artefatti da copiare' }
    else {
      New-Item -ItemType Directory -Path (Split-Path -Parent $dstRegolaArtefatti) -Force | Out-Null
      Copy-Item -LiteralPath $srcRegolaArtefatti -Destination $dstRegolaArtefatti -Force
      $azioni += 'regola artefatti copiata'
    }
  }

  # --- il resoconto dei residui, in sola lettura e senza configurazione -----
  # Lo legge il promemoria di chiusura dell'account e, nei progetti che non ne hanno una
  # copia in tools/, chiudi-sessione.ps1.
  $serveStato = (Diverso $srcStato $dstStato) -or $Forza
  if ($serveStato) {
    if ($Verifica) { $azioni += 'resoconto da copiare' }
    else { Copy-Item -LiteralPath $srcStato -Destination $dstStato -Force; $azioni += 'resoconto copiato' }
  }

  # --- iscrizione alla cassetta fra sessioni dagli hook di sessione ---------
  # Dal 2026-12-07: anche le sessioni aperte da VS Code si iscrivono, non solo quelle del
  # comando di avvio. posta-hook.py carica posta-sessioni.py dalla propria cartella.
  foreach ($coppia in @(@('posta-hook.py', $dstPostaHook), @('posta-sessioni.py', (Join-Path $hooksDir 'posta-sessioni.py')))) {
    $src = Join-Path $PSScriptRoot $coppia[0]
    if ((Diverso $src $coppia[1]) -or $Forza) {
      if ($Verifica) { $azioni += ($coppia[0] + ' da copiare') }
      else { Copy-Item -LiteralPath $src -Destination $coppia[1] -Force; $azioni += ($coppia[0] + ' copiato') }
    }
  }

  # --- GUARDIA 3: nessun segnaposto deve essere sopravvissuto ---------------
  # E' il modo in cui questa installazione sbaglia senza dare errore: uno
  # script con i segnaposto intatti si rifiuta di girare, ma uno con una
  # sostituzione parziale e' molto peggio.
  # Si guardano le sole righe di ASSEGNAMENTO, non i commenti: l'intestazione
  # del template cita i nomi dei segnaposto per spiegare quali sostituire, e
  # quelle citazioni restano li' legittimamente. Una guardia che contasse anche
  # quelle darebbe un allarme a ogni installazione riuscita, e un allarme che
  # suona sempre smette di essere letto.
  $residui = 0
  if ((-not $Verifica) -and (Test-Path -LiteralPath $dstWipe)) {
    $residui = @(Get-Content -LiteralPath $dstWipe | Where-Object {
        $t = $_.TrimStart()
        ($t.StartsWith('$base = ') -or $t.StartsWith('$keepPrefixes = ') -or $t.StartsWith('$keepPathPrefixes = ')) -and
        ($_ -match '<CLAUDE_CONFIG_DIR>|<KEEP_PREFIXES>|<KEEP_PATH_PREFIXES>')
      }).Count
    if ($residui -gt 0) {
      Scrivi ("  {0}: ANOMALIA, {1} segnaposto non sostituiti in session-end-wipe.ps1" -f $r.Nome, $residui) 'Red'
      Scrivi '  Il formato del template potrebbe essere cambiato. Verifica a mano prima di usarlo.' 'Red'
    }
  }

  # --- settings.json, fusione difensiva via Node ---------------------------
  # Si passa a Node il solo PERCORSO, e il comando lo compone lui. Motivo,
  # appurato sul campo: PowerShell 5.1 mangia le virgolette annidate quando passa
  # un argomento a un eseguibile nativo, e l'hook finiva registrato con il
  # percorso non quotato. Su un percorso con spazi non avrebbe funzionato, e il
  # difetto sarebbe emerso solo alla prima chiusura di sessione.
  $hookOk = $false
  if (Test-Path -LiteralPath $settings) {
    $hookOk = @(Select-String -LiteralPath $settings -Pattern 'SessionEnd' -ErrorAction SilentlyContinue).Count -gt 0
    # dal 2026-11-30 la fusione porta anche il permesso di pulire lo scratchpad: un account
    # con l'hook ma senza quel permesso si riallinea senza bisogno di -Forza
    $hookOk = $hookOk -and (@(Select-String -LiteralPath $settings -Pattern 'pulisci-scratchpad' -SimpleMatch -ErrorAction SilentlyContinue).Count -gt 0)
    $hookOk = $hookOk -and (@(Select-String -LiteralPath $settings -Pattern 'posta-hook.py' -SimpleMatch -ErrorAction SilentlyContinue).Count -gt 0)
  }
  # La fusione e' idempotente per contenuto (scrive solo se cambia qualcosa), quindi fuori dalla
  # sola lettura si lancia sempre: un comando del wipe cambiato si riallinea senza -Forza.
  if ((-not $hookOk) -or $Forza -or -not $Verifica) {
    if ($Verifica) { $azioni += 'settings.json da aggiornare' }
    elseif (-not $node) { Scrivi ("  {0}: node non disponibile, settings.json non aggiornato" -f $r.Nome) 'Yellow' }
    elseif (-not (Test-Path -LiteralPath $merge)) { Scrivi ("  {0}: manca merge-claude-settings.js" -f $r.Nome) 'Yellow' }
    else {
      $esitoMerge = @(& node $merge $settings $dstWipe $dstPostaHook)
      if ($LASTEXITCODE -eq 0) { if (-not ($esitoMerge -match '^invariato')) { $azioni += 'settings.json aggiornato' } }
      else { Scrivi ("  {0}: fusione di settings.json FALLITA, file lasciato intatto" -f $r.Nome) 'Red' }
    }
  }

  if ($azioni.Count -eq 0) { $azioni += 'gia a posto' }

  $quadro += [pscustomobject]@{
    Radice = $r.Nome
    Wipe   = (Test-Path -LiteralPath $dstWipe)
    Hook   = ((Test-Path -LiteralPath $settings) -and (@(Select-String -LiteralPath $settings -Pattern 'SessionEnd' -ErrorAction SilentlyContinue).Count -gt 0))
    Login  = $(if (Test-Path -LiteralPath (Join-Path $r.Percorso '.credentials.json')) { 'presente' } else { 'DA FARE' })
    Azione = ($azioni -join ' + ')
  }
}

Scrivi '' 'Gray'
$quadro | Format-Table -AutoSize

$daLoggare = @($quadro | Where-Object { $_.Login -eq 'DA FARE' })
if ($daLoggare.Count -gt 0) {
  Scrivi 'Login ancora da fare (uno alla volta, da una finestra browser pulita):' 'Yellow'
  foreach ($r in $daLoggare) {
    Scrivi ("  `$env:CLAUDE_CONFIG_DIR = '{0}\{1}'; claude" -f $env:USERPROFILE, $r.Radice) 'White'
  }
}
else { Scrivi 'Tutte le radici hanno credenziali.' 'Green' }

Scrivi '' 'Gray'
Scrivi 'Promemoria: mcp.json e .credentials.json non sono toccati da questo script.' 'DarkGray'
Scrivi 'I server MCP di account vanno ricreati a mano su una macchina nuova.' 'DarkGray'
Scrivi '' 'Gray'

# Progetti MCP autorizzati della macchina: registro privato, nessun token copiato.
& (Join-Path $PSScriptRoot 'Progetti-Agenti.ps1') -Agente claude -Account $Account -Verifica:$Verifica
