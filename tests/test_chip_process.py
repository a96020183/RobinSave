"""The chip in a child process (backends/chip_process.py) with a stand-in chip: a hung or crashed child is killed
and replaced while the CPU answers, and the station switches back to the chip. Proves the process plumbing only;
whether a real UGen300 comes back after a kill was measured on the notebook (hailo_exit_modes.json).
Run: python -m unittest tests.test_chip_process  (or discover -s tests)
"""
import os
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ['ROBINSAVE_CHIP_FAKE'] = 'fake_chip:make'
os.environ['ROBINSAVE_CHIP_STAGED'] = '0'  # these tests load every model before 'ready'; tests/test_chip_staged.py covers the staged start

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
needs.packages('numpy')   # skipped, with the reason, in a Python that has no AI packages
from backends import FallbackBackend, is_timeout  # noqa: E402
from backends.chip_process import ChipDetector, ChipGone, ChipHung, ChipProcess  # noqa: E402
from backends.room import FallbackDetector  # noqa: E402

FAST = {'intent': 2.0, 'transcribe_samples': 2.0, 'detect': 2.0}


class Spare:
    name = 'CPU detector'

    def intent(self, text, *a, **kw):
        return {'intent': 'REFUSE', 'pid': 'cpu'}

    def transcribe_samples(self, *a, **kw):
        return {'text': '我不要', 'pid': 'cpu'}

    def __call__(self, bgr):
        return [['cpu']]

    def health(self):
        return {}

    def release(self):
        pass


def chip(**kw):
    return ChipProcess(camera=True, budgets=FAST, **kw)


class ChipProcessTest(unittest.TestCase):
    def test_round_trip_runs_in_another_process(self):
        c = chip()
        try:
            out = c.intent('我不要')
            self.assertEqual(out['intent'], 'REFUSE')
            self.assertNotEqual(out['pid'], os.getpid())
            self.assertEqual(c.transcribe_samples('x')['text'], '我不要')
            self.assertEqual(c.detect('frame'), [[0, 0, 10, 10]])
            self.assertEqual(c.stt_model, 'Fake-Whisper · HEF')
            self.assertTrue(c.camera)
            self.assertEqual(c.thermal()['max_c'], 41.5)
            self.assertEqual(c.health()['process']['alive'], True)
        finally:
            c.release()
        self.assertFalse(c.proc.is_alive())

    def test_hung_call_kills_the_child_inside_its_budget(self):
        c = chip()
        t0 = time.monotonic()
        with self.assertRaises(ChipHung):
            c.intent('HANG')
        self.assertLess(time.monotonic() - t0, 4.0)
        self.assertTrue(c.dead)
        self.assertFalse(c.proc.is_alive())
        with self.assertRaises(ChipGone):
            c.intent('我不要')
        self.assertFalse(is_timeout(ChipHung('x')), 'a hung chip must count as an error, not as busy')

    def test_crashed_child_is_gone(self):
        c = chip()
        with self.assertRaises(ChipGone):
            c.intent('CRASH')
        self.assertTrue(c.dead)

    def test_errors_inside_the_child_keep_their_kind(self):
        c = chip()
        try:
            with self.assertRaises(TimeoutError):
                c.intent('BUSY')
            with self.assertRaises(RuntimeError) as cm:
                c.intent('BOOM')
            self.assertIn('ValueError', str(cm.exception))
            self.assertFalse(c.dead, 'an ordinary error does not kill the child')
        finally:
            c.release()

    def test_failed_start_up_is_reported(self):
        os.environ['FAKE_CHIP_START_FAIL'] = '1'
        try:
            with self.assertRaises(RuntimeError) as cm:
                chip()
            self.assertIn('no UGen300 found', str(cm.exception))
        finally:
            del os.environ['FAKE_CHIP_START_FAIL']

    def test_hang_goes_to_cpu_then_back_to_a_new_chip(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.5)
        try:
            first_pid = fb.intent('我不要')['pid']
            self.assertNotEqual(first_pid, 'cpu')
            self.assertEqual(fb.intent('HANG')['pid'], 'cpu', 'the turn that hung is answered by the CPU')
            self.assertEqual(fb.health()['serving'], 'host CPU')
            deadline = time.time() + 60
            while fb.primary_failed and time.time() < deadline:
                time.sleep(0.2)
            self.assertFalse(fb.primary_failed, 'a new chip process came up')
            out = fb.intent('我不要')
            self.assertNotIn(out['pid'], ('cpu', first_pid))
            h = fb.health()
            self.assertEqual(h['serving'], 'UGen300')
            self.assertEqual(h['fallback']['recoveries'], 1)
            self.assertIsNotNone(h['fallback']['last_recovery_s'])
        finally:
            fb.release()

    def test_camera_uses_cpu_while_restarting_and_never_gives_up(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.5)
        cam = FallbackDetector(ChipDetector(fb), Spare())
        try:
            self.assertEqual(cam('frame'), [[0, 0, 10, 10]])
            self.assertEqual(cam.primary.off_reason(), None)
            os.environ['FAKE_CHIP_START_FAIL'] = '1'  # hold the restart, so the words below are read while it is down
            try:
                self.assertEqual(cam('HANG'), [['cpu']])
                self.assertFalse(cam.failed, 'a restart is not a permanent camera failure')
                self.assertIn('(UGen300 restarting)', cam.served)  # the stick is still there: not "busy", not "unplugged"
                self.assertEqual(cam('frame'), [['cpu']])
                self.assertIn('(UGen300 restarting)', cam.served)
                fb.stick_present, fb._stick_seen = (lambda: False), None  # the USB scan finds no stick
                self.assertEqual(cam('frame'), [['cpu']])
                self.assertIn('(UGen300 unplugged)', cam.served)
                self.assertEqual(fb.health()['fallback']['state'], 'unplugged')
            finally:
                os.environ.pop('FAKE_CHIP_START_FAIL', None)
                fb.stick_present, fb._stick_seen = (lambda: True), None
            deadline = time.time() + 60
            while fb.primary_failed and time.time() < deadline:
                time.sleep(0.2)
            self.assertEqual(cam('frame'), [[0, 0, 10, 10]], 'camera back on the chip')
        finally:
            fb.release()


