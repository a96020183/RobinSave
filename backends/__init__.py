"""Inference backends. Every backend exposes the two calls the station needs:
intent(text) -> {'intent', 'raw_model_intent', 'guard_applied', 'elapsed_ms'} and
transcribe_samples(float32 16 kHz mono, language) -> {'text', 'elapsed_ms'}.
"""
import os
import sys
import threading
import time


def is_timeout(exc):
    """Busy or slow, not broken: Python's TimeoutError and HailoRT's own timeout exceptions (HailoRTTimeout)."""
    return isinstance(exc, TimeoutError) or 'timeout' in type(exc).__name__.lower() or 'HAILO_TIMEOUT' in str(exc)


# HailoRT words that mean the stick itself is gone (a pulled cable, a USB reset): replace the chip at once
FATAL_WORDS = ('COMMUNICATION_CLOSED', 'LIBUSB', 'OUT_OF_PHYSICAL_DEVICES', 'released')


def stick_gone(exc):
    """The error says the device itself went away (its message, or HailoRT's exception class name)."""
    text = f'{type(exc).__name__}: {exc}'
    return any(k in text for k in FATAL_WORDS) or 'CommunicationClosed' in text


class BackendSwitching(RuntimeError):
    """The accelerator failed and the spare is still loading; the browser answers this turn with its rules."""


