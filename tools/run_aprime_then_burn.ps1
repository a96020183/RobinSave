# Run 10.4 then 10.5 (12-01 night): the fair all-CPU arms A' on two physical cores (counting in its own process,
# or capped at 3 frames/s; each tuned first), then the overnight burn of split C through server.py.
# Logs in work\three_arms_<step>.log and work\overnight_c.log; work\aprime_burn_done.txt at the end.
param([string]$Until = '2026-12-01 10:30', [double]$Minutes = 20)
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PATH = "C:\Program Files\HailoRT\bin;$env:PATH"
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
Remove-Item Env:ROBINSAVE_CHIP_FAKE -ErrorAction SilentlyContinue
$py = Join-Path $root '.venv-hailo\Scripts\python.exe'
$steps = @(
  @{ name = 'tune_cores02_camproc'; args = @('tools\hailo_three_arms.py', '--tune', '--cores', '0,2', '--camera', 'process') },
  @{ name = 'A_cores02_tuned_camproc'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--cores', '0,2', '--tuned', '--camera', 'process') },
  @{ name = 'tune_cores02_cam3fps'; args = @('tools\hailo_three_arms.py', '--tune', '--cores', '0,2', '--camera', 'rate3') },
  @{ name = 'A_cores02_tuned_cam3fps'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--cores', '0,2', '--tuned', '--camera', 'rate3') },
  @{ name = 'overnight_c'; args = @('tools\hailo_overnight_c.py', '--until', $Until) }
)
Remove-Item (Join-Path $root 'work\aprime_burn_done.txt') -ErrorAction SilentlyContinue
foreach ($s in $steps) {
  $log = Join-Path $root "work\three_arms_$($s.name).log"
  "start $(Get-Date -Format s)" | Out-File $log -Encoding unicode
  & $py @($s.args) *>> $log
  "exit=$LASTEXITCODE end $(Get-Date -Format s)" | Out-File $log -Append -Encoding unicode
}
"done $(Get-Date -Format s)" | Out-File (Join-Path $root 'work\aprime_burn_done.txt') -Encoding utf8
