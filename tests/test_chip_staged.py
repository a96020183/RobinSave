"""Staged start of the chip child (12-04, ROBINSAVE_CHIP_STAGED, default on), with the stand-in chip (tests/fake_chip.py).

Rehearsal 12-04: after a re-plug the chip took 17-22 s to say it was back, 15-17 s of it loading all four models. Now the
child says 'ready' after the base backend (the Taiwanese ear's encoder) and loads Dolphin, the person detector and the
card detector after it. Checked here: 'ready' comes before the extra models; while they load, the cards go to the CPU
for that frame (never to the CPU for good) and Dolphin is heard on the CPU; each model moves to the chip once it is in;
release while loading is clean.
Run: python -m unittest tests.test_chip_staged
"""
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
needs.packages('numpy', 'cv2')   # skipped, with the reason, in a Python that has no AI packages
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ['ROBINSAVE_CHIP_FAKE'] = 'fake_chip:make'

from backends import FallbackBackend, card_v2  # noqa: E402
from backends.chip_process import ChipCardDetector, ChipProcess  # noqa: E402

DELAY = 1.0  # each extra model takes this long to load in the fake child
BUDGETS = {'intent': 2.0, 'transcribe_samples': 2.0, 'detect': 2.0, 'card_tiles': 2.0}


class Spare:
    def intent(self, text, *a, **kw):
        return {'intent': 'REFUSE', 'pid': 'cpu'}

    def transcribe_samples(self, *a, **kw):
        return {'text': '我不要', 'pid': 'cpu'}

    def health(self):
        return {}

    def release(self):
        pass


class CpuCards:
    name = 'card YOLOX-Tiny v2 (CPU, onnxruntime)'

    def __init__(self):
        self.calls = 0

    def __call__(self, bgr):
        self.calls += 1
        return np.array([[150, 120, 210, 205, 0.9, 2]], np.float64)


def chip():
    return ChipProcess(camera=True, budgets=BUDGETS, card_hef='fake_card.hef', dolphin_pack='fake_pack')


class Staged(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.get(k) for k in ('ROBINSAVE_CHIP_STAGED', 'FAKE_CHIP_LOAD_DELAY')}
        os.environ['ROBINSAVE_CHIP_STAGED'] = '1'
        os.environ['FAKE_CHIP_LOAD_DELAY'] = str(DELAY)

    def tearDown(self):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def wait(self, cond, limit=20.0):
        end = time.time() + limit
        while not cond():
            self.assertLess(time.time(), end)
            time.sleep(0.2)

    def test_ready_comes_before_the_extra_models_and_they_join_one_by_one(self):
        t0 = time.monotonic()
        c = chip()
        try:
            self.assertLess(time.monotonic() - t0, 3 * DELAY, "'ready' must not wait for Dolphin, people and cards")
            self.assertTrue(c.info['staged'])
            self.assertEqual(c.info['dolphin_error'], 'loading')
            self.assertFalse(c.cards_on_chip)
            self.assertEqual(c.transcribe_samples('')['text'], '我不要')  # the ear answers while the rest loads
            self.assertEqual(c.health()['process'].get('health_skipped'), 'models still loading')  # no heartbeat kill while loading
            self.assertTrue(c.loading_now())
            self.wait(lambda: c.dolphin_on_chip)
            self.wait(lambda: c.camera)
            self.wait(lambda: c.cards_on_chip)
            ls = c.health()['process']['load_s']
            self.assertTrue({'base', 'dolphin', 'people', 'cards', 'total'} <= set(ls), ls)
            self.assertFalse(c.health()['process']['loading'])
            self.assertEqual(c.dolphin(np.zeros(16000, np.float32))['text'], '我毋免')
        finally:
            c.release()

    def test_cards_still_loading_go_to_the_cpu_for_that_frame_not_for_good(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.5)
        cpu = CpuCards()
        cards = card_v2.CardFinder(cpu)
        cards.use_chip(ChipCardDetector(fb))
        try:
            img = np.full((1080, 1920, 3), 120, np.uint8)
            cards.detector(img)  # still loading: the CPU reads this frame
            self.assertEqual(cpu.calls, 1)
            self.assertFalse(cards.detector.failed, 'a model still loading must not hand the cards to the CPU for good')
            self.wait(lambda: fb.primary.cards_on_chip)
            cards.detector(img)
            self.assertEqual(cpu.calls, 1, 'once loaded, the chip reads the cards')
            self.assertIn('child process', cards.served)
        finally:
            fb.release()

    def test_release_while_loading_is_clean(self):
        c = chip()
        t0 = time.monotonic()
        c.release()
        self.assertLess(time.monotonic() - t0, 15)
        self.assertFalse(c.proc.is_alive())


if __name__ == '__main__':
    unittest.main()
