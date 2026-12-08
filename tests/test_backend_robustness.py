"""Corner cases of the chip fallback found in a code review (12-05), with the stand-in chip (tests/fake_chip.py):

* a station started without the stick (--backend auto) starts as split C on the CPU and picks the stick up later;
  a machine with no HailoRT at all gets the plain CPU kit, as before;
* a classifier error in split C reaches the caller as that error, and the server answers 503 (the page then uses its
  rules), not 400 "Invalid input";
* a hedged chip call that ends just as its wait runs out never leaves the chip marked as stuck;
* a failure right after a restart loop handed over a new chip starts a new restart;
* after giving up, a stick that is pulled and plugged in again is tried at once;
* the known-answer check hears a real clip, keeps its own error count and replaces a chip that starts to answer wrong;
* the USB scan runs off the caller's thread: a scan that hangs cannot freeze the station;
* a new chip child gets 45 s to say 'ready' (measured starts: 4.5-15.8 s), not 240 s;
* a restart waits for the old chip process to let go of the stick (a bounded wait), then starts the new one;
* when the chip child says speech is off for good, /api/health says the second ear is not on the chip.
Run: python -m unittest tests.test_backend_robustness
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ['ROBINSAVE_CHIP_FAKE'] = 'fake_chip:make'

import backends  # noqa: E402
import needs  # noqa: E402
import server  # noqa: E402
from backends import FallbackBackend, SplitBackend  # noqa: E402
from backends import chip_process  # noqa: E402
from backends.chip_process import ChipProcess, NoChipYet  # noqa: E402

BUDGETS = {'intent': 2.0, 'transcribe_samples': 2.0, 'detect': 2.0}


class Spare:
    stt_model, llm_model, device = 'cpu ear', 'cpu classifier', 'CPU'

    def intent(self, text, *a, **kw):
        return {'intent': 'REFUSE', 'pid': 'cpu'}

    def transcribe_samples(self, *a, **kw):
        return {'text': '我不要', 'pid': 'cpu'}

    def health(self):
        return {}

    def release(self):
        pass


def chip():
    return ChipProcess(camera=True, budgets=BUDGETS)


def wait(test, cond, limit=40.0, what=''):
    end = time.time() + limit
    while not cond():
        test.assertLess(time.time(), end, what)
        time.sleep(0.1)


class StartWithoutTheStick(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.get(k) for k in ('FAKE_CHIP_START_FAIL', 'ROBINSAVE_HAILO_WAIT_S', 'ROBINSAVE_DOLPHIN_ON_CHIP',
                                                   'ROBINSAVE_TW_PACK', 'ROBINSAVE_CHIP_ROLE', 'ROBINSAVE_USB_WATCH_S', 'ROBINSAVE_CHIP_PROCESS')}
        os.environ.update(FAKE_CHIP_START_FAIL='1', ROBINSAVE_HAILO_WAIT_S='0', ROBINSAVE_DOLPHIN_ON_CHIP='0', ROBINSAVE_TW_PACK='',
                          ROBINSAVE_USB_WATCH_S='0', ROBINSAVE_CHIP_PROCESS='1')
        os.environ.pop('ROBINSAVE_CHIP_ROLE', None)
        self.saved = backends.cpu_kit, chip_process.stick_present, backends._hailo_runtime_here
        backends.cpu_kit = lambda chip_dolphin=None, **kw: Spare()
        self.present = [False]
        chip_process.stick_present = lambda: self.present[0]

    def tearDown(self):
        backends.cpu_kit, chip_process.stick_present, backends._hailo_runtime_here = self.saved
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    @needs.installed('numpy')
    def test_auto_starts_on_the_cpu_and_picks_the_stick_up_later(self):
        sb = backends.load_backend('auto', chip_camera=True)
        try:
            self.assertIsInstance(sb, SplitBackend)
            self.assertIsInstance(sb.chip.primary, NoChipYet)
            self.assertTrue(sb.chip.primary_failed)
            self.assertEqual(sb.intent('我不要')['pid'], 'cpu')          # the turn is answered
            self.assertEqual(sb.transcribe_samples('x', 'zh')['pid'], 'cpu')
            h = sb.health()
            self.assertEqual(h['serving'], 'host CPU')
            self.assertEqual(h['chip']['fallback']['state'], 'unplugged')
            self.assertTrue(h['chip']['fallback']['restarting'])
            self.assertEqual((sb.chip.chip_models['camera'], sb.chip.chip_models['dolphin']), (True, False))
            os.environ.pop('FAKE_CHIP_START_FAIL')  # the stick is plugged in
            self.present[0] = True
            wait(self, lambda: not sb.chip.primary_failed, what='the stick plugged in later was not picked up')
            self.assertIsInstance(sb.chip.primary, ChipProcess)
            self.assertEqual(sb.health()['serving'], 'UGen300')
            self.assertFalse(sb.chip.gave_up)
            self.assertEqual(sb.chip.failures_at, [], 'a station that started without the stick has not failed')
        finally:
            sb.release()

    @needs.installed('numpy')
    def test_the_camera_follows_the_stick_too(self):
        import numpy as np
        from backends import room
        sb = backends.load_backend('auto', chip_camera=True)

        class People:
            name, calls = 'YOLOX-Tiny (CPU, onnxruntime)', 0

            def __call__(self, bgr):
                self.calls += 1
                return np.zeros((0, 5), np.float32)

        class Room:
            cards = None

        r = Room()
        r.detector = cpu = People()
        watch = server.camera_on_chip_child(r, sb.chip)
        try:
            r.detector(np.zeros((240, 320, 3), np.uint8))
            self.assertEqual(cpu.calls, 1)
            self.assertIn('(UGen300 unplugged)', r.detector.served)
            self.assertFalse(r.detector.failed)
            os.environ.pop('FAKE_CHIP_START_FAIL')
            self.present[0] = True
            wait(self, lambda: not sb.chip.primary_failed and sb.chip.primary.camera)
            r.detector(np.zeros((240, 320, 3), np.uint8))
            self.assertEqual(cpu.calls, 1)
            self.assertEqual(room.served_where(r.detector), 'chip')
        finally:
            watch.stop()
            sb.release()

    def test_explicit_hailo_still_fails_without_the_stick(self):
        with self.assertRaises(Exception):
            backends.load_backend('hailo')

    def test_no_hailort_on_the_machine_is_the_plain_cpu_kit(self):
        backends._hailo_runtime_here = lambda: False
        be = backends.load_backend('auto')
        self.assertIsInstance(be, Spare)

    def test_no_hailort_does_not_wait_for_a_chip_that_cannot_come(self):
        """12-06c (W4). --backend auto with no HailoRT waited ROBINSAVE_HAILO_WAIT_S (30 s), starting a chip child every
        3 s that could only fail. It asks whether HailoRT is there before the first start and goes to the CPU kit."""
        os.environ['ROBINSAVE_HAILO_WAIT_S'] = '30'
        backends._hailo_runtime_here = lambda: False
        t0 = time.time()
        be = backends.load_backend('auto')
        self.assertIsInstance(be, Spare)
        self.assertLess(time.time() - t0, 5.0, 'it waited for a chip that cannot come')

    def test_cpu_kit_is_the_product_cpu_side_and_never_looks_for_the_stick(self):
        # --backend cpu is the Stage I station (Whisper-Base); the product without the stick has its own name
        old = backends._chip_in_child
        backends._chip_in_child = lambda *a, **kw: self.fail('cpu-kit must not start a chip child')
        try:
            be = backends.load_backend('cpu-kit', threads=2, chip_camera=True, mandarin_check=True)
        finally:
            backends._chip_in_child = old
        self.assertIsInstance(be, Spare)

    @needs.installed('numpy')
    def test_the_chip_child_is_the_default_and_0_turns_it_off(self):
        # 12-05: split C is what was measured, so a station started with the defaults must be split C
        seen = []
        old = backends._chip_in_child
        backends._chip_in_child = lambda name, hailo_kwargs, camera, cpu_kwargs: seen.append((name, camera)) or 'split C'
        try:
            os.environ.pop('ROBINSAVE_CHIP_PROCESS', None)
            self.assertEqual(backends.load_backend('auto', chip_camera=True), 'split C')
            self.assertEqual(backends.load_backend('hailo'), 'split C')
            os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
            self.assertEqual(backends.load_backend('auto'), 'split C')
            self.assertEqual(seen, [('auto', True), ('hailo', False), ('auto', False)])
            os.environ['ROBINSAVE_CHIP_PROCESS'] = '0'  # the older single-process backend
            import backends.hailo as hailo
            real, hailo.HailoBackend = hailo.HailoBackend, lambda **kw: (_ for _ in ()).throw(RuntimeError('no device'))
            try:
                self.assertIsInstance(backends.load_backend('auto'), Spare)  # its own wait, then the CPU kit
            finally:
                hailo.HailoBackend = real
            self.assertEqual(len(seen), 3, 'with 0 the chip child is not used')
        finally:
            backends._chip_in_child = old


class ClassifierError(unittest.TestCase):
    class Chip:
        primary_failed = False

        def transcribe_samples(self, samples, language='zh'):
            return {'text': '我不要', 'stt_engine': 'taiwanese-whisper', 'elapsed_ms': 5}

        def health(self):
            return {}

        def release(self):
            pass

    class BrokenCpu(Spare):
        def intent(self, text, *a, **kw):
            raise RuntimeError('llama context lost')

    def test_split_c_hands_the_classifier_error_on(self):
        sb = SplitBackend(self.BrokenCpu(), self.Chip())
        heard = sb.transcribe_samples('x', 'zh')
        with self.assertRaisesRegex(RuntimeError, 'llama context lost'):  # was KeyError('r'), which the server called bad input
            sb.intent(heard['text'])

    def post(self, port, path, body, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        c.request('POST', path, body=body, headers=headers or {'Content-Type': 'application/json'})
        r = c.getresponse()
        out = (r.status, json.loads(r.read() or b'{}'))
        c.close()
        return out

    def test_the_server_answers_503_for_a_model_error_and_400_for_bad_input(self):
        class Ai(Spare):
            def intent(self, text):
                raise KeyError('r')  # any error inside the models, whatever its type

            def transcribe_samples(self, samples, language='zh'):
                raise ValueError('decoder state')

        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        old = server.Handler.port, server.Handler.ai, server.decode_audio
        server.Handler.port, server.Handler.ai = httpd.server_address[1], Ai()
        server.decode_audio = lambda data: [0.0] * 1600
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            port = server.Handler.port
            self.assertEqual(self.post(port, '/api/intent', json.dumps({'text': '我不要'}))[0], 503)
            self.assertEqual(self.post(port, '/api/stt', b'x' * 64, {'Content-Type': 'audio/webm'})[0], 503)
            self.assertEqual(self.post(port, '/api/intent', b'not json')[0], 400)
            self.assertEqual(self.post(port, '/api/intent', json.dumps({'text': ''}))[0], 400)
            self.assertEqual(self.post(port, '/api/intent', json.dumps({'text': '我的電話是零九一二三四五六七八'}))[0], 400)  # never classified
        finally:
            httpd.shutdown()
            httpd.server_close()
            server.Handler.port, server.Handler.ai, server.decode_audio = old


class Races(unittest.TestCase):
    def test_a_hedged_call_that_ends_at_the_deadline_is_not_left_stuck(self):
        class Chip(Spare):
            dead = False

            def intent(self, text, *a, **kw):
                time.sleep(0.02)
                return {'intent': 'REFUSE', 'pid': 'chip'}

        fb = FallbackBackend(Chip(), Spare, prewarm=True, hedge_s={'intent': 0.02})
        wait(self, lambda: fb.spare is not None)
        try:
            for _ in range(150):
                fb.intent('我不要')  # the chip, or the CPU when the chip was a hair late
                time.sleep(0.03)     # the late call has ended by now
                self.assertFalse(fb._chip_stuck, 'a call that has returned must not keep the chip marked as stuck')
            self.assertEqual(fb.intent('我不要')['pid'] in ('chip', 'cpu'), True)
        finally:
            fb.release()

    def test_a_failure_right_after_a_restart_starts_a_new_restart(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2)
        try:
            for n in (1, 2, 3):
                fb.primary_down(RuntimeError('gone'))
                wait(self, lambda: fb.recoveries == n, what=f'restart {n} never came')  # asked again at once, each time
            self.assertFalse(fb.primary_failed)
            self.assertFalse(fb.health()['fallback']['restarting'])
        finally:
            fb.release()

    def test_after_giving_up_a_replugged_stick_is_tried_at_once(self):
        os.environ['ROBINSAVE_CHIP_MAX_RESTARTS'] = '0'
        try:
            fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2)
        finally:
            del os.environ['ROBINSAVE_CHIP_MAX_RESTARTS']
        present = [True]
        fb.stick_present = lambda: present[0]
        try:
            fb.intent('CRASH')  # the chip fails with the stick still on USB: with 0 restarts allowed, the station gives up
            wait(self, lambda: fb.gave_up)
            time.sleep(1.5)
            self.assertTrue(fb.primary_failed)
            self.assertEqual(fb.recoveries, 0, 'ten minutes on the CPU unless someone re-plugs the stick')
            present[0] = False  # staff pull the stick ...
            time.sleep(2.2)
            present[0] = True   # ... and plug it in again
            wait(self, lambda: not fb.primary_failed, limit=30, what='the re-plugged stick was not tried')
            self.assertFalse(fb.gave_up)
        finally:
            fb.release()


class RestartWaitsForRelease(unittest.TestCase):
    """A chip process that is still alive when it is declared failed holds the stick until its release() has run.
    The restart used to open the new one at the same moment."""

    def make(self, release_s):
        events = self.events = []

        class Old(Spare):
            dead = False

            def release(self):
                time.sleep(release_s)
                events.append('old released')

        def new():
            events.append('new started')
            return Spare()
        return FallbackBackend(Old(), Spare, prewarm=True, remake_primary=new, retry_s=0.2)

    def test_the_new_chip_process_starts_after_the_old_one_let_go(self):
        fb = self.make(0.6)
        try:
            t0 = time.monotonic()
            fb.primary_down(RuntimeError('two wrong answers'))
            wait(self, lambda: fb.recoveries == 1, what='no restart')
            self.assertEqual(self.events, ['old released', 'new started'])
            # 0.05 s: on Windows time.monotonic() moves in steps of about 15.6 ms while time.sleep() does not, so a
            # 0.6 s release read 0.593 s here on 2 of 5 runs (Python 3.12, Windows 11). Starting the new one before the
            # old one let go would be 0.6 s short, not 7 ms.
            self.assertGreaterEqual(time.monotonic() - t0, 0.6 - 0.05)
            self.assertGreaterEqual(fb.last_recovery_s, 0.6)   # the wait is part of the recovery time it reports
        finally:
            fb.release()

    def test_a_release_that_hangs_is_waited_for_only_so_long(self):
        fb = self.make(3.0)
        fb.release_wait_s = 0.3
        try:
            t0 = time.monotonic()
            fb.primary_down(RuntimeError('two wrong answers'))
            wait(self, lambda: fb.recoveries == 1, what='no restart')
            self.assertLess(time.monotonic() - t0, 2.0)
            self.assertEqual(self.events, ['new started'])     # the old one is still on its way out
        finally:
            fb.release()

    def test_a_chip_process_that_is_already_gone_costs_no_wait(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2)
        try:
            fb.intent('CRASH')                                   # the child dies: nothing to release
            wait(self, lambda: fb.recoveries == 1, what='no restart')
            self.assertFalse(fb._releasing.is_alive())
        finally:
            fb.release()


class EarOffTheChip(unittest.TestCase):
    """Our Taiwanese ear fails twice and no backup is loaded: the chip child says NotOnChip for good ("sticky"), the
    main process stops asking it, and no second ear runs. /api/health must say so; the stage screen reads it."""

    class Chip(Spare):
        dead = False

        def transcribe_samples(self, *a, **kw):
            from backends.hailo import NotOnChip
            raise NotOnChip('speech is off for this chip process (sticky): the Taiwanese ear failed twice')

        def health(self):
            return {'startup': {'second_ear': 'off for this chip process: the Taiwanese ear failed twice, no backup Whisper HEF loaded'}}

    @needs.installed('numpy')   # the stand-in chip's ear takes numpy samples
    def test_health_says_the_ear_is_off_the_chip_and_on_again_after_a_restart(self):
        made = []

        def remake():
            made.append(1)
            return Spare()
        fb = FallbackBackend(self.Chip(), backends._NoSecondEar, prewarm=True, remake_primary=remake, retry_s=0.2)
        wait(self, lambda: fb.spare is not None)
        split = SplitBackend(Spare(), fb)
        try:
            h = split.health()
            self.assertEqual((h['serving'], h['chip']['speech_on_chip'], h['ears']['on_chip']), ('UGen300', True, True))
            self.assertIsNone(fb.transcribe_samples('samples')['text'])     # nobody heard it a second time
            h = split.health()
            self.assertEqual(h['serving'], 'UGen300')                        # the chip process is up: camera, cards, Dolphin
            self.assertEqual(h['chip']['fallback']['on_host_cpu'], ['transcribe_samples'])
            self.assertFalse(h['chip']['speech_on_chip'])
            self.assertFalse(h['ears']['on_chip'])
            self.assertIn('failed twice', h['ears']['why_off'])
            fb.primary_down(RuntimeError('pulled'))
            wait(self, lambda: fb.recoveries == 1, what='no restart')
            h = split.health()                                               # a new chip process starts with our ear again
            self.assertEqual((h['chip']['speech_on_chip'], h['ears']['on_chip']), (True, True))
            self.assertNotIn('why_off', h['ears'])
        finally:
            split.release()


class KnownAnswer(unittest.TestCase):
    """ChipWatch.probe with the stand-in chip. FAKE_CHIP_EAR_FILE is what the chip writes for the reference clip."""

    def setUp(self):
        from backends.chip_process import ChipWatch
        self.ear = Path(tempfile.gettempdir()) / f'robinsave_fake_ear_{os.getpid()}.txt'
        self.ear.write_text('明天下午兩點半的門診請記得帶健保卡', encoding='utf-8')
        os.environ['FAKE_CHIP_EAR_FILE'] = str(self.ear)
        self.fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2)
        self.watch = ChipWatch(self.fb, every_s=3600, idle_s=0.0)
        self.watch.probe_clip = [0.0] * 1600  # the stand-in ignores the samples

    def tearDown(self):
        self.watch.stop()
        self.fb.release()
        os.environ.pop('FAKE_CHIP_EAR_FILE', None)
        self.ear.unlink(missing_ok=True)

    def test_the_reference_is_a_real_sentence_and_the_same_answer_passes(self):
        self.assertTrue(self.watch.probe(self.fb))
        self.assertEqual(self.watch.probe_ref[1], '明天下午兩點半的門診請記得帶健保卡')
        self.ear.write_text('明天下午兩點半的門診請記得帶健保卡。', encoding='utf-8')  # punctuation is not a different answer
        self.assertTrue(self.watch.probe(self.fb))
        s = self.watch.summary()
        self.assertEqual((s['known_answer_ok'], s['known_answer_checks'], s['heartbeat_found_dead']), (True, 2, 0))

    def test_two_wrong_answers_replace_the_chip_and_a_temperature_reading_between_them_does_not_reset_the_count(self):
        self.assertTrue(self.watch.probe(self.fb))
        self.ear.write_text('啊啊啊啊啊啊啊啊', encoding='utf-8')  # the chip starts to return something else, without raising
        self.assertTrue(self.watch.probe(self.fb))
        self.assertFalse(self.watch.summary()['known_answer_ok'])
        self.assertFalse(self.fb.primary_failed, 'one wrong answer is not enough')
        self.watch.tick()  # a temperature reading (ticks % 6 != 0): fine, and it must not forgive the wrong answer
        self.assertEqual(self.watch.errors_in_row, 0)
        self.assertEqual(self.watch.probe_errors, 1)
        self.assertFalse(self.watch.probe(self.fb), 'the second wrong answer replaces the child')
        self.assertEqual(self.watch.missed, 1)
        self.ear.write_text('明天下午兩點半的門診請記得帶健保卡', encoding='utf-8')
        wait(self, lambda: not self.fb.primary_failed and self.fb.recoveries == 1)
        self.assertTrue(self.watch.probe(self.fb))  # the new child sets its own reference
        self.assertTrue(self.watch.summary()['known_answer_ok'])

    def test_an_empty_answer_after_a_reference_is_wrong(self):
        self.assertTrue(self.watch.probe(self.fb))
        self.ear.write_text('NOTHING', encoding='utf-8')
        self.assertTrue(self.watch.probe(self.fb))
        self.assertEqual(self.watch.probe_errors, 1)

    def test_no_reference_is_said_not_counted(self):
        self.ear.write_text('NOTHING', encoding='utf-8')  # the chip hears nothing in the clip from the start
        for _ in range(3):
            self.assertTrue(self.watch.probe(self.fb))
        s = self.watch.summary()
        self.assertIsNone(s['known_answer_ok'])
        self.assertIn('no reference', s['known_answer_note'])
        self.assertFalse(self.fb.primary_failed)

    @needs.installed('numpy')
    def test_an_ear_that_is_not_on_the_chip_or_a_busy_chip_is_not_a_wrong_answer(self):
        self.ear.write_text('OFFCHIP', encoding='utf-8')
        for _ in range(3):
            self.assertTrue(self.watch.probe(self.fb))
        self.assertIn('not on the chip', self.watch.summary()['known_answer_note'])
        self.ear.write_text('BUSY', encoding='utf-8')
        for _ in range(3):
            self.assertTrue(self.watch.probe(self.fb))
        self.assertEqual(self.watch.probe_errors, 0)
        self.assertFalse(self.fb.primary_failed)

    def test_the_tick_runs_the_probe_every_sixth_time_on_an_idle_chip(self):
        wait(self, lambda: not self.fb.primary.loading_now())  # staged start: no heartbeat while a model still loads
        for _ in range(12):
            self.watch.tick()
        self.assertEqual(self.watch.probes, 2)
        self.assertEqual(len(self.watch.log), 12, 'the temperature is still read at every tick')

    def test_the_bundled_clip_is_there(self):
        from backends.chip_process import _probe_clip
        try:
            import av  # noqa: F401
        except ImportError:
            self.skipTest('PyAV not installed')
        clip = _probe_clip()
        self.assertIsNot(clip, False)
        self.assertGreater(len(clip), 16000)  # more than a second of speech


class UsbScanOffThread(unittest.TestCase):
    def test_a_scan_that_hangs_does_not_hold_the_caller(self):
        from backends.chip_process import UsbScan
        gate, calls = threading.Event(), []

        def scan():
            calls.append(1)
            gate.wait(20)
            return False
        s = UsbScan(scan, timeout_s=0.2)
        try:
            t0 = time.monotonic()
            self.assertIsNone(s(), '"cannot tell" while the scan is stuck')   # 12-06c: None, it was True
            self.assertIsNone(s())
            self.assertLess(time.monotonic() - t0, 2.0)
            self.assertEqual(len(calls), 1, 'no second scan is stacked on a stuck one')
            self.assertEqual(s.slow, 2)
        finally:
            gate.set()
        time.sleep(0.3)
        self.assertFalse(s(), 'the next scan answers again')  # a new scan: the stick is not there
        self.assertEqual(len(calls), 2)

    def test_answers_and_errors(self):
        from backends.chip_process import UsbScan
        self.assertTrue(UsbScan(lambda: True)())
        self.assertFalse(UsbScan(lambda: False)())

        def broken():
            raise OSError('no HailoRT')
        self.assertIsNone(UsbScan(broken)(), 'cannot tell = keep the ordinary back-off')

    def test_a_scan_that_cannot_tell_is_neither_a_pull_nor_a_stick_on_usb(self):
        """12-06c. The callers of a scan that failed: the stick is not "missing" (no restart, state not 'unplugged'), the
        heartbeat counts no pull, and a failed restart is not counted as "failed with the stick on USB"."""
        from backends import FallbackBackend
        from backends.chip_process import ChipWatch, UsbScan

        def broken():
            raise OSError('scan failed')

        class Chip:
            dead = False

            def health(self):
                return {}

            def release(self):
                pass
        attempts = []

        def remake():
            attempts.append(1)
            raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
        fb = FallbackBackend(Chip(), lambda: Chip(), prewarm=False, remake_primary=remake)
        fb.retry_s, fb._nap = 0.01, lambda s: time.sleep(0.01)
        fb.stick_present = UsbScan(broken)
        self.addCleanup(fb.release)
        self.assertFalse(fb.stick_missing())
        self.assertIsNone(fb._present())
        watch = ChipWatch(fb, every_s=3600)
        for _ in range(3):
            watch.usb_tick()
        self.assertFalse(fb.primary_failed, 'a scan that cannot tell is not a pull')
        fb.primary_down(RuntimeError('child died'), fb.primary)
        end = time.monotonic() + 5
        while len(attempts) < fb.max_restart_failures + 2 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertGreaterEqual(len(attempts), fb.max_restart_failures + 2)
        self.assertEqual(fb.restart_failures_in_row, 0, 'nobody saw the stick on USB')
        self.assertFalse(fb.gave_up)
        self.assertEqual(fb.health()['fallback']['state'], 'restarting')

    def test_the_station_uses_it(self):
        from backends.chip_process import UsbScan, stick_present
        self.assertIsInstance(stick_present, UsbScan)


class StartBudget(unittest.TestCase):
    def test_a_child_gets_45_s_to_say_ready(self):
        if os.environ.get('ROBINSAVE_CHIP_START_S'):
            self.skipTest('ROBINSAVE_CHIP_START_S is set')
        self.assertEqual(chip_process.START_BUDGET_S, 45.0)


if __name__ == '__main__':
    unittest.main()
