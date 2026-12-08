"""Card detector v2 (the default since 12-05; ROBINSAVE_CARD_MODEL=v1 goes back to the colour patches, room.card_blobs).

A YOLOX-Tiny trained to find raised red / yellow / green cards (base weights Apache-2.0; trained only on
CC BY / CC BY-SA / public-domain photos and our own synthetic cards: the "final_free" model). Its boxes take the
place of v1's colour patches inside the product's own rules (room.assign, unchanged): a card counts above a detected
person's shoulders, one card per person; with a pre-vote baseline, new card-sized boxes off the body count too and
boxes that were already there are dropped. The volunteer still confirms every vote.

Per frame (the frozen settings of the desktop study, work/room_counter_v2/results/v2_config_frozen.json):
the frame is brought to 1920 px wide, cut into 640x640 tiles (128 px overlap) and seen once more as a whole,
letterboxed into 640. A tile box cut by an inner tile edge is dropped (the neighbour sees it whole); the whole-frame
pass only adds boxes of 100 px or more. Class-agnostic NMS (0.45) merges the rest; a box counts from score 0.4.

Input of the network: BGR uint8 0-255, NOT normalised and NOT swapped to RGB (as trained), on both paths.
  CPU: card_yolox_tiny_640.onnx (raw heads, decoded here) on onnxruntime.
  UGen300: card_yolox_tiny_640.hef; the HEF ends in HailoRT's YOLOX NMS by class (3 classes, score 0.05, IoU 0.45),
  read like the person model. The host feeds the same BGR tiles; there is no channel swap in the HEF.
Files: planb_hef/card_v2/ (the card pack; not in git, see the README for where it comes from), or ROBINSAVE_CARD_DIR.
Where it runs: in-process HailoBackend: HailoCardDetector on the station's VDevice (server.py). Split C (the shipped
station, the default): the chip child loads this HEF next to the person detector and the Taiwanese encoder,
and the parent reads it through chip_process.ChipCardDetector, one chunk of tiles a call (ROBINSAVE_CARD_CHUNK, 12-04),
below speech. Both with the CPU ONNX as
the spare (room.FallbackDetector); a count reads about 3 frames on the chip (room.CARD_BUDGET_S), 1 on the CPU.
"""
import os
import sys
import time
from pathlib import Path

import numpy as np

from . import room

DIR = Path(os.environ.get('ROBINSAVE_CARD_DIR') or room.ROOT / 'planb_hef' / 'card_v2')
HEF = DIR / 'card_yolox_tiny_640.hef'
ONNX = DIR / 'card_yolox_tiny_640.onnx'
SIZE = 640
CFG = {'to_width': 1920, 'overlap': 128, 'whole': True, 'whole_min': 100, 'nms': 0.45, 'conf': 0.4, 'low': 0.05}


def _starts(n, overlap):
    if n <= SIZE:
        return [0]
    return sorted(set(list(range(0, n - SIZE, SIZE - overlap)) + [n - SIZE]))


def cut(bgr, cfg=CFG):
    """Frame -> (tiles uint8 BGR 640x640, meta [(x0, y0, ratio, is_tile)], (W, H) of the scaled frame, scale)."""
    cv2 = room._cv2()
    h0, w0 = bgr.shape[:2]
    f = 1.0
    if cfg['to_width'] and w0 != cfg['to_width']:
        f = cfg['to_width'] / w0
        bgr = cv2.resize(bgr, (cfg['to_width'], round(h0 * f)), interpolation=cv2.INTER_CUBIC if f > 1 else cv2.INTER_AREA)
    h, w = bgr.shape[:2]
    tiles, meta = [], []
    if max(h, w) > SIZE:
        for y in _starts(h, cfg['overlap']):
            for x in _starts(w, cfg['overlap']):
                t = bgr[y:y + SIZE, x:x + SIZE]
                if t.shape[0] < SIZE or t.shape[1] < SIZE:
                    t = cv2.copyMakeBorder(t, 0, SIZE - t.shape[0], 0, SIZE - t.shape[1], cv2.BORDER_CONSTANT, value=(114, 114, 114))
                tiles.append(np.ascontiguousarray(t))
                meta.append((x, y, 1.0, True))
    if cfg['whole'] or not tiles:
        r = min(SIZE / h, SIZE / w)
        whole = np.full((SIZE, SIZE, 3), 114, np.uint8)
        rs = cv2.resize(bgr, (int(w * r), int(h * r)), interpolation=cv2.INTER_AREA if r < 1 else cv2.INTER_LINEAR)
        whole[:rs.shape[0], :rs.shape[1]] = rs
        tiles.append(whole)
        meta.append((0, 0, r, False))
    return tiles, meta, (w, h), f


