"""The chip restart loop while restarts keep failing (12-06b, a seventh review), with stand-ins only:

* A. the stick is on USB and restarts fail; it is pulled and put back DURING a back-off. "Is it missing" used to be
  asked once, before the sleep, so nobody looked at USB and the re-plugged stick waited for the end of the back-off;
* B. the stick comes back and the first start on it hangs (a half-enumerated device). The 30 s of fast retries used to
  run from the moment the stick was seen, so the hung start used them up and the next failure slept the old, doubled
  back-off. They now run from the end of that first attempt, and the back-off starts again at retry_s;
* restarts that fail for ever with the stick on USB end in gave_up (they counted toward nothing), and /api/health
  carries restart_failures;
* a child that hangs while it starts is killed when the stick leaves USB, not at the end of its start budget;
* the heartbeat's "two errors in a row" is about one child; a child killed between two checks of the camera or the
  card detector is a restart, not "not on this chip process"; fell_back_to_cpu is read after the backend's health().
Run: python -m unittest tests.test_chip_restart_backoff
"""
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ['ROBINSAVE_CHIP_FAKE'] = 'fake_chip:make'

import needs  # noqa: E402
needs.packages('numpy')   # skipped, with the reason, in a Python that has no AI packages (backends.room imports numpy)
from backends import FallbackBackend, SplitBackend, room  # noqa: E402
from backends.chip_process import ChipCardDetector, ChipDetector, ChipGone, ChipProcess, ChipWatch  # noqa: E402


class Chip:
    dead, camera, cards_on_chip, dolphin_on_chip, last_call = False, True, True, True, 0.0

    def __init__(self, name='chip'):
        self.name, self.fails, self.info = name, None, {}

    def _call(self, *a, **kw):
        if self.fails is not None:
            raise self.fails
        return {'text': 'chip ' + self.name, 'max_c': 40.0}

    intent = transcribe_samples = detect = thermal = _call

    def health(self):
        return {'process': {'alive': not self.dead}}

    def release(self):
        pass


class Spare:
    stt_model = 'spare'

    def intent(self, text, *a, **kw):
        return {'intent': 'REFUSE'}

    def transcribe_samples(self, *a, **kw):
        return {'text': 'cpu'}

    def health(self):
        return {}

    def release(self):
        pass


def wait(case, cond, limit=10.0, what=''):
    end = time.monotonic() + limit
    while not cond():
        case.assertLess(time.monotonic(), end, what)
        time.sleep(0.02)


class Station:
    """A FallbackBackend whose restarts do what the test says: `plan(n, present)` raises or returns for attempt n."""

    def __init__(self, case, plan, retry_s, **attrs):
        self.present, self.attempts = True, []          # attempts: when each restart began
        self.t0 = time.monotonic()

        def remake():
            self.attempts.append(round(time.monotonic() - self.t0, 2))
            return plan(len(self.attempts), self.present)
        self.fb = FallbackBackend(Chip('first'), Spare, prewarm=True, remake_primary=remake, retry_s=retry_s)
        self.fb.stick_present = lambda: self.present
        for k, v in attrs.items():
            setattr(self.fb, k, v)
        case.addCleanup(self.fb.release)
        wait(case, lambda: self.fb.spare is not None, what='the spare never loaded')

    def now(self):
        return time.monotonic() - self.t0


class PulledAndPutBackDuringABackOff(unittest.TestCase):
    """A."""

    def test_the_stick_is_looked_for_in_every_back_off(self):
        ok = threading.Event()

        def plan(n, present):
            if not present or not ok.is_set():
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES' if not present else 'the chip would not open')
            return Chip('back')
        s = Station(self, plan, retry_s=2.0)
        s.t0 = time.monotonic()
        s.fb.primary_down(RuntimeError('two errors in a row'), s.fb.primary)    # the stick is on USB: not a pull
        wait(self, lambda: len(s.attempts) >= 3, limit=12, what='three failed restarts (waits of 2 and 4 s)')
        # the third failure is sleeping its 8 s now, and it began with the stick on USB
        time.sleep(0.5)
        s.present = False            # pulled ...
        time.sleep(1.6)
        s.present = True             # ... and put back, with seven-odd seconds of the back-off still to go
        ok.set()
        back = s.now()
        wait(self, lambda: s.fb.recoveries == 1, limit=8, what='the re-plugged stick was not tried')
        took = s.now() - back
        self.assertLess(took, 4.5, f'a scan a second, 1.5 s for Windows, one start: took {took:.1f} s; attempts at {s.attempts}')
        self.assertTrue(s.fb.last_outage_pulled)
        self.assertEqual(s.fb.health()['fallback']['state'], 'up')

    def test_a_stick_that_stays_keeps_the_doubling_back_off(self):
        s = Station(self, lambda n, present: (_ for _ in ()).throw(RuntimeError('the chip would not open')), retry_s=1.0)
        s.t0 = time.monotonic()
        s.fb.primary_down(RuntimeError('two errors in a row'), s.fb.primary)
        wait(self, lambda: len(s.attempts) >= 4, limit=12)
        gaps = [round(b - a) for a, b in zip(s.attempts, s.attempts[1:])]
        self.assertEqual(gaps[:3], [1, 2, 4], s.attempts)


