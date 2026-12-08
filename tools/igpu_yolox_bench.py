"""Run 16.6: the same YOLOX-Tiny on every engine this laptop has, same image, same code path.

    python tools/igpu_yolox_bench.py [--n 100]

Engines: onnxruntime CPU (2 and 4 threads), OpenVINO CPU, OpenVINO GPU (the laptop's Intel HD 620), and the UGen300
(the station's HailoPersonDetector, its own VDevice). For each: person detection back to back (median/p95 ms, FPS,
whole-machine CPU %), and one full count (people + the CPU's card-colour reading) so the host-side cost is separated
from the detector's. Also the web page's real pace: one full count every 1.5 s for 30 s, CPU %.
Writes evaluation/results/igpu_yolox_bench.json. Stop the station first (the chip must be free).
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backends import room  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / 'docs' / 'group_tv_room_count.jpg'


class OvDetector:
    def __init__(self, device):
        import openvino as ov
        core = ov.Core()
        self.name = f'YOLOX-Tiny (OpenVINO {device}: {core.get_property(device, "FULL_DEVICE_NAME")})'
        self.cm = core.compile_model(str(room.ONNX), device)
        self.out = self.cm.output(0)

    def __call__(self, bgr):
        img, r = room.letterbox(bgr)
        x = ((img[:, :, ::-1].astype(np.float32) - room.MEAN) / room.STD).transpose(2, 0, 1)[None]
        return room.decode_yolox(self.cm([np.ascontiguousarray(x)])[self.out], r)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def bench(det, bgr, n):
    import psutil
    for _ in range(5):
        det(bgr)
    psutil.cpu_percent(None)
    ts = []
    t0 = time.perf_counter()
    for _ in range(n):
        t = time.perf_counter(); det(bgr); ts.append((time.perf_counter() - t) * 1000)
    wall = time.perf_counter() - t0
    cpu = psutil.cpu_percent(None)
    full = [room.count_frame(bgr, det)['ms'] for _ in range(10)]
    psutil.cpu_percent(None)
    end = time.time() + 30
    while time.time() < end:  # the kiosk's pace: one full count every 1.5 s
        t = time.time(); room.count_frame(bgr, det); time.sleep(max(0.0, 1.5 - (time.time() - t)))
    paced_cpu = psutil.cpu_percent(None)
    return {'detect_ms_median': round(statistics.median(ts), 1), 'detect_ms_p95': round(pct(ts, 0.95), 1),
            'detect_fps': round(n / wall, 2), 'machine_cpu_pct_back_to_back': cpu,
            'full_count_ms_median': int(statistics.median(full)), 'machine_cpu_pct_at_page_pace': paced_cpu,
            'people_found': int(len(room.people_in(bgr, det)))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=100)
    ap.add_argument('--only', default='', help='comma-separated words; run only engines whose name contains one (e.g. GPU)')
    ap.add_argument('--out', default='igpu_yolox_bench.json')
    args = ap.parse_args()
    bgr = room.imread(IMG)
    makers = [('onnxruntime CPU, 2 threads', lambda: room.CpuPersonDetector(threads=2)),
              ('onnxruntime CPU, 4 threads', lambda: room.CpuPersonDetector(threads=4)),
              ('OpenVINO CPU', lambda: OvDetector('CPU')),
              ('OpenVINO GPU (HD 620)', lambda: OvDetector('GPU')),
              ('OpenVINO GPU.1 (second GPU, e.g. GeForce 940MX)', lambda: OvDetector('GPU.1')),
              ('onnxruntime DirectML GPU 0', lambda: room.CpuPersonDetector(gpu=0)),
              ('onnxruntime DirectML GPU 1', lambda: room.CpuPersonDetector(gpu=1)),
              ('UGen300 (Hailo-10H)', lambda: room.HailoPersonDetector())]
    try:
        import openvino as ov
        core = ov.Core()
        gpus = {d: core.get_property(d, 'FULL_DEVICE_NAME') for d in core.available_devices}
    except Exception as exc:
        gpus = {'error': repr(exc)[:200]}
    out = {'openvino_devices': gpus, 'image': IMG.name, 'n': args.n, 'note': 'same ONNX weights on CPU/iGPU (float); the HEF is the zoo int8 build', 'engines': {}}
    only = [w.strip() for w in args.only.split(',') if w.strip()]
    for name, make in makers:
        if only and not any(w in name for w in only):
            continue
        try:
            det = make()
            r = bench(det, bgr, args.n)
            r['engine'] = getattr(det, 'name', name)
            out['engines'][name] = r
            print(name, json.dumps(r), flush=True)
            if hasattr(det, 'release'):
                det.release()
        except Exception as exc:
            out['engines'][name] = {'error': repr(exc)[:300]}
            print(name, 'FAILED', repr(exc)[:200], flush=True)
    (ROOT / 'evaluation' / 'results' / args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