class BetterThanRestartTest(unittest.TestCase):
    """What we add on top of kill-and-restart: the participant never waits for a slow chip, a chip that died
    between turns is found before the next reply, and a hot chip hands the camera to the CPU."""

    def test_slow_chip_turn_is_answered_by_the_cpu_without_waiting(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, hedge_s={'intent': 0.5})
        try:
            fb._loader.join(5)
            t0 = time.monotonic()
            self.assertEqual(fb.intent('SLOW')['pid'], 'cpu')
            self.assertLess(time.monotonic() - t0, 1.2)
            self.assertEqual(fb.health()['fallback']['hedged'], {'intent': 1})
            time.sleep(1.5)
            self.assertFalse(fb.primary_failed, 'a slow answer is not a failure')
            self.assertNotEqual(fb.intent('我不要')['pid'], 'cpu')
        finally:
            fb.release()

    def test_heartbeat_finds_a_dead_chip_between_turns(self):
        from backends.chip_process import ChipWatch
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.5)
        watch = ChipWatch(fb, every_s=3600)
        try:
            old = fb.primary
            watch.idle_s = 0
            watch.tick()
            self.assertEqual(watch.summary()['now_c'], 41.5)
            old.proc.kill()  # the stick dies while nobody speaks
            old.proc.join(5)
            watch.tick()
            self.assertEqual(watch.missed, 1)
            deadline = time.time() + 60
            while fb.primary is old or fb.primary_failed:
                self.assertLess(time.time(), deadline)
                time.sleep(0.2)
            self.assertNotEqual(fb.intent('我不要')['pid'], 'cpu', 'replaced before the next participant spoke')
        finally:
            watch.stop()
            fb.release()

    def test_hot_chip_gives_the_camera_to_the_cpu_until_it_cools(self):
        import tempfile
        from backends import chip_process
        tf = Path(tempfile.mkdtemp()) / 'temp.txt'
        tf.write_text('50')
        os.environ['FAKE_CHIP_TEMP_FILE'] = str(tf)
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip)
        watch = chip_process.ChipWatch(fb, every_s=3600)
        cam = FallbackDetector(ChipDetector(fb, watch), Spare())
        watch.idle_s = 0
        try:
            watch.tick()
            self.assertEqual(cam('frame'), [[0, 0, 10, 10]])
            tf.write_text(str(chip_process.HOT_C + 1))
            watch.tick()
            self.assertEqual(cam('frame'), [['cpu']])
            tf.write_text(str(chip_process.HOT_C - 2))
            watch.tick()
            self.assertTrue(watch.hot, 'stays on the CPU until it is clearly cooler')
            tf.write_text(str(chip_process.COOL_C))
            watch.tick()
            self.assertEqual(cam('frame'), [[0, 0, 10, 10]])
            self.assertFalse(cam.failed)
            self.assertEqual(watch.summary()['max_c'], chip_process.HOT_C + 1)
        finally:
            del os.environ['FAKE_CHIP_TEMP_FILE']
            watch.stop()
            fb.release()