class FallbackBackend:
    """Run on the UGen300. A failed call starts warming the spare (CPU) in the background and
    answers that turn with the spare if it is ready, else fails fast so the browser's rules
    answer it. After max_errors consecutive device errors (e.g. the USB stick was pulled) the
    station stops using the accelerator. One transient error does not abandon it, and a busy or slow
    device (TimeoutError) is not an error: only max_busy timeouts in a row (a hung device) abandon it.
    prewarm=True loads the spare at start-up, for kits with RAM to spare.
    """

    def __init__(self, primary, make_spare, prewarm=False, max_errors=2, max_busy=5, remake_primary=None, retry_s=10.0,
                 hedge_s=None):
        self.primary = self.active = primary
        self.make_spare = make_spare
        self.spare = None
        self.spare_error = None
        self.primary_failed = False
        self.fell_back = False
        self.errors = {}  # consecutive device errors per call type (intent, transcribe_samples)
        self.max_errors, self.max_busy = max_errors, max_busy
        self._lock = threading.Lock()
        self._loader = None
        # remake_primary (chip in a child process): after a failure keep trying a new primary in the background
        # and switch back to it, instead of staying on the CPU for good.
        self.remake_primary, self.retry_s = remake_primary, retry_s
        self.recoveries, self.last_failure, self.last_recovery_s = 0, None, None
        self._remaker, self._remaking = None, False  # _remaking: a restart loop is running and has not handed over yet
        self._released = False
        self.stick_present = None  # optional callable: is the stick on USB (a scan that does not open it)
        # a chip that keeps failing (bad port, overheating, power) is not restarted forever: the CPU keeps the session
        self.max_restarts = int(os.environ.get('ROBINSAVE_CHIP_MAX_RESTARTS', '3'))
        self.restart_window_s = float(os.environ.get('ROBINSAVE_CHIP_RESTART_WINDOW_S', '600'))
        self.failures_at, self.gave_up = [], False
        # 12-06b: ... and neither is a chip that cannot be opened at all with the stick on USB (a broken stick, a driver
        # that is gone). Failed restarts used to count toward nothing: the loop tried for ever and /api/health said
        # 'restarting' for ever. THE RULE: max_restart_failures failed restarts in a row with the stick on USB the whole
        # time (5: with the default retry_s of 10, which _chip_in_child uses, that is the waits 10 + 20 + 40 + 80 s, about
        # four to eight minutes with the attempts) and the
        # station says gave_up and stays on the CPU, exactly as after too many crashes: a pull and a re-plug is tried at
        # once, and after restart_window_s it tries again by itself. Failures in the 30 s after a re-plug (a stick that is
        # still enumerating) are not counted, and a pull starts the count again.
        self.max_restart_failures = int(os.environ.get('ROBINSAVE_CHIP_MAX_RESTART_FAILURES', '5'))
        self.restart_failures = self.restart_failures_in_row = 0   # failed restarts: all, and in a row with the stick on USB
        self.replug_window_s = 30.0   # after a re-plug: a failed restart is tried again every 2 s for this long
        # how long a restart waits for the old chip process to let go of the stick (chip_process: 15 s for a call in
        # flight, 15 s for its answer, 5 s for the process to end)
        self.release_wait_s = float(os.environ.get('ROBINSAVE_CHIP_RELEASE_WAIT_S', '40'))
        # hedge_s {'transcribe_samples': s, 'intent': s}: past this the CPU answers the same input (needs a warm spare)
        self.hedge_s, self.hedged = dict(hedge_s or {}), {}
        self.off_chip = set()      # methods the chip process says are on the host CPU now (NotOnChip): the spare serves them
        # what every chip child of this backend is asked to load next to the ear: {'camera', 'cards', 'dolphin'} -> bool.
        # server.py installs the camera's chip detectors from this, not from what one child has loaded so far.
        self.chip_models = {}
        self._stuck = set()        # hedged chip calls still running: the chip is skipped until every one has returned
        if prewarm:
            self._load_spare_async()

    @property
    def _chip_stuck(self):
        return bool(self._stuck)

    def stick_missing(self):
        """A USB scan says the stick is not there (cached 2 s; a scan does not open it). False when nobody can tell."""
        if self.stick_present is None:
            return False
        now, seen = time.monotonic(), getattr(self, '_stick_seen', None)
        if seen is None or now - seen[0] > 2.0:
            try:
                present = self.stick_present()
            except Exception:
                present = None
            seen = self._stick_seen = (now, True if present is None else bool(present))   # None: nobody can tell
        return not seen[1]

    def chip_state(self):
        """'up'; 'unplugged' (the chip is down and no stick is on USB); 'gave_up' (down, the stick is on USB, and the
        restart loop has stopped trying: see _start_remake); 'restarting' (down, a new chip process on its way).
        12-06: a chip that was given up on said 'restarting' next to restarting: false, gave_up: true. A stick that is
        off USB stays 'unplugged' also after giving up: that is what a person sees, and pulling it is what ends it."""
        with self._lock:
            failed, dead, gave_up = self.primary_failed, getattr(self.primary, 'dead', False) is True, self.gave_up
        return self._state(failed, dead, gave_up)

    def _state(self, failed, dead, gave_up):
        if not failed and not dead:
            return 'up'
        if self.stick_missing():   # a USB scan (cached 2 s): never under the lock
            return 'unplugged'
        return 'gave_up' if gave_up else 'restarting'

    def primary_down(self, exc, primary=None):
        """The primary is gone (a killed or crashed chip process): CPU from now on, and start replacing it.
        primary: the chip process the caller saw fail; if a new one has taken its place since, this is old news.
        True when this call is the one that marked it failed."""
        with self._lock:
            if self.primary_failed or (primary is not None and primary is not self.primary):
                return False
            self.primary_failed = True
            self.last_failure = (time.strftime('%H:%M:%S'), repr(exc)[:200])
            now = time.monotonic()
            self.failures_at = [t for t in self.failures_at if now - t < self.restart_window_s] + [now]
            old = self.primary  # 12-06: read under the lock, the one that was marked failed
        # The old chip process lets go of the device on its own thread (the turn in hand goes to the CPU now). The
        # restart loop waits for it (_remake): a chip process that is still alive when it is declared failed (two errors
        # in a row, a wrong known answer, a hedged call) holds the stick until release() has run.
        self._releasing = threading.Thread(target=self._let_go, args=(old,), name='chip-release', daemon=True)
        self._releasing.start()
        self._load_spare_async()
        self._start_remake()
        return True

    def _let_go(self, old):
        """12-05c: a stick that is off USB (a fresh scan, on this thread) has nothing to release, and its child may sit
        in a call that never returns: release() would wait 15 s for that call, 15 s for the answer and 5 s for the
        process before it kills it. A pulled stick's child is killed at once instead (chip_process.ChipProcess.kill);
        ROBINSAVE_CHIP_KILL_PULLED=0 asks it to release as before."""
        kill = getattr(old, 'kill', None)
        if callable(kill) and os.environ.get('ROBINSAVE_CHIP_KILL_PULLED', '1') != '0' and self._pulled_now():
            _quiet(lambda: kill('the stick is off USB'))
        else:
            _quiet(old.release)

    def primary_dead(self):
        """12-05c: the chip process is dead and no call has said so yet: it was killed inside a control ask (the staged
        start's 'loaded', a health poll), whose error is not handed to anyone. Say so now, so the restart starts.
        Called by the heartbeat, the USB tick and every health poll. True when this call reported it."""
        chip = self.primary
        if self.primary_failed or self._released or getattr(chip, 'dead', False) is not True:
            return False
        return self.primary_down(RuntimeError(f'chip process found dead: {getattr(chip, "why_dead", None)}'), chip)

    def _start_remake(self):
        if self.remake_primary is None or self._released:
            return
        if len(self.failures_at) > self.max_restarts and not self._pulled_now():
            # /api/health says gave_up. The station stays on the CPU until staff pull the stick and plug it in again
            # (seen on USB within a second), or for restart_window_s, then it tries once more.
            self.gave_up = True
            threading.Thread(target=self._wait_after_giving_up, name='chip-gave-up', daemon=True).start()
            print(f'accelerator failed {len(self.failures_at)} times in {self.restart_window_s:.0f} s: staying on the CPU',
                  file=sys.stderr, flush=True)
            return
        with self._lock:
            # not "is the thread alive": a loop that has just handed over a new chip may still be alive for a moment,
            # and a failure in that moment would be left without anyone restarting the chip
            if self._remaking:
                return
            self._remaking = True
            self._remaker = threading.Thread(target=self._remake_loop, name='chip-restart', daemon=True)
            self._remaker.start()

    def _present(self):
        """A fresh USB scan (not cached): True, False, or None when nobody can tell."""
        if self.stick_present is None:
            return None
        try:
            present = self.stick_present()   # chip_process.UsbScan: None for a scan that failed or did not answer in time
        except Exception:
            return None
        return None if present is None else bool(present)

    def _pulled_now(self):
        """12-04 rehearsal: the stick is off USB right now, so this outage is a pulled cable, not a failing chip."""
        return self._present() is False

    def _wait_after_giving_up(self):
        """After giving up: wait restart_window_s (ten minutes), or until the stick has been pulled and is back on USB."""
        end, pulled = time.monotonic() + self.restart_window_s, False
        while not self._released and time.monotonic() < end:
            self._nap(1.0)
            present = self._present()
            if present is False:
                pulled = True
            elif pulled and present:
                print('UGen300 was pulled and is back on USB: trying it again', file=sys.stderr, flush=True)
                self._nap(1.5)  # let Windows finish enumerating it
                break
        self._retry_after_giving_up()

    def _retry_after_giving_up(self):
        """One more try (a re-plugged stick comes back without a restart of the station)."""
        if self._released or not self.primary_failed:
            return
        self.gave_up, self.failures_at = False, []
        self._start_remake()

    def _remake_loop(self):
        try:
            self._remake()
        finally:
            # also when the loop ends on release or on an error of its own. 12-05c: only while this is still the newest
            # loop. A loop that has handed over stays alive for a moment; a failure in that moment starts the next
            # loop, and this line then cleared the flag of that one (/api/health said restarting: false).
            with self._lock:
                if self._remaker is threading.current_thread():
                    self._remaking = False

    def _remake(self):
        t0 = time.monotonic()
        # First the old chip process must be gone. Opening a new one at the same moment found the stick still held
        # (the first try failed and the loop slept retry_s). A process that died has nothing to release and this
        # returns at once; one whose stick is off USB is killed, not asked (_let_go, 12-05c), which takes well under a
        # second; a hung release of a stick that is still there is not waited for longer than release_wait_s.
        releasing = getattr(self, '_releasing', None)
        if releasing is not None and releasing is not threading.current_thread():
            releasing.join(self.release_wait_s)
            if releasing.is_alive():
                print(f'old chip process still releasing after {self.release_wait_s:.0f} s: starting the new one anyway',
                      file=sys.stderr, flush=True)
        wait = self.retry_s
        pulled = self._present() is False  # the stick is off USB: a person pulled it (or the cable fell out)
        back_at = None                     # when the fast retries after a re-plug began
        returned = False                   # the stick has come back and no attempt has ended since
        gone = pulled                      # seen off USB since it was last seen to come back
        self.restart_failures_in_row = 0
        while not self._released:
            try:
                new = self.remake_primary()
            except Exception as exc:
                self.restart_failures += 1
                present = self._present()
                if present is False:
                    pulled = gone = True
                    back_at, returned, self.restart_failures_in_row = None, False, 0
                elif present and gone:
                    # 12-05e: the stick came back while this attempt was running, and the attempt failed on a stick that
                    # was still enumerating (LIBUSB). No scan of the wait below had seen it return, so back_at stayed
                    # None and the loop slept the whole back-off (10, 20, 40 ... 300 s) without one look at USB.
                    returned, gone, wait = True, False, self.retry_s
                # 12-04 rehearsal: re-plugged sticks took 37-55 s. Right after a re-plug HailoRT often says LIBUSB_FAILURE
                # (the stick is still enumerating), and that failure fell into the 40 s back-off. Now: for 30 s after
                # the stick comes back, retry every 2 s.
                # 12-06b: the 30 s run from the END of the first attempt made after the stick came back, not from the
                # moment it was seen. One start that hung on the half-enumerated stick (45 s to say ready) used the
                # whole window up, and the next failure slept the old, doubled back-off: 72.8 s from re-plug to chip.
                if present and returned:
                    back_at, returned = time.monotonic(), False
                if present and back_at is not None and time.monotonic() - back_at < self.replug_window_s:
                    print(f'accelerator restart failed just after a re-plug, retrying in 2 s: {exc!r}', file=sys.stderr, flush=True)
                    self._nap(2.0)
                    continue
                if present:
                    self.restart_failures_in_row += 1
                    if self.restart_failures_in_row >= self.max_restart_failures:
                        # __init__ has the rule. The loop ends here; _wait_after_giving_up starts the next one.
                        self.gave_up = True
                        print(f'accelerator could not be restarted {self.restart_failures_in_row} times in a row with the stick '
                              f'on USB: staying on the CPU ({exc!r})', file=sys.stderr, flush=True)
                        threading.Thread(target=self._wait_after_giving_up, name='chip-gave-up', daemon=True).start()
                        return
                print(f'accelerator restart failed, retrying in up to {wait:.0f} s: {exc!r}', file=sys.stderr, flush=True)
                # 12-01 notebook: the doubling wait reached 40 s, so a re-plugged stick sat idle. Back off as before, but
                # look for the stick every second (a scan does not open it) and retry when it is back.
                # 12-06b: in EVERY back-off, not only one that began with the stick off USB. "Is it missing" was asked
                # once, before the sleep: a stick that was on USB when the attempt failed and was then pulled and put
                # back during the sleep was never looked for (16 s from re-plug to chip with a first wait of 5 s; the
                # station's default is 10 s; up to 300 s later in the back-off). And the stick coming back puts the wait
                # back to retry_s.
                end = time.monotonic() + wait
                was, came_back = present, False
                while not self._released and time.monotonic() < end:
                    self._nap(min(1.0, max(0.0, end - time.monotonic())))
                    now = self._present()
                    if now is False:
                        if was is not False:
                            pulled = gone = True
                            back_at, returned, self.restart_failures_in_row = None, False, 0
                        was = False
                    elif now and was is False:
                        print('UGen300 is back on USB: restarting in 1.5 s', file=sys.stderr, flush=True)
                        returned, came_back, gone, wait = True, True, False, self.retry_s
                        self._nap(1.5)  # let Windows finish enumerating it
                        break
                if not came_back:
                    wait = min(wait * 2, 300.0)  # a missing stick must not compete with the CPU every 10 s
                continue
            if self._released:
                new.release()
                return
            with self._lock:
                self.primary = self.active = new
                self.errors, self.off_chip, self._stuck = {}, set(), set()
                self.primary_failed = self.fell_back = False
                self._remaking = False  # handed over: a failure from here on starts a new loop
                self.restart_failures_in_row = 0
                self.recoveries += 1
                self.last_recovery_s = round(time.monotonic() - t0, 1)
                if pulled and self.failures_at:
                    # a pulled cable is not a failing chip: it does not count toward giving up (12-04: the 4th pull of
                    # a rehearsal left the station on the CPU for 10 min)
                    self.failures_at.pop()
                self.last_outage_pulled = pulled
            print(f'accelerator back after {self.last_recovery_s} s (recovery {self.recoveries})', file=sys.stderr, flush=True)
            return

    def __getattr__(self, name):  # device, stt_model, llm_model, ...
        if name in ('primary', 'active'):
            raise AttributeError(name)
        return getattr(self.active, name)

    def _nap(self, s):
        end = time.monotonic() + s
        while not self._released and time.monotonic() < end:
            time.sleep(min(0.2, max(0.0, end - time.monotonic())))

    def _load_spare_async(self):
        with self._lock:
            if self._loader is None:
                self._loader = threading.Thread(target=self._load_spare, name='spare-backend', daemon=True)
                self._loader.start()
            return self._loader

    def _load_spare(self):
        try:
            self.spare = self.make_spare()
        except Exception as exc:  # reported in /api/health; the browser keeps using rules
            self.spare_error = repr(exc)

    def _primary_call(self, method, *args, **kwargs):
        """One call on the accelerator with the error bookkeeping; re-raises after counting."""
        primary = self.primary
        try:
            result = getattr(primary, method)(*args, **kwargs)
            self.errors[method] = self.errors['busy ' + method] = 0
            return result
        except Exception as exc:
            if primary is not self.primary:  # a hedged call that finished after a restart: old news
                raise
            if type(exc).__name__ == 'NotOnChip':  # not a device error: the spare answers; sticky only if the work moved for good
                if method == 'intent' or 'sticky' in str(exc):
                    self.off_chip.add(method)
                self._load_spare_async()
                raise
            if stick_gone(exc):  # the stick is gone (the message, or HailoRT's class name): no second strike needed
                self.primary_down(exc, primary)  # 12-06: the child this call ran on, never a newer one
                raise
            key, limit = ('busy ' + method, self.max_busy) if is_timeout(exc) else (method, self.max_errors)
            self.errors[key] = self.errors.get(key, 0) + 1
            print(f'accelerator {key} {self.errors[key]}/{limit}: {exc!r}', file=sys.stderr)
            if not is_timeout(exc) or self.errors[key] >= limit:  # a busy turn does not load 1-2 GB of CPU models
                self._load_spare_async()
            if self.errors[key] >= limit or getattr(primary, 'dead', False) is True:
                self.primary_down(exc, primary)  # a killed child process is gone at once, no second try needed
            raise

    def _hedged(self, method, wait_s, *args, **kwargs):
        """Chip first; if it has not answered within its usual slowest time, the CPU answers the same input now
        and the chip's late answer is dropped. The participant never waits for a chip that is about to be killed."""
        box, done, call = {}, threading.Event(), object()

        def run():
            try:
                box['out'] = self._primary_call(method, *args, **kwargs)
            except Exception as exc:
                box['err'] = exc
            finally:
                with self._lock:  # with the mark below: a call that ends just as the wait runs out is never left marked
                    done.set()
                    self._stuck.discard(call)
        threading.Thread(target=run, name='chip-call', daemon=True).start()
        if done.wait(wait_s) and 'out' in box:
            return box['out']
        with self._lock:
            if not done.is_set():
                self.hedged[method] = self.hedged.get(method, 0) + 1
                self._stuck.add(call)  # the next turns go straight to the CPU until this call returns or is killed
        raise TimeoutError('hedged to the CPU')

    def _call(self, method, *args, **kwargs):
        if not self.primary_failed and method not in self.off_chip and not self._chip_stuck:
            wait_s = self.hedge_s.get(method)
            try:
                if wait_s and self.spare is not None:
                    return self._hedged(method, wait_s, *args, **kwargs)
                return self._primary_call(method, *args, **kwargs)
            except Exception:
                pass  # counted in _primary_call; the spare answers below
        if self.spare is None:
            raise BackendSwitching('accelerator unavailable; CPU backend loading')
        # 12-06: under the lock, and only while the primary is still the failed one. Unlocked, this write could land just
        # after the restart loop handed over (_remake sets active = the new chip under the same lock) and leave the
        # station saying "on the spare" with a working chip: 35 of 250 restarts with three threads on the second ear.
        with self._lock:
            if self.primary_failed:
                self.active, self.fell_back = self.spare, True
        return getattr(self.spare, method)(*args, **kwargs)

    def intent(self, text, *args, **kwargs):
        return self._call('intent', text, *args, **kwargs)

    def transcribe_samples(self, *args, **kwargs):
        return self._call('transcribe_samples', *args, **kwargs)

    def health(self):
        inner = {}
        try:
            inner = self.active.health()
        except Exception as exc:  # 12-06: said in the answer (it was swallowed), the rest of health still goes out
            inner = {'health_error': f'{type(exc).__name__}: {exc}'[:200]}
        self.primary_dead()  # 12-05c: a child killed inside this very poll (or a 'loaded' ask) is reported here
        # 12-06c: ONE look at the flags, under the lock. They were read one by one while the restart loop wrote them, so
        # one answer could say primary_failed: false next to state: 'restarting', or restarting: true next to gave_up.
        with self._lock:
            failed, dead, gave_up, remaking = (self.primary_failed, getattr(self.primary, 'dead', False) is True,
                                               self.gave_up, self._remaking)
            recoveries, last_failure, last_recovery_s = self.recoveries, self.last_failure, self.last_recovery_s
            restart_failures, in_row = self.restart_failures, self.restart_failures_in_row
        state = self._state(failed, dead, gave_up)
        fb = {'primary_failed': failed, 'consecutive_errors': self.errors,
              'spare_ready': self.spare is not None, 'spare_error': self.spare_error}
        if self.remake_primary is not None:
            fb.update(recovers=True, gave_up=gave_up, recoveries=recoveries, last_failure=last_failure, hedged=self.hedged,
                      state=state,
                      last_recovery_s=last_recovery_s,
                      restart_failures=restart_failures, restart_failures_in_row=in_row,
                      restarting=remaking)
        if self.remake_primary is not None:
            fb['on_host_cpu'] = sorted(self.off_chip)
        # `serving` is about the chip process as a whole (camera, cards, Dolphin). Speech can be off the chip while
        # the process is up: after two failures of our Taiwanese ear the child says NotOnChip for good ("sticky") and
        # this backend stops asking it. speech_on_chip says so; the stage screen reads it for the ear's row.
        speech_off = 'transcribe_samples' in self.off_chip
        # 12-05c: both follow chip_state(), as fallback.state does. They used to follow primary_failed alone and said
        # UGen300 for a chip process that was dead and not yet marked failed (process.alive false, state 'restarting').
        up = state == 'up'
        return {**inner, 'serving': 'UGen300' if up else 'host CPU',
                'speech_on_chip': up and not speech_off, 'fallback': fb}

    def release(self):
        self._released = True
        for be in {id(b): b for b in (self.primary, self.spare) if b is not None}.values():
            try:
                be.release()
            except Exception:
                pass


