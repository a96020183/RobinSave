param([switch]$Group, [switch]$Kiosk, [switch]$VoiceCheck, [switch]$Camera, [int]$CameraIndex = 0,
      [switch]$Chip, [switch]$Cpu, [switch]$Judge)
# -Group opens group-session mode (venue TV, room votes); -Kiosk opens it full-screen in Edge.
# -Judge opens the stage screen (?judge=1): one TV, the stick's state at the top right.
# -VoiceCheck opens the older-adult voice check and also loads Whisper-Small and Paraformer (if models/paraformer exists) for comparison.
# -Camera lets the station count raised vote cards with a webcam (opened only while counting).
# The UGen300: when a Python with HailoRT (hailo_platform) is found, the station starts as split C
#   (server.py --backend auto), with no environment variable to set: the host CPU hears and labels; the stick runs the
#   Taiwanese second ear's encoder, Dolphin-base, the person detector and the card detector; the CPU takes over while
#   the stick is out and gives the work back when it is plugged in again.
#   -Chip insists on split C (an error if no Python with HailoRT is found, or if a CPU model file is missing).
#   -Chip cannot be combined with -VoiceCheck: the voice check runs on the Stage I backend (cpu) and never uses the stick.
#   -Cpu never touches the stick: the product's CPU side alone (server.py --backend cpu-kit: Paraformer, then Dolphin-small;
#   Qwen). It uses the first of .venv, .venv-hailo and the Python on the PATH that has the CPU packages.
# If Windows refuses to run this file ("running scripts is disabled on this system"), start it like this:
#   powershell -ExecutionPolicy Bypass -File .\Start-Demo.ps1 -Judge
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
$model = Join-Path $projectRoot 'models\qwen\qwen2.5-1.5b-instruct-q4_k_m.gguf'
$whisperModel = Join-Path $projectRoot 'models\whisper-base\model.bin'
$smallModel = Join-Path $projectRoot 'models\whisper-small\model.bin'

function Find-HailoPython {
    # The first Python that can import HailoRT: the project's .venv-hailo, then the one on the PATH.
    $candidates = @((Join-Path $projectRoot '.venv-hailo\Scripts\python.exe'))
    $onPath = Get-Command python -ErrorAction SilentlyContinue
    if ($onPath) { $candidates += $onPath.Source }
    foreach ($py in $candidates) {
        if (-not (Test-Path -LiteralPath $py)) { continue }
        $p = Start-Process -FilePath $py -ArgumentList '-c', '"import hailo_platform"' -Wait -PassThru -WindowStyle Hidden
        if ($p.ExitCode -eq 0) { return $py }
    }
    return $null
}

function Find-AiPython {
    # The first Python that has the CPU packages (requirements-ai.txt, or requirements-hailo.txt which includes them):
    # .venv (the CPU-only environment), then .venv-hailo, then the one on the PATH.
    $candidates = @((Join-Path $projectRoot '.venv\Scripts\python.exe'), (Join-Path $projectRoot '.venv-hailo\Scripts\python.exe'))
    $onPath = Get-Command python -ErrorAction SilentlyContinue
    if ($onPath) { $candidates += $onPath.Source }
    foreach ($py in $candidates) {
        if (-not (Test-Path -LiteralPath $py)) { continue }
        $p = Start-Process -FilePath $py -ArgumentList '-c', '"import llama_cpp, faster_whisper"' -Wait -PassThru -WindowStyle Hidden
        if ($p.ExitCode -eq 0) { return $py }
    }
    return $null
}

