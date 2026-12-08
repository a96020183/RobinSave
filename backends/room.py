"""Room vote counter: how many red / yellow / green cards are raised, and how many people are there.

The volunteer presses "Count the cards" at a vote (or the station counts every 1.5 s while a vote is open); the
camera stays open while the vote is counted and closes 3 s after the last count. Only counts leave this module: frames stay in
memory, are never written, sent or shown on the TV, and no face is detected or recognised.

Pipeline per frame:
1. People: YOLOX-Tiny (COCO "person") with the weights Hailo compiles for Hailo-10H (hailo_model_zoo
   yolox_tiny, 2023-05-31 export: RGB input, ImageNet normalisation inside the network).
   CPU path: that ONNX on onnxruntime, normalised on the host. UGen300 path: HailoPersonDetector,
   on the station's shared VDevice; HailoRT runs the NMS on the host (the zoo's alls: engine=cpu).
2. Cards: saturated red, yellow and green patches (HSV), roughly rectangular and card-sized.
3. A card counts only if it is held up: its centre is above the shoulder line of a detected
   person (or above their head), within reach horizontally. Clothes, posters and the stage are
   ignored. Each person counts once (the card closest to their shoulder line), and each card once.
The station takes the median over a few frames, and the volunteer confirms before a vote is used.

Default since 12-05 (ROBINSAVE_CARD_MODEL, default v2; =v1 for the colour patches): step 2 is done by a trained card
detector (backends/card_v2.py) whose boxes take the place of the colour patches; step 3, the baseline and the
confirmation are unchanged. Without its model files the counter uses the colour patches and says so. On 31 team photos
of our own printed cards: 31 of 32 held cards with v2, 15 of 32 with the colour patches (team_card_photos_1204.json).
"""
import importlib
import os
import statistics
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ONNX = ROOT / 'models' / 'vision' / 'yolox_tiny_hailo.onnx'
HEF = ROOT / 'models' / 'hailo' / 'yolox_tiny.hef'
SIZE = 416
PERSON_CONF = 0.35
CAMERA_PRIORITY = 8  # HailoRT scheduler priority (normal is 16): speech and the classifier go first
# v2 on the chip: how long a count may spend reading frames (people + cards) after the camera's ~0.6 s capture of 5.
# Per 1080p frame on the chip: people ~0.1 s (split C overnight, 3 passes), cards ~0.15 s (card_v2_bench, 9 passes)
# + ~0.03-0.06 s to pipe the 9 tiles to the chip child = ~0.3 s, so 3 of the 5 frames (median of 3) fit in 0.9 s and
# capture + reading stays at about the page's 1.5 s pace. A frame whose cards the CPU had to read ends the count
# (RoomCounter.enough_cards). ROBINSAVE_CARD_FRAMES=n reads exactly n frames instead. The burn-in records the real number.
CARD_BUDGET_S = float(os.environ.get('ROBINSAVE_CARD_BUDGET_S', '0.9'))
LOCK_MODES = ('shared', 'scheduler')  # the chip detector: wait for the station's one host lock, or let HailoRT's scheduler interleave
MEAN = np.array([123.675, 116.28, 103.53], np.float32)  # RGB, as in the zoo's yolox_tiny.yaml
STD = np.array([58.395, 57.12, 57.375], np.float32)
COLOURS = ('red', 'yellow', 'green')
# OpenCV HSV (H 0-179). Skin sits at H 5-20 with moderate saturation, so red and yellow need
# high saturation; shape and position checks remove the rest.
HSV = {
    'red': [((0, 150, 70), (7, 255, 255)), ((170, 150, 70), (179, 255, 255))],
    'yellow': [((20, 140, 120), (34, 255, 255))],
    'green': [((40, 110, 70), (85, 255, 255))],
}


def _cv2():
    import cv2  # optional: rules-mode installs do not need it
    return cv2


# ---------- people ----------
def letterbox(bgr):
    """Resize keeping aspect into 416x416, pad bottom/right with 114 (YOLOX style). Returns BGR uint8 + scale."""
    cv2 = _cv2()
    h, w = bgr.shape[:2]
    r = min(SIZE / h, SIZE / w)
    img = np.full((SIZE, SIZE, 3), 114, dtype=np.uint8)
    img[:int(h * r), :int(w * r)] = cv2.resize(bgr, (int(w * r), int(h * r)), interpolation=cv2.INTER_LINEAR)
    return img, r


