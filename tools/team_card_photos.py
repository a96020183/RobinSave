"""Our own printed cards, photographed by the team: both card finders against the team's answer sheet, inside the
product's own rules (room.assign: one card per detected person, above the shoulders).

    python tools/team_card_photos.py <photo folder> --labels evaluation/team_card_photos_labels_1204.json
        [--person-onnx <yolox_tiny_hailo.onnx>] [--card-onnx <card_yolox_tiny_640.onnx>] [--out <json>] [--marked <folder>]
        [--chip]       (adds 'v2_chip': the same card model as the HEF on the UGen300; stop the station first)
        [--baseline]   (use the answer sheet's baseline photos as the station's pre-vote baseline, see below)
        [--date YYYY-MM-DD]   (the run's date in the result file; default today)
    python tools/team_card_photos.py --combine <result json> <result json> ... --out <json>
        (adds up the 'all' scores of several result files, arm by arm)

Sets so far: 12-04, 31 photos, team members in one room, 2-4 m (evaluation/team_card_photos_labels_1204.json);
12-05, 27 photos, one person, near to far, over the face, sideways, sitting, clothes with no card
(evaluation/team_card_photos_labels_1205.json); 12-06, three sets: 7 more photos of the 12-04 room at 4 m
(..._1206_4m.json), 55 photos of three people outdoors, standing and sitting, with one baseline photo
(..._1206_three.json), and 38 photos of one person indoors with two card designs (..._1206_random.json).

What counts as a held card in the answer sheets: a card held in the hand with its face toward the camera, at the chest
or belly too (the 12-04 sheet counted cards "at the chest"; the team lead's rule of 12-06). A card on the lap, hanging
down, with its back to the camera or on a table does not.
A photo marked "unclear": true (with a "reason") is not scored: the team has to say what it shows.

Baseline. Still photos have no "before", so by default no pre-vote baseline is used, as before. An answer sheet may
give one: a photo marked "baseline": true is a shot of the room before the vote (not scored), and a vote photo names
its baseline with "baseline_of": "<photo name>"; or photos share a "group" key and the group's first photo is the
baseline. With --baseline, each arm reads the baseline photo the way RoomCounter.baseline() does (v1: room.card_blobs;
v2: the card detector's boxes) and passes them to room.assign as `static`. Vote photos without a baseline are counted
without one.

The photos show team members (they agreed to the team keeping them): they are kept privately, with the answer sheet,
not in this repository. Only counts are written here.
Arms: v1 (colour patches) and v2 (the trained YOLOX-Tiny, float ONNX on the CPU: the same network as the HEF; the
chip's quantized numbers are close on the held-out photos, evaluation/card_v2_heldout_manifest.json).
Also written per photo: every card box the finder saw anywhere in the frame (cards lying on a bed included), so a
miss can be told apart from a box the person rule threw away.
"""
import argparse
import datetime
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

COLOURS = ('red', 'yellow', 'green')   # room.COLOURS; repeated so the pure functions below need no numpy
SCORES = ('photos', 'exact', 'cards_held', 'cards_counted_right', 'extra_counted')


def baselines(photos):
    """{vote photo: its baseline photo} and the set of baseline photos, from the answer sheet's 'photos' dict."""
    names = list(photos)
    base = {n for n, t in photos.items() if t.get('baseline')}
    of = {}
    first = {}
    for n in names:
        g = photos[n].get('group')
        if g is not None and g not in first:
            first[g] = n
            base.add(n)
    for n in names:
        t = photos[n]
        if n in base:
            continue
        b = t.get('baseline_of')
        if b is None and t.get('group') is not None:
            b = first[t['group']]
        if b is not None:
            if b not in photos:
                raise ValueError(f'{n}: baseline photo {b} is not in the answer sheet')
            of[n] = b
    return of, base


def score(arm, subset):
    n = len(subset)
    ok = sum(r[arm + '_ok'] for r in subset)
    held = sum(sum(r['truth'].values()) for r in subset)
    found = sum(min(r[arm][c], r['truth'][c]) for r in subset for c in COLOURS)
    extra = sum(max(0, r[arm][c] - r['truth'][c]) for r in subset for c in COLOURS)
    clear = right = 0
    for r in subset:   # the room's majority, as tools/room_bench.py scores it
        tt = sorted(COLOURS, key=lambda c: -r['truth'][c])
        if r['truth'][tt[0]] == r['truth'][tt[1]]:
            continue   # no card, or a tie in the truth: no single majority
        clear += 1
        gg = sorted(COLOURS, key=lambda c: -r[arm][c])
        right += r[arm][gg[0]] > r[arm][gg[1]] and gg[0] == tt[0]   # a tie in the count is a miss
    return {'photos': n, 'exact': ok, 'cards_held': held, 'cards_counted_right': found, 'extra_counted': extra,
            'photos_with_a_clear_majority': clear, 'majority_right': int(right)}


