# 12-01, after the overnight burn (waits for work\aprime_burn_done.txt):
#   run 11.2  the ears alone (Paraformer, Qwen3-ASR, Dolphin; 2 and 4 threads)
#   run 10.4  A' once more with the camera at the kiosk's own pace (one count every 1.5 s), tuned first, 2 cores
#   run 11.3  arm C with each CPU ear, 20 minutes each, all cores (ear 4 threads) and two physical cores (ear 2 threads)
# Logs in work\three_arms_<step>.log; work\after_burn_done.txt at the end.
param([double]$Minutes = 20)
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
while (-not (Test-Path (Join-Path $root 'work\aprime_burn_done.txt'))) { Start-Sleep -Seconds 30 }
Start-Sleep -Seconds 20
$env:PATH = "C:\Program Files\HailoRT\bin;$env:PATH"
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
Remove-Item Env:ROBINSAVE_CHIP_FAKE -ErrorAction SilentlyContinue
$py = Join-Path $root '.venv-hailo\Scripts\python.exe'
$steps = @(
  @{ name = 'ear_speed'; args = @('tools\hailo_ear_speed.py') },
  @{ name = 'tune_cores02_camkiosk'; args = @('tools\hailo_three_arms.py', '--tune', '--cores', '0,2', '--camera', 'kiosk') },
  @{ name = 'A_cores02_tuned_camkiosk'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--cores', '0,2', '--tuned', '--camera', 'kiosk') },
  @{ name = 'C_earparaformer'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--ear', 'paraformer') },
  @{ name = 'C_earqwen3'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--ear', 'qwen3') },
  @{ name = 'C_eardolphin'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--ear', 'dolphin') },
  @{ name = 'C_cores02_earparaformer'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--cores', '0,2', '--ear', 'paraformer') },
  @{ name = 'C_cores02_earqwen3'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--cores', '0,2', '--ear', 'qwen3') },
  @{ name = 'C_cores02_eardolphin'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--cores', '0,2', '--ear', 'dolphin') }
)
Remove-Item (Join-Path $root 'work\after_burn_done.txt') -ErrorAction SilentlyContinue
foreach ($s in $steps) {
  $log = Join-Path $root "work\three_arms_$($s.name).log"
  "start $(Get-Date -Format s)" | Out-File $log -Encoding unicode
  & $py @($s.args) *>> $log
  "exit=$LASTEXITCODE end $(Get-Date -Format s)" | Out-File $log -Append -Encoding unicode
}
"done $(Get-Date -Format s)" | Out-File (Join-Path $root 'work\after_burn_done.txt') -Encoding utf8