def decode_yolox(raw, ratio, conf=PERSON_CONF):
    """Raw YOLOX heads (3549 x 85 at 416) -> person boxes [x1, y1, x2, y2, score] in frame pixels."""
    cv2 = _cv2()
    grids, strides = [], []
    for s in (8, 16, 32):
        n = SIZE // s
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), s))
    grids, strides = np.concatenate(grids), np.concatenate(strides)
    p = raw.reshape(-1, 85).astype(np.float32)
    xy = (p[:, :2] + grids) * strides
    wh = np.exp(p[:, 2:4]) * strides
    score = p[:, 4] * p[:, 5]  # objectness x P(person)
    keep = score >= conf
    if not keep.any():
        return np.zeros((0, 5), np.float32)
    xy, wh, score = xy[keep], wh[keep], score[keep]
    boxes = np.concatenate([xy - wh / 2, xy + wh / 2], 1) / ratio
    idx = cv2.dnn.NMSBoxes([[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])] for b in boxes],
                           score.tolist(), conf, 0.45)
    idx = np.array(idx).reshape(-1)
    return np.concatenate([boxes[idx], score[idx, None]], 1).astype(np.float32)


def ort_session(path, threads=2, gpu=None):
    """onnxruntime session on the CPU, or on a GPU through DirectML (gpu = DirectML device id; needs the
    onnxruntime-directml package, which works for NVIDIA, AMD and Intel GPUs alike). Returns (session, label)."""
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    if gpu is None:
        return ort.InferenceSession(str(path), so, providers=['CPUExecutionProvider']), f'CPU, onnxruntime, {threads} threads'
    so.enable_mem_pattern = False  # DirectML requirements
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    s = ort.InferenceSession(str(path), so, providers=[('DmlExecutionProvider', {'device_id': int(gpu)}), 'CPUExecutionProvider'])
    if s.get_providers()[0] != 'DmlExecutionProvider':
        raise RuntimeError('DirectML not available (pip install onnxruntime-directml)')
    return s, f'GPU {gpu}, onnxruntime DirectML'


class CpuPersonDetector:
    """Stage I and the spare: Hailo's yolox_tiny ONNX on onnxruntime (same weights as the HEF, float).
    gpu=<DirectML device id> runs the same ONNX on a GPU instead (benchmarks only)."""
    name = 'YOLOX-Tiny (CPU, onnxruntime)'

    def __init__(self, threads=2, onnx=None, gpu=None):
        self.sess, where = ort_session(onnx or ONNX, threads, gpu)
        if gpu is not None:
            self.name = f'YOLOX-Tiny ({where})'
        self.input = self.sess.get_inputs()[0].name

    def __call__(self, bgr):
        img, r = letterbox(bgr)
        x = ((img[:, :, ::-1].astype(np.float32) - MEAN) / STD).transpose(2, 0, 1)[None]  # RGB, normalised
        return decode_yolox(self.sess.run(None, {self.input: np.ascontiguousarray(x)})[0], r)


def person_boxes(detections, ratio, person=0, conf=PERSON_CONF):
    """HailoRT NMS-by-class result (a list per class of [y1, x1, y2, x2, score], normalised to the 416 input,
    as read in hailo-apps' extract_detections) -> person boxes [x1, y1, x2, y2, score] in frame pixels."""
    dets = np.asarray(detections[person] if len(detections) > person else [], np.float32).reshape(-1, 5)
    dets = dets[dets[:, 4] >= conf]
    if not len(dets):
        return np.zeros((0, 5), np.float32)
    y1, x1, y2, x2 = (dets[:, i] * SIZE / ratio for i in range(4))
    return np.stack([x1, y1, x2, y2, dets[:, 4]], 1).astype(np.float32)