def evaluate(photos, load, people_in, arms, assign, use_baseline=False, say=print, on_row=None):
    """Count every scored photo with every arm. load(name) -> image; people_in(image) -> person boxes;
    arms: {arm: image -> card blobs}; assign(people, blobs, static) -> counts (room.assign).
    on_row(row, image, people, {arm: blobs}) is called for each photo (the marked copies); no image is kept.
    Photos the answer sheet marks "unclear" are not counted or scored (see unclear())."""
    of, base = baselines(photos) if use_baseline else ({}, set())
    static_cache = {}

    def static_for(name, arm, finder):
        if (name, arm) not in static_cache:
            static_cache[(name, arm)] = list(finder(load(name)))
        return static_cache[(name, arm)]

    rows = []
    for name, truth in photos.items():
        if name in base or truth.get('unclear'):
            continue
        img = load(name)
        people = people_in(img)
        drawn = {}
        row = {'photo': name, 'truth': {c: truth.get(c, 0) for c in COLOURS}, 'situation': truth.get('situation'),
               'test': truth.get('test'), 'people_found': int(len(people)), 'people_truth': truth.get('people', 1)}
        if use_baseline:
            row['baseline_photo'] = of.get(name)
        for arm, finder in arms.items():
            static = static_for(of[name], arm, finder) if name in of else None
            t = time.perf_counter()
            blobs = finder(img)
            got = assign(people, blobs, static)
            row[arm] = {c: got[c] for c in COLOURS}
            row[arm + '_ok'] = all(got[c] == row['truth'][c] for c in COLOURS)
            row[arm + '_seen_anywhere'] = {c: sum(1 for b in blobs if b[0] == c) for c in COLOURS}
            row[arm + '_ms'] = round((time.perf_counter() - t) * 1000)
            if static is not None:
                row[arm + '_static_patches'] = len(static)
            drawn[arm] = blobs
        if on_row is not None:
            on_row(row, img, people, drawn)
        rows.append(row)
        say(name, row['truth'], *[f"{k} {row[k]} {row[k + '_ok']}" for k in arms], 'people', len(people))
    return rows


def unclear(photos):
    """{photo: reason} for the photos the answer sheet could not answer; they are left out of every score."""
    return {n: t.get('reason') for n, t in photos.items() if t.get('unclear')}


def summarise(rows, arms):
    tests = []
    for r in rows:
        if r['test'] not in tests:
            tests.append(r['test'])
    return {arm: {'all': score(arm, rows), 'by_test': {t: score(arm, [r for r in rows if r['test'] == t]) for t in tests}}
            for arm in arms}


def combine(results):
    """results: [(file name, loaded result json)] -> the 'all' scores added up, for the arms every file has."""
    arms = [a for a in results[0][1]['summary'] if all(a in r['summary'] for _, r in results)]
    return {arm: {k: sum(r['summary'][arm]['all'][k] for _, r in results) for k in SCORES} for arm in arms}


