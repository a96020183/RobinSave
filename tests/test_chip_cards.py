"""Card detector v2 on the chip child (split C, 12-03) with the stand-in chip (tests/fake_chip.py): no hardware.

Checked here: with the switch on, the child loads the card model next to the person detector and the parent reads
cards through it (ChipCardDetector, the same boxes as merging the tiles here); a busy chip sends that frame to the CPU
and the chip is asked again next frame; a speech call waiting for the chip goes first; a hung child or a pulled stick
restarts the child (CPU meanwhile, cards back on the chip after); two card-model errors leave the cards on the CPU for
good; a card HEF that does not load leaves them on the CPU; switch off = v1, unchanged. Count pace: on the chip a count
reads frames until CARD_BUDGET_S, and stops after a frame the CPU had to read.
Run: python -m unittest tests.test_chip_cards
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
os.environ['ROBINSAVE_CHIP_STAGED'] = '0'  # these tests load every model before 'ready'; tests/test_chip_staged.py covers the staged start
MODE = Path(tempfile.gettempdir()) / f'robinsave_fake_card_mode_{os.getpid()}.txt'
os.environ['FAKE_CHIP_CARD_FILE'] = str(MODE)

from backends import FallbackBackend, _card_hef_on_chip, card_v2, room  # noqa: E402
from backends.common import JOBS  # noqa: E402
from backends.chip_process import ChipBusy, ChipCardDetector, ChipProcess  # noqa: E402

BUDGETS = {'intent': 2.0, 'transcribe_samples': 2.0, 'detect': 2.0, 'card_tiles': 2.0}
TILE_BOX = np.array([[100, 100, 160, 185, 0.9, 0]], np.float32)  # what the fake chip answers for every tile
PEOPLE = [[100, 200, 300, 700, .9], [500, 220, 700, 700, .9]]


def frame():
    return np.full((1080, 1920, 3), 120, np.uint8)


def expected(bgr):
    tiles, meta, size, f = card_v2.cut(bgr)
    return card_v2.merge([TILE_BOX.copy() for _ in tiles], meta, size, f)


def mode(m):
    MODE.write_text(m)


class CpuCards:
    name = 'card YOLOX-Tiny v2 (CPU, onnxruntime)'

    def __init__(self):
        self.calls = 0

    def __call__(self, bgr):
        self.calls += 1
        return np.array([[150, 120, 210, 205, 0.9, 2]], np.float64)  # one green card: tells CPU frames apart


class People:
    name = 'stub people'

    def __call__(self, img):
        return np.array(PEOPLE, np.float32) if img.shape[1] == 1280 else np.zeros((0, 5), np.float32)


class Spare:
    def intent(self, text, *a, **kw):
        return {'intent': 'REFUSE', 'pid': 'cpu'}

    def transcribe_samples(self, *a, **kw):
        return {'text': '我不要', 'pid': 'cpu'}

    def health(self):
        return {}

    def release(self):
        pass


def chip(card_hef='fake_card.hef'):
    return ChipProcess(camera=True, budgets=BUDGETS, card_hef=card_hef)


class ChipCards(unittest.TestCase):
    def setUp(self):
        mode('ok')
        self.fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.5)
        self.cpu = CpuCards()
        self.cards = card_v2.CardFinder(self.cpu)
        self.cards.use_chip(ChipCardDetector(self.fb))

    def tearDown(self):
        self.fb.release()
        MODE.unlink(missing_ok=True)

    def wait_back(self):
        deadline = time.time() + 60
        while self.fb.primary_failed and time.time() < deadline:
            time.sleep(0.2)
        self.assertFalse(self.fb.primary_failed, 'a new chip child came up')

    def test_v2_is_read_on_the_child_with_the_same_boxes(self):
        self.assertTrue(self.fb.primary.cards_on_chip)
        self.assertTrue(self.fb.primary.health()['process']['cards_on_chip'])
        img = frame()
        got = self.cards.detector(img)
        np.testing.assert_allclose(got, expected(img), rtol=1e-5)
        self.assertEqual(self.cpu.calls, 0)
        self.assertIn('child process', self.cards.served)
        self.assertEqual(room.card_label(self.cards.served), 'chip')
        self.assertTrue(self.cards.on_chip())
        self.assertEqual(self.cards.detector.primary.passes, 9)

    def test_a_count_on_the_child_reports_who_read_the_cards(self):
        old = room.CARD_BUDGET_S
        room.CARD_BUDGET_S = 30.0  # the fake's pipe time is not the chip's: read every frame here
        try:
            c = room.RoomCounter(detector=People(), cards=self.cards)
            c._grab = lambda: [frame() for _ in range(5)]
            out = c.count()
        finally:
            room.CARD_BUDGET_S = old
        self.assertEqual((out['frames'], out['cards_by']), (5, 'chip'))
        self.assertIn('child process', out['cards'])
        st = c.cards_state()
        self.assertEqual((st['model'], st['counts_by'], st['on_chip_now'], st['last_count_on_chip'], st['chip_failed_for_good']),
                         ('v2', {'chip': 1}, True, True, False))

    def test_job_ms_says_how_long_a_card_frame_took_and_where(self):
        JOBS.clear()
        self.cards(frame())
        ms, where = JOBS.snapshot()
        self.assertEqual(where['cards'], 'chip')
        self.assertGreater(ms['cards'], 0)
        mode('BUSY')
        self.cards(frame())
        ms2, where2 = JOBS.snapshot()
        self.assertEqual(where2['cards'], 'cpu')  # the CPU read that frame: its time alone, not mixed with the chip's
        mode('ok')
        self.cards(frame())
        self.assertEqual(JOBS.snapshot()[1]['cards'], 'chip')
        self.assertEqual(self.fb.health()['fallback']['state'], 'up')

    def test_busy_reads_that_frame_on_the_cpu_and_asks_the_chip_again(self):
        mode('BUSY')
        self.cards(frame())
        self.assertEqual((self.cpu.calls, room.card_label(self.cards.served)), (1, 'cpu (chip busy)'))
        self.assertFalse(self.cards.detector.failed)
        self.assertFalse(self.cards.on_chip())    # the last frame was the CPU's (last_count_on_chip)...
        self.assertTrue(self.cards.chip_ready())  # ...but the chip is up with the card model on it (on_chip_now)
        mode('ok')
        self.cards(frame())
        self.assertEqual((self.cpu.calls, room.card_label(self.cards.served)), (1, 'chip'))

    def test_a_waiting_speech_call_goes_first(self):
        p = self.fb.primary
        p.speech_waiting = 1  # a second-ear call is waiting for the slot
        with self.assertRaises(ChipBusy):
            p.card_tiles([frame()[:640, :640]])
        self.cards(frame())
        self.assertEqual(room.card_label(self.cards.served), 'cpu (chip busy)')
        self.assertGreaterEqual(p.health()['process']['camera_yielded_to_speech'], 2)
        p.speech_waiting = 0
        self.cards(frame())
        self.assertEqual(room.card_label(self.cards.served), 'chip')

    def test_chunks_of_tiles_a_call_give_the_same_boxes(self):
        p, img = self.fb.primary, frame()
        for per_call, calls in ((None, 9), (1, 9), (2, 5), (3, 3), (9, 1)):  # None: ROBINSAVE_CARD_CHUNK's default, 1
            det = ChipCardDetector(self.fb, tiles_per_call=per_call)
            before = p.calls
            np.testing.assert_allclose(det(img), expected(img), rtol=1e-5)
            self.assertEqual(p.calls - before, calls, per_call)
        os.environ['ROBINSAVE_CARD_CHUNK'] = '4'
        try:
            self.assertEqual(ChipCardDetector(self.fb).per_call, 4)
        finally:
            os.environ.pop('ROBINSAVE_CARD_CHUNK', None)

    def test_speech_waiting_between_two_chunks_takes_the_chip(self):
        p = self.fb.primary
        sent = []
        real = p.card_tiles

        def one_chunk_then_speech(tiles):
            sent.append(len(tiles))
            out = real(tiles)
            p.speech_waiting = 1  # a second-ear call arrives while the first chunk was on the chip
            return out
        p.card_tiles = one_chunk_then_speech
        self.cards.use_chip(ChipCardDetector(self.fb, tiles_per_call=3))  # chunks of 3 (the default is 1 since 12-04)
        try:
            self.cards(frame())
        finally:
            del p.card_tiles
            p.speech_waiting = 0
        self.assertEqual(sent, [3, 3])  # the second chunk was refused at once (ChipBusy), the third never sent
        self.assertEqual(room.card_label(self.cards.served), 'cpu (chip busy)')
        self.assertEqual(self.cpu.calls, 1)
        self.cards(frame())
        self.assertEqual(room.card_label(self.cards.served), 'chip')

    def test_two_card_model_errors_leave_the_cards_on_the_cpu_for_good(self):
        mode('BOOM')
        self.cards(frame())
        self.assertFalse(self.cards.detector.failed)
        self.cards(frame())
        self.assertTrue(self.cards.detector.failed)
        self.assertFalse(self.fb.primary_failed, 'the chip itself keeps serving speech and people')
        mode('ok')
        self.cards(frame())
        self.assertEqual(room.card_label(self.cards.served), 'cpu (chip failed)')

    def test_a_hung_child_is_replaced_and_the_cards_come_back(self):
        mode('HANG')
        t0 = time.monotonic()
        self.cards(frame())
        self.assertLess(time.monotonic() - t0, 5)
        self.assertEqual(room.card_label(self.cards.served), 'cpu (chip restarting)')  # a timeout, not a failure
        self.assertFalse(self.cards.detector.failed)
        mode('ok')
        self.cards(frame())  # while the child restarts
        self.assertEqual(self.cpu.calls, 2)
        self.wait_back()
        self.assertTrue(self.fb.primary.cards_on_chip, 'the new child loads the card model too')
        self.cards(frame())
        self.assertEqual(room.card_label(self.cards.served), 'chip')

    def test_a_pulled_stick_restarts_the_child_not_the_cards(self):
        present = [False]
        self.fb.stick_present = lambda: present[0]  # the USB scan finds no stick
        os.environ['FAKE_CHIP_START_FAIL'] = '1'  # and no new child can open it until it is back
        try:
            mode('GONE')
            self.cards(frame())
            self.assertTrue(self.fb.primary_failed)
            self.assertFalse(self.cards.detector.failed)
            self.assertEqual(room.card_label(self.cards.served), 'cpu (chip unplugged)')
            self.assertIn('(UGen300 unplugged)', self.cards.served)
            self.assertFalse(self.cards.on_chip())
            self.assertFalse(self.cards.chip_ready())
            self.assertEqual(self.fb.health()['fallback']['state'], 'unplugged')
            mode('ok')
            self.cards(frame())
            self.assertEqual(room.card_label(self.cards.served), 'cpu (chip unplugged)')
        finally:
            os.environ.pop('FAKE_CHIP_START_FAIL', None)
        present[0] = True  # plugged back: the restart loop sees it on its next scan
        mode('ok')
        self.wait_back()
        # 12-05 (stage rehearsal): back and loaded, before any count: the last frame was the CPU's, yet the chip is ready.
        # /api/health says on_chip_now true at once, so the judge page can ask for the one count that shows it.
        self.assertFalse(self.cards.on_chip())
        self.assertTrue(self.cards.chip_ready())
        c = room.RoomCounter(detector=People(), cards=self.cards)
        self.assertEqual((c.cards_state()['on_chip_now'], c.cards_state()['last_count_on_chip']), (True, False))
        self.cards(frame())
        self.assertEqual(room.card_label(self.cards.served), 'chip')
        self.assertTrue(self.cards.on_chip())


class Switch(unittest.TestCase):
    def tearDown(self):
        os.environ.pop('ROBINSAVE_CARD_MODEL', None)
        os.environ.pop('FAKE_CHIP_CARD_LOAD', None)

    def test_switch_off_is_v1_and_no_card_model_on_the_chip(self):
        os.environ['ROBINSAVE_CARD_MODEL'] = 'v1'
        self.assertIsNone(_card_hef_on_chip())
        p = chip(card_hef=None)
        try:
            self.assertFalse(p.cards_on_chip)
            self.assertEqual(p.info['cards_error'], 'off')
            self.assertEqual(p.detect('frame'), [[0, 0, 10, 10]], 'the person detector is unchanged')
        finally:
            p.release()
        c = room.RoomCounter(detector=People())
        self.assertIsNone(c.cards)
        c._grab = lambda: [frame() for _ in range(5)]
        out = c.count()
        # v1 says who read the cards too: the CPU's colour rules, whoever found the people (the stage screen used to
        # read served_by, the person detector, and say the UGen300 was counting the cards)
        self.assertEqual((out['cards'], out['cards_by']), ('v1: colour rules', 'cpu (colour rules)'))
        self.assertEqual(out['frames'], 5)
        self.assertEqual(c.cards_state(), {'model': 'v1 colour patches', 'reads_on': 'host CPU (colour rules, no model)',
                                           'counts_by': {'cpu (colour rules)': 1}})

    def test_v1_cards_are_the_cpus_even_when_the_people_are_found_on_the_chip(self):
        os.environ['ROBINSAVE_CARD_MODEL'] = 'v1'

        class ChipPeople(People):
            name = 'YOLOX-Tiny (UGen300, Hailo-10H, child process)'
        c = room.RoomCounter(detector=room.FallbackDetector(ChipPeople(), People()))
        c._grab = lambda: [frame() for _ in range(5)]
        out = c.count()
        self.assertIn('UGen300', out['served_by'])                   # the people: on the chip
        self.assertEqual(out['cards_by'], 'cpu (colour rules)')      # the cards: not
        self.assertEqual(room.card_label(out['cards_by']), 'cpu')

    def test_v2_that_cannot_load_is_reported_not_silent(self):
        os.environ['ROBINSAVE_CARD_MODEL'] = 'v2'
        old = card_v2.load

        def missing():
            raise FileNotFoundError('card_v2.onnx')
        card_v2.load = missing
        try:
            c = room.RoomCounter(detector=People())
        finally:
            card_v2.load = old
        self.assertIsNone(c.cards)
        st = c.cards_state()
        self.assertEqual(st['model'], 'v1 colour patches')
        self.assertIn('v2 not loaded', st['fallback'])
        self.assertIn('card_v2.onnx', st['fallback'])
        os.environ['ROBINSAVE_CARD_MODEL'] = 'v1'                    # asked for v1: nothing fell back
        self.assertNotIn('fallback', room.RoomCounter(detector=People()).cards_state())

    def test_v2_without_a_hef_does_not_ask_the_child_for_cards(self):
        os.environ['ROBINSAVE_CARD_MODEL'] = 'v2'
        old = card_v2.HEF
        card_v2.HEF = HERE.parent / 'work' / 'no_such_card.hef'
        try:
            self.assertIsNone(_card_hef_on_chip())
        finally:
            card_v2.HEF = old

    def test_a_card_hef_that_does_not_load_leaves_the_cards_on_the_cpu(self):
        os.environ['FAKE_CHIP_CARD_LOAD'] = 'fail'
        fb = FallbackBackend(chip(), Spare, prewarm=True)
        try:
            self.assertFalse(fb.primary.cards_on_chip)
            self.assertIn('HEF not loadable', fb.primary.info['cards_error'])
            self.assertTrue(fb.primary.camera, 'the person detector is still on the chip')
            cpu = CpuCards()
            cards = card_v2.CardFinder(cpu)
            cards.use_chip(ChipCardDetector(fb))
            self.assertFalse(cards.on_chip())
            cards(frame())
            self.assertEqual((cpu.calls, cards.detector.failed), (1, True))
        finally:
            fb.release()


class Pace(unittest.TestCase):
    """How many frames a count reads with v2 (no child: stubs with a set time per frame)."""

    class Slow:
        name, live = 'card YOLOX-Tiny v2 (UGen300, Hailo-10H)', True

        def __init__(self, s, busy_from=None):
            self.s, self.busy_from, self.calls = s, busy_from, 0

        def __call__(self, img):
            self.calls += 1
            if self.busy_from is not None and self.calls >= self.busy_from:
                raise TimeoutError('device busy')
            time.sleep(self.s)
            return np.zeros((0, 6))

    def counter(self, chip):
        cards = card_v2.CardFinder(CpuCards())
        cards.use_chip(chip)
        c = room.RoomCounter(detector=People(), cards=cards)
        c._grab = lambda: [np.full((720, 1280, 3), 120, np.uint8) for _ in range(5)]
        return c

    def test_the_chip_reads_frames_until_the_budget(self):
        old = room.CARD_BUDGET_S
        room.CARD_BUDGET_S = 0.8
        try:
            out = self.counter(self.Slow(0.3)).count()  # 0.3 s a frame: a third would end past 0.8 s
        finally:
            room.CARD_BUDGET_S = old
        self.assertEqual((out['frames'], out['cards_by']), (2, 'chip'))

    def test_a_busy_chip_mid_count_ends_the_count_after_the_cpu_frame(self):
        c = self.counter(self.Slow(0.0, busy_from=3))
        out = c.count()
        self.assertEqual((out['frames'], out['cards_by']), (3, 'cpu (chip busy)'))
        self.assertEqual(c.cards.detector.spare.calls, 1, 'never a second CPU frame in one count')
        self.assertEqual(c.cards_state()['counts_by'], {'cpu (chip busy)': 1})

    def test_still_images_can_stand_in_for_the_cameras_five_frames(self):
        import cv2
        tmp = tempfile.TemporaryDirectory(prefix='知更_')    # not work/ in the repository (it was left behind, empty); a
        self.addCleanup(tmp.cleanup)                          # non-ASCII folder name, as the project path has on our PCs
        path = Path(tmp.name) / '_room_frames_test.png'
        cv2.imencode('.png', np.full((720, 1280, 3), 120, np.uint8))[1].tofile(str(path))
        try:
            # cards=False (v1): where the card pack is installed the default is v2, and on the CPU it reads the middle frame only
            self.assertEqual(room.RoomCounter(detector=People(), image=path, cards=False).count()['frames'], 1)  # the demo: unchanged
            self.assertEqual(room.RoomCounter(detector=People(), image=path, image_frames=5, cards=False).count()['frames'], 5)
        finally:
            path.unlink()


if __name__ == '__main__':
    unittest.main()
