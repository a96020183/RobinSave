"""The chip fallback, 12-06 review (stand-in chips only: plain objects, no child process, no stick).

* C1  /api/health fell_back_to_cpu was always false in split C (SplitBackend has no fell_back).
* C2  a chip that was given up on said state 'restarting' next to restarting: false, gave_up: true.
* C3  the turn that switched `active` to the spare wrote it without the lock and could land just after the restart loop
      had handed over to the new chip: "on the spare" with a working chip.
* C4  a failure seen on an old chip child must not take down the child that replaced it (primary_down(exc, child)).
* C5  the CPU kit failing to load after the chip child had started left the child holding the stick.
* C6a Dolphin's "failed twice on this child" mark was id(child): a new child can get the id of the freed one.
* health: an error inside a health() call is said in the answer (health_error), it was swallowed.
Run: python -m unittest tests.test_chip_fallback_races
"""
import io
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import needs  # noqa: E402

import backends  # noqa: E402
from backends import FallbackBackend, SplitBackend  # noqa: E402
from backends import chip_process  # noqa: E402
from backends.chip_process import ChipCardDetector, ChipDetector, ChipGone, ChipWatch  # noqa: E402


class Chip:
    """A chip child as the parent sees it. `fails`: what the next chip call raises, after `before` has run (the tests
    use `before` to hand over to a new child in the middle of the call, as a restart that ends just then would)."""
    dead, camera, cards_on_chip, dolphin_on_chip, last_call = False, True, True, True, 0.0

    def __init__(self, name='chip'):
        self.name, self.fails, self.before, self.released = name, None, None, 0
        self.info = {}

    def _call(self, *a, **kw):
        if self.before is not None:
            self.before()
        if self.fails is not None:
            raise self.fails
        return {'text': 'chip ' + self.name, 'max_c': 40.0}

    intent = transcribe_samples = detect = dolphin = thermal = _call

    def card_tiles(self, tiles):
        self._call()
        return [[] for _ in tiles]

    def health(self):
        return {'process': {'alive': not self.dead}}

    def release(self):
        self.released += 1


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


class Cpu(Spare):
    """The CPU side of split C."""


def wait(case, cond, limit=10.0, what='', nap=0.001):
    end = time.monotonic() + limit
    while not cond():
        case.assertLess(time.monotonic(), end, what)
        time.sleep(nap)   # nap=0: only give the turn away (a sleep on Windows is ~15 ms whatever is asked)


def hand_over(fb, new):
    """What FallbackBackend._remake does when the new chip process is up."""
    with fb._lock:
        fb.primary = fb.active = new
        fb.primary_failed = fb.fell_back = False
        fb.recoveries += 1


class Base(unittest.TestCase):
    def fallback(self, remake=None, **kw):
        fb = FallbackBackend(Chip('first'), Spare, prewarm=True, remake_primary=remake, **kw)
        self.addCleanup(fb.release)
        wait(self, lambda: fb.spare is not None, what='the spare never loaded')
        return fb