class TheFirstStartAfterARePlugHangs(unittest.TestCase):
    """B."""

    def test_the_fast_retries_begin_when_that_start_ends(self):
        def plan(n, present):
            if not present:
                raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
            plan.on_stick = getattr(plan, 'on_stick', 0) + 1
            if plan.on_stick == 1:
                time.sleep(4.0)                 # longer than the window below: a start that hung, then was killed
                raise RuntimeError('start-up gave no answer')
            if plan.on_stick == 2:
                raise RuntimeError('LIBUSB_FAILURE')   # still enumerating
            return Chip('back')
        s = Station(self, plan, retry_s=6.0, replug_window_s=3.0)
        s.present = False
        s.t0 = time.monotonic()
        s.fb.primary_down(ChipGone('UGen300 not on USB (scan)'), s.fb.primary)
        wait(self, lambda: len(s.attempts) >= 2, limit=10, what='the second failed restart (after 6 s without the stick)')
        time.sleep(1.0)              # inside the 12 s back-off
        s.present = True
        back = s.now()
        wait(self, lambda: s.fb.recoveries == 1, limit=20, what='no restart after the re-plug')
        took = s.now() - back
        # a scan (1 s), 1.5 s, the hung start (4 s), 2 s, a quick failure, 2 s, the start: about 10.5 s.
        # From the moment the stick was seen, the 3 s were over when the hung start ended, and the next wait was 24 s.
        self.assertLess(took, 13.0, f'took {took:.1f} s; attempts at {s.attempts}')
        on_stick = s.attempts[2:]
        self.assertLess(on_stick[1] - on_stick[0], 4.0 + 2.6, s.attempts)
        self.assertLess(on_stick[2] - on_stick[1], 2.6, s.attempts)

    def test_the_stick_coming_back_puts_the_back_off_back_to_retry_s(self):
        def plan(n, present):
            raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES' if not present else 'the chip would not open')
        s = Station(self, plan, retry_s=1.0, replug_window_s=0.0, max_restart_failures=99)
        s.present = False
        s.t0 = time.monotonic()
        s.fb.primary_down(ChipGone('UGen300 not on USB (scan)'), s.fb.primary)
        wait(self, lambda: len(s.attempts) >= 3, limit=10)     # waits of 1 and 2 s; the next is 4 s
        s.present = True
        n = len(s.attempts)
        wait(self, lambda: len(s.attempts) >= n + 2, limit=10)
        gap = s.attempts[n + 1] - s.attempts[n]
        self.assertLess(gap, 1.9, f'the first wait on the returned stick is retry_s again, not 8 s: {s.attempts}')