class HailoPersonDetector:
    """UGen300 path: the zoo's yolox_tiny.hef on the VDevice that already holds Whisper and Qwen.

    backend: the HailoBackend that owns the VDevice and the one device lock. This detector never releases
    a device it borrowed. Without a backend (tests, tools) it opens its own VDevice the same way.
    lock_mode 'shared': every call waits for the backend's one host lock, so speech, the classifier and the
    camera never overlap a call; a count that cannot get the device within wait_s goes to the CPU spare.
    lock_mode 'scheduler': only this detector's own calls are serialised; HailoRT's round-robin scheduler
    interleaves its frames with the GenAI calls (the camera's priority is below theirs). This is what a live
    count during a vote needs while someone speaks. Whether a UGen300 accepts that overlap is measured on
    the chip (overlap_check at start-up, tools/hailo_day1.py), not assumed.
    InferModel calls as in hailo-apps (create_infer_model, configure, create_bindings(output_buffers),
    run, bindings.output().get_buffer()); input RGB uint8, normalisation happens inside the HEF.
    Status: contract-tested with a stub; ran on a real UGen300 on 2026-11-29 (0.14 s a count, 100 rounds, 0 errors).
    Counting on photos: evaluation/results/team_card_photos_1204.json (31 photos of our own printed cards, CPU) and
    team_card_photos_1204_ux310uq.json (the same photos with the card model on the UGen300: the same counts);
    card_public_photos_45.json (public photos of other people's cards, much harder). No result file scores a live room.
    """
    name = 'YOLOX-Tiny (UGen300, Hailo-10H)'

    def __init__(self, backend=None, hef=None, timeout_ms=2000, wait_s=0.2, lock_mode='shared', batch_size=1):
        hp = importlib.import_module('hailo_platform')
        if lock_mode not in LOCK_MODES:
            raise ValueError(f'lock_mode must be one of {LOCK_MODES}')
        self.backend, self.timeout_ms, self.wait_s, self.lock_mode = backend, timeout_ms, wait_s, lock_mode
        self.lock = threading.Lock()  # this detector's own calls never overlap each other (scheduler mode, own device)
        if backend is not None:
            self.vdevice, self.owns = backend.vdevice, False
            backend.attach(self)  # released before the device it borrows
        else:
            params = hp.VDevice.create_params()
            params.group_id = 'SHARED'
            if hasattr(hp, 'HailoSchedulingAlgorithm'):
                params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
            self.vdevice, self.owns = hp.VDevice(params), True
        self.model = self.vdevice.create_infer_model(str(hef or HEF))
        self.model.set_batch_size(int(batch_size))  # 1 for people; the card detector may ask more (card_v2.HailoCardDetector)
        self.model.input().set_format_type(hp.FormatType.UINT8)
        self.model.output().set_format_type(hp.FormatType.FLOAT32)
        fo = getattr(hp, 'FormatOrder', None)
        if hasattr(self.model.output(), 'set_format_order') and hasattr(fo, 'HAILO_NMS_BY_CLASS'):
            try:
                self.model.output().set_format_order(fo.HAILO_NMS_BY_CLASS)  # ask for the layout person_boxes reads
            except Exception:
                pass  # a host-NMS output may refuse the request; the order check below still decides
        order = getattr(getattr(self.model.output(), 'format', None), 'order', None)
        if order is not None and 'NMS_BY_CLASS' not in str(order).upper():
            raise RuntimeError(f'yolox_tiny.hef must end in HailoRT NMS by class (got {order})')
        self._ctx = self.model.configure()
        self.configured = self._ctx.__enter__()
        self.live = True
        # In scheduler mode HailoRT interleaves this model with the GenAI calls: the camera's priority is
        # below theirs, so a count never delays a speech window. Under the shared lock it does not matter.
        if hasattr(self.configured, 'set_scheduler_priority'):
            self.configured.set_scheduler_priority(CAMERA_PRIORITY)

    def _turn(self):
        if self.backend is not None:
            if self.lock_mode == 'shared':
                return self.backend.device_call(self.wait_s)
            if getattr(self.backend, 'dead', False) or self.backend.vdevice is None:
                raise DeviceGone('UGen300 released')
        if not self.lock.acquire(timeout=self.wait_s):
            raise TimeoutError('device busy')
        lock = self.lock

        class _Release:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                lock.release()
        return _Release()

    def __call__(self, bgr):
        if not self.live:
            raise DeviceGone('UGen300 released')
        img, r = letterbox(bgr)
        rgb = np.ascontiguousarray(img[:, :, ::-1])
        name = self.model.output().name
        with self._turn():
            b = self.configured.create_bindings(output_buffers={name: np.empty(self.model.output().shape, dtype=np.float32)})
            b.input().set_buffer(rgb)
            self.configured.run([b], self.timeout_ms)
            dets = b.output().get_buffer()
        return person_boxes(dets, r)

    def unconfigure(self):
        if self.live:
            self.live = False
            got = self.lock.acquire(timeout=5)  # never exit the configured model under a run() still in flight
            try:
                self._ctx.__exit__(None, None, None)
            except Exception:
                pass
            finally:
                if got:
                    self.lock.release()

    def release(self):
        self.unconfigure()
        self.configured = self.model = None  # no InferModel outlives its device
        if self.owns:
            self.vdevice.release()


class DeviceGone(RuntimeError):
    """The UGen300 was released (pulled stick, or the station fell back to CPU)."""


# Why one call ran on the CPU and the chip is asked again next time (FallbackDetector.served "... (UGen300 <word>)"):
# busy (speech holds it), unplugged (the stick is not on USB), restarting (a new chip process is on its way), hot.
OFF_WORDS = ('busy', 'unplugged', 'restarting', 'hot')


def cpu_this_once(served):
    """The last call went to the CPU for a passing reason (OFF_WORDS), not for good."""
    s = str(served or '')
    return any('(UGen300 ' + w in s for w in OFF_WORDS)


