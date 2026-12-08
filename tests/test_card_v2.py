"""Unit tests for the card detector v2 (backends/card_v2.py; the default since 12-05) and its switch in backends/room.py.

No model and no chip: the network is replaced by stubs. Checked here: the default stays v1; tiling and merging
(a box cut by an inner tile edge is dropped, the whole-frame pass only adds large cards, one card seen in two
tiles counts once); reading HailoRT's NMS-by-class result; the UGen300 class feeds BGR uint8 640x640 tiles in a
single device turn; v2 boxes go through the product's own rules (above the shoulders, one card per person,
pre-vote baseline). The stub of the InferModel API does NOT prove hardware behaviour (tools/card_v2_bench.py does).
Run: python tests/test_card_v2.py
"""
import os
import sys
import threading
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
needs.packages('numpy', 'cv2')   # skipped, with the reason, in a Python that has no AI packages
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backends import card_v2, room  # noqa: E402

PEOPLE = [[100, 200, 300, 700, .9], [500, 220, 700, 700, .9], [900, 210, 1100, 700, .9]]


def frame(h=720, w=1280):
    return np.clip(np.random.default_rng(0).normal(120, 6, (h, w, 3)), 0, 255).astype(np.uint8)


class People:
    name = 'stub people'

    def __call__(self, img):  # answers for the whole frame only; the two half tiles see nobody
        return np.array(PEOPLE, np.float32) if img.shape[1] == 1280 else np.zeros((0, 5), np.float32)


class Boxes:
    """A card detector that answers with fixed boxes [x1, y1, x2, y2, score, class] in frame pixels."""
    name = 'stub cards'

    def __init__(self, boxes):
        self.boxes, self.calls = np.array(boxes, np.float64).reshape(-1, 6), 0

    def __call__(self, img):
        self.calls += 1
        return self.boxes.copy()


def box(cx, cy, colour, score=0.9, w=60, h=85):
    return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, score, room.COLOURS.index(colour)]


