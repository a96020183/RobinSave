"""Unit tests for the room vote counter (backends/room.py) and its server endpoints.

Synthetic frames with a stub person detector check the counting rules: a raised card counts,
a shirt of the same colour does not, lip- or badge-sized patches and wall-sized patches do not,
each person counts once, and a pre-vote baseline removes posters while still counting a card
raised by someone the detector missed. The Hailo path is checked against a stub of the HailoRT
InferModel API (call shape and NMS-by-class parsing), which does NOT prove hardware behaviour.
Run: python tests/test_room.py   (needs opencv-python-headless + numpy; no camera, no model)
"""
import json
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
needs.packages('numpy', 'cv2')   # skipped, with the reason, in a Python that has no AI packages
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cv2  # noqa: E402

from backends import card_v2, room  # noqa: E402

BGR = {'red': (47, 36, 224), 'yellow': (0, 196, 255), 'green': (74, 160, 17)}


def frame():
    rng = np.random.default_rng(0)
    return np.clip(rng.normal(120, 6, (720, 1280, 3)), 0, 255).astype(np.uint8)


def card(img, colour, cx, cy, h=90):
    w = int(h * 148 / 210)
    cv2.rectangle(img, (cx - w // 2, cy - h // 2), (cx + w // 2, cy + h // 2), (255, 255, 255), -1)
    b = max(2, w // 20)
    cv2.rectangle(img, (cx - w // 2 + b, cy - h // 2 + b), (cx + w // 2 - b, cy + h // 2 - b), BGR[colour], -1)
    cv2.line(img, (cx - 8, cy - 8), (cx + 8, cy + 8), (255, 255, 255), 4)  # the white symbol


class Stub:
    name = 'stub'

    def __init__(self, boxes):
        self.boxes = np.array(boxes, np.float32).reshape(-1, 5)

    def __call__(self, img):  # answers for the whole frame only; the two half tiles see nobody
        return self.boxes.copy() if img.shape[1] == 1280 else np.zeros((0, 5), np.float32)


PEOPLE = [[100, 200, 300, 700, .9], [500, 220, 700, 700, .9], [900, 210, 1100, 700, .9]]


class CpuCards:
    """Card model v2 on the CPU, as card_v2.load() gives it where the card pack is installed (no network here)."""
    name = 'card YOLOX-Tiny v2 (CPU, onnxruntime)'

    def __call__(self, img):
        return np.zeros((0, 6), np.float64)


def card_pack(test, installed):
    """For one test, room.card_finder() answers as if v2's files were installed (a CPU CardFinder) or not (None).
    RoomCounter(...) without cards= takes that default, and v2 on the CPU reads the middle frame only (card_frames),
    so the colour-patch tests below pass cards=False (v1) and do not depend on what the machine has (12-06: the
    notebook, which has the card pack, failed three of them)."""
    old = room.card_finder
    room.card_finder = lambda: card_v2.CardFinder(CpuCards()) if installed else None
    test.addCleanup(setattr, room, 'card_finder', old)


class Counting(unittest.TestCase):
    def count(self, img, people=PEOPLE, static=None):
        return room.assign(np.array(people, np.float32), room.card_blobs(img), static)

    def test_raised_cards_count_one_per_person(self):
        img = frame()
        card(img, 'red', 200, 230)
        card(img, 'red', 600, 180)
        card(img, 'green', 1000, 240)
        self.assertEqual(self.count(img), {'red': 2, 'yellow': 0, 'green': 1})

    def test_shirt_of_the_same_colour_is_not_a_vote(self):
        img = frame()
        cv2.rectangle(img, (130, 480), (270, 620), BGR['red'], -1)  # chest height
        card(img, 'yellow', 600, 200)
        self.assertEqual(self.count(img), {'red': 0, 'yellow': 1, 'green': 0})

    def test_lips_and_walls_are_ignored(self):
        img = frame()
        cv2.rectangle(img, (195, 260), (205, 266), BGR['red'], -1)  # lip-sized
        cv2.rectangle(img, (0, 0), (1280, 120), BGR['green'], -1)    # a green wall band
        self.assertEqual(sum(self.count(img).values()), 0)

    def test_two_cards_one_person_counts_once(self):
        img = frame()
        card(img, 'red', 170, 220)
        card(img, 'green', 240, 220, h=70)
        out = self.count(img, people=[PEOPLE[0]])
        self.assertEqual(sum(out.values()), 1)
        self.assertEqual(out['red'], 1)  # the larger card wins

    def test_baseline_removes_posters_and_keeps_missed_people(self):
        before = frame()
        card(before, 'red', 1200, 120, h=80)  # a red poster on the wall, already there
        static = room.card_blobs(before)
        img = before.copy()
        card(img, 'red', 200, 230)
        card(img, 'green', 1000, 240)
        card(img, 'yellow', 800, 240)  # raised by someone the detector missed
        without = self.count(img)
        with_base = self.count(img, static=static)
        self.assertEqual(with_base, {'red': 1, 'yellow': 1, 'green': 1})
        self.assertLessEqual(sum(without.values()), 3)

    def test_median_over_frames(self):
        f = [{'red': 3, 'yellow': 1, 'green': 0, 'people': 9, 'ms': 10},
             {'red': 4, 'yellow': 1, 'green': 0, 'people': 9, 'ms': 12},
             {'red': 0, 'yellow': 0, 'green': 0, 'people': 2, 'ms': 11}]  # a blurred frame
        m = room.median_counts(f)
        self.assertEqual((m['red'], m['yellow'], m['people']), (3, 1, 9))

    def test_median_of_an_even_number_of_frames_rounds_half_up(self):
        # v2 may stop after two frames: 1 card and 2 cards are 2, not 1 (int() used to cut the .5 off)
        f = [{'red': 1, 'yellow': 0, 'green': 2, 'people': 3, 'ms': 10}, {'red': 2, 'yellow': 0, 'green': 2, 'people': 4, 'ms': 13}]
        m = room.median_counts(f)
        self.assertEqual((m['red'], m['yellow'], m['green'], m['people'], m['ms_per_frame'], m['frames']), (2, 0, 2, 4, 12, 2))

    def test_a_count_finds_people_once_and_reads_cards_in_every_frame(self):
        seen = []

        class Counting(Stub):
            def __call__(self, img):
                seen.append(img.shape)
                return super().__call__(img)
        img = frame()
        card(img, 'red', 200, 230)
        c = room.RoomCounter(detector=Counting(PEOPLE), cards=False)
        c._grab = lambda: [img.copy() for _ in range(5)]
        out = c.count()
        self.assertEqual((out['red'], out['frames']), (1, 5))
        self.assertEqual(len(seen), len(room.tiles(img)))  # one frame's tiles, not five frames' worth

    def test_on_the_chip_people_are_found_in_every_frame(self):
        seen = []

        class Chip(Stub):
            name, live = 'chip', True

            def __call__(self, img):
                seen.append(img.shape)
                return super().__call__(img)
        img = frame()
        card(img, 'red', 200, 230)
        fb = room.FallbackDetector(Chip(PEOPLE), Stub(PEOPLE))
        c = room.RoomCounter(detector=fb, cards=False)
        c._grab = lambda: [img.copy() for _ in range(5)]
        self.assertTrue(c.every_frame())
        out = c.count()
        self.assertEqual(out['red'], 1)
        self.assertEqual(len(seen), 5 * len(room.tiles(img)))  # every frame's tiles: people who move are followed
        fb.failed = True  # the CPU spare finds people once again
        self.assertFalse(c.every_frame())

    def test_the_chip_child_finds_people_once_a_count(self):
        """Split C, the default: chip_process.ChipDetector has no `live`, so a count finds people once (on the chip) and
        reads the cards in every frame. Every split-C count time in evaluation/results was measured this way."""
        from backends.chip_process import ChipDetector
        self.assertFalse(hasattr(ChipDetector, 'live'))
        seen = []

        class Fb:  # the FallbackBackend a ChipDetector asks
            primary_failed, recoveries = False, 0

            class primary:
                dead, camera, info = False, True, {}

                @staticmethod
                def detect(img):
                    seen.append(img.shape)
                    return np.array(PEOPLE, np.float32) if img.shape[1] == 1280 else np.zeros((0, 5), np.float32)
        img = frame()
        card(img, 'red', 200, 230)
        c = room.RoomCounter(detector=room.FallbackDetector(ChipDetector(Fb()), Stub(PEOPLE)), cards=False)
        c._grab = lambda: [img.copy() for _ in range(5)]
        self.assertFalse(c.every_frame())
        out = c.count()
        self.assertEqual((out['red'], out['frames']), (1, 5))
        self.assertEqual(len(seen), len(room.tiles(img)))   # one frame's tiles on the chip, not five frames' worth
        self.assertIn('UGen300', out['served_by'])

    def test_a_busy_chip_mid_count_falls_back_to_finding_people_once(self):
        spare_calls = []

        class Busy:
            name, live = 'chip', True

            def __call__(self, img):
                raise TimeoutError('device busy')

        class Spare(Stub):
            def __call__(self, img):
                spare_calls.append(img.shape)
                return super().__call__(img)
        img = frame()
        card(img, 'red', 200, 230)
        c = room.RoomCounter(detector=room.FallbackDetector(Busy(), Spare(PEOPLE)), cards=False)
        c._grab = lambda: [img.copy() for _ in range(5)]
        out = c.count()
        self.assertEqual(out['red'], 1)
        self.assertEqual(len(spare_calls), len(room.tiles(img)))  # one frame's tiles on the CPU, then reused
        self.assertIn('busy', out['served_by'])

    def test_counter_with_still_image_skips_baseline(self):
        img = frame()
        card(img, 'red', 200, 230)
        import tempfile
        tmp = tempfile.TemporaryDirectory(prefix='知更_')    # not work/ in the repository (it was left behind, empty)
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / '_room_test.png'
        cv2.imencode('.png', img)[1].tofile(str(path))  # non-ASCII project path on Windows
        try:
            c = room.RoomCounter(detector=Stub(PEOPLE), image=path, cards=False)
            self.assertEqual(c.baseline().get('skipped'), 'still image')
            out = c.count()
            self.assertEqual(out['red'], 1)
            self.assertEqual(out['people'], 3)
            self.assertFalse(out['baseline'])
        finally:
            path.unlink()


class CardPack(unittest.TestCase):
    """12-06: the tests that count colour patches give the same answer whether or not v2's files are on the machine.
    card_pack() makes room.card_finder() answer either way, so this runs both cases on every machine."""

    def count(self, detector, cards=False, image_frames=None):
        img = frame()
        card(img, 'red', 200, 230)
        kw = {} if cards is None else {'cards': cards}
        if image_frames:   # still images standing in for the camera's frames (the burn-ins pass 5)
            import tempfile
            tmp = tempfile.TemporaryDirectory(prefix='知更_')
            self.addCleanup(tmp.cleanup)
            path = Path(tmp.name) / '_room_pack_test.png'
            cv2.imencode('.png', img)[1].tofile(str(path))
            return room.RoomCounter(detector=detector, image=path, image_frames=image_frames, **kw).count()
        c = room.RoomCounter(detector=detector, **kw)
        c._grab = lambda: [img.copy() for _ in range(5)]
        return c.count()

    def test_v1_reads_five_frames_with_and_without_the_card_pack(self):
        class Chip(Stub):
            name, live = 'chip', True

            def __call__(self, img):
                seen.append(img.shape)
                return super().__call__(img)
        for installed in (False, True):
            with self.subTest(card_pack_installed=installed):
                card_pack(self, installed)
                out = self.count(Stub(PEOPLE))
                self.assertEqual((out['red'], out['frames'], out['cards_by']), (1, 5, 'cpu (colour rules)'))
                seen = []
                out = self.count(room.FallbackDetector(Chip(PEOPLE), Stub(PEOPLE)))
                self.assertEqual((out['red'], len(seen)), (1, 5 * len(room.tiles(frame()))))
                self.assertEqual(self.count(Stub(PEOPLE), image_frames=5)['frames'], 5)

    def test_the_default_follows_the_machine(self):
        # Why the colour tests pass cards=False: without it, an installed v2 counts, and on the CPU it reads one frame.
        card_pack(self, True)
        out = self.count(Stub(PEOPLE), cards=None)
        self.assertEqual((out['frames'], out['cards'], out['cards_by']), (1, 'v2: ' + CpuCards.name, 'cpu'))
        card_pack(self, False)
        out = self.count(Stub(PEOPLE), cards=None)
        self.assertEqual((out['red'], out['frames'], out['cards_by']), (1, 5, 'cpu (colour rules)'))


class Yolox(unittest.TestCase):
    def test_decode_finds_a_person(self):
        raw = np.zeros((1, 3549, 85), np.float32)
        raw[0, :, 4] = -9  # nothing
        i = 1000  # stride-8 cell (x=12, y=19)
        raw[0, i, 0:4] = [0.5, 0.5, np.log(10), np.log(20)]
        raw[0, i, 4] = 0.9
        raw[0, i, 5] = 0.9
        raw[0, :, 4] = np.where(np.arange(3549) == i, 0.9, 0.0)
        boxes = room.decode_yolox(raw, ratio=1.0)
        self.assertEqual(len(boxes), 1)
        x1, y1, x2, y2, s = boxes[0]
        self.assertAlmostEqual((x1 + x2) / 2, (1000 % 52 + 0.5) * 8, places=3)
        self.assertGreater(s, 0.35)

    def test_hailo_nms_result_to_person_boxes(self):
        # HailoRT NMS-by-class: one list per class of [y1, x1, y2, x2, score], normalised to the 416 input
        dets = [np.array([[0.1, 0.2, 0.5, 0.4, 0.8], [0.3, 0.6, 0.9, 0.8, 0.2]], np.float32), np.array([[0, 0, 1, 1, 0.9]], np.float32)]
        boxes = room.person_boxes(dets + [np.zeros((0, 5))] * 78, ratio=416 / 1280)
        self.assertEqual(len(boxes), 1)  # the low-score person and the bicycle are dropped
        np.testing.assert_allclose(boxes[0][:4], [0.2 * 1280, 0.1 * 1280, 0.4 * 1280, 0.5 * 1280], rtol=1e-4)


def hailo_stub(calls):
    """A strict stub of the HailoRT InferModel calls used in hailo-apps' object detection."""
    class Fmt:
        UINT8, FLOAT32 = 'uint8', 'float32'

    class Order:
        def __str__(self):
            return 'FormatOrder.HAILO_NMS_BY_CLASS'

    class Stream:
        name = 'yolox_tiny/nms'
        shape = (80, 5, 100)
        format = types.SimpleNamespace(order=Order())

        def set_format_type(self, t):
            calls.append(('format', t))

        def set_format_order(self, o):
            calls.append(('order', o))

    class Bind:
        def __init__(self, output_buffers):
            assert set(output_buffers) == {'yolox_tiny/nms'}
            self.inp = None

        def input(self):
            return types.SimpleNamespace(set_buffer=lambda b: setattr(self, 'inp', b))

        def output(self):
            dets = [np.array([[0.2, 0.2, 0.8, 0.5, 0.9]], np.float32)] + [np.zeros((0, 5), np.float32)] * 79
            return types.SimpleNamespace(get_buffer=lambda: dets)

    class Configured:
        def create_bindings(self, output_buffers):
            return Bind(output_buffers)

        def set_scheduler_priority(self, p):
            calls.append(('priority', p))

        def run(self, bindings, timeout):
            b = bindings[0]
            assert b.inp.shape == (416, 416, 3) and b.inp.dtype == np.uint8 and b.inp.flags['C_CONTIGUOUS']
            calls.append(('run', timeout))

    class Ctx:
        def __enter__(self):
            return Configured()

        def __exit__(self, *exc):
            calls.append(('unconfigure',))

    class Model:
        def set_batch_size(self, n):
            calls.append(('batch', n))

        def input(self):
            return Stream()

        def output(self):
            return Stream()

        def configure(self):
            return Ctx()

    class Params:
        group_id = None
        scheduling_algorithm = None

    class VDevice:
        @staticmethod
        def create_params():
            return Params()

        def __init__(self, params):
            calls.append(('vdevice', params.group_id, params.scheduling_algorithm))

        def create_infer_model(self, hef):
            calls.append(('hef', Path(hef).name))
            return Model()

        def release(self):
            calls.append(('release',))

    return types.SimpleNamespace(VDevice=VDevice, FormatType=Fmt,
                                 FormatOrder=types.SimpleNamespace(HAILO_NMS_BY_CLASS='HAILO_NMS_BY_CLASS'),
                                 HailoSchedulingAlgorithm=types.SimpleNamespace(ROUND_ROBIN='round_robin'))


class HailoStub(unittest.TestCase):
    """The UGen300 detector uses only InferModel calls from Hailo's public examples."""

    def setUp(self):
        self.calls = []
        sys.modules['hailo_platform'] = hailo_stub(self.calls)

    def tearDown(self):
        del sys.modules['hailo_platform']

    def test_shares_the_backend_device_and_lock(self):
        import threading
        calls = self.calls
        vd = sys.modules['hailo_platform'].VDevice(types.SimpleNamespace(group_id='SHARED', scheduling_algorithm='round_robin'))

        class Backend:  # what HailoBackend exposes: the VDevice, the one device lock, attach()
            vdevice = vd
            lock = threading.Lock()
            attached = []

            def attach(self, model):
                self.attached.append(model)

            def device_call(self, timeout_s):
                assert self.lock.acquire(timeout=timeout_s), 'device busy'
                calls.append(('lock', timeout_s))
                lock = self.lock

                class R:
                    def __enter__(self):
                        return self

                    def __exit__(self, *e):
                        lock.release()
                return R()
        be = Backend()
        det = room.HailoPersonDetector(backend=be, hef='yolox_tiny.hef')
        boxes = det(frame())
        self.assertEqual(len(boxes), 1)
        self.assertEqual([c for c in calls if c[0] == 'vdevice'], [('vdevice', 'SHARED', 'round_robin')])  # no second VDevice
        self.assertIn(('priority', room.CAMERA_PRIORITY), calls)
        self.assertLess(calls.index(('lock', det.wait_s)), calls.index(('run', det.timeout_ms)))
        self.assertFalse(be.lock.locked())
        self.assertIn(det, be.attached)  # the backend releases the camera model before the device
        det.release()
        self.assertNotIn(('release',), calls)  # never frees the device Whisper and Qwen are using
        with self.assertRaises(room.DeviceGone):
            det(frame())

    def test_asks_for_the_nms_layout_it_reads(self):
        from backends import room as r
        det = r.HailoPersonDetector(hef='yolox_tiny.hef')
        self.assertIn(('order', 'HAILO_NMS_BY_CLASS'), self.calls)
        det.release()

    def test_unconfigure_waits_for_a_run_in_flight(self):
        det = room.HailoPersonDetector(hef='yolox_tiny.hef', lock_mode='scheduler')
        self.assertTrue(det.lock.acquire(timeout=1))  # a run() in flight holds the detector's lock
        import threading
        t = threading.Thread(target=det.unconfigure)
        t.start()
        t.join(timeout=0.3)
        self.assertNotIn(('unconfigure',), self.calls)  # still waiting
        det.lock.release()
        t.join(timeout=5)
        self.assertIn(('unconfigure',), self.calls)
        det.release()

    def test_own_device_round_robin_and_release(self):
        det = room.HailoPersonDetector(hef='yolox_tiny.hef')
        self.assertEqual(len(det(frame())), 1)
        self.assertIn(('vdevice', 'SHARED', 'round_robin'), self.calls)
        det.release()
        self.assertIn(('release',), self.calls)

    def test_scheduler_mode_keeps_only_its_own_lock(self):
        import threading
        vd = sys.modules['hailo_platform'].VDevice(types.SimpleNamespace(group_id='SHARED', scheduling_algorithm='round_robin'))

        class Backend:
            vdevice = vd
            lock = threading.Lock()
            attached = []
            dead = False

            def attach(self, model):
                self.attached.append(model)

            def device_call(self, timeout_s):
                raise AssertionError('scheduler mode must not take the shared lock')
        be = Backend()
        det = room.HailoPersonDetector(backend=be, hef='yolox_tiny.hef', lock_mode='scheduler')
        be.lock.acquire()  # speech holds the device: the count still runs, HailoRT's scheduler interleaves
        try:
            self.assertEqual(len(det(frame())), 1)
        finally:
            be.lock.release()
        be.dead = True
        with self.assertRaises(room.DeviceGone):
            det(frame())
        with self.assertRaises(ValueError):
            room.HailoPersonDetector(backend=be, hef='yolox_tiny.hef', lock_mode='free-for-all')

    def test_overlap_check_decides_the_lock_mode_on_the_chip(self):
        import threading
        import time
        from backends.hailo import SELF_TEST
        vd = sys.modules['hailo_platform'].VDevice(types.SimpleNamespace(group_id='SHARED', scheduling_algorithm='round_robin'))

        class Backend:
            vdevice = vd
            lock = threading.Lock()
            attached = []
            dead = False
            llm = object()
            wrong = False

            def attach(self, model):
                self.attached.append(model)

            def raw_intent(self, text):  # the classifier on the device, as HailoBackend.raw_intent
                with self.lock:
                    time.sleep(0.05)
                    return 'OTHER' if self.wrong else dict(SELF_TEST)[text]
        be = Backend()
        det = room.HailoPersonDetector(backend=be, hef='yolox_tiny.hef')
        out = room.overlap_check(be, det)
        self.assertEqual((out['mode'], det.lock_mode), ('scheduler', 'scheduler'))  # counts came back, labels unchanged
        self.assertGreater(out['counts'], 0)
        det.lock_mode, be.wrong = 'shared', True
        self.assertEqual(room.overlap_check(be, det)['mode'], 'shared')  # labels changed under the overlap: keep the lock
        be.wrong = False
        self.assertEqual(room.overlap_check(be, det, budget_s=0.0)['mode'], 'shared')  # counts too slow next to the LLM
        be.llm = None
        self.assertIn('skipped', room.overlap_check(be, det))  # classifier on the host: nothing to overlap with

    def test_busy_device_is_not_a_failure_and_a_released_one_is(self):
        class Busy:
            name = 'hailo'

            def __call__(self, img):
                raise TimeoutError('device busy')

        class Gone:
            name = 'hailo'

            def __call__(self, img):
                raise room.DeviceGone('UGen300 released')
        fb = room.FallbackDetector(Busy(), Stub(PEOPLE))
        for _ in range(3):
            self.assertEqual(len(fb(frame())), 3)  # the count runs on the CPU this once
        self.assertFalse(fb.failed)
        self.assertEqual(fb.busy, 3)
        self.assertIn('UGen300 busy', fb.served)  # the count says who took it
        fg = room.FallbackDetector(Gone(), Stub(PEOPLE))
        fg(frame())
        self.assertTrue(fg.failed)

    def test_a_chip_that_says_why_is_not_called_busy(self):
        class Off:
            name = 'hailo'
            why = None

            def off_reason(self):
                return self.why

            def __call__(self, img):
                raise TimeoutError('UGen300 restarting')
        off = Off()
        fb = room.FallbackDetector(off, Stub(PEOPLE))
        fb(frame())
        self.assertIn('(UGen300 busy)', fb.served)  # the chip is up: speech holds it
        for word in ('unplugged', 'restarting', 'hot'):
            off.why = word
            fb(frame())
            self.assertIn(f'(UGen300 {word})', fb.served)
            self.assertEqual(room.card_label(fb.served), f'cpu (chip {word})')
            self.assertTrue(room.cpu_this_once(fb.served))
            self.assertEqual(room.served_where(fb), 'cpu')
        self.assertFalse(fb.failed)
        self.assertEqual(room.card_label('card YOLOX-Tiny v2 (UGen300, Hailo-10H, child process)'), 'chip')

    def test_people_job_ms_says_where_each_detection_ran(self):
        from backends.common import JOBS

        class Chip:
            name = 'YOLOX-Tiny (UGen300, Hailo-10H)'

            def __call__(self, img):
                return Stub(PEOPLE)(img)
        JOBS.clear()
        fb = room.FallbackDetector(Chip(), Stub(PEOPLE))
        room.people_in(frame(), fb)
        ms, where = JOBS.snapshot()
        self.assertEqual(where['people'], 'chip')
        self.assertGreaterEqual(ms['people'], 0)
        room.people_in(frame(), Stub(PEOPLE))
        self.assertEqual(JOBS.snapshot()[1]['people'], 'cpu')

    def test_a_hailort_timeout_is_busy_for_the_camera(self):
        class HailoRTTimeout(Exception):
            pass

        class Slow:
            name = 'hailo'

            def __call__(self, img):
                raise HailoRTTimeout('HAILO_TIMEOUT')
        fb = room.FallbackDetector(Slow(), Stub(PEOPLE))
        for _ in range(3):
            self.assertEqual(len(fb(frame())), 3)
        self.assertFalse(fb.failed)

    def test_two_device_errors_hand_the_camera_to_the_cpu(self):
        class Broken:
            name = 'hailo'

            def __call__(self, img):
                raise RuntimeError('USB device removed')
        spare = Stub(PEOPLE)
        fb = room.FallbackDetector(Broken(), spare)
        self.assertEqual(len(fb(frame())), 3)
        self.assertFalse(fb.failed)
        fb(frame())
        self.assertTrue(fb.failed)
        self.assertIn('UGen300 failed', fb.name)


class ImportCheck(unittest.TestCase):
    def test_room_check_csv_becomes_numbers_only(self):
        import os, subprocess, tempfile
        d = Path(tempfile.mkdtemp())
        (d / 'room_check_2026-10-25.csv').write_text(
            'check,cam_red,cam_yellow,cam_green,cam_people,real_red,real_yellow,real_green,farthest_m\n'
            '1,5,1,0,7,5,1,0,6\n2,3,3,1,7,4,2,1,6.5\n3,0,1,4,7,0,2,4,\n', encoding='utf-8')
        out = d / 'live.json'
        env = dict(os.environ, ROOM_CHECK_DIR=str(d), ROOM_CHECK_OUT=str(out))
        subprocess.run([sys.executable, str(ROOT / 'tools' / 'import_room_check.py')], env=env, check=True, capture_output=True)
        j = json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual((j['votes'], j['majority_right'], j['majority_scored'], j['farthest_m']), (3, 2, 3, 6.5))
        self.assertEqual(j['cards_raised'], 19)


class Server(unittest.TestCase):
    def test_tally_accepts_only_three_small_counts(self):
        import server
        t = server.Tally()
        rec = {'caseId': 'investment', 'heldFirm': True, 'hungUp': True, 'verified': False, 'verdictCorrect': True}
        t.add({**rec, 'roomMoney': {'red': 7, 'yellow': 2, 'green': 1}})
        t.add(rec)
        self.assertEqual(t.snapshot()['money_votes'], [{'red': 7, 'yellow': 2, 'green': 1}])
        for bad in ({'red': 7}, {'red': -1, 'yellow': 0, 'green': 0}, {'red': True, 'yellow': 0, 'green': 0},
                    {'red': 1, 'yellow': 0, 'green': 0, 'face': 'x'}, 'red'):
            with self.assertRaises(ValueError):
                t.add({**rec, 'roomMoney': bad})
        json.dumps(t.snapshot())

    def test_health_has_host_cpu_and_job_times_and_the_judge_replay_is_served(self):
        import http.client
        import threading
        from http.server import ThreadingHTTPServer

        import server
        from backends.common import JOBS
        JOBS.clear()
        JOBS.add('cards', 160, 'chip')
        JOBS.add('cards', 170, 'chip')
        JOBS.add('cards', 1240, 'cpu')  # the stick is pulled: the CPU time alone, not a mix
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        old_port, server.Handler.port = server.Handler.port, httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            server.HOST_CPU.start()
            deadline = time.time() + 5
            while server.HOST_CPU.pct() is None and time.time() < deadline:
                time.sleep(0.1)

            def get(path):
                c = http.client.HTTPConnection('127.0.0.1', server.Handler.port, timeout=10)
                c.request('GET', path)
                r = c.getresponse()
                out = (r.status, r.read())
                c.close()
                return out
            status, body = get('/api/health')
            h = json.loads(body)
            self.assertEqual(status, 200)
            self.assertIsInstance(h['host_cpu_pct'], (int, float))
            self.assertTrue(0 <= h['host_cpu_pct'] <= 100)
            self.assertEqual((h['job_ms'], h['job_where']), ({'cards': 1240.0}, {'cards': 'cpu'}))
            status, body = get('/judge_mock.json')
            self.assertEqual(status, 200)
            self.assertEqual([s['id'] for s in json.loads(body)['states']], ['normal', 'busy', 'unplugged', 'restarting', 'loading', 'back', 'hot'])
            self.assertEqual(get('/judge_mock.json.bak')[0], 404)
        finally:
            httpd.shutdown()
            httpd.server_close()
            server.Handler.port = old_port
            JOBS.clear()


if __name__ == '__main__':
    unittest.main(verbosity=2)
