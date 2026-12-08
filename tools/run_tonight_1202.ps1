# Run 16 (12-02 night): everything in one go, each result pushed as soon as it exists.
#   powershell -ExecutionPolicy Bypass -File tools\run_tonight_1202.ps1
# 1 unit tests  2 Dolphin-base speed (run 15)  3 split C with the new Taiwanese fallback ear, 30 min through server.py
# (4-5 dropped 12-02: see run 17, tools/run_tonight_1202b.ps1)
# Stop the station and any burn-in first: nothing else may use the chip.
$ErrorActionPreference = 'Continue'
Set-Location (Split-Path $PSScriptRoot -Parent)
$R = 'evaluation/results'
$log = "$R/tonight_1202_log.txt"

function Push-Result($paths, $msg) {
    git add $paths $log 2>$null
    git commit -q -m $msg
    git pull -q --rebase --autostash
    git push -q
    "$(Get-Date -Format 'MM-dd HH:mm') pushed: $msg" | Out-File -Append -Encoding utf8 $log
}

git pull -q --ff-only
"$(Get-Date -Format 'MM-dd HH:mm') start" | Out-File -Encoding utf8 $log
python -m pip install -q kaldi-native-fbank 2>&1 | Out-File -Append -Encoding utf8 $log
hailortcli scan 2>&1 | Out-File -Append -Encoding utf8 $log

# 1 unit tests (138 on the desktop)
python -m unittest discover -s tests -p "test_*.py" 2>&1 | Select-Object -Last 4 | Out-File -Append -Encoding utf8 $log

# 2 Dolphin-base speed
if (-not (Test-Path "$R/hailo_dolphin_hef_dolphin_base_q0.json")) {
    python tools/hailo_dolphin_hef.py --pack planb_hef/dolphin_base_q0 --audio-dir planb_hef/taigi_check 2>&1 | Out-File -Append -Encoding utf8 $log
    Push-Result "$R/hailo_dolphin_hef_dolphin_base_q0.json" "Run 16.2: Dolphin-base HEF speed on the UGen300"
}

# 3 split C with the default ear (Paraformer, then Dolphin when its text makes no sense), 30 minutes
if (-not (Test-Path "$R/hailo_overnight_c_taiwanese_ear.json")) {
    python tools/hailo_overnight_c.py --minutes 30 --out "$R/hailo_overnight_c_taiwanese_ear.json" 2>&1 | Select-Object -Last 30 | Out-File -Append -Encoding utf8 $log
    Push-Result "$R/hailo_overnight_c_taiwanese_ear.json" "Run 16.3: split C with the Taiwanese fallback ear, 30 min"
}

# 6 (Intel judge) the same YOLOX on CPU, OpenVINO CPU, OpenVINO GPU (HD 620) and the UGen300; then the chip's own FPS
if (-not (Test-Path "$R/igpu_yolox_bench.json")) {
    python -m pip install -q openvino psutil 2>&1 | Out-File -Append -Encoding utf8 $log
    python tools/igpu_yolox_bench.py 2>&1 | Out-File -Append -Encoding utf8 $log
    "--- hailortcli run2 yolox_tiny.hef (the chip alone, no host code) ---" | Out-File -Append -Encoding utf8 $log
    hailortcli run2 -t 15 set-net models/hailo/yolox_tiny.hef 2>&1 | Out-File -Append -Encoding utf8 $log
    Push-Result "$R/igpu_yolox_bench.json" "Run 16.6: YOLOX on CPU / OpenVINO CPU / HD 620 / UGen300, and hailortcli run"
}

# 4-5 dropped 12-02 afternoon: the all-on-chip v5 is replaced by the hybrid ear (encoder on the chip, decoder on the CPU),
# measured in run 17 (tools/run_tonight_1202b.ps1), elder clips included.
"$(Get-Date -Format 'MM-dd HH:mm') done" | Out-File -Append -Encoding utf8 $log
git add $log; git commit -q -m "Run 16: tonight log"; git pull -q --rebase --autostash; git push -q
