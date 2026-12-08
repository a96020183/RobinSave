# Run 20 (12-03): the laptop's own GPUs again, after updating the Intel graphics driver.
#   powershell -ExecutionPolicy Bypass -File tools\run_gpu_retry.ps1
# 16.6 / 17A failed on the HD 620 (driver 27.20.100.8682, 2020: CL_BUILD_PROGRAM_FAILURE). The GeForce 940MX (GPU.1)
# was never tried. Same YOLOX-Tiny and the same Taiwanese ear (encoder on the GPU, decoder on the CPU), GPUs only;
# the CPU / UGen300 numbers from 16.6 and 17 stay as they are. No elder audio needed. Stop the station first.
$ErrorActionPreference = 'Continue'
Set-Location (Split-Path $PSScriptRoot -Parent)
$R = 'evaluation/results'
$log = "$R/gpu_retry_log.txt"

function Push-Result($paths, $msg) {
    git add $paths $log 2>$null
    git commit -q -m $msg
    for ($i = 0; $i -lt 12; $i++) {
        git pull -q --rebase --autostash
        git push -q
        if ($LASTEXITCODE -eq 0) { "$(Get-Date -Format 'MM-dd HH:mm') pushed: $msg" | Out-File -Append -Encoding utf8 $log; return }
        Start-Sleep -Seconds 60
    }
    "$(Get-Date -Format 'MM-dd HH:mm') PUSH FAILED: $msg" | Out-File -Append -Encoding utf8 $log
}

git pull -q --ff-only
"$(Get-Date -Format 'MM-dd HH:mm') start" | Out-File -Encoding utf8 $log
Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, DriverDate | Format-Table -AutoSize | Out-String | Out-File -Append -Encoding utf8 $log
python -m pip install -q -U openvino 2>&1 | Out-File -Append -Encoding utf8 $log
python tools/igpu_yolox_bench.py --only GPU --out igpu_yolox_bench_gpu_retry.json 2>&1 | Out-File -Append -Encoding utf8 $log
python tools/tw_ear_compare.py --pack planb_hef/tw_v5_hybrid --elders no-elder-audio --engines ov-gpu,ov-gpu1 --out tw_ear_compare_gpu_retry.json 2>&1 | Select-String -NotMatch 'llama|warn' | Out-File -Append -Encoding utf8 $log
Push-Result @("$R/igpu_yolox_bench_gpu_retry.json", "$R/tw_ear_compare_gpu_retry.json") "Run 20: HD 620 and GeForce 940MX after the driver update"
"$(Get-Date -Format 'MM-dd HH:mm') done" | Out-File -Append -Encoding utf8 $log