class NothingHiddenTest(unittest.TestCase):
    """11-29: a pulled stick must not keep saying UGen300; no CPU copy hidden in the child; a stuck chip must not make
    every later turn wait for the hedge again."""

    def test_work_that_left_the_chip_goes_to_the_main_cpu_without_counting_as_an_error(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip)
        try:
            self.assertEqual(fb.intent('OFFCHIP')['pid'], 'cpu')
            self.assertFalse(fb.primary_failed)
            self.assertEqual(fb.health()['fallback']['on_host_cpu'], ['intent'])
            self.assertEqual(fb.intent('我不要')['pid'], 'cpu', 'stays on the main CPU, the chip is not asked again')
            self.assertNotEqual(fb.transcribe_samples('x')['pid'], 'cpu', 'speech still on the chip')
        finally:
            fb.release()

    def test_heartbeat_errors_twice_mean_the_stick_is_gone(self):
        import tempfile
        from backends.chip_process import ChipWatch
        tf = Path(tempfile.mkdtemp()) / 'temp.txt'
        tf.write_text('50')
        os.environ['FAKE_CHIP_TEMP_FILE'] = str(tf)
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2)
        watch = ChipWatch(fb, every_s=3600)
        watch.idle_s = 0
        try:
            old = fb.primary
            tf.write_text('GONE')
            watch.tick()
            self.assertFalse(fb.primary_failed, 'one bad reading is not enough')
            watch.tick()
            self.assertTrue(fb.primary_failed or fb.primary is not old)
            self.assertEqual(watch.missed, 1)
        finally:
            del os.environ['FAKE_CHIP_TEMP_FILE']
            watch.stop()
            fb.release()

    def test_after_one_hedge_the_next_turn_does_not_wait_for_the_stuck_chip(self):
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2,
                             hedge_s={'intent': 0.5, 'transcribe_samples': 0.5})
        try:
            fb._loader.join(5)
            self.assertEqual(fb.intent('HANG')['pid'], 'cpu')
            t0 = time.monotonic()
            self.assertEqual(fb.transcribe_samples('x')['pid'], 'cpu')
            self.assertLess(time.monotonic() - t0, 0.3, 'straight to the CPU while the chip is stuck')
            deadline = time.time() + 60
            while fb.recoveries < 1:
                self.assertLess(time.time(), deadline)
                time.sleep(0.2)
            self.assertNotEqual(fb.intent('我不要')['pid'], 'cpu')
        finally:
            fb.release()


