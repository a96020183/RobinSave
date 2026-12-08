"""Composite check of the room vote counter on real crowd photos.

Real photos of seated or standing groups with no coloured cards in them (kept locally, never in
this repository) get our vote cards pasted where the volunteer asks for them, raised to head
height, next to people the detector finds: tilted, sized as an A5 card, re-lit and blurred. Half of the scenes also get same-colour "clothing" patches at chest
height, which must NOT be counted. Ground truth is known, so the count can be scored.

What this measures: reading raised cards and ignoring clothes, on real backgrounds.
What it does not: finding people (cards only go to people the detector found) or real hands,
real printing and real room light. Those are the webcam check with printed cards.
Run: python tools/room_bench.py <folder of crowd photos> [--trials 10]
Writes evaluation/results/room_composite.json (numbers only).
"""
import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends import room  # noqa: E402

# print colours of kit/vote_cards.html (BGR)
CARD = {'red': (47, 36, 224), 'yellow': (0, 196, 255), 'green': (74, 160, 17)}


def render_card(colour, h):
    """Front of our A5 card: solid colour, white border, white symbol (x / ? / tick)."""
    w = int(h * 148 / 210)
    c = np.full((h, w, 3), 255, np.uint8)
    b = max(2, int(w * 0.05))
    c[b:h - b, b:w - b] = CARD[colour]
    t = max(1, int(w * 0.07))
    cx, cy, r = w // 2, h // 2, int(w * 0.2)
    if colour == 'red':
        cv2.line(c, (cx - r, cy - r), (cx + r, cy + r), (255, 255, 255), t)
        cv2.line(c, (cx - r, cy + r), (cx + r, cy - r), (255, 255, 255), t)
    elif colour == 'green':
        cv2.polylines(c, [np.array([(cx - r, cy), (cx - r // 4, cy + r * 3 // 4), (cx + r, cy - r * 3 // 4)])], False, (255, 255, 255), t)
    else:
        cv2.putText(c, '?', (cx - r // 2, cy + r // 2), cv2.FONT_HERSHEY_SIMPLEX, r / 18, (255, 255, 255), t)
    return c


def paste(img, patch, cx, cy, angle, light):
    h, w = patch.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    rot = cv2.warpAffine(patch, m, (nw, nh), borderValue=(0, 0, 0))
    alpha = cv2.warpAffine(np.full((h, w), 255, np.uint8), m, (nw, nh))
    x0, y0 = int(cx - nw / 2), int(cy - nh / 2)
    H, W = img.shape[:2]
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + nw), min(H, y0 + nh)
    if xb <= xa or yb <= ya:
        return False
    sub = rot[ya - y0:yb - y0, xa - x0:xb - x0].astype(np.float32) * light
    a = alpha[ya - y0:yb - y0, xa - x0:xb - x0, None].astype(np.float32) / 255
    img[ya:yb, xa:xb] = (img[ya:yb, xa:xb] * (1 - a) + np.clip(sub, 0, 255) * a).astype(np.uint8)
    return True


def finish(img, rng):
    k = rng.choice([1, 3, 5])
    if k > 1:
        img = cv2.GaussianBlur(img, (k, k), 0)
    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, 4, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


def scene(img, people, rng, clothes, min_card=0):
    """Returns (before the vote, during the vote, truth). Clothes are there in both."""
    img = img.copy()
    if clothes:  # red / yellow / green shirts: must never be counted
        for x1, y1, x2, y2, _ in people:
            bw, bh = x2 - x1, y2 - y1
            pw, ph = int(0.45 * bw), int(0.3 * bh)
            if rng.random() < 0.5 and pw > 6 and ph > 6:
                patch = np.full((ph, pw, 3), CARD[rng.choice(room.COLOURS)], np.uint8)
                paste(img, patch, (x1 + x2) / 2, y1 + 0.68 * bh, rng.uniform(-8, 8), rng.uniform(0.6, 1.0))
    before = img.copy()
    truth = {c: 0 for c in room.COLOURS}
    for x1, y1, x2, y2, _ in people:
        bw, bh = x2 - x1, y2 - y1
        if rng.random() < 0.75:
            colour = rng.choice(room.COLOURS)
            # an A5 card (21 cm) next to a seated person (~1.2 m box) or across the shoulders (~0.6 m)
            ch = int(np.clip(rng.uniform(0.13, 0.22) * bh, 0.25 * bw, 0.6 * bw))
            if ch < max(14, min_card):
                continue  # too far for this camera: this person's card is out of range
            # the volunteer asks the room to raise the cards above their heads
            cx = (x1 + x2) / 2 + rng.uniform(-0.3, 0.3) * bw
            cy = y1 + rng.uniform(-0.5, 0.05) * ch
            if paste(img, render_card(colour, ch), cx, cy, rng.uniform(-25, 25), rng.uniform(0.6, 1.1)):
                truth[colour] += 1
    return finish(before, rng), finish(img, rng), truth


def score(rows, key):
    n = len(rows)
    raised = sum(sum(r['truth'].values()) for r in rows)
    abs_err = sum(abs(r[key][c] - r['truth'][c]) for r in rows for c in room.COLOURS)
    exact = sum(all(r[key][c] == r['truth'][c] for c in room.COLOURS) for r in rows)
    majority = decisive = 0
    for r in rows:
        tt = sorted(room.COLOURS, key=lambda c: -r['truth'][c])
        if r['truth'][tt[0]] == r['truth'][tt[1]]:
            continue  # a tie in the truth has no single majority: left out, as the console's accuracy check does
        decisive += 1
        gg = sorted(room.COLOURS, key=lambda c: -r[key][c])
        majority += r[key][gg[0]] > r[key][gg[1]] and gg[0] == tt[0]  # a tie in the count is a miss
    cl = [r for r in rows if r['clothes']]
    over = sum(max(0, sum(r[key].values()) - sum(r['truth'].values())) for r in cl)
    return {'cards_counted_right_pct': round(100 * (1 - abs_err / max(1, raised)), 1),
            'scenes_exact_pct': round(100 * exact / max(1, n), 1),
            'majority_right_pct': round(100 * majority / max(1, decisive), 1), 'scenes_with_a_majority': decisive,
            'extra_counts_in_clothes_scenes': round(over / max(1, len(cl)), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--trials', type=int, default=10)
    ap.add_argument('--min-card', type=int, default=30,
                    help='smallest card height in px that the setup supports (A5 within ~8 m of a 1080p webcam)')
    ap.add_argument('--out', default=str(ROOT / 'evaluation' / 'results' / 'room_composite.json'))
    a = ap.parse_args()
    import psutil
    psutil.cpu_percent(None)
    time.sleep(2)
    background = psutil.cpu_percent(None)
    det = room.CpuPersonDetector()
    rng = random.Random(7)
    files = sorted(p for p in Path(a.folder).iterdir() if p.suffix.lower() in ('.jpg', '.jpeg', '.png'))
    rows = []
    for f in files:
        base = cv2.imread(str(f))
        h, w = base.shape[:2]
        base = cv2.resize(base, (1280, int(1280 * h / w)))
        people = room.find_people(base, det)
        if len(people) < 2:
            continue
        for t in range(a.trials):
            before, img, truth = scene(base, people, rng, clothes=t % 2 == 1, min_card=a.min_card)
            static = room.card_blobs(before)
            t0 = time.perf_counter()
            plain = room.count_frame(img, det)
            ms = round((time.perf_counter() - t0) * 1000)
            based = room.count_frame(img, det, static)
            rows.append({'photo': f.stem, 'clothes': t % 2 == 1, 'truth': truth, 'ms': ms,
                         'plain': {c: plain[c] for c in room.COLOURS}, 'baseline': {c: based[c] for c in room.COLOURS}})
    # CPU cost of one real count: 5 frames at 1080p (people once on a 1280 copy, 3 tiles; cards at full size in every frame)
    big = cv2.resize(base, (1920, 1080))
    t0 = time.perf_counter()
    ppl = room.people_in(big, det)  # as RoomCounter.count: people once, cards in all 5 frames
    room.median_counts([room.count_frame(big, det, None, ppl) for _ in range(5)])
    count_s = round(time.perf_counter() - t0, 2)
    out = {
        'what': 'Our vote cards pasted near people the detector finds in real crowd photos (local only); '
                'half the scenes add same-colour clothing patches that must be ignored. Measures card reading, '
                'not people finding, real hands, printing or room light.',
        'photos': len({r['photo'] for r in rows}), 'scenes': len(rows),
        'cards_raised': sum(sum(r['truth'].values()) for r in rows),
        'without_baseline': score(rows, 'plain'),
        'with_baseline': score(rows, 'baseline'),
        'median_ms_per_frame_cpu': int(np.median([r['ms'] for r in rows])) if rows else None,
        'cpu_seconds_per_count_1080p_5_frames': count_s, 'cpu': 'desktop i5-12400, 2 onnxruntime threads', 'background_cpu_percent_before': background,
        'min_card_px': a.min_card, 'frame_width_px': 1280,
        'detector': det.name + ', Hailo model-zoo weights (yolox_tiny 2023-05-31)', 'date': time.strftime('%Y-%m-%d'),
    }
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    with open(Path(a.out).with_name('room_composite_scenes.csv'), 'w', newline='', encoding='utf-8') as fh:  # every scene, no images
        w = csv.writer(fh)
        w.writerow(['photo', 'clothes', 'ms'] + [f'{k}_{c}' for k in ('truth', 'plain', 'baseline') for c in room.COLOURS])
        for r in rows:
            w.writerow([r['photo'], int(r['clothes']), r['ms']] + [r[k][c] for k in ('truth', 'plain', 'baseline') for c in room.COLOURS])
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
