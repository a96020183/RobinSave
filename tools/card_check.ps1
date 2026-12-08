# Real-hands card check: printed cards, real people, room light, the room camera on the UGen300 (split C, as shipped).
#   powershell -ExecutionPolicy Bypass -File tools\card_check.ps1 [-CameraIndex 0] [-CpuOnly]
# Opens the station; in the browser: footer button 'Facilitator' -> 'Camera accuracy check'. Raise cards, press 'Count cards',
# type the real counts, press 'Record'; after the last one press 'Save the check'. Numbers only: no frame is kept.
# Then: python tools/import_room_check.py  (writes evaluation/results/room_live.json) and push.
# Stop any overnight run first: nothing else may use the chip.
param([int]$CameraIndex = 0, [switch]$CpuOnly)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
git pull -q --ff-only
$env:ROBINSAVE_CHIP_PROCESS = $(if ($CpuOnly) { '0' } else { '1' })
$backend = $(if ($CpuOnly) { 'cpu' } else { 'auto' })
$wait = "for (`$i = 0; `$i -lt 180; `$i++) { try { Invoke-RestMethod http://127.0.0.1:8873/api/health -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 } }; Start-Process 'http://127.0.0.1:8873/?group=1&hud=1'"
Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', $wait
Write-Host 'Browser opens when the station is ready: Facilitator -> Camera accuracy check. Close this window to stop.'
python server.py --backend $backend --camera $CameraIndex
