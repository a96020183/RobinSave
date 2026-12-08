"""Turn the team's camera accuracy check (printed cards, real people) into evaluation/results/room_live.json.

Input: room_check_*.csv downloaded from the facilitator console ("Camera accuracy check"), placed in
work/room_check/ (also picked up from Downloads). One row per vote: the camera's counts next to the
counts people typed in. Numbers only; nothing identifies anyone. Never create these files from test data.
Then rebuild the deck: python tools/build_deck.py && python tools/export_deck.py
"""
import csv
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN = Path(os.environ.get('ROOM_CHECK_DIR', ROOT / 'work' / 'room_check'))
OUT = Path(os.environ.get('ROOM_CHECK_OUT', ROOT / 'evaluation' / 'results' / 'room_live.json'))
COLS = ('red', 'yellow', 'green')
IN.mkdir(parents=True, exist_ok=True)
if 'ROOM_CHECK_DIR' not in os.environ:
    for f in (Path.home() / 'Downloads').glob('room_check_*.csv'):
        if not (IN / f.name).exists():
            shutil.copy2(f, IN / f.name)

rows = []
for f in sorted(IN.glob('room_check_*.csv')):
    with open(f, encoding='utf-8-sig', newline='') as fh:
        for r in csv.DictReader(fh):
            try:
                cam = {c: int(r['cam_' + c]) for c in COLS}
                real = {c: int(r['real_' + c]) for c in COLS}
            except (KeyError, ValueError):
                continue
            dist = float(r['farthest_m']) if r.get('farthest_m') not in (None, '') else None
            rows.append({'cam': cam, 'real': real, 'people': int(r.get('cam_people') or 0), 'dist': dist})
if not rows:
    sys.exit('No room_check_*.csv found in ' + str(IN))


def majority(v):
    m = max(v[c] for c in COLS)
    top = [c for c in COLS if v[c] == m]
    return top[0] if len(top) == 1 and m > 0 else None


scored = [r for r in rows if majority(r['real'])]
raised = sum(sum(r['real'].values()) for r in rows)
err = sum(abs(r['cam'][c] - r['real'][c]) for r in rows for c in COLS)
dists = [r['dist'] for r in rows if r['dist']]
out = {
    'what': 'Camera count vs the real count, printed RobinSave cards held up by real people in a real room; '
            'informal team check, not a study.',
    'votes': len(rows),
    'cards_raised': raised,
    'majority_right': sum(majority(r['cam']) == majority(r['real']) for r in scored),
    'majority_scored': len(scored),
    'cards_counted_right_pct': round(100 * max(0.0, 1 - err / max(1, raised)), 1),
    'exact_votes': sum(all(r['cam'][c] == r['real'][c] for c in COLS) for r in rows),
    'people_seen_max': max(r['people'] for r in rows),
    'farthest_m': max(dists) if dists else None,
    'files': len(list(IN.glob('room_check_*.csv'))),
    'imported': time.strftime('%Y-%m-%d'),
}
if '--dry-run' in sys.argv:
    print(json.dumps(out, indent=2))
    sys.exit()
OUT.write_text(json.dumps(out, indent=2), encoding='utf-8')
print(json.dumps(out, indent=2))
print('Wrote', OUT, '- now rebuild the deck.')
