# Run 30 (12-08 night): Slide 4 again, three times. "Take the stick away" (cpu0) against the station as it ships
# (chip-tw), 10 minutes each, three rounds in alternating order (cpu0 first, then chip-tw first, then cpu0 first), so
# the notebook warming up does not favour one side. About 65 min. No questions asked.
#   powershell -ExecutionPolicy Bypass -File tools\run_speed_x3_1208.ps1        (-ArmMinutes 1 for a smoke run)
# Same tool and settings as the single run of 12-03 behind Slide 4 (tools/tw_second_ear_arms.py --cards v2, 8 held-out
# public photos, a reply every 20 s, a card count asked every 1.5 s, no elder audio). Dolphin is left to the station
# (on the chip when its pack is there, as on stage now; on 12-03 it was on the CPU).
# Keep the charger plugged in, as on 12-03. Stop the station first.
# -> evaluation/results/tw_second_ear_arms_cardv2_x3r<1..3>_<Tag>.json, one file a round, pushed as each arm ends
# -> evaluation/results/speed_x3_1208_<Tag>.json, the medians of the three runs (tools/summarize_speed_x3.py)
param([int]$ArmMinutes = 10, [int]$Scenes = 8, [string]$Tag = 'ux310uq')
$ErrorActionPreference = 'Continue'
Set-Location (Split-Path $PSScriptRoot -Parent)
$Res = 'evaluation/results'
$log = "$Res/speed_x3_1208_log_$Tag.txt"
$py = $(if (Test-Path '.venv-hailo\Scripts\python.exe') { (Resolve-Path '.venv-hailo\Scripts\python.exe').Path } else { (Get-Command python).Source })

function Write-Log($text) { "$(Get-Date -Format 'MM-dd HH:mm:ss') $text" | Out-File -Append -Encoding utf8 $log }
function Push-Result($paths, $msg) {
    $have = @($paths | Where-Object { Test-Path $_ })
    if ($have.Count -eq 0) { Write-Log "nothing to push yet: $msg"; return }
    git add -- $have 2>$null
    git commit -q -m $msg -- $have 2>$null
    for ($i = 0; $i -lt 12; $i++) {
        git pull -q --rebase --autostash 2>$null
        git push -q 2>$null
        if ($LASTEXITCODE -eq 0) { Write-Log "pushed: $msg"; return }
        Start-Sleep -Seconds 30
    }
    Write-Log "PUSH FAILED (kept for the next push): $msg"
}

Write-Log "start; commit $(git rev-parse --short HEAD); power: $((Get-CimInstance -Namespace root\wmi -ClassName BatteryStatus -ErrorAction SilentlyContinue | Select-Object -First 1).PowerOnline)"
Write-Log "hailortcli scan: $((hailortcli scan 2>&1 | Out-String).Trim())"
$busy = @(Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -match 'server(_launch)?\.py|hailo_|card_v2_bench|tw_ear' } | ForEach-Object { "$($_.ProcessId): $($_.CommandLine)" })
Write-Log "python processes that may hold the chip: $($busy.Count) $($busy -join ' | ')"

$env:ROBINSAVE_CARD_MODEL = 'v2'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'

$orders = @(@('cpu0', 'chip-tw'), @('chip-tw', 'cpu0'), @('cpu0', 'chip-tw'))
for ($r = 1; $r -le 3; $r++) {
    $file = "tw_second_ear_arms_cardv2_x3r${r}_$Tag.json"
    foreach ($arm in $orders[$r - 1]) {
        Write-Log "round $r, arm $arm ($ArmMinutes min, cards v2)"
        & $py tools/tw_second_ear_arms.py --arm $arm --minutes $ArmMinutes --cards v2 --scenes $Scenes --elders no-elder-audio --out $file 2>&1 |
            Select-String -NotMatch 'llama|warn' | Select-Object -Last 4 | ForEach-Object { Write-Log "  $_" }
        Push-Result @("$Res/$file", $log) "Run 30 ($Tag): Slide 4 three times, round $r, $arm"
    }
}
& $py tools/summarize_speed_x3.py --tag $Tag 2>&1 | ForEach-Object { Write-Log "summary: $_" }
Push-Result @("$Res/speed_x3_1208_$Tag.json", $log) "Run 30 ($Tag): Slide 4 three times, medians"
Write-Log "done"