class FallbackDetector:
    """UGen300 first; two device errors in a row hand the camera to the CPU detector for good.
    A busy device (speech is using it) is not an error: that one count runs on the CPU, and `served`
    says so, so a session log shows how often the chip was not there for the count. A primary with
    off_reason() (the chip child's detectors) says why: unplugged, restarting or hot instead of busy.
    "For good" means for that chip process: a primary with generation() (the chip child's detectors) gets the
    camera back when a new child has come up, e.g. after the stick was pulled and plugged in again."""

    def __init__(self, primary, spare, max_errors=2):
        self.primary, self.spare, self.max_errors, self.errors = primary, spare, max_errors, 0
        self._failed, self._failed_in = False, None
        self.served, self.busy = None, 0  # who answered the last call; counts the CPU took because the chip was busy

    def _generation(self):
        gen = getattr(self.primary, 'generation', None)
        return gen() if callable(gen) else None

    @property
    def failed(self):
        if self._failed and self._failed_in is not None and self._generation() != self._failed_in:
            self._failed, self._failed_in, self.errors = False, None, 0  # a new chip process: its models start clean
            print(f'{self.primary.name}: a new chip process is up, it is asked again', file=sys.stderr, flush=True)
        return self._failed

    @failed.setter
    def failed(self, value):
        self._failed = bool(value)
        self._failed_in = self._generation() if value else None

    @property
    def name(self):
        return self.spare.name + ' (UGen300 failed)' if self.failed else self.primary.name

    def __call__(self, bgr):
        if not self.failed:
            try:
                out = self.primary(bgr)
                self.errors = 0
                self.served = self.primary.name
                return out
            except Exception as exc:
                from . import is_timeout
                if is_timeout(exc):  # busy (speech holds the device) or HailoRT's own timeout: CPU this once
                    self.busy += 1
                    why = getattr(self.primary, 'off_reason', None)
                    word = (why() if callable(why) else None) or 'busy'
                    self.served = self.spare.name + ' (UGen300 ' + word + ')'
                    return self.spare(bgr)
                if isinstance(exc, DeviceGone) or 'released' in str(exc):
                    self.failed = True
                    self.served = self.spare.name + ' (UGen300 failed)'
                    return self.spare(bgr)
                self.errors += 1
                print(f'camera on UGen300 failed {self.errors}/{self.max_errors}: {exc!r}', file=sys.stderr, flush=True)
                if self.errors >= self.max_errors:
                    self.failed = True
        self.served = self.spare.name + (' (UGen300 failed)' if self.failed else ' (UGen300 error)')
        return self.spare(bgr)


def overlap_check(backend, det, frame=None, budget_s=0.9, turns=3, max_s=30.0, frames=5, speech=None):
    """Start-up decision for the chip detector's lock mode (server --camera-lock auto), made on the chip itself.

    Scheduler mode is what a live count during a vote needs while someone speaks: the detector keeps only its own
    lock and HailoRT's round-robin scheduler interleaves its frames with the GenAI calls. This check times whole
    counts (people re-found in each of `frames` frames, as RoomCounter.count does with this in-process detector) while the classifier
    answers its self-test replies AND while the speech HEF hears a Mandarin clip (`speech`: float32 16 kHz samples).
    It passes when every count's work (detector and card colours) came back within budget_s (0.9 s, so a count with its
    ~0.6 s of capture stays within 1.5 s, the app's counting pace) and the labels are unchanged; otherwise the detector keeps
    the shared lock, where a count waits for the device or goes to the CPU spare and says so."""
    from .hailo import SELF_TEST
    if getattr(backend, 'llm', None) is None:
        return {'mode': det.lock_mode, 'skipped': 'classifier runs on the host CPU: nothing to overlap with'}
    frame = frame if frame is not None else np.clip(np.random.default_rng(1).normal(115, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
    old, det.lock_mode = det.lock_mode, 'scheduler'
    counts, labels, error = [], [], None

    def one_count():  # a real count on the chip: people re-found in every frame (tiles), cards read, `frames` frames
        t0 = time.perf_counter()
        for _ in range(frames):
            count_frame(frame, det)
        return time.perf_counter() - t0

    def during(call):
        got = {}

        def run():
            try:
                got['out'] = call()
            except Exception as exc:
                got['error'] = repr(exc)[:200]
        th = threading.Thread(target=run, daemon=True)
        t_start = time.perf_counter()
        th.start()
        while th.is_alive() and time.perf_counter() - t_start < max_s:
            counts.append(one_count())
        th.join(timeout=max_s)
        return got
    try:
        det(frame)  # warm
        for text, expect in SELF_TEST[:turns]:
            got = during(lambda: backend.raw_intent(text))
            if 'error' in got:
                error = got['error']
                break
            labels.append(got.get('out') == expect)
        if error is None and speech is not None and getattr(backend, 'stt', None) is not None:
            got = during(lambda: backend.transcribe_samples(speech, 'zh'))
            error = got.get('error')
    except Exception as exc:
        error = repr(exc)[:200]
    ok = error is None and bool(counts) and bool(labels) and all(labels) and max(counts) <= budget_s
    det.lock_mode = 'scheduler' if ok else old
    out = {'mode': det.lock_mode, 'counts': len(counts), 'frames_per_count': frames, 'labels_unchanged': bool(labels) and all(labels),
           'budget_s_per_count': budget_s, 'speech_window_checked': speech is not None}
    if counts:
        c = sorted(counts)
        out.update(count_median_s=round(statistics.median(c), 3), count_max_s=round(c[-1], 3))
    if error:
        out['error'] = error
    return out


# ---------- cards ----------
def card_blobs(bgr):
    """Card-like patches per colour: [(colour, cx, cy, w, h, area)]."""
    cv2 = _cv2()
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(cv2.GaussianBlur(bgr, (3, 3), 0), cv2.COLOR_BGR2HSV)
    fill, clean = np.ones((5, 5), np.uint8), np.ones((3, 3), np.uint8)
    min_area, max_area = h * w * 0.0002, h * w * 0.08
    out = []
    for colour, ranges in HSV.items():
        mask = np.zeros((h, w), np.uint8)
        for lo, hi in ranges:
            mask |= cv2.inRange(hsv, lo, hi)
        # close first: the white symbol and print texture must not split a small card
        mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, fill), cv2.MORPH_OPEN, clean)
        for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            area = cv2.contourArea(c)
            if not min_area <= area <= max_area:
                continue
            (cx, cy), (rw, rh), _ = cv2.minAreaRect(c)
            if rw * rh == 0 or area / (rw * rh) < 0.6 or not 0.33 <= rw / rh <= 3.0:
                continue  # cards are solid rectangles; clothes folds and stage lights are not
            out.append((colour, float(cx), float(cy), float(rw), float(rh), float(area)))
    return out


