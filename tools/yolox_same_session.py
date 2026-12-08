# Same-session re-run (12-02 late, right after the HD 620 run on OpenVINO 2023.3) of the other engines with the product
# venv (.venv-hailo, OpenVINO 2026.4), so all numbers in the HD 620 comparison come from one quiet half hour.
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools')); sys.path.insert(0, str(ROOT))
import openvino as ov
import igpu_yolox_bench as b
from backends import room
bgr = room.imread(b.IMG)
out = {'image': b.IMG.name, 'n': 100, 'openvino': ov.get_version(),
       'note': 'same-session re-run with .venv-hailo, right after igpu_yolox_bench_hd620_ov2023.json', 'engines': {}}
makers = [('onnxruntime CPU, 2 threads', lambda: room.CpuPersonDetector(threads=2)),
          ('OpenVINO 2026.4 CPU', lambda: b.OvDetector('CPU')),
          ('UGen300 (Hailo-10H)', lambda: room.HailoPersonDetector())]
for name, make in makers:
    try:
        det = make()
        r = b.bench(det, bgr, 100)
        r['engine'] = getattr(det, 'name', name)
        out['engines'][name] = r
        print(name, json.dumps(r), flush=True)
        if hasattr(det, 'release'):
            det.release()
    except Exception as exc:
        out['engines'][name] = {'error': repr(exc)[:300]}
        print(name, 'FAILED', repr(exc)[:300], flush=True)
(ROOT / 'evaluation' / 'results' / 'igpu_yolox_bench_same_session.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
print('wrote igpu_yolox_bench_same_session.json')