class Switch(unittest.TestCase):
    def setUp(self):
        self.old = os.environ.pop('ROBINSAVE_CARD_MODEL', None)

    def tearDown(self):
        os.environ.pop('ROBINSAVE_CARD_MODEL', None)
        os.environ.pop('ROBINSAVE_CARD_FRAMES', None)
        if self.old is not None:
            os.environ['ROBINSAVE_CARD_MODEL'] = self.old

    def test_default_is_v2(self):
        self.assertEqual(room.card_model(), 'v2')
        os.environ['ROBINSAVE_CARD_MODEL'] = 'V1 '
        self.assertEqual(room.card_model(), 'v1')

    def test_v1_switch_is_the_colour_patches(self):
        os.environ['ROBINSAVE_CARD_MODEL'] = 'v1'
        self.assertIsNone(room.card_finder())
        c = room.RoomCounter(detector=People())
        self.assertIsNone(c.cards)
        c._grab = lambda: [frame() for _ in range(5)]
        out = c.count()
        self.assertEqual((out['cards'], out['cards_by']), ('v1: colour rules', 'cpu (colour rules)'))   # v1 names its reader too
        self.assertEqual(out['frames'], 5)

    def test_v2_without_its_files_stays_on_v1(self):  # the default too: a copy without the model files counts with v1
        old = card_v2.ONNX
        card_v2.ONNX = ROOT / 'work' / 'no_such_card_model.onnx'
        try:
            self.assertIsNone(room.card_finder())
            self.assertIn('fallback', room.RoomCounter(detector=People()).cards_state())   # and /api/health says so
        finally:
            card_v2.ONNX = old

    def test_v2_boxes_go_through_the_product_rules(self):
        cards = card_v2.CardFinder(Boxes([
            box(200, 210, 'red'),             # held up by person 1
            box(600, 180, 'green'),           # held up by person 2
            box(1000, 520, 'yellow'),         # on person 3's torso: not a vote
            box(980, 200, 'yellow', 0.3),     # under the score threshold
        ]))
        c = room.RoomCounter(detector=People(), cards=cards)
        img = frame()
        img[150:260, 560:640] = (47, 36, 224)  # a red colour patch v1 would read: ignored while v2 is on
        c._grab = lambda: [img.copy() for _ in range(5)]
        out = c.count()
        self.assertEqual((out['red'], out['yellow'], out['green'], out['people']), (1, 0, 1, 3))
        self.assertEqual(out['cards'], 'v2: stub cards')

    def test_one_card_per_person(self):
        cards = card_v2.CardFinder(Boxes([box(180, 210, 'red'), box(240, 190, 'red', w=40, h=60)]))
        got = room.count_frame(frame(), People(), cards=cards)
        self.assertEqual(got['red'], 1)

    def test_baseline_drops_what_was_there_and_keeps_a_new_card_off_the_body(self):
        poster = box(400, 100, 'green')
        before, after = Boxes([poster]), [poster, box(200, 210, 'green'), box(1245, 150, 'green')]  # 1245: out of every detected person's reach
        cards = card_v2.CardFinder(before)
        c = room.RoomCounter(detector=People(), cards=cards)
        c._grab = lambda: [frame() for _ in range(5)]
        self.assertEqual(c.baseline(), {'static_patches': 1})  # on the CPU: one frame is read
        cards.detector = Boxes(after)
        out = c.count()
        self.assertEqual(out['green'], 2)
        self.assertTrue(out['baseline'])

    def test_cpu_reads_one_frame_and_the_chip_reads_all(self):
        det = Boxes([box(200, 210, 'red')])
        c = room.RoomCounter(detector=People(), cards=card_v2.CardFinder(det))
        frames = [frame() for _ in range(5)]
        c._grab = lambda: frames
        out = c.count()
        self.assertEqual((det.calls, out['frames'], out['red']), (1, 1, 1))
        self.assertIs(c.card_frames(frames)[0], frames[2])  # the middle frame

        class Chip(Boxes):
            name, live = 'chip cards', True
        chip = Chip([box(200, 210, 'red')])
        c.cards.use_chip(chip)
        self.assertTrue(c.cards.on_chip())
        out = c.count()
        self.assertEqual((chip.calls, out['frames'], out['cards']), (5, 5, 'v2: chip cards'))
        os.environ['ROBINSAVE_CARD_FRAMES'] = '3'
        self.assertEqual(len(c.card_frames(frames)), 3)

    def test_a_busy_chip_sends_the_frame_to_the_cpu_spare(self):
        class Busy:
            name, live = 'chip cards', True

            def __call__(self, img):
                raise TimeoutError('device busy')
        spare = Boxes([box(200, 210, 'yellow')])
        cards = card_v2.CardFinder(spare)
        cards.use_chip(Busy())
        self.assertIsInstance(cards.detector, room.FallbackDetector)
        self.assertEqual(cards(frame())[0][0], 'yellow')
        self.assertIn('busy', cards.served)
        self.assertFalse(cards.on_chip())
        self.assertFalse(cards.detector.failed)  # busy is not a failure: the chip is asked again next time


