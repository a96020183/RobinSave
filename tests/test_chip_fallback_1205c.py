"""Chip fallback, second review (12-05c), with the stand-in chip (tests/fake_chip.py):

* a chip child that stops answering while its models load (staged start) used to hold /api/health for the whole
  15 s budget of the 'loaded' ask, was killed, and then nobody said so: the heartbeat skipped a child that was "still
  loading" for good and the USB scan saw the stick. Now the poll answers from what it knows, and the heartbeat, the USB
  tick and the next health poll each report a dead child, so the restart starts;
* /api/health never says the UGen300 serves (serving, speech_on_chip, ears.on_chip, process.alive) while the chip
  process is dead;
* a restart loop that has handed over and is still on its way out does not clear the "restarting" flag of the next loop;
* a stick that the USB scan says is gone: the old child is killed, not asked to release (up to 35 s on a call in flight).
Run: python -m unittest tests.test_chip_fallback_1205c
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ['ROBINSAVE_CHIP_FAKE'] = 'fake_chip:make'

import backends  # noqa: E402
from backends import FallbackBackend, SplitBackend  # noqa: E402
from backends.chip_process import ChipGone, ChipProcess, ChipWatch  # noqa: E402

LOADED_S = 2.0  # the 'loaded' ask's budget in these tests (the station's is 15 s)
BUDGETS = {'intent': 2.0, 'transcribe_samples': 2.0, 'detect': 2.0, 'loaded': LOADED_S, 'health': 1.0}
ENV = ('ROBINSAVE_CHIP_STAGED', 'FAKE_CHIP_LOAD_DELAY', 'FAKE_CHIP_LOAD_FREEZE', 'FAKE_CHIP_HEALTH_FILE', 'ROBINSAVE_USB_WATCH_S')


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


def wait(test, cond, limit=40.0, what=''):
    end = time.time() + limit
    while not cond():
        test.assertLess(time.time(), end, what)
        time.sleep(0.05)


class EnvCase(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.get(k) for k in ENV}
        os.environ.update(ROBINSAVE_CHIP_STAGED='1', ROBINSAVE_USB_WATCH_S='0')  # the ticks are run by hand
        for k in ('FAKE_CHIP_LOAD_DELAY', 'FAKE_CHIP_LOAD_FREEZE', 'FAKE_CHIP_HEALTH_FILE'):
            os.environ.pop(k, None)
        self.fb = self.watch = None

    def tearDown(self):
        if self.watch is not None:
            self.watch.stop()
        if self.fb is not None:
            self.fb.release()
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class HungWhileLoading(EnvCase):
    """C1. The child says 'ready', then hangs while it configures Dolphin (the whole process: the GIL is held)."""

    def start(self):
        os.environ['FAKE_CHIP_LOAD_FREEZE'] = '1'
        first = ChipProcess(camera=True, budgets=BUDGETS, dolphin_pack='fake_pack')
        os.environ.pop('FAKE_CHIP_LOAD_FREEZE')  # the next child loads as usual
        os.environ['ROBINSAVE_CHIP_STAGED'] = '0'
        self.fb = FallbackBackend(first, Spare, prewarm=True, retry_s=0.2,
                                  remake_primary=lambda: ChipProcess(camera=True, budgets=BUDGETS, dolphin_pack='fake_pack'))
        self.fb.stick_present = lambda: True  # the stick is on USB the whole time: the scan has nothing to report
        self.watch = ChipWatch(self.fb, every_s=3600)
        time.sleep(0.5)  # the child is inside the model load by now
        return first

    def until_killed(self, first):
        """Something asks which models are in about once a second (a health poll, a camera frame, the heartbeat); the
        ask that gets no answer in its budget kills the child."""
        def dead():
            first.loading_now()
            return first.dead
        wait(self, dead, limit=LOADED_S + 5, what="the 'loaded' ask never ran out of its budget")
        self.assertIn('loaded gave no answer', first.why_dead)

    def test_a_health_poll_does_not_wait_for_the_child_and_reports_it_once_it_is_killed(self):
        first = self.start()
        slowest, polls, end = 0.0, 0, time.time() + LOADED_S + 5
        while True:  # the page polls /api/health
            t0 = time.monotonic()
            h = self.fb.health()
            slowest, polls = max(slowest, time.monotonic() - t0), polls + 1
            if h['fallback']['state'] != 'up':
                break
            self.assertEqual(h['process']['health_skipped'], 'models still loading')  # not known to be hung yet
            self.assertEqual(h['serving'], 'UGen300')
            self.assertLess(time.time(), end, 'the child that does not answer was never killed')
            time.sleep(0.2)
        self.assertLess(slowest, 1.0, 'a poll waited for a child that does not answer')
        self.assertGreater(polls, 2)
        self.assertIn('loaded gave no answer', first.why_dead)
        self.assertTrue(self.fb.primary_failed, 'the health poll that finds the child dead must say so')
        self.assertEqual((h['serving'], h['speech_on_chip'], h['fallback']['state'], h['fallback']['restarting']),
                         ('host CPU', False, 'restarting', True))
        self.assertIn('loaded gave no answer', h['fallback']['last_failure'][1])
        wait(self, lambda: self.fb.recoveries == 1 and not self.fb.primary_failed, what='no new chip process')
        h = self.fb.health()
        self.assertEqual((h['serving'], h['process']['alive']), ('UGen300', True))

    def test_the_heartbeat_reports_a_child_killed_while_it_loaded(self):
        first = self.start()
        t0 = time.monotonic()
        self.assertTrue(first.loading_now())  # what the heartbeat asks first; it must not wait for the answer either
        self.assertLess(time.monotonic() - t0, 1.0)
        self.watch.tick()
        self.assertFalse(self.fb.primary_failed, 'still inside its budget: a child that is loading is left alone')
        self.until_killed(first)
        self.assertFalse(first.loading_now(), 'a dead child is not loading')
        self.watch.tick()  # nobody polls /api/health and nobody speaks: the heartbeat alone
        self.assertTrue(self.fb.primary_failed, 'the heartbeat skipped a dead child as "still loading"')
        self.assertEqual(self.watch.summary()['heartbeat_found_dead'], 1)
        wait(self, lambda: self.fb.recoveries == 1 and not self.fb.primary_failed, what='no new chip process')

    def test_the_usb_tick_reports_it_too(self):
        first = self.start()
        self.until_killed(first)
        self.watch.usb_tick()  # every second on the station; the stick is on USB, the child is not there
        self.assertTrue(self.fb.primary_failed)
        self.assertEqual(self.watch.summary()['usb_scan_found_pulled'], 0, 'a dead child is not a pulled stick')
        self.assertEqual(self.fb.chip_state(), 'restarting')


class HealthAgrees(EnvCase):
    """C2. serving, speech_on_chip, ears.on_chip and process.alive follow the chip's state."""

    class Chip(Spare):
        dead = False

        def health(self):
            return {'process': {'alive': not self.dead}}

    def test_a_dead_chip_process_is_never_reported_as_serving(self):
        def remake():
            raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')
        chip = self.Chip()
        self.fb = fb = FallbackBackend(chip, backends._NoSecondEar, prewarm=True, remake_primary=remake, retry_s=0.2)
        fb.stick_present = lambda: True
        split = SplitBackend(Spare(), fb)
        h = split.health()
        self.assertEqual((h['serving'], h['chip']['speech_on_chip'], h['ears']['on_chip']), ('UGen300', True, True))
        chip.dead = True          # killed inside a control call: no turn has failed on it yet
        fb.primary_dead = lambda: False  # and, for this test, nobody has reported it either
        h = split.health()
        self.assertFalse(fb.primary_failed)
        self.assertEqual(h['chip']['fallback']['state'], 'restarting')
        self.assertEqual((h['serving'], h['chip']['serving'], h['chip']['speech_on_chip'], h['ears']['on_chip']),
                         ('host CPU', 'host CPU', False, False))
        self.assertEqual(h['ears']['why_off'], 'chip down')
        del fb.primary_dead       # the station: the poll itself reports the dead child, so a restart is on its way
        h = split.health()
        self.assertTrue(fb.primary_failed)
        self.assertEqual((h['serving'], h['chip']['fallback']['restarting']), ('host CPU', True))

    def test_a_health_poll_that_kills_the_child_says_so_in_the_same_answer(self):
        os.environ['ROBINSAVE_CHIP_STAGED'] = '0'
        mode = Path(tempfile.gettempdir()) / f'robinsave_fake_health_{os.getpid()}.txt'
        mode.write_text('ok')
        os.environ['FAKE_CHIP_HEALTH_FILE'] = str(mode)
        try:
            make = lambda: ChipProcess(camera=True, budgets=BUDGETS)  # noqa: E731
            self.fb = fb = FallbackBackend(make(), Spare, prewarm=True, remake_primary=make, retry_s=0.2)
            fb.stick_present = lambda: True
            h = fb.health()
            self.assertEqual((h['serving'], h['process']['alive'], h['fallback']['restarting']), ('UGen300', True, False))
            mode.write_text('HANG')  # the child has the slot to itself and gives no answer in its budget: killed
            h = fb.health()
            self.assertIn('ChipHung', h['process']['health_error'])
            self.assertEqual((h['process']['alive'], h['serving'], h['speech_on_chip'], h['fallback']['state'], h['fallback']['restarting']),
                             (False, 'host CPU', False, 'restarting', True))
            mode.write_text('ok')
            wait(self, lambda: fb.recoveries == 1 and not fb.primary_failed, what='no new chip process')
            self.assertEqual(fb.health()['serving'], 'UGen300')
        finally:
            mode.unlink(missing_ok=True)