class RestartsThatFailForEver(unittest.TestCase):
    def test_with_the_stick_on_usb_the_station_gives_up_and_says_so(self):
        ok = threading.Event()

        def plan(n, present):
            if not ok.is_set():
                raise RuntimeError('the chip would not open')
            return Chip('back')
        s = Station(self, plan, retry_s=0.05, max_restart_failures=3)
        self.assertEqual(s.fb.health()['fallback']['restart_failures'], 0)
        s.fb.primary_down(RuntimeError('two errors in a row'), s.fb.primary)
        wait(self, lambda: s.fb.gave_up, limit=10, what='three failed restarts did not end in gave_up')
        wait(self, lambda: not s.fb._remaking, limit=3)
        fb = s.fb.health()['fallback']
        self.assertEqual((fb['state'], fb['gave_up'], fb['restarting'], fb['restart_failures'], fb['restart_failures_in_row']),
                         ('gave_up', True, False, 3, 3))
        self.assertEqual(len(s.attempts), 3)
        time.sleep(1.3)
        self.assertEqual(len(s.attempts), 3, 'given up: no more attempts by themselves until the window is over')
        ok.set()
        s.present = False            # staff pull the stick ...
        time.sleep(2.2)
        self.assertEqual(s.fb.health()['fallback']['state'], 'unplugged')
        s.present = True             # ... and plug it in again: tried at once
        wait(self, lambda: s.fb.recoveries == 1, limit=15, what='the re-plugged stick was not tried after giving up')
        fb = s.fb.health()['fallback']
        self.assertEqual((fb['state'], fb['gave_up'], fb['restart_failures_in_row']), ('up', False, 0))

    def test_failures_without_the_stick_are_not_counted(self):
        s = Station(self, lambda n, present: (_ for _ in ()).throw(RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')),
                    retry_s=0.05, max_restart_failures=2)
        s.present = False
        s.fb.primary_down(ChipGone('UGen300 not on USB (scan)'), s.fb.primary)
        wait(self, lambda: len(s.attempts) >= 4, limit=15)
        fb = s.fb.health()['fallback']
        self.assertEqual((fb['state'], fb['gave_up'], fb['restart_failures_in_row']), ('unplugged', False, 0))
        self.assertGreaterEqual(fb['restart_failures'], 4)


class AChildThatHangsWhileItStarts(unittest.TestCase):
    """The real ChipProcess with the stand-in chip (tests/fake_chip.py) in its child."""

    def setUp(self):
        os.environ['FAKE_CHIP_START_HANG'] = '30'
        self.addCleanup(os.environ.pop, 'FAKE_CHIP_START_HANG', None)

    def test_it_is_killed_when_the_stick_leaves_usb(self):
        present, t0 = [True], time.monotonic()
        threading.Timer(1.0, lambda: present.__setitem__(0, False)).start()
        with self.assertRaises(ChipGone) as raised:
            ChipProcess(start_budget_s=25.0, stick_present=lambda: present[0])
        self.assertLess(time.monotonic() - t0, 6.0, 'two scans a second apart after the pull, not the 25 s budget')
        self.assertIn('not on USB', str(raised.exception))

    def test_a_scan_that_cannot_tell_or_fails_kills_nothing(self):
        os.environ['FAKE_CHIP_START_HANG'] = '2.5'

        def scan():
            scan.n = getattr(scan, 'n', 0) + 1
            if scan.n % 2:
                raise OSError('scan failed')
            return None
        chip = ChipProcess(start_budget_s=25.0, stick_present=scan)
        try:
            self.assertFalse(chip.dead)
            self.assertGreaterEqual(scan.n, 1)
        finally:
            chip.release()

    def test_one_scan_that_misses_the_stick_is_not_a_pull(self):
        os.environ['FAKE_CHIP_START_HANG'] = '3.5'
        seen = iter([True, False, True, True, True, True, True, True])
        chip = ChipProcess(start_budget_s=25.0, stick_present=lambda: next(seen, True))
        try:
            self.assertFalse(chip.dead)
        finally:
            chip.release()


class Nits(unittest.TestCase):
    def fallback(self):
        fb = FallbackBackend(Chip('first'), Spare, prewarm=True, remake_primary=None)
        self.addCleanup(fb.release)
        wait(self, lambda: fb.spare is not None)
        return fb

    def test_the_heartbeats_two_errors_in_a_row_are_about_one_child(self):
        fb = self.fallback()
        watch = ChipWatch(fb, every_s=3600)
        self.addCleanup(watch.stop)
        fb.primary.fails = ValueError('thermal failed')
        watch.tick()
        self.assertEqual(watch.errors_in_row, 1)
        new = Chip('second')
        with fb._lock:
            fb.primary = fb.active = new             # a restart for another reason
        new.fails = ValueError('thermal failed')
        watch.tick()
        self.assertFalse(fb.primary_failed, 'the first error of a new child was counted as its second')
        watch.tick()
        self.assertTrue(fb.primary_failed)

    def test_a_child_killed_between_the_two_checks_is_a_restart_not_a_missing_model(self):
        class DiesWhenAsked(Chip):
            """Reading which models are loaded is the ask that finds the child hung and kills it."""
            info = {'camera_error': None, 'cards_error': None}

            @property
            def camera(self):
                self.dead = True
                return False
            cards_on_chip = camera
        for detector in (ChipDetector, ChipCardDetector):
            fb = self.fallback()
            with fb._lock:
                fb.primary = fb.active = DiesWhenAsked()
            try:
                detector(fb)(None)
            except TimeoutError as exc:
                self.assertIn('restarting', str(exc))
            except room.DeviceGone as exc:
                self.fail(f'{detector.__name__}: said as failed for good: {exc}')

    def test_fell_back_to_cpu_is_read_after_the_backend_marked_a_dead_child(self):
        if needs.missing('numpy'):
            self.skipTest(needs.why('numpy'))
        import server
        go = threading.Event()
        self.addCleanup(go.set)
        fb = FallbackBackend(Chip('first'), Spare, prewarm=True, remake_primary=lambda: go.wait(10) and Chip('back'))
        self.addCleanup(fb.release)
        fb.primary.dead, fb.primary.why_dead = True, 'killed inside a control ask'    # dead, and nobody has said so yet
        h = server.Handler.health(types.SimpleNamespace(ai=SplitBackend(Spare(), fb)))
        self.assertEqual((h['serving'], h['chip']['fallback']['primary_failed']), ('host CPU', True))
        self.assertTrue(h['fell_back_to_cpu'], 'the answer that marks the chip failed still said "not on the CPU"')

    def test_a_hailort_class_name_that_says_the_device_is_gone_needs_no_second_error(self):
        CommunicationClosed = type('CommunicationClosed', (Exception,), {})
        fb = self.fallback()
        fb.primary.fails = CommunicationClosed('')          # nothing in the message; stick_gone() reads the class name
        fb.intent('好')                                      # the spare answers
        self.assertTrue(fb.primary_failed)


if __name__ == '__main__':
    unittest.main()
