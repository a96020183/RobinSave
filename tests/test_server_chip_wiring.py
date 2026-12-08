"""server.py puts the room camera behind the chip child (split C), with the stand-in chip (tests/fake_chip.py).

* Staged start: the child says 'ready' before the person detector and the card detector are in. The server must
  install the chip detectors anyway (12-05: it looked once, found them still loading, and the camera stayed on the
  CPU for the whole session). While they load a count is read on the CPU; once they are in, on the chip.
* Without a camera asked for, or without a card HEF, nothing is installed for it.
* Cards the CPU took over after two card-model errors go back to the chip when a new chip child comes up
  (12-05: they stayed on the CPU for good).
Run: python -m unittest tests.test_server_chip_wiring
"""
import os
import sys
import tempfile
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
MODE = Path(tempfile.gettempdir()) / f'robinsave_fake_card_mode_wiring_{os.getpid()}.txt'

import server  # noqa: E402
from backends import FallbackBackend, card_v2, room  # noqa: E402
from backends.chip_process import ChipCardDetector, ChipDetector, ChipProcess  # noqa: E402

DELAY = 1.0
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


class CpuPeople:
    name = 'YOLOX-Tiny (CPU, onnxruntime)'

    def __init__(self):
        self.calls = 0

    def __call__(self, bgr):
        self.calls += 1
        return np.zeros((0, 5), np.float32)


class CpuCards:
    name = 'card YOLOX-Tiny v2 (CPU, onnxruntime)'

    def __init__(self):
        self.calls = 0

    def __call__(self, bgr):
        self.calls += 1
        return np.array([[150, 120, 210, 205, 0.9, 2]], np.float64)


class Room:
    """What server.py needs of backends.room.RoomCounter: the person detector and the card finder."""

    def __init__(self):
        self.people, self.cpu_cards = CpuPeople(), CpuCards()
        self.detector, self.cards = self.people, card_v2.CardFinder(self.cpu_cards)


def frame():
    return np.full((1080, 1920, 3), 120, np.uint8)


def backend(camera=True, card_hef='fake_card.hef'):
    make = lambda: ChipProcess(camera=camera, budgets=BUDGETS, card_hef=card_hef)  # noqa: E731
    fb = FallbackBackend(make(), Spare, prewarm=True, remake_primary=make, retry_s=0.5)
    fb.chip_models = {'camera': bool(camera), 'cards': bool(card_hef), 'dolphin': False}  # as backends._chip_in_child sets it
    return fb


class Wiring(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.get(k) for k in ('ROBINSAVE_CHIP_STAGED', 'FAKE_CHIP_LOAD_DELAY', 'FAKE_CHIP_CARD_FILE', 'ROBINSAVE_USB_WATCH_S')}
        os.environ.update(ROBINSAVE_CHIP_STAGED='1', FAKE_CHIP_LOAD_DELAY=str(DELAY), FAKE_CHIP_CARD_FILE=str(MODE), ROBINSAVE_USB_WATCH_S='0')
        MODE.write_text('ok')
        self.fb = self.watch = None

    def tearDown(self):
        if self.watch is not None:
            self.watch.stop()
        if self.fb is not None:
            self.fb.release()
        MODE.unlink(missing_ok=True)
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def wait(self, cond, limit=30.0):
        end = time.time() + limit
        while not cond():
            self.assertLess(time.time(), end)
            time.sleep(0.2)

    def test_detectors_are_installed_while_the_models_still_load(self):
        self.fb = backend()
        r = Room()
        self.assertFalse(self.fb.primary.camera, 'the test needs a child whose camera model is still loading')
        self.watch = server.camera_on_chip_child(r, self.fb)
        self.assertIsInstance(r.detector, room.FallbackDetector)
        self.assertIsInstance(r.detector.primary, ChipDetector)
        self.assertIsInstance(r.cards.detector.primary, ChipCardDetector)
        r.detector(frame())  # still loading: this frame on the CPU, not the camera for good
        r.cards.detector(frame())
        self.assertEqual((r.people.calls, r.cpu_cards.calls), (1, 1))
        self.assertFalse(r.detector.failed)
        self.assertFalse(r.cards.detector.failed)
        self.assertIn('(UGen300 restarting)', r.detector.served)
        self.wait(lambda: self.fb.primary.camera and self.fb.primary.cards_on_chip)
        r.detector(frame())
        r.cards.detector(frame())
        self.assertEqual((r.people.calls, r.cpu_cards.calls), (1, 1), 'once loaded, the chip reads people and cards')
        self.assertIn('child process', r.detector.served)
        self.assertIn('child process', r.cards.served)
        self.assertTrue(r.cards.chip_ready())

    def test_no_camera_asked_for_installs_nothing(self):
        self.fb = backend(camera=False, card_hef=None)
        r = Room()
        self.watch = server.camera_on_chip_child(r, self.fb)
        self.assertIs(r.detector, r.people)
        self.assertIs(r.cards.detector, r.cpu_cards)
        self.watch.stop()
        self.watch = server.camera_on_chip_child(None, self.fb)  # no room counter at all: only the watch

    def test_no_card_hef_keeps_the_cards_on_the_cpu(self):
        self.fb = backend(card_hef=None)
        r = Room()
        self.watch = server.camera_on_chip_child(r, self.fb)
        self.assertIsInstance(r.detector.primary, ChipDetector)
        self.assertIs(r.cards.detector, r.cpu_cards)

    def test_cards_the_cpu_took_over_go_back_to_a_new_chip_child(self):
        os.environ['ROBINSAVE_CHIP_STAGED'] = '0'
        self.fb = backend()
        r = Room()
        self.watch = server.camera_on_chip_child(r, self.fb)
        MODE.write_text('BOOM')  # the card model answers with an error, twice: the CPU reads the cards from now on
        r.cards(frame())
        r.cards(frame())
        self.assertTrue(r.cards.detector.failed)
        MODE.write_text('ok')
        r.cards(frame())
        self.assertEqual(room.card_label(r.cards.served), 'cpu (chip failed)')  # same child: still the CPU
        self.assertFalse(r.cards.chip_ready())
        self.fb.primary_down(RuntimeError('pulled'))  # the stick is pulled and a new child comes up
        self.wait(lambda: not self.fb.primary_failed and self.fb.recoveries == 1)
        self.assertFalse(r.cards.detector.failed, 'a new chip child gets the cards back')
        self.assertTrue(r.cards.chip_ready())
        r.cards(frame())
        self.assertEqual(room.card_label(r.cards.served), 'chip')

    def test_a_card_model_that_does_not_load_is_tried_again_by_the_next_child(self):
        os.environ.update(ROBINSAVE_CHIP_STAGED='0', FAKE_CHIP_CARD_LOAD='fail')
        try:
            self.fb = backend()
            r = Room()
            self.watch = server.camera_on_chip_child(r, self.fb)
            r.cards(frame())
            self.assertTrue(r.cards.detector.failed)  # this child has no card model: the CPU reads
            self.assertEqual(r.cpu_cards.calls, 1)
        finally:
            os.environ.pop('FAKE_CHIP_CARD_LOAD', None)
        self.fb.primary_down(RuntimeError('pulled'))
        self.wait(lambda: not self.fb.primary_failed and self.fb.recoveries == 1)
        r.cards(frame())
        self.assertEqual(room.card_label(r.cards.served), 'chip')
        self.assertEqual(r.cpu_cards.calls, 1)


if __name__ == '__main__':
    unittest.main()