class HandOverRace(Base):
    """C3."""

    backend = FallbackBackend

    def test_after_every_hand_over_the_station_is_on_the_chip(self):
        rounds, made = 300, []

        def remake():
            made.append(Chip(f'restart {len(made) + 1}'))
            return made[-1]
        fb = self.backend(Chip('first'), Spare, prewarm=True, remake_primary=remake, retry_s=0.01)
        self.addCleanup(fb.release)
        wait(self, lambda: fb.spare is not None, what='the spare never loaded')
        fb.max_restarts = 10 ** 9   # this test restarts on purpose: never give up
        stop, calls, errors = threading.Event(), [0, 0, 0], []

        def second_ear(i):
            while not stop.is_set():
                try:
                    fb.transcribe_samples([0.0], 'zh')
                except Exception as exc:   # nothing may raise here: the spare is warm
                    errors.append(repr(exc))
                calls[i] += 1
        threads = [threading.Thread(target=second_ear, args=(i,), daemon=True) for i in range(3)]
        old_switch, old_err = sys.getswitchinterval(), sys.stderr
        sys.setswitchinterval(1e-5)   # threads change places often, so the window is met within a few hundred rounds
        sys.stderr = io.StringIO()    # 300 times "accelerator back after 0.0 s"
        t0 = time.monotonic()
        try:
            for t in threads:
                t.start()
            wrong = []
            for n in range(1, rounds + 1):
                self.assertTrue(fb.primary_down(RuntimeError(f'failure {n}'), fb.primary))
                wait(self, lambda: fb.recoveries == n, what=f'restart {n} never handed over', nap=0)
                # every turn that was under way at the hand-over has ended: each thread has made two more calls
                seen = list(calls)
                wait(self, lambda: all(c >= s + 2 for c, s in zip(calls, seen)), what='the second ear stopped calling', nap=0)
                if fb.active is not fb.primary or fb.fell_back or fb.primary_failed or fb.primary is not made[-1]:
                    wrong.append((n, fb.active is fb.primary, fb.fell_back, fb.primary_failed))
        finally:
            stop.set()
            sys.setswitchinterval(old_switch)
            sys.stderr = old_err
            for t in threads:
                t.join(5)
        self.assertEqual(wrong, [], f'{len(wrong)} of {rounds} hand-overs left the station on the spare')
        self.assertEqual(errors, [])
        self.assertEqual((fb.recoveries, len(made)), (rounds, rounds))
        # a guard on the test's own run time, not on the product. GitHub's shared Windows runner took 31.8 s here, once 78.6 s
        # (thread switches every 10 us); the workflow sets ROBINSAVE_TEST_TIME_SCALE so only this guard is relaxed there
        limit = 5.0 * float(os.environ.get('ROBINSAVE_TEST_TIME_SCALE', '1'))
        self.assertLess(time.monotonic() - t0, limit, 'the hammer must stay a quick test')

    def test_a_turn_the_spare_answers_marks_the_fallback_while_the_chip_is_down(self):
        fb = self.fallback()   # no remake: the chip stays down
        self.assertFalse(fb.fell_back)
        fb.primary_down(RuntimeError('gone'), fb.primary)
        self.assertEqual(fb.transcribe_samples([0.0], 'zh'), {'text': 'cpu'})
        self.assertTrue(fb.fell_back)
        self.assertIs(fb.active, fb.spare)


class OldNews(Base):
    """C4: a report about a child that has been replaced is ignored, whoever sends it."""

    def setUp(self):
        self.fb = self.fallback()
        self.old, self.new = self.fb.primary, Chip('new')
        self.old.before = lambda: hand_over(self.fb, self.new)   # the restart ends while the call is on the old child

    def unharmed(self):
        self.assertIs(self.fb.primary, self.new)
        self.assertFalse(self.fb.primary_failed, 'a failure of the old child took the new one down')
        self.assertEqual(self.new.released, 0)

    def test_primary_down_ignores_a_child_that_is_no_longer_the_primary(self):
        hand_over(self.fb, self.new)
        self.assertFalse(self.fb.primary_down(ChipGone('old child'), self.old))
        self.unharmed()
        self.assertTrue(self.fb.primary_down(ChipGone('new child'), self.new))   # the current one still counts
        self.assertTrue(self.fb.primary_failed)

    def test_a_turn_that_fails_on_the_old_child(self):
        for exc in (RuntimeError('HAILO_COMMUNICATION_CLOSED(62)'), ChipGone('UGen300 process gone; released')):
            with self.subTest(exc=exc):
                self.fb.primary, self.fb.active, self.old.fails = self.old, self.old, exc
                self.fb.transcribe_samples([0.0], 'zh')   # the spare answers this turn
                self.unharmed()

    def test_the_heartbeat(self):
        watch = ChipWatch(self.fb, every_s=3600)
        self.addCleanup(watch.stop)
        self.old.fails = ChipGone('heartbeat on the old child')
        watch.tick()
        self.unharmed()
        self.fb.primary = self.fb.active = self.old   # two device errors in a row, the second on a replaced child
        self.old.fails, watch.errors_in_row = RuntimeError('thermal failed'), 1
        watch.tick()
        self.unharmed()

    def test_the_known_answer_check(self):
        watch = ChipWatch(self.fb, every_s=3600)
        self.addCleanup(watch.stop)
        watch.probe_clip = [0.0]
        self.old.fails = ChipGone('probe on the old child')
        self.assertFalse(watch.probe(self.fb))
        self.unharmed()
        self.fb.primary = self.fb.active = self.old
        self.old.fails, watch.probe_errors = ValueError('wrong answer'), 1
        self.assertFalse(watch.probe(self.fb))
        self.unharmed()

    def test_a_failed_check_of_the_old_child_does_not_count_for_the_new_one(self):
        # the old child fails one known-answer check, is replaced by another path (a pull, two failed turns), and the
        # new child's first check fails once: that is its first failure, not its second (as the temperature errors, 12-06b)
        watch = ChipWatch(self.fb, every_s=3600)
        self.addCleanup(watch.stop)
        watch.probe_clip = [0.0]
        self.old.before, self.old.fails = None, ValueError('wrong answer on the old child')
        self.assertTrue(watch.probe(self.fb))
        self.assertEqual(watch.probe_errors, 1)
        hand_over(self.fb, self.new)
        self.new.fails = ValueError('one bad answer on the new child')
        self.assertTrue(watch.probe(self.fb), 'the new child was replaced after a single failed check')
        self.unharmed()
        self.assertEqual(watch.probe_errors, 1)
        self.assertFalse(watch.probe(self.fb))   # a second failure in a row on the new child still replaces it
        self.assertTrue(self.fb.primary_failed)

    def test_the_usb_scan(self):
        watch = ChipWatch(self.fb, every_s=3600)
        self.addCleanup(watch.stop)
        self.fb.stick_present = lambda: (hand_over(self.fb, self.new), False)[1]   # a new child comes up during the scan
        watch.usb_missing = 1
        watch.usb_tick()
        self.assertEqual(watch.usb_pulls, 1)
        self.unharmed()

    @needs.installed('numpy', 'cv2')
    def test_the_camera_and_the_cards(self):
        import numpy as np
        frame = np.full((1080, 1920, 3), 120, np.uint8)
        for make, errors in ((ChipDetector, (ChipGone('count on the old child'), RuntimeError('model error'))),
                             (ChipCardDetector, (ChipGone('cards on the old child'), RuntimeError('HAILO_COMMUNICATION_CLOSED(62)')))):
            for exc in errors:
                with self.subTest(detector=make.__name__, exc=exc):
                    self.fb.primary, self.fb.active, self.old.fails = self.old, self.old, exc
                    det = make(self.fb)
                    det.errors = 1   # ChipDetector: this is the second error in a row
                    with self.assertRaises(TimeoutError):
                        det(frame)
                    self.unharmed()

    @needs.installed('numpy')
    def test_dolphin(self):
        from backends.cpu import ChipDolphinEar
        ear = ChipDolphinEar(spare=Spare())
        ear.bind(self.fb)
        self.old.fails = ChipGone('Dolphin on the old child')
        self.assertEqual(ear.transcribe_samples([0.0], 'zh')['dolphin_cpu_why'], 'chip restarting')
        self.unharmed()


