"""Two camera test images for the demo video: our cards pasted at head height into a real group photo.

The video never shows these images (the station only shows counts); they stand in for the camera so the demo
can show a count with a green majority (the room agrees: rewind) and then a red one (hang up). The photo is
local only (pass its path); outputs go to work/video_room/ and are never packaged.
Run: python tools/make_demo_room.py <group photo> -> prints the counts the station will show.
"""
import random
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
from backends import room  # noqa: E402
import room_bench as rb  # noqa: E402

OUT = ROOT / 'work' / 'video_room'
OUT.mkdir(parents=True, exist_ok=True)


def compose(base, people, colours, seed):
    rng = random.Random(seed)
    img = base.copy()
    order = sorted(range(len(people)), key=lambda i: -(people[i][3] - people[i][1]))  # nearest people first
    for colour, i in zip(colours, order):
        x1, y1, x2, y2, _ = people[i]
        bw, bh = x2 - x1, y2 - y1
        ch = int(np.clip(0.18 * bh, 0.3 * bw, 0.6 * bw))
        rb.paste(img, rb.render_card(colour, ch), (x1 + x2) / 2 + rng.uniform(-0.2, 0.2) * bw, y1 - 0.2 * ch, rng.uniform(-12, 12), 0.95)
    return img


def main():
    base = room.imread(sys.argv[1])
    h, w = base.shape[:2]
    base = cv2.resize(base, (1920, int(1920 * h / w)))
    det = room.CpuPersonDetector()
    people = room.find_people(cv2.resize(base, (1280, int(1280 * base.shape[0] / base.shape[1]))), det)
    people[:, :4] *= 1920 / 1280
    n = len(people)
    plans = {'green': ['green'] * max(3, n // 2) + ['yellow', 'red'], 'red': ['red'] * max(3, n // 2) + ['yellow', 'green']}
    for name, colours in plans.items():
        img = compose(base, people, colours[:n], seed=7 if name == 'green' else 11)
        cv2.imencode('.jpg', img)[1].tofile(str(OUT / f'{name}.jpg'))
        print(name, room.count_frame(img, det), 'people', n)


if __name__ == '__main__':
    main()
