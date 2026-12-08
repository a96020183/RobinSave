# Run 9.2, added 11/30 night: A pinned to 2 logical cores took ~70 s a label with the untuned LIMITED threads.
# The test plan asks for A's CPU threads tuned first, so: tune A on two physical cores, run A with that; the same on one.
# Logs in work\three_arms_<step>.log; work\three_arms_tuned_done.txt at the end.
param([double]$Minutes = 20)
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PATH = "C:\Program Files\HailoRT\bin;$env:PATH"
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
Remove-Item Env:ROBINSAVE_CHIP_FAKE -ErrorAction SilentlyContinue
$py = Join-Path $root '.venv-hailo\Scripts\python.exe'
$steps = @(
  @{ name = 'tune_cores02'; args = @('tools\hailo_three_arms.py', '--tune', '--cores', '0,2') },
  @{ name = 'A_cores02_tuned'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--cores', '0,2', '--tuned') },
  @{ name = 'tune_cores01'; args = @('tools\hailo_three_arms.py', '--tune', '--limited') },
  @{ name = 'A_limited_tuned'; args = @('tools\hailo_three_arms.py', '--arm', 'A', '--minutes', "$Minutes", '--limited', '--tuned') }
)
Remove-Item (Join-Path $root 'work\three_arms_tuned_done.txt') -ErrorAction SilentlyContinue
foreach ($s in $steps) {
  $log = Join-Path $root "work\three_arms_$($s.name).log"
  "start $(Get-Date -Format s)" | Out-File $log -Encoding unicode
  & $py @($s.args) *>> $log
  "exit=$LASTEXITCODE end $(Get-Date -Format s)" | Out-File $log -Append -Encoding unicode
}
"done $(Get-Date -Format s)" | Out-File (Join-Path $root 'work\three_arms_tuned_done.txt') -Encoding utf8