class DolphinMark(Base):
    """C6a."""

    @needs.installed('numpy')
    def test_failed_twice_is_about_one_chip_child_not_about_an_object_id(self):
        from backends.cpu import ChipDolphinEar
        fb = self.fallback()
        child = fb.primary
        ear = ChipDolphinEar(spare=Spare())
        ear.bind(fb)
        child.fails = ValueError('decoder shape')
        ear.transcribe_samples([0.0], 'zh')
        self.assertIsNone(ear.why_not_chip(), 'one error is not enough')
        ear.transcribe_samples([0.0], 'zh')
        self.assertEqual(ear.why_not_chip(), 'chip Dolphin failed twice')
        self.assertEqual(ear.off_for, fb.recoveries)   # which child, by its number
        # The next child is the same Python object here: the plainest way to give it the id of the old one, which is
        # what a freed ChipProcess can do to a new one. Dolphin is asked on it again.
        child.fails = None
        hand_over(fb, child)
        self.assertIsNone(ear.why_not_chip(), 'a new chip child must get Dolphin back')
        self.assertEqual(ear.transcribe_samples([0.0], 'zh')['stt_engine'], 'dolphin-chip')


class ErrorCountsAreAboutOneChild(Base):
    """12-06c (W2, W3). One error on a chip child, a restart, one error on the next child: the second child was condemned
    after a single error, because the camera's count (ChipDetector.errors) and Dolphin's (ChipDolphinEar.strikes)
    outlived the restart. The next child is the same Python object here, as in DolphinMark: the count must go by the
    child's number, not only by the object."""

    @needs.installed('numpy', 'cv2')
    def test_the_camera(self):
        import numpy as np
        frame = np.full((1080, 1920, 3), 120, np.uint8)
        fb = self.fallback()
        child, downs = fb.primary, []
        fb.primary_down = lambda exc, chip=None: downs.append(exc)
        det = ChipDetector(fb)
        child.fails = RuntimeError('model error')
        with self.assertRaises(TimeoutError):
            det(frame)
        self.assertEqual(downs, [], 'one error is not enough')
        hand_over(fb, child)                               # a new chip child (some other part asked for the restart)
        with self.assertRaises(TimeoutError):
            det(frame)
        self.assertEqual(downs, [], 'the first error of a new child must not condemn it')
        with self.assertRaises(TimeoutError):
            det(frame)
        self.assertEqual(len(downs), 1, 'two errors in a row on one child still restart it')

    @needs.installed('numpy')
    def test_dolphin(self):
        from backends.cpu import ChipDolphinEar
        fb = self.fallback()
        child = fb.primary
        ear = ChipDolphinEar(spare=Spare())
        ear.bind(fb)
        child.fails = ValueError('decoder shape')
        ear.transcribe_samples([0.0], 'zh')
        hand_over(fb, child)
        ear.transcribe_samples([0.0], 'zh')
        self.assertIsNone(ear.why_not_chip(), 'the first error of a new child must not mark it "failed twice"')
        ear.transcribe_samples([0.0], 'zh')
        self.assertEqual(ear.why_not_chip(), 'chip Dolphin failed twice')
        self.assertEqual(ear.off_for, fb.recoveries)