def _iou(a, b):
    ax1, ay1, ax2, ay2 = a[1] - a[3] / 2, a[2] - a[4] / 2, a[1] + a[3] / 2, a[2] + a[4] / 2
    bx1, by1, bx2, by2 = b[1] - b[3] / 2, b[2] - b[4] / 2, b[1] + b[3] / 2, b[2] + b[4] / 2
    iw, ih = max(0.0, min(ax2, bx2) - max(ax1, bx1)), max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    return inter / (a[3] * a[4] + b[3] * b[4] - inter + 1e-6)


def drop_static(blobs, static):
    """Remove patches that were already there before the vote: posters, a red jacket, the TV frame.
    Same colour, same place and size; a card raised near a green shirt is still a card."""
    if not static:
        return blobs
    return [b for b in blobs if not any(s[0] == b[0] and _iou(b, s) > 0.3 for s in static)]


def assign(people, blobs, static=None):
    """Count raised cards: one per detected person (the card closest to their shoulder line, held above it).

    With a pre-vote baseline (static), card-sized patches that appeared since the baseline and are
    not on a detected person's body also count: people at the back are often missed by the
    detector, and their card is all that is needed.
    """
    blobs = drop_static(blobs, static)
    pairs = []
    for k, (colour, cx, cy, cw, ch, area) in enumerate(blobs):
        for i, (x1, y1, x2, y2, _) in enumerate(people):
            bw, bh = x2 - x1, y2 - y1
            if not (x1 - 0.6 * bw <= cx <= x2 + 0.6 * bw and y1 - 1.2 * bh <= cy <= y1 + 0.42 * bh):
                continue  # held up: above the shoulder line, within arm's reach
            if not 0.012 * bw * bh <= area <= 0.6 * bw * bh:  # lips and badges too small; walls, banners too big
                continue
            pairs.append((abs(cx - (x1 + x2) / 2) / bw + abs(cy - y1) / bh, k, i))
    best, taken = {}, set()
    for cost, k, i in sorted(pairs):  # closest pairs first; one card per person, one person per card
        if i in best or k in taken:
            continue
        best[i] = (blobs[k][0], k)
        taken.add(k)
    used = {k for _, k in best.values()}
    counts = {c: 0 for c in COLOURS}
    for colour, _ in best.values():
        counts[colour] += 1
    if static is not None:
        sizes = [blobs[k][5] for k in used]
        lo, hi = (0.4 * np.median(sizes), 2.5 * np.median(sizes)) if sizes else (0, float('inf'))
        for k, (colour, cx, cy, cw, ch, area) in enumerate(blobs):
            if k in used or not lo <= area <= hi:
                continue
            on_body = any(x1 <= cx <= x2 and y1 + 0.42 * (y2 - y1) < cy <= y2 for x1, y1, x2, y2, _ in people)
            near_card = any(abs(cx - blobs[j][1]) < max(cw, blobs[j][3]) and abs(cy - blobs[j][2]) < max(ch, blobs[j][4])
                            for j in used)  # the same card split in two, or the one a person already holds
            if not on_body and not near_card:
                counts[colour] += 1
                used.add(k)
    return counts


def tiles(bgr):
    """Whole frame plus two overlapping halves, so people at the back of the room are not too small."""
    h, w = bgr.shape[:2]
    if w < 1.3 * h:
        return [(bgr, 0)]
    tw = min(w, int(h * 1.1))
    return [(bgr, 0), (bgr[:, :tw], 0), (bgr[:, w - tw:], w - tw)]


