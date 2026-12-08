"""Run 19: the trained card detector (v2) on the UGen300 against the same network on the CPU.

    python tools/card_v2_bench.py [--n 20] [--engines chip,cpu] [--no-fetch]
    python tools/card_v2_bench.py --only-chunks --chunks 1,2,3,9 --batch-sizes 1,3 --out <json>   (run 26)

What it measures, on the chip (planb_hef/card_v2/card_yolox_tiny_640.hef) and on the CPU (the float ONNX,
onnxruntime, 2 threads), with the product's own code (backends/card_v2.py):
1. Speed: one 1920x1080 frame = 8 tiles + 1 whole-frame pass. ms a frame (median, p95), ms a pass, whole-machine
   CPU % back to back and at the web page's pace (one frame every 1.5 s for 30 s).
2. Accuracy on the held-out public photos whose licence lets us copy them (CC BY / CC BY-SA; the NC / ND ones stay
   on the desktop). They are downloaded from their source into ../card-photos (outside this repository,
   never committed) and counted two ways: 'v2' (every box from score 0.4, badge veto: the desktop study's primary
   rule) and 'in_v1_rules' (v2 boxes inside the product's person rule: what ROBINSAVE_CARD_MODEL=v2 does; still
   images, so no pre-vote baseline). The desktop's numbers for the same photos (float ONNX and the DFC's quantized
   emulation) are in evaluation/card_v2_heldout_manifest.json and are copied into the result for comparison.
3. Synthetic scenes (our card pasted next to people on docs/group_tv_room_count.jpg, tools/room_bench.py): the
   product rule without and with the pre-vote baseline. Flat pasted cards, no hands: a check that the chip and the
   CPU agree and that the baseline works, not an accuracy claim.
Writes evaluation/results/card_v2_bench.json (numbers only). Stop the station first: the chip must be free.
"""
import argparse
import hashlib
import json
import random
import statistics
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
from backends import card_v2, room  # noqa: E402

C = room.COLOURS
MANIFEST = ROOT / 'evaluation' / 'card_v2_heldout_manifest.json'
PHOTOS = ROOT.parent / 'card-photos'
OUT = ROOT / 'evaluation' / 'results' / 'card_v2_bench.json'
UA = 'room-card-bench/0.1 (offline research script)'
API = 'https://commons.wikimedia.org/w/api.php'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def get(url, tries=3):
    last = None
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=120) as r:
                return r.read()
        except Exception as exc:
            last = exc
            time.sleep(10 + 15 * k)
    raise last


def fetch(photo):
    """One licence-OK photo from its source, the way the desktop took it (Wikimedia's standard rendering, or the file)."""
    how = photo['download']
    url = how.get('url')
    if how['kind'] == 'commons_rendering':
        q = urllib.parse.urlencode({'action': 'query', 'titles': how['title'], 'prop': 'imageinfo', 'iiprop': 'url',
                                    'iiurlwidth': how['width'], 'format': 'json'})
        url = next(iter(json.loads(get(API + '?' + q))['query']['pages'].values()))['imageinfo'][0]['thumburl']
        time.sleep(1.5)
    data = get(url)
    time.sleep(3.0)  # be polite to the hosts
    return data


def photos(manifest, do_fetch):
    """[(row, image)] of the photos that are here; downloads the missing ones. Images never enter the repository."""
    PHOTOS.mkdir(exist_ok=True)
    got, notes = [], []
    for p in manifest['photos']:
        dst = PHOTOS / p['file']
        if not dst.exists() and do_fetch:
            try:
                data = fetch(p)
                if room._cv2().imdecode(np.frombuffer(data, np.uint8), 1) is None:
                    raise ValueError('not an image')
                dst.write_bytes(data)
            except Exception as exc:
                notes.append({'file': p['file'], 'error': repr(exc)[:160]})
                continue
        if not dst.exists():
            continue
        img = room.imread(dst)
        if img is None:
            notes.append({'file': p['file'], 'error': 'unreadable'})
            continue
        same = sha(dst) == p['sha256']
        if not same:
            notes.append({'file': p['file'], 'note': f'not the desktop\'s bytes ({img.shape[1]}x{img.shape[0]}, desktop {p["width"]}x{p["height"]})'})
        got.append((dict(p, same_bytes=same), img))
    return got, notes