def load(path):
    import numpy as np
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
    return np.ascontiguousarray(np.asarray(im)[:, :, ::-1])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('folder', nargs='?')
    ap.add_argument('--labels', default=str(ROOT / 'evaluation' / 'team_card_photos_labels_1204.json'))
    ap.add_argument('--person-onnx', default=None)
    ap.add_argument('--card-onnx', default=None)
    ap.add_argument('--out', default=None)
    ap.add_argument('--marked', default=None, help='write marked-up copies here (private: they show people)')
    ap.add_argument('--chip', action='store_true', help="also 'v2_chip': card HEF on the UGen300 (people stay on the CPU, the same boxes for every arm)")
    ap.add_argument('--baseline', action='store_true', help="use the answer sheet's baseline photos as the pre-vote baseline")
    ap.add_argument('--date', default=None, help='the date written in the result file (default: today)')
    ap.add_argument('--combine', nargs='+', default=None, metavar='JSON', help='add up the scores of these result files')
    a = ap.parse_args(argv)
    date = a.date or datetime.date.today().isoformat()

    if a.combine:
        results = [(Path(p).name, json.loads(Path(p).read_text(encoding='utf-8'))) for p in a.combine]
        out = {'what': 'Our own printed cards: the scores of several photo sets added up (tools/team_card_photos.py --combine)',
               'date': date, 'files': [n for n, _ in results],
               'sets': {n: {'source': r.get('source'), 'rules': r.get('rules'), 'all': {arm: r['summary'][arm]['all'] for arm in r['summary']}}
                        for n, r in results},
               'summary': {arm: {'all': s} for arm, s in combine(results).items()}}
        if not a.out:
            ap.error('--combine needs --out')
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps(out['summary'], indent=1))
        return 0
    if not a.folder:
        ap.error('give the photo folder (or --combine)')

    from backends import card_v2, room
    labels = json.loads(Path(a.labels).read_text(encoding='utf-8'))
    people_det = room.CpuPersonDetector(threads=4, onnx=a.person_onnx or str(room.ONNX))
    arms = {'v1': room.card_blobs, 'v2': card_v2.CardFinder(card_v2.CpuCardDetector(threads=4, onnx=a.card_onnx or str(card_v2.ONNX)))}
    chip = None
    if a.chip:
        chip = card_v2.HailoCardDetector()
        arms['v2_chip'] = card_v2.CardFinder(chip)
    folder = Path(a.folder)
    if a.baseline and not baselines(labels['photos'])[1]:
        ap.error('--baseline: the answer sheet marks no baseline photo')
    on_row = (lambda row, img, people, drawn: mark(img, people, row, drawn, Path(a.marked) / row['photo'])) if a.marked else None
    try:
        rows = evaluate(labels['photos'], lambda n: load(folder / n), lambda img: room.people_in(img, people_det), arms,
                        room.assign, use_baseline=a.baseline, say=lambda *x: print(*x, flush=True), on_row=on_row)
    finally:
        if chip is not None:
            chip.release()

    summary = summarise(rows, arms)
    rules = ('room.assign with a pre-vote baseline from the answer sheet\'s baseline photos (RoomCounter.baseline(): '
             'v1 card_blobs, v2 the card detector\'s boxes); vote photos without one are counted without it') if a.baseline \
        else 'room.assign without a pre-vote baseline (still photos)'
    out = {'what': __doc__.strip().splitlines()[0], 'date': date, 'source': labels.get('source'),
           'rules': rules, 'person_detector': 'YOLOX-Tiny float ONNX (CPU)',
           'v2_cards': 'card_yolox_tiny_640 final_free, float ONNX (CPU), score >= %.2f' % card_v2.CFG['conf'],
           'v2_chip_cards': 'the same model as card_yolox_tiny_640.hef on the UGen300' if chip is not None else None,
           'summary': summary, 'rows': rows}
    if a.baseline:
        out['baseline_photos'] = sorted(baselines(labels['photos'])[1])
    if unclear(labels['photos']):
        out['not_scored_unclear'] = unclear(labels['photos'])
    dest = Path(a.out) if a.out else ROOT / 'evaluation' / 'results' / ('team_card_photos_' + Path(a.labels).stem.split('_')[-1] + '.json')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, indent=1))
    return 0


def mark(bgr, people, row, drawn, path):
    from backends import room
    cv2 = room._cv2()
    img = bgr.copy()
    for x1, y1, x2, y2, _ in people:
        cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), (255, 255, 255), 6)
    ink = {'red': (0, 0, 255), 'yellow': (0, 220, 255), 'green': (0, 200, 0)}
    for arm, dy in (('v1', 0), ('v2', 14)):
        for colour, cx, cy, w, h, _ in drawn[arm]:
            p1, p2 = (int(cx - w / 2) - dy, int(cy - h / 2) - dy), (int(cx + w / 2) + dy, int(cy + h / 2) + dy)
            cv2.rectangle(img, p1, p2, ink[colour], 4 if arm == 'v1' else 10)
    cv2.putText(img, f"v1 {row['v1']} v2 {row['v2']}", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 12)
    cv2.putText(img, f"v1 {row['v1']} v2 {row['v2']}", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 3, (255, 255, 255), 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    s = 1280 / img.shape[1]
    # imencode + write_bytes: cv2.imwrite writes nothing, without an error, when the folder name is not ASCII (Windows)
    ok, buf = cv2.imencode('.jpg', cv2.resize(img, (1280, int(img.shape[0] * s))))
    if not ok:
        raise RuntimeError(f'could not encode the marked copy of {path.name}')
    path.with_suffix('.jpg').write_bytes(buf.tobytes())


if __name__ == '__main__':
    sys.exit(main())