class RestartFlag(EnvCase):
    """C3. Loop A hands over a new chip; that chip fails at once and loop B starts; then loop A ends."""

    def test_an_old_loop_on_its_way_out_does_not_clear_the_flag_of_the_new_one(self):
        a_may_end, b_started, b_may_end = threading.Event(), threading.Event(), threading.Event()
        made = []

        def remake():
            made.append(1)
            if len(made) > 1:  # loop B: its chip takes a while to start
                b_started.set()
                b_may_end.wait(20)
            return Spare()

        class Fb(FallbackBackend):
            def _remake(self):
                first = not made
                super()._remake()
                if first:
                    a_may_end.wait(20)  # handed over, and not yet gone

        self.fb = fb = Fb(Spare(), Spare, prewarm=True, remake_primary=remake, retry_s=0.2)
        try:
            fb.primary_down(RuntimeError('gone'))
            wait(self, lambda: fb.recoveries == 1, what='loop A never handed over')
            self.assertFalse(fb.health()['fallback']['restarting'])
            loop_a = fb._remaker
            fb.primary_down(RuntimeError('gone again'))  # right after the handover
            self.assertTrue(b_started.wait(10), 'the second failure started no restart')
            a_may_end.set()
            loop_a.join(10)
            self.assertFalse(loop_a.is_alive())
            self.assertTrue(fb.primary_failed)
            self.assertTrue(fb._remaker.is_alive())
            self.assertTrue(fb.health()['fallback']['restarting'], 'loop B is running: /api/health must say restarting')
            b_may_end.set()
            wait(self, lambda: fb.recoveries == 2, what='loop B never handed over')
            wait(self, lambda: not fb._remaker.is_alive())
            self.assertFalse(fb.health()['fallback']['restarting'])
        finally:
            for e in (a_may_end, b_may_end):
                e.set()


