# Run 14: wait overnight for the Dolphin pack, run it on the chip once, push the result.
#   powershell -ExecutionPolicy Bypass -File tools\wait_dolphin.ps1
# Every 10 minutes: git pull. When planb_hef/dolphin_small/pack.json shows up and there is no result yet,
# run tools/hailo_dolphin_hef.py, commit the result and the log, push, and stop. Gives up after 16 hours.
$ErrorActionPreference = 'Continue'
Set-Location (Split-Path $PSScriptRoot -Parent)
$pack = 'planb_hef/dolphin_small'
$res = 'evaluation/results/hailo_dolphin_hef_dolphin_small.json'
$log = 'evaluation/results/hailo_dolphin_run.log'
python -m pip install -q kaldi-native-fbank
python -c "import kaldi_native_fbank; print('kaldi_native_fbank ok')"
$deadline = (Get-Date).AddHours(16)
while ((Get-Date) -lt $deadline) {
    git pull -q --ff-only
    if ((Test-Path "$pack/pack.json") -and -not (Test-Path $res)) {
        "$(Get-Date -Format 'MM-dd HH:mm') pack found, running" | Tee-Object -FilePath $log
        hailortcli scan 2>&1 | Out-File -Append $log
        python tools/hailo_dolphin_hef.py --pack $pack --audio-dir planb_hef/taigi_check 2>&1 | Out-File -Append -Encoding utf8 $log
        git add $res $log
        git commit -q -m "Run 14: Dolphin HEF on the UGen300 (auto run by tools/wait_dolphin.ps1)"
        git push -q
        "$(Get-Date -Format 'MM-dd HH:mm') pushed" | Tee-Object -Append -FilePath $log
        break
    }
    "$(Get-Date -Format 'MM-dd HH:mm') waiting for $pack"
    Start-Sleep -Seconds 600
}