class SplitCTest(unittest.TestCase):
    """Split C (11-30): the CPU hears and labels the turn; the chip is the camera and a second ear that never delays it."""

    class Cpu:
        stt_model = 'Paraformer-zh · host CPU'

        def __init__(self, text='我不要', delay=0.0):
            self.text, self.delay = text, delay

        def transcribe_samples(self, samples, language='zh', *a, **k):
            time.sleep(self.delay)
            return {'text': self.text, 'pid': 'cpu'}

        def intent(self, text, *a, **k):
            return {'intent': 'REFUSE', 'pid': 'cpu'}

        def health(self):
            return {'cpu': True}

        def release(self):
            pass

    def split(self, cpu):
        from backends import SplitBackend, _NoSecondEar
        fb = FallbackBackend(chip(), _NoSecondEar, prewarm=True, remake_primary=chip, retry_s=0.2)
        return SplitBackend(cpu, fb, grace_s=0.5)

    def test_cpu_answers_and_the_second_ear_agrees(self):
        sb = self.split(self.Cpu('我不要', delay=0.2))
        try:
            out = sb.transcribe_samples('x', 'zh')
            self.assertEqual(out['pid'], 'cpu')
            self.assertEqual(out['second_ear'], '我不要')
            self.assertFalse(out['ears_disagree'])
            self.assertEqual(sb.intent('我不要')['pid'], 'cpu')
            self.assertEqual(sb.stt_model, 'Paraformer-zh · host CPU')
            self.assertEqual(sb.health()['ears'], {'heard': 1, 'second_ear_in_time': 1, 'disagree': 0, 'on_chip': True})
            from backends.common import JOBS
            ms, where = JOBS.snapshot()
            self.assertEqual(where['ear'], 'chip')
            self.assertGreater(ms['ear'], 0)
        finally:
            sb.release()

    def test_ears_disagree_is_reported_but_does_not_ask_again_by_default(self):
        sb = self.split(self.Cpu('我現在去轉帳', delay=0.2))
        try:
            out = sb.transcribe_samples('x', 'zh')
            self.assertTrue(out['ears_disagree'])
            self.assertFalse(out['ask_again'])
        finally:
            sb.release()

    def test_a_hung_chip_never_delays_the_turn(self):
        sb = self.split(self.Cpu('我不要'))
        try:
            t0 = time.monotonic()
            out = sb.transcribe_samples('HANG', 'zh')
            self.assertLess(time.monotonic() - t0, 1.2, 'the CPU ear answers; the second ear is just late')
            self.assertEqual(out['text'], '我不要')
            self.assertIsNone(out['second_ear'])
        finally:
            sb.release()

    def test_a_late_second_ear_joins_the_label_without_delaying_the_transcript(self):
        from backends import SplitBackend, _NoSecondEar

        class SlowChip(self.Cpu):
            pass
        fb = FallbackBackend(chip(), _NoSecondEar, prewarm=True, remake_primary=chip, retry_s=0.2)
        sb = SplitBackend(self.Cpu('我不要'), fb, ear_wait_s=2.5)
        try:
            t0 = time.monotonic()
            heard = sb.transcribe_samples('SLOW', 'zh')          # the chip ear takes 1.5 s
            self.assertLess(time.monotonic() - t0, 0.5, 'the transcript does not wait for the chip')
            self.assertIsNone(heard['second_ear'])
            label = sb.intent(heard['text'])
            self.assertEqual(label['second_ear'], '我不要')
            self.assertFalse(label['ears_disagree'])
            self.assertEqual(sb.health()['ears']['second_ear_in_time'], 1)
        finally:
            sb.release()

    class Agrees(Cpu):
        def intent(self, text, *a, **k):
            return {'intent': 'COMPLY' if '轉帳' in (text or '') else 'REFUSE', 'pid': 'cpu'}

    def test_at_the_money_moment_the_chip_ear_is_labelled_too(self):
        import os
        os.environ['FAKE_CHIP_ENGINE'] = 'taiwanese-whisper'   # our own ear on the chip
        sb = self.split(self.Agrees('我現在去轉帳', delay=0.2))   # the fake chip ear hears 我不要
        try:
            heard = sb.transcribe_samples('x', 'zh')
            label = sb.intent(heard['text'])
            self.assertEqual(label['intent'], 'COMPLY')
            self.assertEqual(label['second_label'], 'REFUSE', 'the chip ear disagrees: the page asks a person')
        finally:
            del os.environ['FAKE_CHIP_ENGINE']
            sb.release()

    def test_hailos_genai_second_ear_never_confirms(self):
        sb = self.split(self.Agrees('我現在去轉帳', delay=0.2))   # default fake engine: genai Whisper-Base
        try:
            heard = sb.transcribe_samples('x', 'zh')
            self.assertNotIn('second_label', sb.intent(heard['text']))
        finally:
            sb.release()

    def test_no_second_label_unless_the_station_hears_agreement_or_when_turned_off(self):
        import os
        sb = self.split(self.Cpu('我不要', delay=0.2))
        try:
            heard = sb.transcribe_samples('x', 'zh')
            self.assertNotIn('second_label', sb.intent(heard['text']))
        finally:
            sb.release()
        os.environ['ROBINSAVE_CHIP_CONFIRMS'] = '0'
        os.environ['FAKE_CHIP_ENGINE'] = 'taiwanese-whisper'
        sb = self.split(self.Agrees('我現在去轉帳', delay=0.2))
        try:
            heard = sb.transcribe_samples('x', 'zh')
            self.assertNotIn('second_label', sb.intent(heard['text']))
        finally:
            del os.environ['ROBINSAVE_CHIP_CONFIRMS']
            del os.environ['FAKE_CHIP_ENGINE']
            sb.release()

    def test_text_gap(self):
        from backends import text_gap
        self.assertEqual(text_gap('我不要。', '我不要'), 0.0)
        self.assertGreater(text_gap('我不要', '我現在去轉帳'), 0.5)
        self.assertEqual(text_gap('', ''), 0.0)