def cam_view(img):
    h, w = img.shape[:2]
    return room._cv2().resize(img, (1920, round(1920 * h / w)), interpolation=room._cv2().INTER_AREA) if w > 1920 else img


def badge_veto(boxes, people):
    """The study's primary rule: drop a box on a detected person's torso that is badge-sized for that person."""
    if not len(boxes) or not len(people):
        return boxes
    cx, cy = (boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2
    area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    drop = np.zeros(len(boxes), bool)
    for x1, y1, x2, y2, _ in people:
        bw, bh = x2 - x1, y2 - y1
        drop |= (cx >= x1) & (cx <= x2) & (cy > y1 + 0.42 * bh) & (cy <= y2) & (area < 0.012 * bw * bh)
    return boxes[~drop]


def two_counts(boxes, people):
    b = badge_veto(boxes, people)
    b = b[b[:, 4] >= card_v2.CFG['conf']]
    got = room.assign(people, card_v2.blobs(boxes), None)
    return {'v2': {c: int((b[:, 5] == i).sum()) for i, c in enumerate(C)}, 'in_v1_rules': {c: int(got[c]) for c in C}}


def score(rows, key):
    """The arithmetic of the desktop study (work/room_counter_v2/code/common.py score, evalv2.py summary)."""
    main = [r for r in rows if r['set'] == 'main']
    zero = [r for r in rows if r['set'] == 'zero']
    raised = sum(sum(r['truth'].values()) for r in main)
    err = sum(abs(r[key][c] - r['truth'][c]) for r in main for c in C)
    majority = decisive = 0
    for r in main:
        tt = sorted(C, key=lambda c: -r['truth'][c])
        if r['truth'][tt[0]] == r['truth'][tt[1]]:
            continue
        decisive += 1
        gg = sorted(C, key=lambda c: -r[key][c])
        majority += r[key][gg[0]] > r[key][gg[1]] and gg[0] == tt[0]
    return {'photos': len(main), 'cards_raised_truth': raised, 'cards_reported': sum(sum(r[key].values()) for r in main),
            'cards_counted_right_pct': round(100 * (1 - err / max(1, raised)), 1),
            'photos_every_card_right': sum(all(r[key][c] == r['truth'][c] for c in C) for r in main),
            'majority_right': int(majority), 'photos_with_a_clear_majority': decisive,
            'cards_missed': sum(max(0, r['truth'][c] - r[key][c]) for r in main for c in C),
            'extra_cards': sum(max(0, r[key][c] - r['truth'][c]) for r in main for c in C),
            'should_be_0': {'photos': len(zero), 'cards_reported': sum(sum(r[key].values()) for r in zero),
                            'photos_with_any_card': sum(sum(r[key].values()) > 0 for r in zero)}}


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def speed(det, frame, n):
    import psutil
    for _ in range(3):
        det(frame)
    psutil.cpu_percent(None)
    ts, t0 = [], time.perf_counter()
    for _ in range(n):
        t = time.perf_counter()
        det(frame)
        ts.append((time.perf_counter() - t) * 1000)
    wall = time.perf_counter() - t0
    cpu = psutil.cpu_percent(None)
    tiles = card_v2.cut(frame)[0]
    one = []
    if hasattr(det, 'tile'):
        for _ in range(n):
            t = time.perf_counter()
            det.tile(tiles[0])
            one.append((time.perf_counter() - t) * 1000)
    else:
        for _ in range(n):
            t = time.perf_counter()
            det.tiles(tiles[:1])
            one.append((time.perf_counter() - t) * 1000)
    psutil.cpu_percent(None)
    end, paced = time.time() + 30, []
    while time.time() < end:  # the web page's pace: one frame every 1.5 s
        t = time.time()
        det(frame)
        paced.append((time.time() - t) * 1000)
        time.sleep(max(0.0, 1.5 - (time.time() - t)))
    return {'frame': f'{frame.shape[1]}x{frame.shape[0]}', 'network_passes_per_frame': det.passes,
            'frame_ms_median': round(statistics.median(ts), 1), 'frame_ms_p95': round(pct(ts, 0.95), 1),
            'frames_per_s': round(n / wall, 2), 'one_pass_ms_median': round(statistics.median(one), 1),
            'machine_cpu_pct_back_to_back': cpu, 'machine_cpu_pct_at_page_pace': psutil.cpu_percent(None),
            'frame_ms_median_at_page_pace': round(statistics.median(paced), 1),
            'five_frames_a_count_ms': round(5 * statistics.median(ts))}


def synthetic(dets, people_det, base, scenes=20):
    """Our card pasted next to detected people (room_bench.scene), the product rule without and with a baseline."""
    import room_bench
    cv2 = room._cv2()
    h, w = base.shape[:2]
    base = cv2.resize(base, (1280, int(1280 * h / w)))
    people = room.find_people(base, people_det)
    if len(people) < 2:
        return {'skipped': f'{len(people)} people found on the base photo'}
    rng = random.Random(7)
    made = [room_bench.scene(base, people, rng, clothes=t % 2 == 1, min_card=30) for t in range(scenes)]
    out = {'scenes': scenes, 'cards_raised': sum(sum(t.values()) for _, _, t in made), 'people_found': int(len(people)), 'engines': {}}
    seen = {}
    for name, det in dets.items():
        rows = []
        for before, img, truth in made:
            b0, b1 = card_v2.blobs(det(before)), card_v2.blobs(det(img))
            plain, based = room.assign(people, b1, None), room.assign(people, b1, b0)
            rows.append({'truth': truth, 'plain': {c: plain[c] for c in C}, 'baseline': {c: based[c] for c in C}, 'boxes_before': len(b0)})
        seen[name] = rows
        res = {}
        for key in ('plain', 'baseline'):
            raised = sum(sum(r['truth'].values()) for r in rows)
            err = sum(abs(r[key][c] - r['truth'][c]) for r in rows for c in C)
            res[key] = {'cards_counted_right_pct': round(100 * (1 - err / max(1, raised)), 1),
                        'scenes_exact': sum(all(r[key][c] == r['truth'][c] for c in C) for r in rows)}
        res['boxes_seen_before_the_vote'] = sum(r['boxes_before'] for r in rows)
        out['engines'][name] = res
    if len(seen) == 2:
        a, b = seen.values()
        out['scenes_where_chip_and_cpu_agree'] = {k: sum(x[k] == y[k] for x, y in zip(a, b)) for k in ('plain', 'baseline')}
    return out


TARGET_MS = 60.0  # run 26: one 1080p frame on the chip under ~60 ms (12-03: ~150-161 ms, 9 runs of one tile)


def _echo(conn):
    """Pipe child for pipe_cost: answers every list of tiles with one small box array per tile, like the chip child."""
    while True:
        msg = conn.recv()
        if msg is None:
            break
        conn.send([np.zeros((1, 6), np.float32) for _ in msg])


def pipe_cost(frame, chunks, n):
    """Parent <-> child pipe time alone (no chip) for a frame's tiles sent `c` tiles a call: what split C adds."""
    import multiprocessing as mp
    tiles = card_v2.cut(frame)[0]
    ctx = mp.get_context('spawn')
    a, b = ctx.Pipe()
    p = ctx.Process(target=_echo, args=(b,), daemon=True)
    p.start()
    out = {}
    try:
        for c in chunks:
            ts = []
            for k in range(n + 2):
                t = time.perf_counter()
                for i in range(0, len(tiles), c):
                    a.send(tiles[i:i + c])
                    a.recv()
                if k >= 2:
                    ts.append((time.perf_counter() - t) * 1000)
            out[c] = {'calls_per_frame': -(-len(tiles) // c), 'ms_per_frame_median': round(statistics.median(ts), 1)}
    finally:
        a.send(None)
        p.join(5)
    return out


def chunking(frame, images, n=20, chunks=(1, 2, 3, 9), batches=(1,), pipe=True, target_ms=TARGET_MS):
    """Run 26: the same frame on the chip one tile a run (12-03) and in chunks of tiles a run, in one run of this tool.
    images: [(name, bgr)] whose boxes every variant must give exactly as one tile a run does.
    Per variant (InferModel batch size x chunk): ms a frame (median, p95), ms a chunk (= the longest a speech call waits
    in the chip child), runs a frame, same boxes as per tile, and any error. 'suggested' applies the rule of run 26."""
    out = {'target_ms_per_frame': target_ms, 'frame': f'{frame.shape[1]}x{frame.shape[0]}', 'tiles_per_frame': len(card_v2.cut(frame)[0]),
           'images_checked': len(images) + 1, 'variants': {}, 'errors': {}}
    try:
        import hailo_platform
        out['hailort'] = getattr(hailo_platform, '__version__', None)
    except Exception:
        pass
    pics = [('bench_frame', frame)] + list(images)
    chunks = [1] + [c for c in chunks if c != 1]  # one tile a run is always timed: it is the reference
    batches = [1] + [b for b in batches if b != 1]
    ref = None
    for bs in batches:
        try:
            det = card_v2.HailoCardDetector(batch_size=bs, chunk=1)
        except Exception as exc:
            out['errors'][f'batch{bs}'] = repr(exc)[:300]
            print(f'batch {bs}: could not configure: {exc!r}', flush=True)
            continue
        out.setdefault('async_queue_size', {})[bs] = det.queue_size
        try:
            if ref is None and bs == 1:
                ref = {name: det(img) for name, img in pics}  # one tile a run, batch 1: the 12-03 path
            orig = det._run
            for c in chunks:
                det.chunk, det.chunk_error = det.capped(c), None
                key = f'batch{bs}_chunk{det.chunk}'
                if key in out['variants']:
                    continue
                spans = []

                def timed(tiles, _orig=orig, _spans=spans):
                    t = time.perf_counter()
                    try:
                        return _orig(tiles)
                    finally:
                        _spans.append((time.perf_counter() - t) * 1000)
                det._run = timed
                try:
                    for _ in range(3):
                        det(frame)  # warm-up
                    spans.clear()
                    ts = []
                    for _ in range(n):
                        t = time.perf_counter()
                        det(frame)
                        ts.append((time.perf_counter() - t) * 1000)
                    runs = len(spans) // max(1, n)
                    one = spans[:]
                    same = exact = None
                    if ref is not None:
                        got = {name: det(img) for name, img in pics}
                        same = all(got[k].shape == ref[k].shape and np.allclose(got[k], ref[k], atol=1e-4) for k in ref)
                        exact = all(np.array_equal(got[k], ref[k]) for k in ref)
                    out['variants'][key] = {
                        'batch_size': bs, 'chunk': det.chunk, 'asked_chunk': c, 'runs_per_frame': runs,
                        'frame_ms_median': round(statistics.median(ts), 1), 'frame_ms_p95': round(pct(ts, 0.95), 1),
                        'chunk_ms_median': round(statistics.median(one), 1) if one else None,
                        'chunk_ms_p95': round(pct(one, 0.95), 1) if one else None,
                        'chunk_ms_max': round(max(one), 1) if one else None,
                        'same_boxes_as_per_tile': same, 'bit_identical': exact,
                        'chunk_error': det.chunk_error}  # set: the device refused chunks and this variant fell back to one tile
                    print(key, json.dumps(out['variants'][key]), flush=True)
                except Exception as exc:
                    out['errors'][key] = repr(exc)[:300]
                    print(key, 'FAILED', repr(exc)[:300], flush=True)
                finally:
                    det._run = orig
        finally:
            det.release()
    if pipe:
        try:
            pc = pipe_cost(frame, sorted({v['chunk'] for v in out['variants'].values()}) or list(chunks), n)
            out['pipe_parent_child'] = pc
            for v in out['variants'].values():
                if v['chunk'] in pc:  # split C: the same chunks, one parent call each, plus the pipe
                    v['station_frame_ms_estimate'] = round(v['frame_ms_median'] + pc[v['chunk']]['ms_per_frame_median'], 1)
        except Exception as exc:
            out['errors']['pipe'] = repr(exc)[:300]
    out['suggested'] = suggest(out['variants'], target_ms)
    return out


def suggest(variants, target_ms=TARGET_MS):
    """Run 26 rule: only variants with the per-tile boxes and no fallback; of those under target_ms a frame on the chip
    (in-process; the pipe of split C is reported apart, station_frame_ms_estimate), the smallest chunk (the shortest wait
    for speech), then batch 1, then the fastest. None under the target: the fastest, and say so."""
    ok = [v for v in variants.values() if v.get('same_boxes_as_per_tile') and not v.get('chunk_error')]
    if not ok:
        return {'chunk': 1, 'batch_size': 1, 'why': 'no chunked variant gave the per-tile boxes: keep one tile a run'}

    def ms(v):
        return v['frame_ms_median']
    fast = [v for v in ok if ms(v) <= target_ms]
    if fast:
        v = min(fast, key=lambda v: (v['chunk'], v['batch_size'], ms(v)))
        why = f'smallest chunk under {target_ms:.0f} ms a frame ({ms(v)} ms; a speech call waits up to ~{v["chunk_ms_p95"]} ms, p95)'
    else:
        v = min(ok, key=ms)
        why = f'nothing under {target_ms:.0f} ms; fastest is {ms(v)} ms a frame'
    return {'chunk': v['chunk'], 'batch_size': v['batch_size'], 'frame_ms': ms(v), 'why': why,
            'station_frame_ms_estimate': v.get('station_frame_ms_estimate'),
            'env': {'ROBINSAVE_CARD_CHUNK': str(v['chunk']), 'ROBINSAVE_CARD_BATCH': str(v['batch_size'])}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=20, help='frames timed back to back per engine')
    ap.add_argument('--engines', default='chip,cpu', help='chip, cpu (2 threads), cpu4, dml0 / dml1 (GPU via DirectML)')
    ap.add_argument('--no-fetch', action='store_true', help='do not download photos; use what is in ../card-photos')
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--chunks', default='', help='run 26: also time the chip one tile a run against chunks, e.g. 1,2,3,9')
    ap.add_argument('--batch-sizes', default='1', help='InferModel batch sizes for --chunks, e.g. 1,3 (1 = the HEF as compiled)')
    ap.add_argument('--only-chunks', action='store_true', help='only the --chunks part (no CPU engines, no counts, no synthetic scenes)')
    a = ap.parse_args()
    if a.only_chunks and not a.chunks:
        a.chunks = '1,2,3,9'
    cv2 = room._cv2()
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    out = {'date': time.strftime('%Y-%m-%d %H:%M'), 'settings': card_v2.CFG,
           'input': 'BGR uint8 0-255, no normalisation, no channel swap (host and HEF)',
           'files': {p.name: ({'bytes': p.stat().st_size, 'sha256': sha(p), 'same_as_desktop': sha(p) == manifest['files'].get(p.name, {}).get('sha256')}
                              if p.exists() else 'missing') for p in (card_v2.HEF, card_v2.ONNX)},
           'engines': {}, 'desktop_reference_same_photos': manifest.get('desktop_reference', {})}

    def save():
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    pics, notes = photos(manifest, not a.no_fetch)
    out['photos'] = {'in_manifest': len(manifest['photos']), 'here': len(pics), 'same_bytes_as_desktop': sum(p['same_bytes'] for p, _ in pics),
                     'notes': notes, 'kept_in': '../card-photos (outside the repository)'}
    views = [(p, cam_view(img)) for p, img in pics]
    frame = room.imread(ROOT / 'docs' / 'group_tv_room_count.jpg')
    frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA) if frame is not None else \
        np.clip(np.random.default_rng(1).normal(115, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
    if a.chunks:  # before the engines: the chip engine below keeps its VDevice until the end
        ints = lambda txt: [int(x) for x in txt.split(',') if x.strip()]  # noqa: E731
        out['chunking'] = chunking(frame, [(p['file'], v) for p, v in views], n=a.n, chunks=ints(a.chunks), batches=ints(a.batch_sizes))
        print('suggested', json.dumps(out['chunking']['suggested']), flush=True)
        save()
        if a.only_chunks:
            print('wrote', a.out, flush=True)
            return
    people_det = room.CpuPersonDetector(threads=2)
    people = {p['file']: room.people_in(v, people_det) for p, v in views}
    makers = {'chip': lambda: card_v2.HailoCardDetector(), 'cpu': lambda: card_v2.CpuCardDetector(threads=2),
              'cpu4': lambda: card_v2.CpuCardDetector(threads=4),
              'dml0': lambda: card_v2.CpuCardDetector(gpu=0), 'dml1': lambda: card_v2.CpuCardDetector(gpu=1)}  # dml: GPUs via DirectML
    dets, per_photo = {}, {}
    for name in [e.strip() for e in a.engines.split(',') if e.strip()]:
        try:
            det = makers[name]()
            res = {'engine': det.name, 'speed': speed(det, frame, a.n)}
            if hasattr(det, 'chunk'):
                res['chunk'], res['batch_size'], res['chunk_error'] = det.chunk, det.batch_size, det.chunk_error  # 12-04: chunked runs
            rows = []
            for p, v in views:
                boxes = det(v)
                rows.append(dict(p, **two_counts(boxes, people[p['file']])))
            per_photo[name] = {r['file']: {'truth': r['truth'], 'v2': r['v2'], 'in_v1_rules': r['in_v1_rules']} for r in rows}
            if rows:
                res['photos'] = {k: score(rows, k) for k in ('v2', 'in_v1_rules')}
            out['engines'][name] = res
            dets[name] = det
            print(name, json.dumps(res), flush=True)
        except Exception as exc:
            out['engines'][name] = {'error': repr(exc)[:300]}
            print(name, 'FAILED', repr(exc)[:300], flush=True)
        save()
    out['per_photo'] = per_photo
    if 'chip' in per_photo and 'cpu' in per_photo:  # was len(per_photo) == 2, which broke --engines dml0,dml1
        x, y = per_photo['chip'], per_photo['cpu']
        out['photos_where_chip_and_cpu_count_the_same'] = {k: sum(x[f][k] == y[f][k] for f in x) for k in ('v2', 'in_v1_rules')}
    ref = manifest.get('desktop_per_photo_quantized_emulation', {})
    if 'chip' in per_photo and ref:
        out['photos_where_chip_matches_the_desktop_emulation'] = {
            k: sum(per_photo['chip'][f][k] == ref[f][k] for f in per_photo['chip'] if f in ref) for k in ('v2', 'in_v1_rules')}
    save()
    try:
        base = room.imread(ROOT / 'docs' / 'group_tv_room_count.jpg')
        out['synthetic_scenes'] = synthetic(dets, people_det, base) if base is not None and dets else {'skipped': 'no base photo or no engine'}
    except Exception as exc:
        out['synthetic_scenes'] = {'error': repr(exc)[:300]}
    save()
    for det in dets.values():
        if hasattr(det, 'release'):
            det.release()
    print('wrote', a.out, flush=True)


if __name__ == '__main__':
    main()