class GaveUp(Base):
    """C2."""

    def setUp(self):
        self.fb = self.fallback(lambda: Chip('never asked for'))
        self.fb.max_restarts = 0   # the first failure is one too many
        self.fb.restart_window_s = 600.0

    def test_state_says_gave_up_not_restarting(self):
        fb = self.fb
        self.assertEqual(fb.chip_state(), 'up')
        fb.primary_down(RuntimeError('failing chip'), fb.primary)
        self.assertTrue(fb.gave_up)
        self.assertEqual(fb.chip_state(), 'gave_up')
        h = fb.health()
        self.assertEqual((h['fallback']['state'], h['fallback']['restarting'], h['fallback']['gave_up']), ('gave_up', False, True))
        self.assertEqual((h['serving'], h['speech_on_chip']), ('host CPU', False))
        # the count's words (room.OFF_WORDS) have no fifth one: a count the CPU takes meanwhile keeps saying 'restarting'
        self.assertEqual(chip_process.off_reason(fb), 'restarting')

    def test_a_stick_that_is_off_usb_says_unplugged_also_after_giving_up(self):
        fb = self.fb
        fb.stick_present = lambda: True
        fb.primary_down(RuntimeError('failing chip'), fb.primary)
        self.assertEqual(fb.chip_state(), 'gave_up')
        fb.stick_present, fb._stick_seen = (lambda: False), None   # pulled (and the 2 s cache of the scan forgotten)
        self.assertEqual(fb.chip_state(), 'unplugged')

    def test_a_restart_that_is_under_way_still_says_restarting(self):
        go = threading.Event()

        def slow():
            go.wait(10)
            return Chip('back')
        fb = self.fallback(slow)
        self.addCleanup(go.set)
        fb.primary_down(RuntimeError('gone'), fb.primary)
        self.assertEqual(fb.chip_state(), 'restarting')
        self.assertFalse(fb.gave_up)
        go.set()
        wait(self, lambda: fb.recoveries == 1, what='no restart')
        self.assertEqual(fb.chip_state(), 'up')


class Orphan(unittest.TestCase):
    """C5: backends._chip_in_child (split C) when the CPU kit does not load."""

    def setUp(self):
        self.made = made = []

        class Child(Chip):
            def __init__(self, *a, **kw):
                Chip.__init__(self, 'child')
                made.append(self)
        self.Child = Child
        env = dict(ROBINSAVE_CHIP_PROCESS='1', ROBINSAVE_CHIP_ROLE='second-ear', ROBINSAVE_DOLPHIN_ON_CHIP='0',
                   ROBINSAVE_HAILO_WAIT_S='0', ROBINSAVE_CHIP_FAKE='fake_chip:make')
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(backends, 'cpu_kit', side_effect=RuntimeError('no CPU models here'))):
            p.start()
            self.addCleanup(p.stop)

    def test_the_chip_child_is_released_before_the_error_goes_on(self):
        with mock.patch.object(chip_process, 'ChipProcess', self.Child):
            with self.assertRaisesRegex(RuntimeError, 'no CPU models here'):
                backends.load_backend('auto')
        self.assertEqual(len(self.made), 1)
        self.assertEqual(self.made[0].released, 1, 'the chip child was left holding the stick')

    def test_no_stick_at_start_the_restart_loop_is_stopped_too(self):
        def no_stick(*a, **kw):
            raise ChipGone('no stick')
        with mock.patch.object(chip_process, 'ChipProcess', no_stick), mock.patch.object(chip_process, 'stick_present', lambda: False):
            with self.assertRaisesRegex(RuntimeError, 'no CPU models here'):
                backends.load_backend('auto')
            wait(self, lambda: not [t for t in threading.enumerate() if t.name == 'chip-restart'], limit=5.0,
                 what='the restart loop kept looking for a stick for a station that did not start')