class Tiling(unittest.TestCase):
    def test_a_1080p_frame_is_eight_tiles_and_one_whole_pass(self):
        tiles, meta, size, f = card_v2.cut(frame(1080, 1920))
        self.assertEqual((len(tiles), size, f), (9, (1920, 1080), 1.0))
        self.assertEqual([m[:2] for m in meta[:8]], [(x, y) for y in (0, 440) for x in (0, 512, 1024, 1280)])
        self.assertTrue(all(t.shape == (640, 640, 3) and t.dtype == np.uint8 and t.flags['C_CONTIGUOUS'] for t in tiles))
        self.assertFalse(meta[8][3])
        self.assertAlmostEqual(meta[8][2], 640 / 1920)
        self.assertTrue((tiles[8][360:] == 114).all())  # letterboxed: grey under the picture

    def test_a_narrow_frame_is_brought_to_1920(self):
        _, meta, size, f = card_v2.cut(frame(720, 1280))
        self.assertEqual((size, f), ((1920, 1080), 1.5))
        self.assertEqual(len(meta), 9)

    def test_tiles_keep_bgr(self):
        img = frame(1080, 1920)
        img[:] = (10, 20, 30)
        tiles = card_v2.cut(img)[0]
        self.assertEqual(tuple(tiles[0][0, 0]), (10, 20, 30))  # no swap to RGB: the network was trained on BGR

    def test_raw_heads_decode(self):
        raw = np.zeros((8400, 8), np.float32)
        raw[:, 4] = 0.01
        k = 10 * 80 + 20  # stride 8, row 10, column 20
        raw[k] = [0.5, 0.25, np.log(4), np.log(8), 0.9, 0.1, 0.8, 0.2]
        b = card_v2.raw_boxes(raw)
        self.assertEqual(len(b), 1)
        np.testing.assert_allclose(b[0], [(20.5) * 8 - 16, (10.25) * 8 - 32, (20.5) * 8 + 16, (10.25) * 8 + 32, 0.72, 1], rtol=1e-5)

    def test_hailort_nms_by_class_to_boxes(self):
        dets = [np.zeros((0, 5), np.float32), np.array([[0.1, 0.2, 0.5, 0.4, 0.8], [0, 0, 1, 1, 0.01]], np.float32), np.array([[0.5, 0.5, 0.75, 1.0, 0.3]], np.float32)]
        b = card_v2.nms_boxes(dets)
        self.assertEqual(len(b), 2)  # the 0.01 box is under the floor
        np.testing.assert_allclose(b[0], [0.2 * 640, 0.1 * 640, 0.4 * 640, 0.5 * 640, 0.8, 1], rtol=1e-5)
        self.assertEqual(int(b[1][5]), 2)
        self.assertEqual(card_v2.nms_boxes([]).shape, (0, 6))

    def merged(self, per_tile):
        tiles, meta, size, f = card_v2.cut(frame(1080, 1920))
        boxes = [np.zeros((0, 6))] * len(tiles)
        for i, b in per_tile.items():
            boxes[i] = np.array(b, np.float64).reshape(-1, 6)
        return card_v2.merge(boxes, meta, size, f)

    def test_a_box_cut_by_an_inner_tile_edge_is_dropped(self):
        # tile 0 is the top-left one: its right and bottom edges are inner edges, its left and top are the frame's
        out = self.merged({0: [[600, 100, 640, 160, 0.9, 0], [0, 100, 40, 160, 0.9, 0], [300, 600, 340, 640, 0.9, 1]]})
        self.assertEqual(len(out), 1)
        np.testing.assert_allclose(out[0][:4], [0, 100, 40, 160])

    def test_one_card_in_two_tiles_counts_once_whatever_colour_each_says(self):
        # frame (540..580, 100..160): x 540 in tile 0, x 28 in tile 1 (tile 1 starts at 512)
        out = self.merged({0: [[540, 100, 580, 160, 0.9, 0]], 1: [[28, 101, 68, 160, 0.6, 1]]})
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0][4], int(out[0][5])), (0.9, 0))

    def test_the_whole_frame_pass_only_adds_large_cards(self):
        out = self.merged({8: [[100, 100, 120, 130, 0.9, 2], [300, 100, 340, 160, 0.8, 2]]})  # 60 px and 180 px tall in the frame
        self.assertEqual(len(out), 1)
        np.testing.assert_allclose(out[0][:4], [900, 300, 1020, 480])

    def test_boxes_come_back_in_the_original_frame(self):
        tiles, meta, size, f = card_v2.cut(frame(720, 1280))
        boxes = [np.zeros((0, 6))] * len(tiles)
        boxes[0] = np.array([[150, 150, 210, 240, 0.9, 0]], np.float64)
        out = card_v2.merge(boxes, meta, size, f)
        np.testing.assert_allclose(out[0][:4], [100, 100, 140, 160])
        self.assertEqual(card_v2.blobs(out), [('red', 120.0, 130.0, 40.0, 60.0, 2400.0)])


