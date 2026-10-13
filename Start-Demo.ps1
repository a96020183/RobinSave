param([switch]$Group, [switch]$Kiosk, [switch]$VoiceCheck)
# -Group opens group-session mode (venue TV, room votes); -Kiosk opens it full-screen in Edge.
# -VoiceCheck opens the older-adult voice check and also loads Whisper-Small for comparison.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
$aiPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$model = Join-Path $projectRoot 'models\qwen\qwen2.5-1.5b-instruct-q4_k_m.gguf'
$whisperModel = Join-Path $projectRoot 'models\whisper-base\model.bin'
$smallModel = Join-Path $projectRoot 'models\whisper-small\model.bin'
try {
    $h = Invoke-RestMethod -Uri 'http://127.0.0.1:8873/api/health' -TimeoutSec 2
    Write-Host ('RobinSave is already running (' + $h.engine + '). Open http://127.0.0.1:8873')
    return
} catch { }
$url = 'http://127.0.0.1:8873/' + $(if ($VoiceCheck) { 'voice-check.html' } elseif ($Group) { '?group=1' } else { '' })
if ($Kiosk) {
    $wait = "for (`$i = 0; `$i -lt 180; `$i++) { try { Invoke-RestMethod http://127.0.0.1:8873/api/health -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 } }; " +
            "Start-Process msedge -ArgumentList '--kiosk','$url','--edge-kiosk-type=fullscreen','--no-first-run'"
    Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', $wait
} elseif ($VoiceCheck) {
    $wait = "for (`$i = 0; `$i -lt 60; `$i++) { try { Invoke-RestMethod http://127.0.0.1:8873/api/health -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 } }; Start-Process '$url'"
    Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', $wait
}
Write-Host ('Open ' + $url + ' (add ?hud=1 to show the AI engine panel). Close this window to stop.')
if ((Test-Path -LiteralPath $aiPython) -and (Test-Path -LiteralPath $model) -and (Test-Path -LiteralPath $whisperModel)) {
    $serverArgs = @('server.py', '--backend', 'cpu')
    if ($VoiceCheck -and (Test-Path -LiteralPath $smallModel)) { $serverArgs += '--compare-small' }
    & $aiPython @serverArgs
} else {
    Write-Host 'Local models not installed: starting the rules-mode station (full practice, no speech input).'
    python server.py
}