def _quiet(fn):
    try:
        fn()
    except Exception:
        pass


def cpu_kit(chip_dolphin=None, **kwargs):
    """The kit without the UGen300 (stick missing or failed): the CPU backend, with Paraformer-zh as the Mandarin ear
    when it is installed, since published tests on older voices favour it; Whisper-Base otherwise.
    chip_dolphin (a cpu.ChipDolphinEar; given when Dolphin-base is asked for on the chip, the default since 12-04 when
    its pack is there): the FallbackEar's Dolphin is heard on the UGen300, with the CPU Dolphin loaded here as its spare."""
    from pathlib import Path
    from .cpu import CpuBackend
    be = CpuBackend(**kwargs)
    # paraformer+dolphin (default, 12-02): Paraformer, and Dolphin's text when Paraformer's makes no sense (cpu.FallbackEar)
    # qwen3 | dolphin: one ear for Mandarin + Taiwanese (12-01); paraformer: Mandarin only
    ear = os.environ.get('ROBINSAVE_EAR', 'paraformer+dolphin')
    has_paraformer = (Path(__file__).resolve().parents[1] / 'models' / 'paraformer' / 'model.int8.onnx').exists()
    if ear == 'paraformer+dolphin' and has_paraformer:
        try:
            from .cpu import EarSwitch, FallbackEar, ParaformerStt, SherpaEar
            first = ParaformerStt(threads=2)
            try:
                second = SherpaEar('dolphin', threads=int(os.environ.get('ROBINSAVE_EAR_THREADS', '2')))
            except Exception as exc:
                if chip_dolphin is None:
                    raise
                print(f'CPU Dolphin not loaded, the chip Dolphin has no spare: {exc!r}', file=sys.stderr, flush=True)
                second = None
            if chip_dolphin is not None:
                chip_dolphin.spare, second = second, chip_dolphin
            return EarSwitch(be, FallbackEar(first, second, be.intent))
        except Exception as exc:
            print(f'Dolphin not loaded, Paraformer alone: {exc!r}', file=sys.stderr, flush=True)
    if ear in ('qwen3', 'dolphin'):
        try:
            from .cpu import EarSwitch, SherpaEar
            return EarSwitch(be, SherpaEar(ear, threads=int(os.environ.get('ROBINSAVE_EAR_THREADS', '4'))))
        except Exception as exc:
            print(f'{ear} ear not loaded, falling back to Paraformer: {exc!r}', file=sys.stderr, flush=True)
    if (Path(__file__).resolve().parents[1] / 'models' / 'paraformer' / 'model.int8.onnx').exists():
        try:
            from .cpu import EarSwitch, ParaformerStt
            return EarSwitch(be, ParaformerStt(threads=2))
        except Exception as exc:
            print(f'Paraformer not loaded, Mandarin stays on Whisper-Base: {exc!r}', file=sys.stderr, flush=True)
    return be