_GRID = []


def _grid():
    if not _GRID:
        g, st = [], []
        for s in (8, 16, 32):
            n = SIZE // s
            xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            g.append(np.stack((xv, yv), 2).reshape(-1, 2))
            st.append(np.full((n * n, 1), s))
        _GRID.extend([np.concatenate(g).astype(np.float32), np.concatenate(st).astype(np.float32)])
    return _GRID


def raw_boxes(p, low=CFG['low']):
    """Raw YOLOX heads of one tile (8400 x 8: x, y, w, h, objectness, 3 classes) -> [x1, y1, x2, y2, score, class] in tile pixels."""
    g, st = _grid()
    p = np.asarray(p, np.float32).reshape(-1, 8)
    cls = p[:, 5:].argmax(1)
    sc = p[:, 4] * p[np.arange(len(p)), 5 + cls]
    k = sc >= low
    p, cls, sc = p[k], cls[k], sc[k]
    xy = (p[:, :2] + g[k]) * st[k]
    wh = np.exp(p[:, 2:4]) * st[k]
    return np.concatenate([xy - wh / 2, xy + wh / 2, sc[:, None], cls[:, None]], 1).astype(np.float32)


def nms_boxes(detections, low=CFG['low']):
    """HailoRT NMS-by-class result of one tile (a list per class of [y1, x1, y2, x2, score], normalised to the 640 input)
    -> [x1, y1, x2, y2, score, class] in tile pixels."""
    out = []
    for c in range(len(room.COLOURS)):
        d = np.asarray(detections[c] if len(detections) > c else [], np.float32).reshape(-1, 5)
        d = d[d[:, 4] >= low]
        if len(d):
            out.append(np.stack([d[:, 1] * SIZE, d[:, 0] * SIZE, d[:, 3] * SIZE, d[:, 2] * SIZE, d[:, 4], np.full(len(d), c, np.float32)], 1))
    return np.concatenate(out).astype(np.float32) if out else np.zeros((0, 6), np.float32)


