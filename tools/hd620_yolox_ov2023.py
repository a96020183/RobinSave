# Run with work/venv-ov-old (Python 3.10, openvino==2023.3.0, numpy<2, psutil, opencv-python-headless==4.10.0.84).
# HD 620 follow-up for run 16.6: OpenVINO 2026.4 cannot build any GPU kernel on this laptop's 2020 Intel driver
# (CL_BUILD_PROGRAM_FAILURE), and Intel's 31.0.101.2141 installer refuses to replace the ASUS legacy (4ID) driver with a
# DCH one. OpenVINO 2023.3 LTS (separate venv work/venv-ov-old) does run on that driver, so: OpenVINO CPU and GPU, both
# on 2023.3, same image / same code as tools/igpu_yolox_bench.py (its bench() and OvDetector reused as is).
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools')); sys.path.insert(0, str(ROOT))
import openvino as ov
import igpu_yolox_bench as b
from backends import room
drv = subprocess.run(['powershell', '-NoProfile', '-Command', "(Get-CimInstance Win32_VideoController | Where-Object Name -like '*Intel*').DriverVersion"], capture_output=True, text=True).stdout.strip()
bgr = room.imread(b.IMG)
out = {'image': b.IMG.name, 'n': 100, 'openvino': ov.get_version(), 'intel_gpu_driver': drv,
       'note': 'OpenVINO 2023.3 in a separate venv (work/venv-ov-old); same ONNX, same bench() as igpu_yolox_bench.py. '
               'OpenVINO 2026.4 fails on this driver (see igpu_yolox_bench.json).', 'engines': {}}
for name, dev in (('OpenVINO 2023.3 CPU', 'CPU'), ('OpenVINO 2023.3 GPU (HD 620)', 'GPU')):
    try:
        det = b.OvDetector(dev)
        r = b.bench(det, bgr, 100)
        r['engine'] = det.name
        out['engines'][name] = r
        print(name, json.dumps(r), flush=True)
    except Exception as exc:
        out['engines'][name] = {'error': repr(exc)[:300]}
        print(name, 'FAILED', repr(exc)[:300], flush=True)
(ROOT / 'evaluation' / 'results' / 'igpu_yolox_bench_hd620_ov2023.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
print('wrote igpu_yolox_bench_hd620_ov2023.json')