class PulledIsFast(EnvCase):
    """C4. The USB scan found the stick gone: the child is still alive and may be inside a call that never returns."""

    def make(self, events):
        class Old(Spare):
            dead = False

            def release(self):
                time.sleep(3.0)
                events.append('old released')

            def kill(self, why):
                events.append('old killed: ' + why)

        def new():
            events.append('new started')
            return Spare()
        return FallbackBackend(Old(), Spare, prewarm=True, remake_primary=new, retry_s=0.2)

    def test_a_pulled_stick_is_not_waited_for(self):
        events = []
        self.fb = fb = self.make(events)
        fb.stick_present = lambda: False
        t0 = time.monotonic()
        fb.primary_down(ChipGone('UGen300 not on USB (scan)'))
        wait(self, lambda: fb.recoveries == 1, what='no restart')
        self.assertLess(time.monotonic() - t0, 1.5, 'the restart waited for the old chip process to release a stick that is gone')
        self.assertEqual(len(events), 2, events)
        self.assertIn('old killed', events[0])
        self.assertIn('USB', events[0])
        self.assertEqual(events[1], 'new started')

    def test_a_stick_that_is_still_there_is_released_as_before(self):
        events = []
        self.fb = fb = self.make(events)
        fb.stick_present = lambda: True
        fb.primary_down(RuntimeError('two wrong answers'))
        wait(self, lambda: fb.recoveries == 1, what='no restart')
        self.assertEqual(events, ['old released', 'new started'])

    def test_the_real_child_is_gone_at_once_even_with_a_call_in_flight(self):
        os.environ['ROBINSAVE_CHIP_STAGED'] = '0'
        old = ChipProcess(camera=True, budgets={**BUDGETS, 'intent': 60.0})
        made = []

        def remake():
            made.append(1)
            raise RuntimeError('HAILO_OUT_OF_PHYSICAL_DEVICES')  # the stick stays out
        self.fb = fb = FallbackBackend(old, Spare, prewarm=True, remake_primary=remake, retry_s=0.2)
        fb.stick_present = lambda: False
        box = {}

        def call():
            try:
                old.intent('HANG')  # a call on the pulled stick that never comes back; it holds the one call slot
            except Exception as exc:
                box['err'] = exc
        caller = threading.Thread(target=call, daemon=True)
        caller.start()
        time.sleep(0.5)
        try:
            t0 = time.monotonic()
            fb.primary_down(ChipGone('UGen300 not on USB (scan)'))
            wait(self, lambda: not old.proc.is_alive(), limit=3.0, what='the old child was asked to release (15 s for the slot alone)')
            wait(self, lambda: bool(made), limit=3.0, what='the restart loop still waits for the old child')
            self.assertLess(time.monotonic() - t0, 4.0)
            caller.join(5)
            self.assertIsInstance(box.get('err'), ChipGone)
            self.assertIn('USB', old.why_dead)  # the first reason stays
            self.assertEqual(old.kills, 1)
        finally:
            if old.proc.is_alive():
                old.proc.kill()


if __name__ == '__main__':
    unittest.main()
