# Run 9.2, run in order, one process per step (a step that fails does not stop the next):
#   tune -> A -> B -> C -> A limited -> C limited. Logs in work\three_arms_<step>.log; work\three_arms_done.txt at the end.
param([double]$Minutes = 20)
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PATH = "C:\Program Files\HailoRT\bin;$env:PATH"
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
Remove-Item Env:ROBINSAVE_CHIP_FAKE -ErrorAction SilentlyContinue
$py = Join-Path $root '.venv-hailo\Scripts\python.exe'
$steps = @(
  @{ name = 'tune'; args = @('tools\hailo_three_arms.py', '--tune') },
  @{ name = 'A'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes") },
  @{ name = 'B'; args = @('tools\hailo_three_arms.py', '--arm', 'B', '--minutes', "$Minutes") },
  @{ name = 'C'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes") },
  @{ name = 'A_limited'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--limited') },
  @{ name = 'C_limited'; args = @('tools\hailo_three_arms.py', '--arm', 'C', '--minutes', "$Minutes", '--limited') }
)
Remove-Item (Join-Path $root 'work\three_arms_done.txt') -ErrorAction SilentlyContinue
foreach ($s in $steps) {
  $log = Join-Path $root "work\three_arms_$($s.name).log"
  "start $(Get-Date -Format s)" | Out-File $log -Encoding utf8
  & $py @($s.args) *>> $log
  "exit=$LASTEXITCODE end $(Get-Date -Format s)" | Out-File $log -Append -Encoding utf8
  Remove-Item Env:ROBINSAVE_CHIP_FAKE -ErrorAction SilentlyContinue
}
"done $(Get-Date -Format s)" | Out-File (Join-Path $root 'work\three_arms_done.txt') -Encoding utf8