try {
    $h = Invoke-RestMethod -Uri 'http://127.0.0.1:8873/api/health' -TimeoutSec 2
    Write-Host ('RobinSave is already running (' + $h.engine + '). Open http://127.0.0.1:8873')
    return
} catch { }
if ($Chip -and $Cpu) { throw 'Use -Chip or -Cpu, not both.' }
# -VoiceCheck skips the search for HailoRT below, so -Chip with it used to stop with "No Python with HailoRT found".
if ($Chip -and $VoiceCheck) {
    throw 'Use -Chip or -VoiceCheck, not both: the voice check runs on the CPU (server.py --backend cpu) and does not use the UGen300.'
}
$hailoPython = $null
if (-not $Cpu -and -not $VoiceCheck) { $hailoPython = Find-HailoPython }
if ($Chip -and -not $hailoPython) {
    throw 'No Python with HailoRT (hailo_platform) found: looked in .venv-hailo and on the PATH. See docs/SETUP_UGEN300_WINDOWS.md, or start without -Chip.'
}
# What every AI station opens from disk, split C included: the CPU side of split C is backends.cpu_kit, and its
# CpuBackend loads the Qwen GGUF and models\whisper-base before anything else (Paraformer and Dolphin are optional).
# The stick's own files (HEFs, packs) are not checked here: one that is missing leaves its job on the CPU, and
# /api/health says which.
$missing = @()
if (-not (Test-Path -LiteralPath $model)) { $missing += 'models\qwen' }
if (-not (Test-Path -LiteralPath $whisperModel)) { $missing += 'models\whisper-base' }
# The command that fetches them names the environment's own Python: a plain `python` may lack huggingface_hub.
$prepPython = $hailoPython
if (-not $prepPython) {
    foreach ($py in @('.venv\Scripts\python.exe', '.venv-hailo\Scripts\python.exe')) {
        if (Test-Path -LiteralPath (Join-Path $projectRoot $py)) { $prepPython = '.\' + $py; break }
    }
}
$prepHow = 'build the environment first (docs/SETUP_UGEN300_WINDOWS.md), then .\.venv\Scripts\python.exe tools\prepare_models.py'
if ($prepPython) { $prepHow = $prepPython + ' tools\prepare_models.py' }
$missingWhy = 'model files are missing (' + ($missing -join ', ') + '): ' + $prepHow
if ($hailoPython -and $missing.Count -gt 0) {
    if ($Chip) { throw ('Split C cannot start: ' + $missingWhy) }
    Write-Host ('HailoRT found, but ' + $missingWhy + '. Starting without the UGen300.')
    $hailoPython = $null
}
$url = 'http://127.0.0.1:8873/' + $(if ($VoiceCheck) { 'voice-check.html' } elseif ($Judge) { '?judge=1' } elseif ($Group) { '?group=1' } else { '' })
if ($Kiosk) {
    $wait = "for (`$i = 0; `$i -lt 180; `$i++) { try { Invoke-RestMethod http://127.0.0.1:8873/api/health -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 } }; " +
            "Start-Process msedge -ArgumentList '--kiosk','$url','--edge-kiosk-type=fullscreen','--no-first-run'"
    Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', $wait
} elseif ($VoiceCheck) {
    $wait = "for (`$i = 0; `$i -lt 60; `$i++) { try { Invoke-RestMethod http://127.0.0.1:8873/api/health -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 } }; Start-Process '$url'"
    Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', $wait
}
# The AI engine panel: ?hud=1 on a plain address, &hud=1 after ?group=1. The stage screen hides that panel (it shows
# the stick's state itself) and the voice check page has none, so those two get no hint.
$hudHint = ''
if (-not $Judge -and -not $VoiceCheck) {
    $hudHint = ' (add ' + $(if ($url.Contains('?')) { '&' } else { '?' }) + 'hud=1 to the address to show the AI engine panel)'
}
Write-Host ('Open ' + $url + $hudHint + '. Close this window to stop.')
if ($hailoPython) {
    # Split C, the measured station. server.py's defaults are the product: nothing else is set here.
    Write-Host 'UGen300 station (split C). Without the stick the CPU answers; the stick is used as soon as it is plugged in.'
    $serverArgs = @('server.py', '--backend', 'auto')
    if ($Camera) { $serverArgs += @('--camera', $CameraIndex) }
    & $hailoPython @serverArgs
    return
}
$aiPython = $null
if ($missing.Count -gt 0) {
    $why = $missingWhy
} else {
    $aiPython = Find-AiPython
    $why = 'no Python with the CPU packages (llama_cpp, faster_whisper) in .venv, .venv-hailo or on the PATH: see docs/SETUP_UGEN300_WINDOWS.md'
}
if ($aiPython) {
    # The voice check compares Whisper-Base with other ears, so it keeps the Stage I backend (cpu).
    # Everything else gets the product's CPU side (cpu-kit): Paraformer, then Dolphin-small; Qwen.
    $backend = $(if ($VoiceCheck) { 'cpu' } else { 'cpu-kit' })
    Write-Host ('CPU station (' + $backend + '), no UGen300: ' + $aiPython)
    $serverArgs = @('server.py', '--backend', $backend)
    if ($VoiceCheck -and (Test-Path -LiteralPath $smallModel)) { $serverArgs += '--compare-small' }
    if ($Camera) { $serverArgs += @('--camera', $CameraIndex) }
    & $aiPython @serverArgs
} else {
    Write-Host ('Starting the rules-mode station (full practice, no speech input), because ' + $why)
    # The rules-mode start below passes no --camera: say so, instead of dropping the switch without a word.
    if ($Camera) { Write-Host '-Camera is ignored in rules mode: no webcam card count in this run.' }
    # Rules mode needs no packages, only Python 3.9 or later: the project's .venv if there is one, else the py launcher,
    # else the python on the PATH.
    $venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) {
        & $venvPython server.py
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 server.py
    } else {
        python server.py
    }
}