def hailo_stub(calls, queue=4, refuse_lists=None):
    """A strict stub of the HailoRT InferModel calls the card detector makes (the same calls as the person detector).
    run() takes a list of bindings as HailoRT 5.3 does (each its own frame), at most `queue` (get_async_queue_size).
    refuse_lists: an exception a run() with more than one binding raises (a device that refuses chunked runs)."""
    class Fmt:
        UINT8, FLOAT32 = 'uint8', 'float32'

    class Order:
        def __str__(self):
            return 'FormatOrder.HAILO_NMS_BY_CLASS'

    class Stream:
        name = 'card_yolox_tiny_640/yolox_nms_postprocess'
        shape = (3, 5, 100)
        format = types.SimpleNamespace(order=Order())

        def set_format_type(self, t):
            calls.append(('format', t))

        def set_format_order(self, o):
            calls.append(('order', o))

    class Bind:
        def __init__(self, output_buffers):
            assert set(output_buffers) == {Stream.name}
            assert output_buffers[Stream.name].shape == Stream.shape and output_buffers[Stream.name].dtype == np.float32
            self.inp = None

        def input(self):
            return types.SimpleNamespace(set_buffer=lambda b: setattr(self, 'inp', b))

        def output(self):
            # a red card in the top-left tile only (the stub marks that tile with a 255 pixel)
            hit = self.inp[0, 0, 0] == 255
            red = np.array([[0.25, 0.5, 0.375, 0.5625, 0.9]], np.float32) if hit else np.zeros((0, 5), np.float32)
            return types.SimpleNamespace(get_buffer=lambda: [red, np.zeros((0, 5), np.float32), np.zeros((0, 5), np.float32)])

    class Configured:
        def create_bindings(self, output_buffers):
            return Bind(output_buffers)

        def set_scheduler_priority(self, p):
            calls.append(('priority', p))

        def get_async_queue_size(self):
            return queue

        def wait_for_async_ready(self, timeout_ms=1000, frames_count=1):
            assert frames_count <= queue, 'HailoRT times out: more frames than the async queue'
            calls.append(('ready', timeout_ms, frames_count))

        def run(self, bindings, timeout):
            assert 1 <= len(bindings) <= queue
            assert len({id(b) for b in bindings}) == len(bindings), 'one binding (and output buffer) per frame'
            if len(bindings) > 1 and refuse_lists is not None:
                raise refuse_lists
            for b in bindings:
                assert b.inp.shape == (640, 640, 3) and b.inp.dtype == np.uint8 and b.inp.flags['C_CONTIGUOUS']
            calls.append(('run', timeout, tuple(int(v) for v in bindings[0].inp[1, 1]), len(bindings)))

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
    def setUp(self):
        self.calls = []
        self.before = sys.modules.get('hailo_platform')  # another test module may have its own stand-in loaded
        sys.modules['hailo_platform'] = hailo_stub(self.calls)

    def tearDown(self):
        if self.before is None:
            del sys.modules['hailo_platform']
        else:
            sys.modules['hailo_platform'] = self.before

    def picture(self):
        img = np.full((1080, 1920, 3), (10, 20, 30), np.uint8)  # B, G, R
        img[0, 0, 0] = 255
        return img

    def test_own_device_bgr_tiles_and_nms_by_class(self):
        det = card_v2.HailoCardDetector(chunk=1)
        self.assertIn(('hef', 'card_yolox_tiny_640.hef'), self.calls)
        self.assertIn(('order', 'HAILO_NMS_BY_CLASS'), self.calls)
        self.assertIn(('format', 'uint8'), self.calls)
        self.assertIn(('batch', 1), self.calls)
        boxes = det(self.picture())
        runs = [c for c in self.calls if c[0] == 'run']
        self.assertEqual((len(runs), det.passes), (9, 9))
        self.assertEqual(runs[0][2], (10, 20, 30))  # BGR as it came from the camera: no swap, no normalisation on the host
        self.assertEqual(len(boxes), 1)
        np.testing.assert_allclose(boxes[0], [320, 160, 360, 240, 0.9, 0], rtol=1e-5)
        self.assertEqual(card_v2.blobs(boxes)[0][0], 'red')
        det.release()
        self.assertIn(('release',), self.calls)  # its own device
        with self.assertRaises(room.DeviceGone):
            det(self.picture())

    def test_shares_the_backend_device_and_takes_one_turn_a_frame(self):
        calls = self.calls
        vd = sys.modules['hailo_platform'].VDevice(types.SimpleNamespace(group_id='SHARED', scheduling_algorithm='round_robin'))

        class Backend:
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
        det = card_v2.HailoCardDetector(backend=be)
        det(self.picture())
        self.assertEqual(len([c for c in calls if c[0] == 'lock']), 1)  # nine tiles, one device turn
        self.assertEqual(len([c for c in calls if c[0] == 'vdevice']), 1)  # no second VDevice
        self.assertIn(det, be.attached)
        self.assertFalse(be.lock.locked())
        det.release()
        self.assertNotIn(('release',), calls)  # never frees the device the other models use

    def test_a_busy_device_is_a_timeout_for_the_fallback(self):
        det = card_v2.HailoCardDetector(wait_s=0.05)
        det.lock.acquire()
        try:
            with self.assertRaises(TimeoutError):
                det(self.picture())
        finally:
            det.lock.release()
        spare = Boxes([box(200, 210, 'green')])
        cards = card_v2.CardFinder(spare)
        cards.use_chip(det)
        self.assertTrue(cards.on_chip())
        self.assertEqual(len(cards(self.picture())), 1)
        self.assertEqual(cards.served, det.name)
        det.release()

    def test_chunked_runs_give_the_per_tile_boxes(self):
        img = self.picture()
        img[440, 1024, 0] = 255  # a second tile with a card: the boxes must come back in tile order
        one = card_v2.HailoCardDetector(chunk=1)
        ref_tiles = one.tiles(card_v2.cut(img)[0])
        ref = one(img)
        for n in (2, 3, 4):
            self.calls.clear()
            det = card_v2.HailoCardDetector(chunk=n)
            got_tiles = det.tiles(card_v2.cut(img)[0])
            self.assertEqual(len(got_tiles), 9)
            for a, b in zip(got_tiles, ref_tiles):
                np.testing.assert_array_equal(a, b)
            np.testing.assert_array_equal(det(img), ref)
            runs = [c for c in self.calls if c[0] == 'run']
            self.assertEqual([r[3] for r in runs], ([n] * (9 // n) + ([9 % n] if 9 % n else [])) * 2)
            self.assertTrue(all(c[2] == n for c in self.calls if c[0] == 'ready'), 'waits for room for the whole chunk')
            self.assertIsNone(det.chunk_error)

    def test_default_chunk_setting_and_batch_size(self):
        os.environ.pop('ROBINSAVE_CARD_CHUNK', None)
        self.assertEqual(card_v2.chunk_setting(), 1)  # 12-04: one tile a run until chunk 3 is measured in the station
        det = card_v2.HailoCardDetector()
        det(self.picture())
        self.assertEqual(([c[3] for c in self.calls if c[0] == 'run'], det.runs), ([1] * 9, 9))
        try:
            os.environ['ROBINSAVE_CARD_CHUNK'] = '9'
            os.environ['ROBINSAVE_CARD_BATCH'] = '3'
            self.calls.clear()
            det = card_v2.HailoCardDetector()
            self.assertEqual((det.chunk, det.queue_size, det.batch_size), (4, 4, 3))  # never more than the async queue holds
            self.assertIn(('batch', 3), self.calls)
            os.environ['ROBINSAVE_CARD_CHUNK'] = 'x'
            self.assertEqual(card_v2.chunk_setting(), 1)
        finally:
            os.environ.pop('ROBINSAVE_CARD_CHUNK', None)
            os.environ.pop('ROBINSAVE_CARD_BATCH', None)

    def test_a_device_that_refuses_chunks_goes_back_to_one_tile_a_run(self):
        ref = card_v2.HailoCardDetector(chunk=1)(self.picture())
        sys.modules['hailo_platform'] = hailo_stub(self.calls, refuse_lists=RuntimeError('HAILO_INVALID_OPERATION(6)'))
        det = card_v2.HailoCardDetector(chunk=3)
        self.calls.clear()
        np.testing.assert_array_equal(det(self.picture()), ref)
        self.assertEqual((det.chunk, 'INVALID_OPERATION' in det.chunk_error), (1, True))
        self.assertEqual([c[3] for c in self.calls if c[0] == 'run'], [1] * 9)

    def test_a_timeout_or_a_lost_stick_in_a_chunk_is_not_a_chunking_problem(self):
        for exc, kind in ((TimeoutError('HAILO_TIMEOUT'), TimeoutError), (RuntimeError('HAILO_COMMUNICATION_CLOSED'), RuntimeError)):
            sys.modules['hailo_platform'] = hailo_stub(self.calls, refuse_lists=exc)
            det = card_v2.HailoCardDetector(chunk=3)
            with self.assertRaises(kind):
                det(self.picture())
            self.assertEqual((det.chunk, det.chunk_error), (3, None))

    def test_bench_times_per_tile_and_chunked_in_one_run(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import card_v2_bench
        img = self.picture()
        res = card_v2_bench.chunking(img, [('a.jpg', img)], n=2, chunks=[1, 3, 9], batches=[1, 3], pipe=False)
        self.assertEqual(sorted(res['variants']), ['batch1_chunk1', 'batch1_chunk3', 'batch1_chunk4', 'batch3_chunk1', 'batch3_chunk3', 'batch3_chunk4'])
        for k, v in res['variants'].items():
            self.assertTrue(v['same_boxes_as_per_tile'], k)
            self.assertEqual(v['runs_per_frame'], {1: 9, 3: 3, 4: 3}[v['chunk']])
        self.assertIn(res['suggested']['chunk'], (1, 3, 4))

if __name__ == '__main__':
    unittest.main()