def _nms(boxes, thr):
    if not len(boxes):
        return boxes
    boxes = boxes[np.argsort(-boxes[:, 4], kind='stable')]
    area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    alive, keep = np.ones(len(boxes), bool), []
    for i in range(len(boxes)):
        if not alive[i]:
            continue
        keep.append(i)
        xx1, yy1 = np.maximum(boxes[i, 0], boxes[i + 1:, 0]), np.maximum(boxes[i, 1], boxes[i + 1:, 1])
        xx2, yy2 = np.minimum(boxes[i, 2], boxes[i + 1:, 2]), np.minimum(boxes[i, 3], boxes[i + 1:, 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        alive[i + 1:] &= ~(inter / (area[i] + area[i + 1:] - inter + 1e-6) > thr)
    return boxes[keep]


def merge(per_tile, meta, size, f, cfg=CFG):
    """Boxes of every tile (tile pixels) -> boxes [x1, y1, x2, y2, score, class] in the original frame's pixels."""
    w, h = size
    any_tile = any(m[3] for m in meta)
    boxes = []
    for b, (x0, y0, r, is_tile) in zip(per_tile, meta):
        b = np.asarray(b, np.float64).reshape(-1, 6)
        if is_tile:
            e = 3  # cut by an inner tile edge: the neighbouring tile or the whole-frame pass has it whole
            cut_ = ((b[:, 0] < e) & (x0 > 0)) | ((b[:, 1] < e) & (y0 > 0)) | ((b[:, 2] > SIZE - e) & (x0 + SIZE < w)) | ((b[:, 3] > SIZE - e) & (y0 + SIZE < h))
            b = b[~cut_]
        b = b.copy()
        b[:, :4] = b[:, :4] / r + np.array([x0, y0, x0, y0])
        if not is_tile and cfg['whole_min'] and any_tile:  # the whole-frame pass only adds cards too large for a tile
            b = b[np.maximum(b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]) >= cfg['whole_min']]
        boxes.append(b)
    boxes = np.concatenate(boxes) if boxes else np.zeros((0, 6))
    boxes[:, [0, 2]] = np.clip(boxes[:, [0, 2]], 0, w)
    boxes[:, [1, 3]] = np.clip(boxes[:, [1, 3]], 0, h)
    boxes = _nms(boxes, cfg['nms'])
    boxes[:, :4] /= f
    return boxes


def blobs(boxes, conf=CFG['conf']):
    """Boxes from score `conf` up, in the shape room.assign reads: [(colour, cx, cy, w, h, area)]."""
    return [(room.COLOURS[int(b[5])], float((b[0] + b[2]) / 2), float((b[1] + b[3]) / 2), float(b[2] - b[0]), float(b[3] - b[1]),
             float((b[2] - b[0]) * (b[3] - b[1]))) for b in boxes if b[4] >= conf]


class CpuCardDetector:
    """The spare, and the path without a UGen300: the float ONNX on onnxruntime (about 9 passes for a 1080p frame)."""
    name = 'card YOLOX-Tiny v2 (CPU, onnxruntime)'

    def __init__(self, threads=2, onnx=None, gpu=None):
        self.sess, where = room.ort_session(onnx or ONNX, threads, gpu)  # gpu: DirectML device id (benchmarks only)
        if gpu is not None:
            self.name = f'card YOLOX-Tiny v2 ({where})'
        self.input = self.sess.get_inputs()[0].name
        self.passes = 0

    def tile(self, bgr640):
        x = np.ascontiguousarray(bgr640.transpose(2, 0, 1)[None].astype(np.float32))  # BGR, 0-255, as trained
        return raw_boxes(self.sess.run(None, {self.input: x})[0][0])

    def __call__(self, bgr):
        tiles, meta, size, f = cut(bgr)
        self.passes = len(tiles)
        return merge([self.tile(t) for t in tiles], meta, size, f)


def chunk_setting():
    """Tiles sent to the chip together (ROBINSAVE_CARD_CHUNK, default 1: one tile a run, as in the 8-hour burn-in).
    In the chip child (split C) it is also how many tiles one parent call carries, so a speech call waits for one chunk
    at most. 12-04 (UX310UQ, card_batch_bench_ux310uq.json): on the chip alone 9 tiles a run (batch 3) is fastest, 71 vs 163 ms a frame, but
    in the station the gain does not show: 10-min runs of chunk 1 / 3 / 9 were within 0.3 s (turn median 1.54 / 1.51 /
    1.40 s, host CPU 18-20%, 96-97% of counts on the chip); an earlier 5-min run that made chunk 9 look slower did not
    repeat. The default stays 1, the setting of the 8-hour burn-in."""
    try:
        return max(1, int(os.environ.get('ROBINSAVE_CARD_CHUNK') or 1))
    except ValueError:
        return 1


def batch_setting():
    """The card model's InferModel batch size (ROBINSAVE_CARD_BATCH, default 1, the HEF's own). With HailoRT's scheduler
    it is the burst size: frames the device runs before it may switch to another model."""
    try:
        return max(1, int(os.environ.get('ROBINSAVE_CARD_BATCH') or 1))
    except ValueError:
        return 1


class HailoCardDetector(room.HailoPersonDetector):
    """UGen300 path: card_yolox_tiny_640.hef next to the other models, with the person detector's device sharing,
    lock modes and release rules (room.HailoPersonDetector). One frame = its tiles inside a single device turn; a busy
    device sends the whole frame to the CPU spare (FallbackDetector).
    12-04: the tiles can go to the chip in chunks (chunk_setting; the default is 1, one tile a run): one ConfiguredInferModel.run() with a list
    of bindings, one per tile. HailoRT 5.3 queues every binding as its own frame (ConfiguredInferModel::run_async over
    the list), so the transfer of one tile overlaps the inference of the next instead of a USB round trip per tile.
    Each binding keeps its own output buffer: the boxes are the per-tile ones. A chunk never exceeds the model's async
    queue (get_async_queue_size); a chunked run the device refuses (not a timeout, not a lost stick) turns chunking off
    for this detector and that chunk is re-read tile by tile (chunk_error says why).
    Status: contract-tested with a stub of the InferModel API; per tile ran on a UGen300 (12-03, ~17 ms a pass);
    chunked: tools/card_v2_bench.py --chunks (tools/run_card_batch.ps1)."""
    name = 'card YOLOX-Tiny v2 (UGen300, Hailo-10H)'

    def __init__(self, backend=None, hef=None, timeout_ms=2000, wait_s=0.5, lock_mode='shared', chunk=None, batch_size=None):
        self.batch_size = max(1, int(batch_size or batch_setting()))
        super().__init__(backend=backend, hef=hef or HEF, timeout_ms=timeout_ms, wait_s=wait_s, lock_mode=lock_mode,
                         batch_size=self.batch_size)
        self.passes = self.runs = 0
        self.chunk_error = None  # why chunked runs were turned off for this detector
        self.queue_size = None
        try:
            self.queue_size = int(self.configured.get_async_queue_size())
        except Exception:
            pass  # an older pyHailoRT: no cap known
        self.chunk = self.capped(chunk or chunk_setting())

    def capped(self, n):
        """A chunk the async queue can hold (more frames than the queue = wait_for_async_ready times out)."""
        n = max(1, int(n))
        return min(n, self.queue_size) if self.queue_size else n

    def _run(self, tiles):
        """One run() for these tiles, one binding (and output buffer) each -> boxes per tile."""
        name, shape = self.model.output().name, self.model.output().shape
        bs = []
        for t in tiles:
            b = self.configured.create_bindings(output_buffers={name: np.empty(shape, dtype=np.float32)})
            b.input().set_buffer(np.ascontiguousarray(t))
            bs.append(b)
        if len(bs) > 1 and hasattr(self.configured, 'wait_for_async_ready'):
            self.configured.wait_for_async_ready(timeout_ms=self.timeout_ms, frames_count=len(bs))
        self.configured.run(bs, self.timeout_ms)
        self.runs += 1
        return [nms_boxes(b.output().get_buffer()) for b in bs]

    def tiles(self, tiles):
        """Tiles (BGR uint8 640x640) -> boxes per tile, in one device turn, `self.chunk` tiles a run."""
        from . import FATAL_WORDS, is_timeout
        out = []
        with self._turn():
            i = 0
            while i < len(tiles):
                part = tiles[i:i + self.chunk]
                if len(part) == 1:
                    out.extend(self._run(part))
                else:
                    try:
                        out.extend(self._run(part))
                    except Exception as exc:
                        if is_timeout(exc) or any(k in str(exc) for k in FATAL_WORDS):
                            raise  # busy, or the stick is gone: not a chunking problem
                        self.chunk, self.chunk_error = 1, repr(exc)[:300]
                        print(f'card chunks of {len(part)} refused, back to one tile a run: {exc!r}', file=sys.stderr, flush=True)
                        for t in part:
                            out.extend(self._run([t]))
                i += len(part)
        return out

    def __call__(self, bgr):
        if not self.live:
            raise room.DeviceGone('UGen300 released')
        tiles, meta, size, f = cut(bgr)
        self.passes = len(tiles)
        return merge(self.tiles(tiles), meta, size, f)


class CardFinder:
    """What RoomCounter uses in place of room.card_blobs with card model v2 (the default): frame -> card boxes as blobs."""

    def __init__(self, detector, conf=CFG['conf']):
        self.detector, self.conf = detector, conf

    @property
    def name(self):
        return self.detector.name

    @property
    def served(self):
        return getattr(self.detector, 'served', None) or self.detector.name

    def on_chip(self):
        """The next count is expected on the chip: the chip is up and the last frame was not read on the CPU for a
        passing reason (room.cpu_this_once). RoomCounter paces a count by it; /api/health reports it as last_count_on_chip."""
        d = self.detector
        if isinstance(d, room.FallbackDetector):
            return not d.failed and getattr(d.primary, 'live', False) and not room.cpu_this_once(d.served)
        return isinstance(d, HailoCardDetector) and d.live

    def chip_ready(self):
        """The card model is on the chip and the chip is up right now (not unplugged, restarting or hot), whoever read
        the last frame. /api/health's on_chip_now. 12-05 (stage rehearsal on the UX310UQ): after a pull the last count
        is always a CPU one, so on_chip() stayed false after the replug and the stage screen could not tell that the
        stick was back."""
        d = self.detector
        if isinstance(d, room.FallbackDetector):
            if d.failed:
                return False
            d = d.primary
        if not getattr(d, 'live', False):
            return False
        why = getattr(d, 'off_reason', None)
        return not (callable(why) and why())

    def use_chip(self, on_chip):
        """UGen300 first, the detector held so far (the CPU one) as the spare."""
        spare = self.detector.spare if isinstance(self.detector, room.FallbackDetector) else self.detector
        self.detector = room.FallbackDetector(on_chip, spare)

    def __call__(self, bgr):
        from .common import JOBS
        t = time.perf_counter()
        boxes = self.detector(bgr)
        JOBS.add('cards', (time.perf_counter() - t) * 1000, room.served_where(self.detector))
        return blobs(boxes, self.conf)


def available():
    try:
        room._cv2()
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return ONNX.exists()


def load(threads=2):
    """The CPU card finder (the UGen300 is added by the server once the device is up: CardFinder.use_chip)."""
    if not available():
        raise RuntimeError(f'card model v2 not found: {ONNX} (the card pack is a download of release v1.0 of this repository: docs/RELEASE_ASSETS.md; ROBINSAVE_CARD_DIR names another folder)')
    return CardFinder(CpuCardDetector(threads=threads))