def text_gap(a, b):
    """Share of characters that differ between two transcripts (0 = the same), spaces and punctuation ignored."""
    import re
    def norm(s):
        return re.sub(r'[\s\W_]+', '', (s or '').lower())
    a, b = norm(a), norm(b)
    if not a and not b:
        return 0.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / max(len(a), len(b))


class _NoSecondEar:
    """While the chip restarts there is no second ear; the participant's turn does not notice."""
    stt_model = 'none (UGen300 restarting)'

    def transcribe_samples(self, *a, **k):
        return {'text': None}

    def health(self):
        return {}

    def release(self):
        pass


class SplitBackend:
    """Split C, the product. Chosen 11-30 from a same-machine comparison of three ways to split the work
    (evaluation/results/hailo_three_arms.json) and from held-out set #4, where the classifier as a HEF got 59/100
    against 72/100 on the host CPU (hailo_holdout4.json).
    The host CPU hears (Paraformer, then Dolphin when Paraformer's text means nothing) and labels (Qwen GGUF + written
    rules). The UGen300, in a child process, finds people and reads the cards while a vote is counted, runs Dolphin-base,
    and listens as a second ear: our Taiwanese Whisper-Base (encoder on the chip, decoder on the host), or Hailo's
    Whisper-Base HEF when our pack is not there.
    The turn never waits for the chip: the second ear hears the same samples in parallel and is reported if it has
    finished when the CPU ear has, plus grace_s. Two ears disagreeing is a confidence signal (notebook, 71 synthetic
    clips: CPU-ear error 5.1% when they agree within 20%, 13.3% when not); our Taiwanese ear also returns the mean
    token probability, which HailoRT's Speech2Text does not.
    Asking the elder to repeat on disagreement stays off until real elder audio sets the threshold (ask_again)."""

    def __init__(self, cpu, chip, grace_s=0.0, gap=0.2, ask_again=False, ear_wait_s=1.5):
        self.cpu, self.chip = cpu, chip  # chip: FallbackBackend(ChipProcess, _NoSecondEar, remake_primary=...)
        self.grace_s, self.gap, self.ask_again = grace_s, gap, ask_again
        self.ear_wait_s = ear_wait_s  # from the start of the reply; the label itself takes ~0.6-0.9 s, so this rarely adds time
        self._pending = None
        self.ears = {'heard': 0, 'second_ear_in_time': 0, 'disagree': 0}

    def __getattr__(self, name):  # stt_model, llm_model, device, ...: the CPU side answers the turn
        if name in ('cpu', 'chip'):
            raise AttributeError(name)
        return getattr(self.cpu, name)

    def transcribe_samples(self, samples, language='zh', *a, **k):
        """The CPU ear answers now. The second ear keeps listening; its text is joined to the label in intent(),
        which comes a moment later, so the participant never waits for it (12-01 notebook: with a 0.3 s wait the
        0.55 s chip ear made it in only 30-77% of turns)."""
        job = {'started': time.monotonic(), 'done': threading.Event(), 'language': language}

        def second_ear():
            try:
                t0 = time.perf_counter()
                r2 = self.chip.transcribe_samples(samples, language) or {}
                job['text2'], job['engine2'] = r2.get('text'), r2.get('stt_engine')
                if r2.get('text') is not None:  # None: the chip is restarting and nobody heard it
                    from .common import JOBS
                    ms = r2.get('elapsed_ms')
                    # always the chip: its spare hears nothing (_NoSecondEar), so a text means the chip child heard it
                    JOBS.add('ear', ms if isinstance(ms, (int, float)) else (time.perf_counter() - t0) * 1000, 'chip')
            except Exception as exc:
                job['err'] = repr(exc)[:160]
            finally:
                job['done'].set()
        threading.Thread(target=second_ear, name='second-ear', daemon=True).start()
        out = dict(self.cpu.transcribe_samples(samples, language, *a, **k))
        job['text1'] = out.get('text')
        self._pending = job
        self.ears['heard'] += 1
        if job['done'].wait(self.grace_s):  # already finished: report it with the transcript too
            self._join(job, out)
        else:
            out['second_ear'] = None  # still listening: it is joined to the label in intent()
        return out

    def _join(self, job, out):
        text2 = job.get('text2')
        if job.get('joined') or text2 is None:
            out.setdefault('second_ear', text2)
            return
        job['joined'] = True
        self.ears['second_ear_in_time'] += 1
        g = text_gap(job.get('text1'), text2)
        disagree = g > self.gap
        self.ears['disagree'] += disagree
        out.update(second_ear=text2, ears_gap=round(g, 3), ears_disagree=disagree, ask_again=bool(self.ask_again and disagree))

    def intent(self, text, *a, **k):
        job = getattr(self, '_pending', None)
        if job is None or (job.get('text1') or '').strip() != (text or '').strip() or job.get('language') != 'zh':
            return self.cpu.intent(text, *a, **k)
        self._pending = None
        box = {}

        def label():
            try:
                box['r'] = self.cpu.intent(text, *a, **k)
            except BaseException as exc:  # handed to the caller below, as if the label had run in its thread
                box['err'] = exc
        labeller = threading.Thread(target=label, daemon=True)
        labeller.start()  # the label and the rest of the second ear run at the same time
        job['done'].wait(max(0.0, self.ear_wait_s - (time.monotonic() - job['started'])))
        labeller.join()
        if 'err' in box:
            raise box['err']
        out = dict(box['r'])
        self._join(job, out)
        # The money moment: when the station hears agreement, the chip's ear is labelled too (second_label) and shown
        # on the HUD. The page (prototype/app.js) does not rewind on it: a COMPLY from the model alone asks a person,
        # whether the chip's ear agrees or not, and the second label is there so the volunteer decides faster. Only a
        # page opened with ?chiprewind=1 rewinds at once when the chip's ear agrees (the default until 12-03; notebook:
        # 4 wrong rewinds on 71 Mandarin clips, 3 on 42 elder clips). ROBINSAVE_CHIP_CONFIRMS=0 turns the second label off.
        # Only our Taiwanese ear counts (a Mandarin second ear that writes the same text cannot catch a mis-label), and
        # only when the model alone said COMPLY (a rule-confirmed COMPLY rewinds anyway).
        text2 = out.get('second_ear')
        from .common import sensitive
        if (out.get('intent') == 'COMPLY' and text2 and job.get('engine2') == 'taiwanese-whisper' and not out.get('guard_applied')
                and not sensitive(text2)  # a transcript with something like a phone or account number is never classified
                and os.environ.get('ROBINSAVE_CHIP_CONFIRMS', '1') != '0'):
            try:
                out['second_label'] = self.cpu.intent(text2)['intent']
            except Exception as exc:
                out['second_label_error'] = repr(exc)[:120]
        return out

    def health(self):
        inner = {}
        try:
            inner = self.cpu.health()
        except Exception as exc:  # 12-06: said in the answer (it was swallowed); the chip side has its own below
            inner = {'health_error': f'{type(exc).__name__}: {exc}'[:200]}
        chip = {}
        try:
            chip = self.chip.health()
        except Exception as exc:
            chip = {'error': repr(exc)[:160], 'health_error': f'{type(exc).__name__}: {exc}'[:200]}
        ears = dict(self.ears)
        # on_chip: is the second ear listening on the UGen300 now? False while the chip is down (chip_state() is not
        # 'up': the chip's own serving / speech_on_chip say so), and for the rest of a chip process whose Taiwanese ear
        # failed twice (no second ear runs then: the spare is _NoSecondEar).
        ears['on_chip'] = bool(chip.get('speech_on_chip', chip.get('serving') == 'UGen300'))
        if not ears['on_chip']:
            ears['why_off'] = ('chip down' if chip.get('serving') != 'UGen300' else
                               (chip.get('startup') or {}).get('second_ear') or 'off for this chip process (the chip said: not on the chip)')
        return {**inner, 'split': 'C: CPU ear + CPU classifier; UGen300 camera + second ear', 'ears': ears,
                'chip': chip, 'serving': chip.get('serving')}

    def release(self):
        for part in (self.chip, self.cpu):
            try:
                part.release()
            except Exception:
                pass