def served_where(detector):
    """'chip' if the detector's last call ran on the UGen300, else 'cpu' (for /api/health job_ms)."""
    if isinstance(detector, FallbackDetector):
        return 'chip' if not detector.failed and detector.served == detector.primary.name else 'cpu'
    return 'chip' if 'Hailo-10H' in str(getattr(detector, 'name', '')) else 'cpu'


def find_people(bgr, detector):
    from .common import JOBS
    cv2 = _cv2()
    boxes = []
    for img, dx in tiles(bgr):
        t = time.perf_counter()
        b = detector(img)
        JOBS.add('people', (time.perf_counter() - t) * 1000, served_where(detector))
        if len(b):
            b = b.copy()
            b[:, [0, 2]] += dx
            boxes.append(b)
    if not boxes:
        return np.zeros((0, 5), np.float32)
    b = np.concatenate(boxes)
    idx = np.array(cv2.dnn.NMSBoxes([[float(x[0]), float(x[1]), float(x[2] - x[0]), float(x[3] - x[1])] for x in b],
                                    b[:, 4].tolist(), PERSON_CONF, 0.45)).reshape(-1)
    b = b[idx]
    # a half-body box from a tile inside a whole-body box from the full frame is the same person
    keep = []
    for i, (x1, y1, x2, y2, _) in enumerate(b):
        inner = any(j != i and x1 >= b[j][0] - 4 and y1 >= b[j][1] - 4 and x2 <= b[j][2] + 4 and y2 <= b[j][3] + 4
                    and (x2 - x1) * (y2 - y1) < 0.8 * (b[j][2] - b[j][0]) * (b[j][3] - b[j][1]) for j in range(len(b)))
        if not inner:
            keep.append(i)
    return b[keep]


def people_in(bgr, detector):
    """People are found on a 1280-wide copy (speed); boxes are returned in full-frame pixels."""
    h, w = bgr.shape[:2]
    if w <= 1280:
        return find_people(bgr, detector)
    s = 1280 / w
    people = find_people(_cv2().resize(bgr, (1280, int(h * s)), interpolation=_cv2().INTER_AREA), detector)
    people[:, :4] /= s
    return people


def count_frame(bgr, detector, static=None, people=None, cards=None):
    """Cards are read at full resolution (small cards). people: boxes already found in this count.
    cards: the v2 card finder (card_v2.CardFinder, the default), or None = the colour patches (v1)."""
    t = time.perf_counter()
    if people is None:
        people = people_in(bgr, detector)
    counts = assign(people, card_blobs(bgr) if cards is None else cards(bgr), static)
    counts['people'] = int(len(people))
    counts['ms'] = round((time.perf_counter() - t) * 1000)
    return counts


def median_counts(per_frame):
    """The count of a vote: the median over the frames read. With an even number of frames (v2 may stop after 2 or 4)
    the median can end in .5; it is rounded half up, as the page rounds (int() cut it down: 1 and 2 cards gave 1)."""
    keys = COLOURS + ('people',)
    out = {k: int(np.floor(np.median([f[k] for f in per_frame]) + 0.5)) for k in keys}
    out['ms_per_frame'] = int(np.floor(np.median([f['ms'] for f in per_frame]) + 0.5))
    out['frames'] = len(per_frame)
    return out


# ---------- camera ----------
def card_model():
    """'v2' (the trained card detector, the default since 12-05) or 'v1' (colour patches): ROBINSAVE_CARD_MODEL."""
    return 'v1' if os.environ.get('ROBINSAVE_CARD_MODEL', 'v2').strip().lower() == 'v1' else 'v2'


CARD_V2_ERROR = None  # why v2 was asked for and v1 is counting instead (card_finder); /api/health room_cards.fallback


def card_finder():
    """The trained card detector (v2, default), on the CPU until the server adds the UGen300. None for the v1 colour
    patches: when ROBINSAVE_CARD_MODEL=v1, or when v2's files are missing. The second case is not silent: the reason
    is kept in CARD_V2_ERROR, RoomCounter.cards_state() reports it and the stage screen's jobs panel shows it."""
    global CARD_V2_ERROR
    CARD_V2_ERROR = None
    if card_model() != 'v2':
        return None
    try:
        from . import card_v2
        return card_v2.load()
    except Exception as exc:
        CARD_V2_ERROR = repr(exc)[:160]
        print('Card model v2 not loaded, cards stay on v1: ' + repr(exc), file=sys.stderr, flush=True)
        return None


