# Run 9.2, the runs the 11/30 afternoon lost (the notebook slept at 14:07, then rebooted at 19:54):
#   C on one physical core -> A on two physical cores -> C on two physical cores -> S (B as shipped).
# Each arm keeps Windows awake itself now. Logs in work\three_arms_<step>.log; work\three_arms_rest_done.txt at the end.
param([double]$Minutes = 20)
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PATH = "C:\Program Files\HailoRT\bin;$env:PATH"
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
Remove-Item Env:ROBINSAVE_CHIP_FAKE -ErrorAction SilentlyContinue
$py = Join-Path $root '.venv-hailo\Scripts\python.exe'
$steps = @(
  @{ name = 'C_limited'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--limited') },
  @{ name = 'A_cores02'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--cores', '0,2') },
  @{ name = 'C_cores02'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--cores', '0,2') },
  @{ name = 'S'; args = @('tools\hailo_three_arms.py', '--arm', 'S', '--minutes', "$Minutes") }
)
Remove-Item (Join-Path $root 'work\three_arms_rest_done.txt') -ErrorAction SilentlyContinue
foreach ($s in $steps) {
  $log = Join-Path $root "work\three_arms_$($s.name).log"
  "start $(Get-Date -Format s)" | Out-File $log -Encoding unicode
  & $py @($s.args) *>> $log
  "exit=$LASTEXITCODE end $(Get-Date -Format s)" | Out-File $log -Append -Encoding unicode
}
"done $(Get-Date -Format s)" | Out-File (Join-Path $root 'work\three_arms_rest_done.txt') -Encoding utf8