class GuardTest(unittest.TestCase):
    def test_temperature_is_read_mid_call_too(self):
        # 12-01 notebook: the camera counts every 1.5 s, so an idle-only heartbeat never ran during a call
        from backends.chip_process import ChipWatch
        fb = FallbackBackend(chip(), Spare, remake_primary=chip)
        watch = ChipWatch(fb, every_s=3600)
        try:
            fb.intent('我不要')
            watch.tick()
            self.assertEqual(len(watch.log), 1, 'a ~1 ms control call: read even right after a turn')
            self.assertEqual(watch.log[0]['max_c'], 41.5)
        finally:
            watch.stop()
            fb.release()

    def test_a_chip_that_keeps_failing_is_left_on_the_cpu(self):
        os.environ['ROBINSAVE_CHIP_MAX_RESTARTS'] = '1'
        try:
            fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.2)
        finally:
            del os.environ['ROBINSAVE_CHIP_MAX_RESTARTS']
        try:
            fb.intent('CRASH')
            deadline = time.time() + 60
            while fb.primary_failed:
                self.assertLess(time.time(), deadline)
                time.sleep(0.2)
            fb.intent('CRASH')
            time.sleep(1.0)
            self.assertTrue(fb.primary_failed)
            self.assertTrue(fb.health()['fallback']['gave_up'])
            self.assertEqual(fb.intent('我不要')['pid'], 'cpu')
        finally:
            fb.release()


class ReplugTest(unittest.TestCase):
    def test_a_replugged_stick_is_tried_at_once_not_after_the_back_off(self):
        import itertools
        made = itertools.count()

        def remake():
            if next(made) < 1:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            return chip()
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=remake, retry_s=30)
        present = {'v': False}
        fb.stick_present = lambda: present['v']
        try:
            fb.intent('CRASH')
            time.sleep(1.0)
            present['v'] = True          # plugged back in
            t0 = time.monotonic()
            while fb.primary_failed:
                self.assertLess(time.monotonic() - t0, 15, 'should not wait the whole 30 s back-off')
                time.sleep(0.2)
        finally:
            fb.release()


