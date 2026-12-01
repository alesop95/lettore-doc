# Prova di doppia esecuzione degli installatori di account, dal 2026-11-30.
#
# Ogni installatore del template deve essere idempotente: rilanciato porta allo stesso stato,
# quello del template corrente, senza duplicare e senza lasciare copie vecchie. La prova gira su
# un profilo finto in una cartella temporanea, in un processo figlio con USERPROFILE e
# LOCALAPPDATA spostati, quindi non tocca gli account veri. Per ciascun installatore:
#   1. prima corsa: installa;
#   2. seconda corsa, senza opzioni: nessun file cambia e la riga dell'account dice gia a posto;
#   3. una copia resa vecchia a mano si riallinea con una corsa senza -Forza.
#   powershell -NoProfile -ExecutionPolicy Bypass -File test-installatori-idempotenti.ps1 [-Solo Claude|Codex]
param([ValidateSet('', 'Claude', 'Codex')][string]$Solo = '')
$ErrorActionPreference = 'Stop'
$script:rossi = 0
function Caso([string]$nome, [bool]$ok, $dettaglio = '') { if ($ok) { Write-Host "ok    $nome" } else { $script:rossi++; Write-Host "ROSSO $nome  $dettaglio" } }

$tools = Join-Path $PSScriptRoot '..\tools'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('installatori-prova-' + [guid]::NewGuid().ToString('N'))
$profilo = Join-Path $tmp 'profilo'
$locale = Join-Path $tmp 'locale'
New-Item -ItemType Directory -Force -Path $profilo, $locale | Out-Null

function Lancia([string]$script, [string]$argomenti) {
  $riga = "`$env:USERPROFILE = '$profilo'; `$env:LOCALAPPDATA = '$locale'; & '$(Join-Path $tools $script)' $argomenti *>&1 | Out-String"
  return (& powershell -NoProfile -ExecutionPolicy Bypass -Command $riga | Out-String)
}

function Fotografia([string]$radice) {
  $f = @{}
  if (Test-Path -LiteralPath $radice) {
    foreach ($x in Get-ChildItem -LiteralPath $radice -Recurse -File -Force) {
      if ($x.Name -like '*.log') { continue }
      $f[$x.FullName.Substring($radice.Length)] = (Get-FileHash -LiteralPath $x.FullName).Hash
    }
  }
  return $f
}

function Uguali($a, $b) {
  if ($a.Count -ne $b.Count) { return $false }
  foreach ($k in $a.Keys) { if (-not $b.ContainsKey($k) -or $b[$k] -ne $a[$k]) { return $false } }
  return $true
}

try {
  # --- Claude Code ---------------------------------------------------------
  if ($Solo -ne 'Codex') {
  $claude = Join-Path $profilo '.claude-account7'
  $uno = Lancia 'Installa-Claude.ps1' '-Account 7 -NienteDaPreservare'
  $f1 = Fotografia $claude
  Caso 'Claude: la prima corsa installa wipe, resoconto e hook' ((Test-Path (Join-Path $claude 'hooks\session-end-wipe.ps1')) -and (Test-Path (Join-Path $claude 'hooks\stato-magazzino.ps1')) -and ((Get-Content (Join-Path $claude 'settings.json') -Raw) -match 'SessionEnd')) $uno
  $due = Lancia 'Installa-Claude.ps1' '-Account 7'
  $f2 = Fotografia $claude
  Caso 'Claude: la seconda corsa, senza opzioni, non cambia nessun file' (Uguali $f1 $f2) $due
  Caso 'Claude: la seconda corsa eredita la scelta di non preservare niente' ($due -match 'ereditati')
  Caso 'Claude: la seconda corsa dice gia a posto' ($due -match 'gia a posto')
  Add-Content -LiteralPath (Join-Path $claude 'hooks\stato-magazzino.ps1') -Value '# copia vecchia'
  $tre = Lancia 'Installa-Claude.ps1' '-Account 7'
  Caso 'Claude: una copia vecchia si riallinea senza -Forza' (Uguali $f1 (Fotografia $claude)) $tre

  }

  # --- Codex ---------------------------------------------------------------
  if ($Solo -ne 'Claude') {
  $codex = Join-Path $profilo '.codex-account7'
  $uno = Lancia 'Installa-Codex.ps1' '-Account 7'
  $f1 = Fotografia $codex
  $hooks = if (Test-Path (Join-Path $codex 'hooks.json')) { Get-Content (Join-Path $codex 'hooks.json') -Raw } else { '' }
  Caso 'Codex: la prima corsa installa config, AGENTS.md, wipe, hook SessionEnd e permesso' ((Test-Path (Join-Path $codex 'config.toml')) -and (Test-Path (Join-Path $codex 'hooks\codex-fine-sessione.ps1')) -and (Test-Path (Join-Path $codex 'hooks\Pulisci-Codex.ps1')) -and (Test-Path (Join-Path $codex 'hooks\wipe-temporanei-perimetro.ps1')) -and ($hooks -match 'SessionEnd') -and (Test-Path (Join-Path $codex 'rules\template.rules'))) $uno
  $due = Lancia 'Installa-Codex.ps1' '-Account 7'
  Caso 'Codex: la seconda corsa non cambia nessun file' (Uguali $f1 (Fotografia $codex)) $due
  Caso 'Codex: la seconda corsa dice gia a posto' ($due -match 'gia a posto') $due
  Add-Content -LiteralPath (Join-Path $codex 'hooks\Pulisci-Codex.ps1') -Value '# copia vecchia'
  Set-Content -LiteralPath (Join-Path $codex 'AGENTS.md') -Value 'puntatore vecchio'
  $tre = Lancia 'Installa-Codex.ps1' '-Account 7'
  Caso 'Codex: copie vecchie di wipe e AGENTS.md si riallineano senza -Forza' (Uguali $f1 (Fotografia $codex)) $tre
  Add-Content -LiteralPath (Join-Path $codex 'config.toml') -Value '[tui]'
  $quattro = Lancia 'Installa-Codex.ps1' '-Account 7'
  Caso 'Codex: config.toml, dove Codex tiene anche il proprio stato, non si riscrive senza -Forza' ((Get-Content (Join-Path $codex 'config.toml') -Raw) -match '\[tui\]') $quattro
  }
}
finally {
  Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ("installatori: {0}" -f $(if ($script:rossi) { "$script:rossi prove fallite" } else { 'tutte le prove verdi' }))
exit $(if ($script:rossi) { 1 } else { 0 })