class Broken(Spare):
    def health(self):
        raise KeyError('thermal')


class HealthErrors(Base):
    """An error inside a health() call is in the answer; the rest of the answer still goes out."""

    def test_the_fallback_says_what_its_backend_raised(self):
        fb = FallbackBackend(Broken(), Spare, remake_primary=lambda: Chip('new'))
        self.addCleanup(fb.release)
        h = fb.health()
        self.assertEqual(h['health_error'], "KeyError: 'thermal'")
        self.assertEqual((h['serving'], h['fallback']['state']), ('UGen300', 'up'))
        self.assertNotIn('health_error', self.fallback().health())

    def test_split_c_says_it_for_each_side(self):
        fb = self.fallback()
        h = SplitBackend(Broken(), fb).health()
        self.assertEqual(h['health_error'], "KeyError: 'thermal'")       # the CPU side
        self.assertNotIn('health_error', h['chip'])
        self.assertEqual(h['serving'], 'UGen300')
        fb.health = Broken().health                                      # the chip side as a whole
        h = SplitBackend(Cpu(), fb).health()
        self.assertNotIn('health_error', h)
        self.assertEqual(h['chip']['health_error'], "KeyError: 'thermal'")
        self.assertIn('KeyError', h['chip']['error'])                    # the older key stays
        self.assertFalse(h['ears']['on_chip'])
        fb2 = FallbackBackend(Broken(), Spare)                           # the chip child's own health()
        self.addCleanup(fb2.release)
        self.assertEqual(SplitBackend(Cpu(), fb2).health()['chip']['health_error'], "KeyError: 'thermal'")


class ServerHealth(Base):
    """C1 and the health error, through server.Handler.health (no socket: the method is called on a stand-in)."""

    @classmethod
    def setUpClass(cls):
        if needs.missing('numpy'):
            raise unittest.SkipTest(needs.why('numpy'))
        import server
        cls.server = server

    def health(self, ai):
        return self.server.Handler.health(types.SimpleNamespace(ai=ai))

    def test_fell_back_to_cpu_follows_the_chip_side_of_split_c(self):
        go = threading.Event()
        self.addCleanup(go.set)

        def remake():
            go.wait(10)
            return Chip('back')
        fb = self.fallback(remake)
        ai = SplitBackend(Cpu(), fb)
        self.assertFalse(self.server.fell_back_to_cpu(ai))
        self.assertFalse(self.health(ai)['fell_back_to_cpu'])
        fb.primary_down(RuntimeError('pulled'), fb.primary)
        h = self.health(ai)   # no turn has been answered by the spare yet: it is true from the failure on
        self.assertTrue(h['fell_back_to_cpu'])
        self.assertEqual((h['serving'], h['chip']['fallback']['primary_failed']), ('host CPU', True))
        go.set()
        wait(self, lambda: fb.recoveries == 1, what='no restart')
        self.assertFalse(self.health(ai)['fell_back_to_cpu'])

    def test_the_single_process_fallback_and_a_cpu_backend_read_as_before(self):
        fb = self.fallback()
        self.assertFalse(self.server.fell_back_to_cpu(fb))
        fb.primary_down(RuntimeError('gone'), fb.primary)
        fb.intent('好')
        self.assertTrue(self.server.fell_back_to_cpu(fb))
        self.assertFalse(self.server.fell_back_to_cpu(Cpu()))
        self.assertFalse(self.server.fell_back_to_cpu(None))

    def test_a_backend_whose_health_raises_is_said_in_the_answer(self):
        h = self.health(Broken())
        self.assertEqual(h['health_error'], "KeyError: 'thermal'")
        self.assertEqual(h['engine'], 'local-ai')
        self.assertIn('host_cpu_pct', h)
        self.assertNotIn('health_error', self.health(Cpu()))
        rules = self.health(None)   # rules mode: no backend to ask, and that is not an error
        self.assertEqual(rules['engine'], 'rules')
        self.assertNotIn('health_error', rules)


if __name__ == '__main__':
    unittest.main()
