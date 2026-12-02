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
  # Codex 0.172 uccide un hook SessionEnd dopo 3 secondi: la soglia e' quella, non una di comodo.
  Caso ("l'hook esce entro i 3 secondi che Codex concede ({0:N1} s)" -f $durata) ($durata -lt 3)
  Start-Sleep -Seconds 3
  Caso "finche' Codex e' vivo la pulizia non parte" (-not (Test-Path -LiteralPath $segno))
  Stop-Process -Id $finto.Id -Force
  $fine = (Get-Date).AddSeconds(30)
  while (-not (Test-Path -LiteralPath $segno) -and (Get-Date) -lt $fine) { Start-Sleep -Milliseconds 500 }
  Caso "uscito Codex, la pulizia parte da se'" (Test-Path -LiteralPath $segno)
  $testo = if (Test-Path -LiteralPath $segno) { Get-Content -LiteralPath $segno -Raw } else { '' }
  Caso "la pulizia riceve l'account della radice e -Tutto" ($testo -match 'account=7 tutto=True')
  Caso "il registro dell'hook dice che cosa ha fatto" ((Test-Path -LiteralPath (Join-Path $radice 'hooks\codex-fine-sessione.log')) -and ((Get-Content -LiteralPath (Join-Path $radice 'hooks\codex-fine-sessione.log') -Raw) -match 'programmata'))

  # La via reale: nessun PID, l'id della sessione dall'input e il lock che Codex tiene finche'
  # la sessione e' aperta.
  Remove-Item -LiteralPath $segno -Force -ErrorAction SilentlyContinue
  $idProva = '01a23000-0000-7000-8000-000000000001'
  $lock = Join-Path $radice "thread-writer-locks\$idProva.lock"
  New-Item -ItemType Directory -Force -Path (Split-Path $lock) | Out-Null
  Set-Content -LiteralPath $lock -Value 'x' -Encoding ASCII
  $tiene = Start-Process powershell -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', ('$f=[IO.File]::Open(''{0}'',''Open'',''ReadWrite'',''ReadWrite''); $f.Lock(0,1); Start-Sleep -Seconds 60' -f $lock)
  Start-Sleep -Seconds 2
  $inizio = Get-Date
  ('{"hook_event_name":"SessionEnd","session_id":"' + $idProva + '"}') | powershell -NoProfile -ExecutionPolicy Bypass -File $hook -Radice $radice -Pulizia $finta
  $durata = ((Get-Date) - $inizio).TotalSeconds
  Caso ("con l'id della sessione l'hook esce entro 3 secondi ({0:N1} s)" -f $durata) ($durata -lt 3)
  Start-Sleep -Seconds 6
  Caso "finche' il lock della sessione e' tenuto la pulizia non parte" (-not (Test-Path -LiteralPath $segno))
  Stop-Process -Id $tiene.Id -Force
  $fine = (Get-Date).AddSeconds(30)
  while (-not (Test-Path -LiteralPath $segno) -and (Get-Date) -lt $fine) { Start-Sleep -Milliseconds 500 }
  Caso "rilasciato il lock, la pulizia parte da se'" (Test-Path -LiteralPath $segno)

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