def _card_hef_on_chip():
    """12-03: with the v2 card detector (the default since 12-05; ROBINSAVE_CARD_MODEL=v1 turns it off) and its HEF in
    place, the chip child also loads it next to the person detector (the parent reads cards through
    chip_process.ChipCardDetector)."""
    from .room import card_model
    if card_model() != 'v2':
        return None
    try:
        from . import card_v2
    except Exception:
        return None
    if not card_v2.HEF.exists():
        print(f'card model v2: no HEF at {card_v2.HEF}, cards stay on the CPU', file=sys.stderr, flush=True)
        return None
    return str(card_v2.HEF)


def _dolphin_pack_on_chip():
    """12-04: the chip child also loads Dolphin-base (ROBINSAVE_DOLPHIN_PACK, default planb_hef/dolphin_base_q2) and the
    FallbackEar's Dolphin is heard there (cpu.ChipDolphinEar). On by default when the pack is there (12-04 burn-in, 3 h on
    the UX310UQ: paced p95 2.50 -> 2.16 s, 981/981 on the chip, 0 restarts; cards over 1.5 s 21% -> 27%);
    ROBINSAVE_DOLPHIN_ON_CHIP=0 keeps Dolphin on the CPU, =1 asks for it even without a local pack. A HEF the device cannot
    hold is reported in /api/health and the CPU Dolphin keeps hearing."""
    switch = os.environ.get('ROBINSAVE_DOLPHIN_ON_CHIP', '').strip()
    if switch == '0':
        return None
    from pathlib import Path
    pack = os.environ.get('ROBINSAVE_DOLPHIN_PACK') or str(Path(__file__).resolve().parents[1] / 'planb_hef' / 'dolphin_base_q2')
    if switch != '1' and not (Path(pack) / 'pack.json').exists():
        return None
    return pack