def imread(path):
    """cv2.imread cannot open non-ASCII paths on Windows (a project folder with a Chinese name, for example)."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return _cv2().imdecode(data, _cv2().IMREAD_COLOR) if data.size else None



class RoomCounter:
    """Opens the camera for a count and keeps it open while a vote is counted (the page counts again within 1.5 s);
    3 s after the last count it is released. Frames stay in memory and are dropped after each count."""

    BASELINE_TTL_S = 15 * 60

    def __init__(self, camera=0, detector=None, frames=5, image=None, cards=None, image_frames=1):
        self.camera, self.frames = camera, frames
        # still images: frames per count (1 = the demo's one photo a count; burn-ins pass 5, like the camera, in turn)
        self.image_frames = max(1, int(image_frames or 1))
        self.cards_by = {}  # who read the cards of each count this session (chip / CPU and why), for /api/health
        # demo/test: still images instead of a camera, used in turn (one per count)
        self.images = [x for x in (image.split(',') if isinstance(image, str) else (image or [])) if str(x).strip()] \
            if image and not isinstance(image, Path) else ([image] if image else [])
        self.image, self.next_image = bool(self.images), 0
        self.detector = detector or CpuPersonDetector()
        self.cards = card_finder() if cards is None else (cards or None)  # None: v1 colour patches
        self.cards_fallback = CARD_V2_ERROR if cards is None and self.cards is None else None  # v2 was wanted, v1 counts
        self.lock = threading.Lock()
        self.static, self.static_at = None, 0.0
        self.cap, self._close_timer = None, None  # the capture stays open between counts while a vote is live

    def _grab(self):
        cv2 = _cv2()
        if self.image:  # demo/test: still images instead of a camera, in turn
            shots = []
            for k in range(self.image_frames):
                img = imread(self.images[self.next_image % len(self.images)])
                self.next_image += 1
                if img is None:
                    raise RuntimeError('room image not readable')
                shots.append(img)
                if k + 1 < self.image_frames:
                    time.sleep(0.12)  # the camera's pace between frames (_grab below)
            return shots
        if self._close_timer is not None:
            self._close_timer.cancel()
        cap = self.cap
        if cap is None or not cap.isOpened():
            api = cv2.CAP_DSHOW if sys.platform == 'win32' else cv2.CAP_V4L2
            cap = cv2.VideoCapture(int(self.camera), api)
            if not cap.isOpened():
                raise RuntimeError('camera not available')
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)  # a 1080p webcam: an A5 card stays >= 30 px up to ~8 m
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
            for _ in range(6):  # let auto-exposure settle, once per opening
                cap.read()
            self.cap = cap
        try:
            shots = []
            for _ in range(self.frames):
                ok, f = cap.read()
                if ok:
                    shots.append(f)
                time.sleep(0.12)
            if not shots:
                self._close_now()
                raise RuntimeError('camera returned no frames')
            return shots
        finally:  # a live vote counts again within 1.5 s: keep the capture open, close it 3 s after the last count
            self._close_timer = threading.Timer(3.0, self._close)
            self._close_timer.daemon = True
            self._close_timer.start()

    def _close_now(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

    def _close(self):
        with self.lock:
            self._close_now()

    def every_frame(self):
        """People are re-found in every frame only with the in-process chip detector (HailoPersonDetector, one-process
        --backend hailo), while it is serving and not the CPU spare. In split C, the default, the camera is on the
        chip child (chip_process.ChipDetector), which has no `live`: people are found once a count, on the chip, and
        the cards are read in every frame. Every split-C count time in evaluation/results was measured that way
        (tw_second_ear_arms_count_split_ux310uq.json, the burn-ins), so ChipDetector deliberately stays without it:
        five person passes a count would also hold the chip five times as long against the second ear and Dolphin."""
        d = self.detector
        return (isinstance(d, FallbackDetector) and not d.failed and getattr(d.primary, 'live', False)
                and not cpu_this_once(d.served))

    def card_frames(self, frames):
        """v2 only. On the UGen300 every frame is read; on the CPU one frame costs about nine network passes, so a
        count reads the middle frame only (ROBINSAVE_CARD_FRAMES overrides both)."""
        n = int(os.environ.get('ROBINSAVE_CARD_FRAMES') or (len(frames) if self.cards.on_chip() else 1))
        if n >= len(frames):
            return frames
        mid = len(frames) // 2
        return frames[max(0, mid - n // 2):][:max(1, n)]

    def enough_cards(self, done, t0, n):
        """v2: stop reading frames now? After a frame the CPU read (the chip was busy, hot, restarting or failed): the
        median of what is there, never a second CPU frame (~1.2-2 s each on the notebook). On the chip: when one more
        frame would pass CARD_BUDGET_S. ROBINSAVE_CARD_FRAMES=n: exactly n frames, no budget."""
        if done >= n or os.environ.get('ROBINSAVE_CARD_FRAMES'):
            return False
        if not self.cards.on_chip():
            return True
        spent = time.perf_counter() - t0
        return spent + spent / done > CARD_BUDGET_S

    def cards_state(self):
        """For /api/health: which card finder is on, who read the last count's cards, and the session's tally.
        on_chip_now: the card model is on the chip and the chip is up now; last_count_on_chip: that, and the last frame
        was read on the chip too (a count the CPU took because the chip was busy, out or restarting makes it false)."""
        if self.cards is None:
            # v1 never runs on the chip. `fallback` is there when v2 was asked for and could not be loaded.
            out = {'model': 'v1 colour patches', 'reads_on': 'host CPU (colour rules, no model)', 'counts_by': dict(self.cards_by)}
            if self.cards_fallback:
                out['fallback'] = 'v2 not loaded: ' + self.cards_fallback
            return out
        d = self.cards.detector
        return {'model': 'v2', 'finder': self.cards.name, 'on_chip_now': self.cards.chip_ready(), 'last_count_on_chip': self.cards.on_chip(),
                'chip_failed_for_good': bool(getattr(d, 'failed', False)), 'last_served_by': getattr(d, 'served', None),
                'counts_by': dict(self.cards_by), 'budget_s': CARD_BUDGET_S}

    def release(self):
        if self._close_timer is not None:
            self._close_timer.cancel()
        self._close()

    def baseline(self):
        """Before a vote (call start): remember where coloured patches already are. Positions only."""
        if self.image:  # a still image has no "before"; a baseline from it would hide every card
            return {'static_patches': 0, 'skipped': 'still image'}
        with self.lock:
            frames = self._grab()
            if self.cards is not None:  # v2: what the card detector already sees before the vote
                frames, static, t0 = self.card_frames(frames), [], time.perf_counter()
                for i, f in enumerate(frames):
                    static += self.cards(f)
                    if self.enough_cards(i + 1, t0, len(frames)):
                        break
                self.static = static
            else:
                self.static = [b for f in frames for b in card_blobs(f)]
            self.static_at = time.time()
            del frames
        return {'static_patches': len(self.static)}

    def count(self):
        t_call = time.perf_counter()
        with self.lock:
            t_locked = time.perf_counter()
            static = self.static if time.time() - self.static_at < self.BASELINE_TTL_S else None
            frames = self._grab()
            t_grabbed = time.perf_counter()
            if self.cards is not None:
                frames = self.card_frames(frames)
            every, per, people, served, t0 = self.every_frame(), [], None, [], time.perf_counter()
            if not every:  # the CPU, and the chip child in split C: find people once (3 detector passes, not 15), then read the cards in every frame
                people = people_in(frames[len(frames) // 2], self.detector)
            for i, f in enumerate(frames):
                found = people
                if every:  # the in-process chip detector: re-find people in every frame (people lean, stand, arrive)
                    found = people if people is not None else people_in(f, self.detector)
                    if people is None and not self.every_frame():
                        people = found  # the chip was busy for this frame: the CPU spare found them, reuse that (find-once)
                per.append(count_frame(f, self.detector, static, found, self.cards))
                if self.cards is not None:
                    served.append(self.cards.served)
                    if self.enough_cards(i + 1, t0, len(frames)):  # v2: median of the frames read so far
                        break
            result = median_counts(per)
            t_read = time.perf_counter() - t0
            del frames  # nothing is kept
        # 12-04: where one count's time goes (so the total can be explained part by part). lock_wait: another
        # count or baseline held the camera; grab: camera frames; models: people + cards in count_frame, summed over
        # the frames read; between_frames: the rest of the read loop.
        models = sum(f['ms'] for f in per)
        result['split_ms'] = {'lock_wait': round((t_locked - t_call) * 1000), 'grab': round((t_grabbed - t_locked) * 1000),
                              'models': models, 'between_frames': max(0, round(t_read * 1000) - models)}
        result['detector'] = self.detector.name
        result['served_by'] = getattr(self.detector, 'served', None) or self.detector.name  # chip, or CPU and why
        result['baseline'] = static is not None
        if self.cards is not None:
            result['cards'] = 'v2: ' + self.cards.served
            by = [card_label(s) for s in served]
            # the count's card reader: the chip only if it read every frame; else the CPU and why
            result['cards_by'] = next((b for b in by if b != 'chip'), by[0] if by else None)
        else:
            # v1: colour rules on the host CPU, whoever found the people. Without this the stage screen read
            # served_by (the person detector, on the chip) and said the UGen300 was counting the cards.
            result['cards'] = 'v1: colour rules'
            result['cards_by'] = 'cpu (colour rules)'
        self.cards_by[result['cards_by']] = self.cards_by.get(result['cards_by'], 0) + 1
        return result


def card_label(served):
    """Who read the cards, in short: chip / cpu (chip busy | unplugged | restarting | hot | failed | error) / cpu."""
    s = str(served or '')
    for word in OFF_WORDS + ('failed', 'error'):
        if '(UGen300 ' + word in s:
            return f'cpu (chip {word})'
    return 'chip' if 'Hailo-10H' in s else 'cpu'


def available():
    try:
        _cv2()
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return ONNX.exists()


if __name__ == '__main__':  # python -m backends.room photo.jpg [...]: counts only, nothing saved
    det = CpuPersonDetector()
    for p in sys.argv[1:]:
        print(Path(p).name, count_frame(imread(p), det))
