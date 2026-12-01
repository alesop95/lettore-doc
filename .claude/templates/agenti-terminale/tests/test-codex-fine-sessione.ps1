# Prova del wipe di Codex agganciato all'hook SessionEnd, per una sessione avviata senza wrapper.
#
# Un processo qualunque fa da Codex: l'hook riceve il suo PID, programma la pulizia in un processo
# indipendente ed esce subito; la pulizia, uno script finto che lascia un segno, deve partire solo
# dopo che il finto Codex e' uscito, con la radice giusta e con -Tutto. Una seconda corsa con la
# variabile del wrapper impostata non deve programmare niente.
#   powershell -NoProfile -ExecutionPolicy Bypass -File test-codex-fine-sessione.ps1
$ErrorActionPreference = 'Stop'
$script:rossi = 0
function Caso([string]$nome, [bool]$ok) { if ($ok) { Write-Host "ok    $nome" } else { $script:rossi++; Write-Host "ROSSO $nome" } }

$hook = Join-Path $PSScriptRoot '..\tools\codex-fine-sessione.ps1'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('codex-fine-sessione-prova-' + [guid]::NewGuid().ToString('N'))
$radice = Join-Path $tmp '.codex-account7'
New-Item -ItemType Directory -Force -Path $radice | Out-Null
$segno = Join-Path $tmp 'segno.txt'
$finta = Join-Path $tmp 'Pulisci-Finto.ps1'
Set-Content -LiteralPath $finta -Encoding ASCII -Value @(
  'param([int[]]$Account, [switch]$Tutto)',
  ('Set-Content -LiteralPath "' + $segno + '" -Value ("account=" + ($Account -join ",") + " tutto=" + $Tutto)')
)

try {
  $finto = Start-Process powershell -ArgumentList '-NoProfile', '-Command', 'Start-Sleep -Seconds 60' -PassThru -WindowStyle Hidden
  Remove-Item Env:AGENTI_PULIZIA_DAL_WRAPPER -ErrorAction SilentlyContinue
  $inizio = Get-Date
  '{"hook_event_name":"SessionEnd","session_id":"x"}' | powershell -NoProfile -ExecutionPolicy Bypass -File $hook -Radice $radice -Pulizia $finta -PidCodex $finto.Id
  $durata = ((Get-Date) - $inizio).TotalSeconds
  Caso "l'hook esce subito, senza attendere Codex" ($durata -lt 20)
  Start-Sleep -Seconds 3
  Caso "finche' Codex e' vivo la pulizia non parte" (-not (Test-Path -LiteralPath $segno))
  Stop-Process -Id $finto.Id -Force
  $fine = (Get-Date).AddSeconds(30)
  while (-not (Test-Path -LiteralPath $segno) -and (Get-Date) -lt $fine) { Start-Sleep -Milliseconds 500 }
  Caso "uscito Codex, la pulizia parte da se'" (Test-Path -LiteralPath $segno)
  $testo = if (Test-Path -LiteralPath $segno) { Get-Content -LiteralPath $segno -Raw } else { '' }
  Caso "la pulizia riceve l'account della radice e -Tutto" ($testo -match 'account=7 tutto=True')
  Caso "il registro dell'hook dice che cosa ha fatto" ((Test-Path -LiteralPath (Join-Path $radice 'hooks\codex-fine-sessione.log')) -and ((Get-Content -LiteralPath (Join-Path $radice 'hooks\codex-fine-sessione.log') -Raw) -match 'programmata'))

  Remove-Item -LiteralPath $segno -Force -ErrorAction SilentlyContinue
  $finto2 = Start-Process powershell -ArgumentList '-NoProfile', '-Command', 'Start-Sleep -Seconds 60' -PassThru -WindowStyle Hidden
  $env:AGENTI_PULIZIA_DAL_WRAPPER = '1'
  '{}' | powershell -NoProfile -ExecutionPolicy Bypass -File $hook -Radice $radice -Pulizia $finta -PidCodex $finto2.Id
  Remove-Item Env:AGENTI_PULIZIA_DAL_WRAPPER -ErrorAction SilentlyContinue
  Stop-Process -Id $finto2.Id -Force
  Start-Sleep -Seconds 4
  Caso "con il wrapper l'hook non programma una seconda pulizia" (-not (Test-Path -LiteralPath $segno))
}
finally {
  if ($script:rossi) { Get-Content -LiteralPath (Join-Path $radice 'hooks\codex-fine-sessione.log') -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    registro: $_" } }
  Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ("codex-fine-sessione: {0}" -f $(if ($script:rossi) { "$script:rossi prove fallite" } else { 'tutte le prove verdi' }))
exit $(if ($script:rossi) { 1 } else { 0 })