class ReplugRehearsalTest(unittest.TestCase):
    """12-04 rehearsal: re-plugs took 37-55 s and the 4th pull left the station on the CPU."""

    def test_libusb_errors_just_after_a_replug_are_retried_every_2_s(self):
        import itertools
        made = itertools.count()
        present = {'v': False}

        def remake():
            n = next(made)
            if not present['v']:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            if n < 3:
                raise RuntimeError('HAILO_LIBUSB_FAILURE')  # still enumerating
            return chip()
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=remake, retry_s=30)
        fb.stick_present = lambda: present['v']
        try:
            fb.intent('CRASH')
            time.sleep(1.0)
            present['v'] = True
            t0 = time.monotonic()
            while fb.primary_failed:
                self.assertLess(time.monotonic() - t0, 15, 'a LIBUSB error after the re-plug must not wait the back-off')
                time.sleep(0.2)
        finally:
            fb.release()

    def test_a_replug_seen_only_by_a_failed_attempt_is_retried_every_2_s(self):
        """12-05e: the stick came back while a restart attempt was running, and that attempt failed on a stick that was
        still enumerating. No scan of the wait had seen it return, so the loop slept the whole back-off (10, 20, 40 ...
        300 s on the station; 30 s here) without looking at USB once."""
        import itertools
        made = itertools.count()
        present = {'v': False}

        def remake():
            n = next(made)
            if n == 0:
                time.sleep(0.5)
                present['v'] = True                           # plugged back in while this attempt is running
            if n < 3:
                raise RuntimeError('HAILO_LIBUSB_FAILURE')    # still enumerating
            return chip()
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=remake, retry_s=30)
        fb.stick_present = lambda: present['v']
        try:
            fb.intent('CRASH')
            t0 = time.monotonic()
            while fb.primary_failed:
                self.assertLess(time.monotonic() - t0, 15, 'a re-plug that only a failed attempt saw must not wait the back-off')
                time.sleep(0.2)
            self.assertEqual(next(made), 4)                   # three failures, then the chip
        finally:
            fb.release()

    def test_pulled_cables_do_not_count_toward_giving_up(self):
        os.environ['ROBINSAVE_CHIP_MAX_RESTARTS'] = '1'
        present = {'v': True}

        def remake():
            if not present['v']:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            return chip()
        try:
            fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=remake, retry_s=30)
        finally:
            del os.environ['ROBINSAVE_CHIP_MAX_RESTARTS']
        fb.stick_present = lambda: present['v']
        try:
            for i in range(3):
                present['v'] = False   # a judge pulls the stick
                fb.intent('CRASH')
                time.sleep(0.5)
                present['v'] = True    # and plugs it back
                t0 = time.monotonic()
                while fb.primary_failed:
                    self.assertFalse(fb.health()['fallback']['gave_up'], f'pull {i + 1} made the station give up')
                    self.assertLess(time.monotonic() - t0, 15)
                    time.sleep(0.2)
            self.assertEqual(fb.recoveries, 3)
        finally:
            fb.release()


class UsbWatchTest(unittest.TestCase):
    """12-04 rehearsal: a pull while nobody spoke took up to ~20 s to notice; the USB scan finds it within ~2 s."""

    def test_a_pull_with_no_calls_is_noticed_by_the_usb_scan(self):
        from backends.chip_process import ChipWatch
        present = {'v': True}

        def remake():
            if not present['v']:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            return chip()
        fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=remake, retry_s=30)
        fb.stick_present = lambda: present['v']
        os.environ['ROBINSAVE_USB_WATCH_S'] = '0.3'
        try:
            watch = ChipWatch(fb, every_s=3600)
        finally:
            del os.environ['ROBINSAVE_USB_WATCH_S']
        try:
            time.sleep(1.0)
            self.assertFalse(fb.primary_failed, 'a stick that is there is never reported pulled')
            present['v'] = False  # pulled while nobody speaks
            t0 = time.monotonic()
            while not fb.primary_failed:
                self.assertLess(time.monotonic() - t0, 3.0)
                time.sleep(0.1)
            self.assertEqual(fb.chip_state(), 'unplugged')
            self.assertEqual(watch.summary()['usb_scan_found_pulled'], 1)
            present['v'] = True
            t0 = time.monotonic()
            while fb.primary_failed:
                self.assertLess(time.monotonic() - t0, 15)
                time.sleep(0.2)
        finally:
            watch.stop()
            fb.release()


if __name__ == '__main__':
    unittest.main()
