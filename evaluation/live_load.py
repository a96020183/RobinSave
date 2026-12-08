"""The live count as its own process: YOLOX-Tiny re-finds people in every frame at 5 fps, pinned to its own cores.

A CPU-only kit would run the camera beside speech in a separate process on separate cores (no shared Python
interpreter, no shared cores). kit_budget.py --live-process and openvino_arm.py --live-process start this
next to their speech turns. It writes its frame rate and CPU use to --stats every second.
Run: .venv/Scripts/python.exe evaluation/live_load.py --cores 2 --exclude 0,2 --stats out.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends import room  # noqa: E402


def frame():  # as evaluation/kit_budget.py
    import cv2
    rng = np.random.default_rng(1)
    img = np.clip(rng.normal(115, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
    for k in range(12):
        x, y = 120 + 140 * k, 300 + 40 * (k % 3)
        cv2.rectangle(img, (x, y), (x + 60, y + 86), [(47, 36, 224), (0, 196, 255), (74, 160, 17)][k % 3], -1)
    return img


class OvPersonDetector:
    """The same YOLOX-Tiny weights and pre/post-processing as room.CpuPersonDetector, run by OpenVINO on the CPU."""
    name = 'YOLOX-Tiny (CPU, OpenVINO)'

    def __init__(self, onnx, threads):
        import openvino as ov
        core = ov.Core()
        self.model = core.compile_model(core.read_model(str(onnx)), 'CPU', {'INFERENCE_NUM_THREADS': threads})
        self.req = self.model.create_infer_request()

    def __call__(self, bgr):
        img, r = room.letterbox(bgr)
        x = ((img[:, :, ::-1].astype(np.float32) - room.MEAN) / room.STD).transpose(2, 0, 1)[None]
        out = self.req.infer({0: np.ascontiguousarray(x)})
        return room.decode_yolox(next(iter(out.values())), r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cores', type=int, default=2)
    ap.add_argument('--exclude', default='', help='logical CPUs the speech process uses')
    ap.add_argument('--stats', required=True)
    ap.add_argument('--seconds', type=float, default=3600)
    ap.add_argument('--cadence', choices=('stream', 'app'), default='stream',
                    help='stream: people re-found in every frame at 5 fps; app: as prototype/app.js, a 5-frame count every 1.5 s')
    ap.add_argument('--runtime', choices=('onnxruntime', 'openvino'), default='onnxruntime',
                    help='YOLOX-Tiny on onnxruntime FP32 (the station) or Intel OpenVINO (the fair CPU bar)')
    ap.add_argument('--onnx', default=None, help='model path (OpenVINO needs an ASCII path on Windows)')
    ap.add_argument('--find-once', action='store_true', help='app cadence, people found once per count (the CPU station today)')
    a = ap.parse_args()
    logical, physical = psutil.cpu_count(), psutil.cpu_count(logical=False)
    step = logical // physical if physical else 1
    skip = {int(x) // step for x in a.exclude.split(',') if x.strip()}
    psutil.cpu_percent(percpu=True)
    time.sleep(2)
    load = psutil.cpu_percent(percpu=True)
    free = sorted((c for c in range(physical) if c not in skip), key=lambda c: sum(load[c * step:(c + 1) * step]))
    cpus = sorted(c * step for c in free[:a.cores])
    me = psutil.Process()
    me.cpu_affinity(cpus)
    det = room.CpuPersonDetector(threads=a.cores, onnx=a.onnx) if a.runtime == 'onnxruntime' else OvPersonDetector(a.onnx, a.cores)
    img = frame()
    t0, c0, n, last = time.perf_counter(), sum(me.cpu_times()[:2]), 0, 0.0
    while time.perf_counter() - t0 < a.seconds:
        t = time.perf_counter()
        if a.cadence == 'stream':
            people = room.people_in(img, det)
            room.count_frame(img, det, None, people)
            n += 1
        else:  # one count as RoomCounter.count: 5 frames, people in every frame (chip) or once (CPU)
            people = room.people_in(img, det) if a.find_once else None
            for _ in range(5):
                room.count_frame(img, det, None, people)
            n += 5
        if t - last > 1.0:
            el = time.perf_counter() - t0
            Path(a.stats).write_text(json.dumps({'pinned_logical_cpus': cpus, 'frames': n, 'fps': round(n / el, 2),
                                                 'cores_busy': round((sum(me.cpu_times()[:2]) - c0) / el, 2)}), encoding='utf-8')
            last = t
        time.sleep(max(0.0, (0.2 if a.cadence == 'stream' else 1.5) - (time.perf_counter() - t)))


if __name__ == '__main__':
    main()