def _chip_in_child(name, hailo_kwargs, camera, cpu_kwargs):
    """UGen300 in a child process (backends/chip_process.py): a hung or pulled chip is killed and replaced while the
    CPU answers, then the station switches back; a slow chip turn is answered by the warm CPU spare (hedge)."""
    from pathlib import Path
    from .chip_process import ChipProcess
    role = os.environ.get('ROBINSAVE_CHIP_ROLE', 'second-ear')  # 'ear' = the chip hears for the turn (11-29 build, split S)
    if role == 'second-ear':
        hailo_kwargs = {**hailo_kwargs, 'classifier': False,
                        'stt_hef': str(Path(__file__).resolve().parents[1] / 'models' / 'hailo' / 'Whisper-Base.hef')}
        # 12-02: our Taiwanese Whisper-Base as the second ear (encoder on the chip, decoder on the host) when its pack is
        # there; ROBINSAVE_TW_PACK='' keeps Hailo's genai Whisper-Base
        tw = os.environ.get('ROBINSAVE_TW_PACK', str(Path(__file__).resolve().parents[1] / 'planb_hef' / 'tw_v5_hybrid'))
        if tw and (Path(tw) / 'pack.json').exists() and (Path(tw) / 'encoder.hef').exists():
            hailo_kwargs['tw_pack'] = tw
    card_hef = _card_hef_on_chip() if camera else None
    dolphin_pack = _dolphin_pack_on_chip()
    chip_dolphin = None
    if dolphin_pack:
        from .cpu import ChipDolphinEar
        chip_dolphin = ChipDolphinEar()  # bound to the chip below; until then (and on the CPU-only kit) the CPU Dolphin hears
    from .chip_process import START_BUDGET_S
    # the classifier on the chip (role 'ear') loads its HEF and runs its self-test before 'ready': ~58 s on the notebook
    start_s = START_BUDGET_S if role == 'second-ear' else max(START_BUDGET_S, 240.0)
    # 12-06b: a child that is starting is killed when the stick leaves USB (ChipProcess.__init__). The scan is the
    # backend's own (set below, and what the tests replace); before there is a backend nobody is asked.
    owner = {}

    def scan():
        fb = owner.get('fb')
        present = getattr(fb, 'stick_present', None)
        return present() if callable(present) else None
    make = lambda: ChipProcess(hailo_kwargs, camera=camera, card_hef=card_hef, dolphin_pack=dolphin_pack, stick_present=scan,  # noqa: E731
                               start_budget_s=start_s)
    spare_box = {}

    def warm():
        try:
            spare_box['spare'] = cpu_kit(chip_dolphin=chip_dolphin, **cpu_kwargs)
        except Exception as exc:
            spare_box['error'] = exc
    warmer = threading.Thread(target=warm, name='cpu-spare-early', daemon=True)
    warmer.start()  # the CPU spare loads while the chip starts (~60 s), not after it

    def make_spare():
        warmer.join()
        if 'error' in spare_box:
            raise spare_box['error']
        return spare_box['spare']
    deadline = time.time() + float(os.environ.get('ROBINSAVE_HAILO_WAIT_S', '30'))
    absent = None
    # 12-06c: --backend auto on a machine with no HailoRT waited the whole 30 s, starting a chip child every 3 s that
    # could only fail. No HailoRT: no stick can ever come up, so the CPU kit at once.
    if name != 'hailo' and not _hailo_runtime_here():
        print('Running on the CPU backend (no HailoRT installed).', file=sys.stderr, flush=True)
        return make_spare()
    while True:
        try:
            primary = make()
            break
        except Exception as exc:
            print(f'UGen300 not ready: {exc!r}', file=sys.stderr, flush=True)
            if name == 'hailo' and time.time() >= deadline:
                raise
            if time.time() >= deadline:
                if not _hailo_runtime_here():  # no HailoRT on this machine: nothing to wait for
                    print('Running on the CPU backend (no HailoRT installed).', file=sys.stderr, flush=True)
                    return make_spare()
                # 12-05: --backend auto used to return the plain CPU kit here, and a stick plugged in later was never
                # picked up. Now the station starts as split C with the chip marked as gone: the CPU answers, and the
                # restart loop keeps looking for the stick (a USB scan a second while it is missing).
                print('Running on the CPU for now; the UGen300 is used as soon as it is there.', file=sys.stderr, flush=True)
                from .chip_process import NoChipYet
                primary, absent = NoChipYet(repr(exc)[:200]), exc
                break
            time.sleep(3)
    # hedge: a little above the notebook's p95 on the chip (speech 2.2 s, classifier 3.1 s)
    hedge = {'transcribe_samples': float(os.environ.get('ROBINSAVE_HEDGE_SPEECH_S', '3.0')),
             'intent': float(os.environ.get('ROBINSAVE_HEDGE_INTENT_S', '3.5'))}
    from .chip_process import stick_present
    models = {'camera': bool(camera), 'cards': bool(card_hef), 'dolphin': bool(dolphin_pack)}
    if role == 'second-ear':
        chip = FallbackBackend(primary, _NoSecondEar, prewarm=True, remake_primary=make)
        chip.stick_present, chip.chip_models = stick_present, models
        owner['fb'] = chip
        if chip_dolphin is not None:
            chip_dolphin.bind(chip)
        if absent is not None:
            chip.primary_down(absent, primary)
        try:
            cpu = make_spare()
        except Exception:
            # 12-06: the CPU kit did not load and the station will not start, but the chip child is already up and
            # holds the stick. Let it go (and stop the restart loop) before the error goes on; it was left orphaned.
            _quiet(chip.release)
            raise
        return SplitBackend(cpu, chip, ask_again=os.environ.get('ROBINSAVE_ASK_AGAIN') == '1')
    fb = FallbackBackend(primary, make_spare, prewarm=True, remake_primary=make, hedge_s=hedge)
    fb.stick_present, fb.chip_models = stick_present, models
    owner['fb'] = fb
    if chip_dolphin is not None:
        chip_dolphin.bind(fb)
    if absent is not None:
        fb.primary_down(absent, primary)
    return fb


def _hailo_runtime_here():
    """Is HailoRT's Python package installed (or the tests' stand-in chip set)? Without it no stick can ever come up."""
    if os.environ.get('ROBINSAVE_CHIP_FAKE'):
        return True
    import importlib.util
    try:
        return importlib.util.find_spec('hailo_platform') is not None
    except Exception:
        return False


def load_backend(name, **kwargs):
    hailo_kwargs = {k: kwargs.pop(k) for k in ('mandarin_check',) if k in kwargs}  # HailoBackend only; the CPU spare takes the rest
    chip_camera = kwargs.pop('chip_camera', False)
    # The product (split C) keeps the UGen300 in a child process, and that is what every station run was measured
    # with, so it is the default (12-05; before, it needed ROBINSAVE_CHIP_PROCESS=1). =0 gives the older
    # single-process backend below (11-29: speech and classifier HEFs in this process).
    if name in ('hailo', 'auto') and os.environ.get('ROBINSAVE_CHIP_PROCESS', '1') != '0':
        return _chip_in_child(name, hailo_kwargs, chip_camera, kwargs)
    if name == 'cpu-kit':
        # The product with no UGen300, and nothing that looks for one: the CPU side of split C alone (Paraformer, then
        # Dolphin-small; Qwen). It is what --backend auto runs on a machine without HailoRT, without auto's wait for a stick.
        return cpu_kit(**kwargs)
    if name == 'cpu':
        from .cpu import CpuBackend
        return CpuBackend(**kwargs)
    if name == 'hailo':
        from .hailo import HailoBackend
        return HailoBackend(**hailo_kwargs)
    if name == 'auto':
        # The USB accelerator may enumerate after the service starts: retry for a while, and say why.
        deadline = time.time() + float(os.environ.get('ROBINSAVE_HAILO_WAIT_S', '30'))
        while True:
            try:
                from .hailo import HailoBackend
                primary = HailoBackend(**hailo_kwargs)
                break
            except Exception as exc:
                print(f'UGen300 not ready: {exc!r}', file=sys.stderr, flush=True)
                if time.time() >= deadline:  # a failed self-test no longer gets here (only the classifier moves); a missing device is retried
                    print('Running on the CPU backend (fallback).', file=sys.stderr, flush=True)
                    return cpu_kit(**kwargs)
                time.sleep(3)
        return FallbackBackend(primary, lambda: cpu_kit(**kwargs))
    raise ValueError('Unknown backend: ' + name)
