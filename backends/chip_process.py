"""The UGen300 in a child process that can be thrown away (the default; ROBINSAVE_CHIP_PROCESS=0 turns it off).

Why (2026-11-29):
* Re-opening the stick inside the same process after a stuck call is the risky path; with the chip in a child
  that the main process kills after a few seconds of silence, recovery is a fresh open in a new process.
* On HailoRT 5.3.2 / Windows a pyHailoRT generation holds the GIL, so a stuck chip call also freezes the
  station's other threads. In a child, only the child freezes.
* Our own notebook test (evaluation/results/hailo_exit_modes.json): killing a child in the middle of a
  generation left the stick usable 10 times out of 10, no re-plug; the next open costs ~2.5 s more.

Main side: ChipProcess speaks for HailoBackend (intent, transcribe_samples, raw_intent, detect, health, release),
one call at a time (one request on the pipe and the device at once: no interleaving to reason about).
A call with no answer inside its budget kills the child and raises ChipHung (an error, not a timeout), so
FallbackBackend answers with the CPU and, given remake_primary, starts a new child in the background and
switches back to the chip when it is up. ChipDetector puts the room camera on the same child, and (12-03; with the v2
card model, the default, and planb_hef/card_v2/card_yolox_tiny_640.hef) ChipCardDetector the v2 card detector too.
Camera calls (people, card tiles) rank below speech: while a speech or classifier call waits for the one call slot, a
camera call does not take it (it goes to the CPU for that frame), and the card frame is sent one chunk of 640 tiles
per call (12-04: ROBINSAVE_CARD_CHUNK, default 1 tile, more run as one batched run() in the child; 12-03 it was one tile, ~17 ms),
so a speech turn never waits behind a whole card frame (~150 ms in 12-03), only behind one chunk.
12-04, on by default when the Dolphin pack is there (ROBINSAVE_DOLPHIN_ON_CHIP=0 turns it off): the child also loads Dolphin-base (backends/dolphin_hef.py) on the same
VDevice; the parent's FallbackEar hears its Taiwanese ear through cpu.ChipDolphinEar (a speech call: the camera yields
to it), with the CPU Dolphin as the spare when the chip is busy past a short wait, failed or did not load it.
"""
import importlib
import itertools
import multiprocessing as mp
import os
import sys
import threading
import time

from . import is_timeout

# How long a new child may take to say 'ready' before it is killed and tried again. Measured on the notebook, from the
# spawn to 'ready' (`start_s`): 4.5-7.5 s with today's staged start (rehearsal_load_ux310uq_v5 / v6 and
# rehearsal_load_judge_d*); 10.7-14.9 s when Hailo's Whisper HEF still loaded before 'ready' (v3, v4);
# 13.0 and 15.8 s with every model before 'ready' (burnin_1203.json, burnin_1204_dolphin_chip.json: start/child_start_s).
# 45 s is about three times the slowest of these. It was 240 s when the child also loaded the classifier HEF and ran
# its self-test first (~58 s); a start that hung then held the restart loop for four minutes.
# ROBINSAVE_CHIP_ROLE=ear with the classifier on the chip needs ROBINSAVE_CHIP_START_S=240 again.
START_BUDGET_S = float(os.environ.get('ROBINSAVE_CHIP_START_S', '45'))
CALL_BUDGET_S = {  # no answer inside this = hung; the notebook's p95 is 2.2 s (speech) and 3.1 s (classifier)
    'transcribe_samples': float(os.environ.get('ROBINSAVE_CHIP_SPEECH_S', '8')),
    'intent': float(os.environ.get('ROBINSAVE_CHIP_INTENT_S', '10')),  # intent may add the YES/NO check
    'raw_intent': 8.0, 'confirm_comply': 8.0,
    'detect': float(os.environ.get('ROBINSAVE_CHIP_CAMERA_S', '3')),
    'card_tiles': float(os.environ.get('ROBINSAVE_CHIP_CAMERA_S', '3')),
    'dolphin': float(os.environ.get('ROBINSAVE_CHIP_DOLPHIN_S', '5')),  # 0.38 s on the notebook (one 10 s window, fixed)
    'health': 3.0, 'thermal': 5.0,  # a healthy chip answers a control call in milliseconds
    # staged start: a model being configured can hold the child (native code) for a few seconds; this only reads flags
    'loaded': 15.0,
}
# 12-05c: that 'loaded' ask runs on its own thread; whoever wanted the flags (a health poll, a camera frame, a Dolphin
# turn) waits this long for it and then goes on with the flags it has
LOADED_WAIT_S = 0.3
WAIT_S = {'detect': 0.2, 'card_tiles': 0.2, 'health': 0.0, 'loaded': 0.0, 'thermal': 1.0,
          # Dolphin is the FallbackEar's Taiwanese ear: past this wait for the slot the CPU Dolphin hears that turn instead.
          # The Taiwanese second ear starts first each turn and holds the slot ~0.95 s on the notebook (its start-up
          # check, 12-03), so 1.5 s lets Dolphin follow it; the CPU fallback then answers by ~2.5 s at worst
          'dolphin': float(os.environ.get('ROBINSAVE_DOLPHIN_CHIP_WAIT_S', '1.5'))}  # waiting for the one call slot; speech and the classifier wait up to 15 s
RELEASE_S = 15.0
CAMERA_CALLS = ('detect', 'card_tiles')  # below speech: they never take the slot while a speech / classifier call waits


def _scan():
    return bool(importlib.import_module('hailo_platform').Device.scan())


class UsbScan:
    """Is a Hailo device on USB? Device.scan() lists devices without opening one, so it does not fight the chip child.
    The scan runs in the main process, which is the one process that must never hang, so it runs in a worker thread and
    the caller waits at most timeout_s for it (no scan has been seen to hang; this is the guard for one). While a scan
    is still running, or after one that failed, the answer is None ("cannot tell"; 12-06c: it was True, so a machine
    whose scan always fails counted every failed restart as "the stick is on USB"): the callers then keep their
    ordinary back-off, count nothing, and leave a pull to the heartbeat."""

    def __init__(self, scan=_scan, timeout_s=None):
        self.scan = scan
        self.timeout_s = float(os.environ.get('ROBINSAVE_USB_SCAN_TIMEOUT_S', '1.0')) if timeout_s is None else timeout_s
        self._lock, self._running = threading.Lock(), None  # (thread, box) of the scan in flight
        self.slow = 0  # scans that did not answer in time

    def __call__(self):
        with self._lock:
            running = self._running
            if running is None or not running[0].is_alive():
                box = {}

                def run():
                    try:
                        box['present'] = self.scan()
                    except Exception:
                        box['present'] = None  # cannot tell
                running = self._running = (threading.Thread(target=run, name='usb-scan', daemon=True), box)
                running[0].start()
            # else: an earlier scan has not come back yet; wait for that one, never stack a second scan on a stuck one
        running[0].join(self.timeout_s)
        if running[0].is_alive():
            self.slow += 1
            return None
        return running[1].get('present')


stick_present = UsbScan()


class ChipHung(RuntimeError):
    """The child gave no answer in time and was killed. Deliberately not a timeout: the fallback counts it."""


class ChipGone(RuntimeError):
    """The child is not there (killed, crashed, or released)."""


class ChipCallError(RuntimeError):
    """An exception inside the child, carried over by name and message."""


class ChipBusy(TimeoutError):
    """Another chip call holds the slot (a normal, short wait)."""


class NoChipYet:
    """Stands where the chip child would be when the station started without the stick (--backend auto): gone from
    the start, so FallbackBackend's restart loop looks for the stick and the first child that starts takes this place."""
    dead, camera, cards_on_chip, dolphin_on_chip, last_call, calls, kills = True, False, False, False, 0.0, 0, 0

    def __init__(self, why):
        self.why_dead = 'not started: ' + str(why)
        self.info = {'camera_error': 'no chip yet', 'cards_error': 'no chip yet', 'dolphin_error': 'no chip yet'}

    def loading_now(self):
        return False

    def _gone(self, *a, **kw):
        raise ChipGone(f'UGen300 process gone ({self.why_dead}); released')

    intent = transcribe_samples = raw_intent = detect = card_tiles = dolphin = thermal = _gone

    def health(self):
        return {'process': {'pid': None, 'alive': False, 'why_dead': self.why_dead, 'calls': 0, 'start_s': None}}

    def release(self):
        pass


def _make_backend(kwargs):
    fake = os.environ.get('ROBINSAVE_CHIP_FAKE')  # tests: 'module:function' builds a stand-in backend
    if fake:
        mod, fn = fake.split(':')
        return getattr(importlib.import_module(mod), fn)(**kwargs)
    from .hailo import HailoBackend
    if os.environ.get('ROBINSAVE_CHIP_STAGED', '1') != '0':
        kwargs.setdefault('defer_backup', True)  # Hailo's Whisper HEF loads after 'ready' (load_backup_ear)
    kwargs.setdefault('host_spares', False)  # CPU models live in the main process only (no second copy, no hidden fallback)
    return HailoBackend(**kwargs)


def _info(be, camera_error, cards_error='off', dolphin_error='off', dolphin_check=None, cards=None):
    keep = {}
    for k in ('stt_model', 'llm_model', 'device', 'startup', 'self_test', 'mandarin'):
        v = getattr(be, k, None)
        if isinstance(v, (str, int, float, bool, dict, list, tuple)) or v is None:
            keep[k] = v
    keep['camera'] = camera_error is None  # the person detector is on the chip ('off', 'loading' or an error: it is not)
    keep['camera_error'] = camera_error
    keep['cards'] = cards_error is None  # v2 card detector on the chip next to the person detector
    keep['cards_error'] = cards_error
    keep['cards_chunk'] = {k: getattr(cards, k, None) for k in ('chunk', 'queue_size', 'batch_size')} if cards is not None else None
    keep['dolphin'] = dolphin_error is None  # Dolphin-base on the chip for the FallbackEar (12-04)
    keep['dolphin_error'] = dolphin_error
    keep['dolphin_check'] = dolphin_check
    keep['pid'] = os.getpid()
    return keep


_THROTTLING_UNSUPPORTED = None  # set to the error once the firmware refuses the throttling query


def thermal(be):
    """Chip temperature (two on-die sensors, °C) and whether temperature/over-current throttling is on.
    pyHailoRT 5.3: VDevice.get_physical_devices()[i].control.get_chip_temperature() / get_throttling_state().
    UGen300 notebook test (11/29, firmware 5.3.2 over USB): the temperature reads in ~1 ms; the throttling query is
    refused (HAILO_UNSUPPORTED_FW_VERSION, and HailoRT logs two error lines each time), so after the first refusal it
    is not asked again and every reading says so. Every field that fails says why instead."""
    global _THROTTLING_UNSUPPORTED
    if hasattr(be, 'thermal'):  # test stand-in
        return be.thermal()
    if getattr(be, 'dead', False) or getattr(be, 'vdevice', None) is None:
        raise ChipGone('UGen300 released')
    out = {'at': time.strftime('%Y-%m-%d %H:%M:%S')}
    # raises if the stick is gone: the watch counts it. Keep `dev`: in a one-liner (...[0].control) the Device object
    # is freed at once and every control call fails with "The device in use has been released" (notebook, 11/29).
    dev = be.vdevice.get_physical_devices()[0]
    ctl = dev.control
    try:
        t = ctl.get_chip_temperature()
        out['ts0_c'], out['ts1_c'] = round(float(t.ts0_temperature), 1), round(float(t.ts1_temperature), 1)
        out['max_c'] = max(out['ts0_c'], out['ts1_c'])
    except Exception as exc:
        out['temperature_error'] = repr(exc)[:200]
    if _THROTTLING_UNSUPPORTED is not None:
        out['throttling_error'] = 'not supported by this firmware: ' + _THROTTLING_UNSUPPORTED
        return out
    try:
        out['throttling_on'] = bool(ctl.get_throttling_state())
    except Exception as exc:
        out['throttling_error'] = repr(exc)[:200]
        if 'UNSUPPORTED' in str(exc).upper():
            _THROTTLING_UNSUPPORTED = repr(exc)[:160]
    return out


def _load_dolphin(be, pack):
    """Dolphin-base on the child's VDevice (12-04). Returns (model, None, check) or (None, why, None): a pack that
    is missing or a HEF the device cannot hold (memory, contexts) leaves the parent on the CPU Dolphin."""
    if hasattr(be, 'make_dolphin'):  # test stand-in
        try:
            return be.make_dolphin(pack), None, {'stand_in': True}
        except Exception as exc:
            return None, repr(exc)[:300], None
    from . import dolphin_hef
    why = dolphin_hef.pack_ready(pack)
    if why:
        return None, why, None
    d = None
    try:
        with be.device_call(10.0):  # configure the HEF while nothing else runs
            d = dolphin_hef.HefDolphin(pack, vdevice=be.vdevice, device_lock=lambda: be.device_call(3.0))
        from .common import decode_audio
        clip = dolphin_hef.ROOT / 'prototype' / 'assets' / 'audio' / 'zh_clinic_opening.mp3'
        audio = decode_audio(clip.read_bytes()) if clip.exists() else [0.0] * 16000
        t = d.transcribe(audio)  # one real pass (also the warm-up): a bad pack fails here, not on an elder
        return d, None, {'secs': t['secs'], 'chip_s': t['chip_s'], 'chars': len(t['text'])}
    except Exception as exc:
        if d is not None:
            try:
                d.release()
            except Exception:
                pass
        return None, repr(exc)[:300], None


def _serve(conn, kwargs, camera, card_hef=None, dolphin_pack=None):
    """Child process: own the VDevice and every model on it; answer one request at a time.
    12-04 staged start (ROBINSAVE_CHIP_STAGED, default on; =0 loads everything before 'ready' as before): the base backend
    (the Taiwanese ear's encoder) is loaded, 'ready' is sent, and Dolphin-base, the person detector and the card detector
    load in a background thread after it, each under the device lock. Until a model is in, its calls go to the CPU (the
    parent sees 'loading' in /api/health and its proxies route around it). Rehearsal 12-04: a re-plug took 17-22 s, 15-17 s
    of it loading all four models before the chip said it was back."""
    t0 = time.monotonic()
    try:
        be = _make_backend(kwargs)
    except BaseException as exc:
        conn.send(('failed', f'{type(exc).__name__}: {exc}'[:400]))
        return
    m = {'det': None, 'camera_error': 'off', 'cards': None, 'cards_error': 'off', 'dol': None, 'dolphin_error': 'off',
         'dolphin_check': None, 'load_s': {'base': round(time.monotonic() - t0, 2)}, 'loading': False, 'stop': False}

    def load_dolphin():
        t = time.monotonic()
        dol, err, check = _load_dolphin(be, dolphin_pack)
        m.update(dol=dol, dolphin_error=err, dolphin_check=check)
        m['load_s']['dolphin'] = round(time.monotonic() - t, 2)
        if err:
            print(f'Dolphin not loaded on the chip, the CPU Dolphin stays: {err}', file=sys.stderr, flush=True)

    def load_camera():
        t = time.monotonic()
        try:
            if hasattr(be, 'make_detector'):  # test stand-in
                m['det'] = be.make_detector()
            else:
                from . import room
                with be.device_call(10.0):  # configure YOLOX while nothing else runs
                    m['det'] = room.HailoPersonDetector(backend=be)
            m['camera_error'] = None
        except Exception as exc:
            m['camera_error'] = repr(exc)[:300]
        m['load_s']['people'] = round(time.monotonic() - t, 2)

    def load_cards():  # v2 cards: their HEF on the same VDevice, the person detector's lock and priority
        t = time.monotonic()
        if m['det'] is None:
            m['cards_error'] = 'no person detector'
            return
        try:
            if hasattr(be, 'make_card_detector'):  # test stand-in
                m['cards'] = be.make_card_detector(card_hef)
            else:
                from . import card_v2
                with be.device_call(10.0):
                    m['cards'] = card_v2.HailoCardDetector(backend=be, hef=card_hef)
            m['cards_error'] = None
        except Exception as exc:
            m['cards_error'] = repr(exc)[:300]
        m['load_s']['cards'] = round(time.monotonic() - t, 2)

    # Order: Dolphin first (it can change what the station hears from a Taiwanese reply), then the camera. Mandarin
    # replies never wait for the chip: the main ear and the classifier are on the host CPU.
    steps = []
    if dolphin_pack:
        m['dolphin_error'] = 'loading'
        steps.append(load_dolphin)
    if camera:
        m['camera_error'] = 'loading'
        steps.append(load_camera)
        if card_hef:
            m['cards_error'] = 'loading'
            steps.append(load_cards)

    # Hailo's Whisper HEF (the Taiwanese ear's backup) took 5-8 s to configure after a re-plug and stalled the child, so
    # the heartbeat killed it (12-04 re-plug rehearsal, rehearsal_load_ux310uq_v5.json: 4 of 5 re-plugs). It is only needed if our Taiwanese ear fails, and
    # then that turn goes to the host CPU anyway: it loads only with ROBINSAVE_CHIP_LOAD_BACKUP=1.
    if (getattr(be, 'backup_deferred', False) and hasattr(be, 'load_backup_ear')
            and os.environ.get('ROBINSAVE_CHIP_LOAD_BACKUP') == '1'):
        def load_backup():  # last: it only matters if our Taiwanese ear fails
            t = time.monotonic()
            try:
                be.load_backup_ear()
            except Exception as exc:
                print(f'backup Whisper HEF did not load after ready: {exc!r}', file=sys.stderr, flush=True)
            m['load_s']['backup_whisper'] = round(time.monotonic() - t, 2)
        steps.append(load_backup)

    def load_all():
        m['loading'] = True
        try:
            for step in steps:
                if m['stop']:
                    break
                step()
        finally:
            m['loading'] = False
            m['load_s']['total'] = round(time.monotonic() - t0, 2)

    def loaded():
        return {'camera': m['camera_error'] is None, 'camera_error': m['camera_error'], 'cards': m['cards_error'] is None,
                'cards_error': m['cards_error'], 'dolphin': m['dolphin_error'] is None, 'dolphin_error': m['dolphin_error'],
                'dolphin_check': m['dolphin_check'], 'loading': m['loading'], 'load_s': dict(m['load_s']),
                'cards_chunk': ({k: getattr(m['cards'], k, None) for k in ('chunk', 'queue_size', 'batch_size')}
                                if m['cards'] is not None else None)}

    m['load_s'].update({'base_' + k: v for k, v in (getattr(be, 'load_s', None) or {}).items()})
    staged = os.environ.get('ROBINSAVE_CHIP_STAGED', '1') != '0' and bool(steps)
    loader = None
    if staged:
        m['loading'] = True
        conn.send(('ready', {**_info(be, m['camera_error'], m['cards_error'], m['dolphin_error'], None, None), **loaded(),
                             'staged': True}))
        loader = threading.Thread(target=load_all, name='chip-load', daemon=True)
        loader.start()
    else:
        load_all()
        conn.send(('ready', {**_info(be, m['camera_error'], m['cards_error'], m['dolphin_error'], m['dolphin_check'], m['cards']),
                             **loaded(), 'staged': False}))
    while True:
        try:
            cid, method, args, kw = conn.recv()
        except (EOFError, OSError):
            break  # the main process went away: release below
        if method == 'release':
            break
        try:
            det, cards, dol = m['det'], m['cards'], m['dol']
            if method == 'detect':
                if det is None:
                    if m['camera_error'] == 'loading':
                        raise TimeoutError('person detector still loading on the chip')
                    raise ChipGone('no camera model on the chip')
                out = det(*args)
            elif method == 'card_tiles':
                if cards is None or not getattr(cards, 'live', True):
                    if m['cards_error'] == 'loading':
                        raise TimeoutError('card detector still loading on the chip')
                    raise ChipGone('no card model on the chip')
                out = cards.tiles(*args)
            elif method == 'dolphin':
                if dol is None:
                    if m['dolphin_error'] == 'loading':
                        raise TimeoutError('Dolphin still loading on the chip')
                    raise ChipGone('no Dolphin on the chip')
                out = dol.transcribe(*args)
            elif method == 'thermal':
                out = thermal(be)
            elif method == 'loaded':
                out = loaded()
            elif method == 'health':
                h = be.health()
                out = dict(h if isinstance(h, dict) else {}, chip_loaded=loaded())
            else:
                out = getattr(be, method)(*args, **kw)
            conn.send((cid, True, out))
        except Exception as exc:
            conn.send((cid, False, (type(exc).__name__, str(exc)[:400], is_timeout(exc))))
    m['stop'] = True
    if loader is not None:
        loader.join(20)  # a model being configured finishes first; the device is released after it
    dol = m['dol']
    if dol is not None:  # its configured model before the device
        try:
            dol.release()
        except Exception:
            pass
    try:
        be.release()  # normal release: ~3 s, the next open is fastest (hailo_exit_modes.json, way 1)
    finally:
        try:
            conn.send(('released', None))
        except Exception:
            pass


class ChipProcess:
    """Main-process stand-in for HailoBackend. Raises ChipHung / ChipGone when the child must be replaced."""

    def __init__(self, hailo_kwargs=None, camera=False, start_budget_s=START_BUDGET_S, budgets=None, card_hef=None, dolphin_pack=None,
                 stick_present=None):
        ctx = mp.get_context('spawn')
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=_serve, args=(child, dict(hailo_kwargs or {}), camera, card_hef and str(card_hef),
                                                              dolphin_pack and str(dolphin_pack)),
                                name='ugen300', daemon=True)
        self.budgets = {**CALL_BUDGET_S, **(budgets or {})}
        self.slot = threading.Lock()
        self.speech_waiting, self._waiting_lock = 0, threading.Lock()  # speech / classifier calls waiting for the slot
        self.camera_yielded = 0  # camera calls that went to the CPU because a speech call was waiting
        self.ids = itertools.count(1)
        self.dead, self.why_dead = False, None
        self.calls = self.kills = 0
        self.last_call = 0.0  # monotonic time of the last participant call (speech, classifier, camera)
        self.last_health = {}
        self._loaded_lock, self._loaded_ask, self._loaded_at = threading.Lock(), None, 0.0  # staged start: _refresh_loaded
        t0 = time.monotonic()
        self.proc.start()
        child.close()
        # 12-06b: the wait for 'ready' is taken a second at a time. A child that hangs opening a stick that is then
        # pulled used to be waited for to the end of the budget (45 s; 240 s with the classifier on the chip) before
        # the restart loop could look at USB again. stick_present (a scan that opens nothing; None: nobody asks): two
        # scans in a row that find no stick, and the starting child is killed now.
        end, missing = t0 + start_budget_s, 0
        while not self.conn.poll(max(0.0, min(1.0, end - time.monotonic()))):
            if time.monotonic() >= end:
                self._kill(f'start-up gave no answer in {start_budget_s:.0f} s')
                raise ChipHung(self.why_dead)
            if stick_present is not None:
                try:
                    here = stick_present()
                except Exception:
                    here = None  # cannot tell
                missing = missing + 1 if here is False else 0
                if missing >= 2:
                    self._kill('the stick left USB during start-up')
                    raise ChipGone('UGen300 not on USB (scan) while its process was starting')
        try:
            kind, info = self.conn.recv()
        except (EOFError, OSError) as exc:
            self._kill('child ended during start-up')
            raise ChipGone(f'UGen300 process ended during start-up: {exc!r}') from None
        if kind != 'ready':
            self._kill(f'start-up failed: {info}')
            raise RuntimeError(f'UGen300 start-up failed: {info}')
        self.info = info
        self.info['start_s'] = round(time.monotonic() - t0, 1)

    def __getattr__(self, name):  # stt_model, llm_model, startup, ... as the child reported them
        if name in ('info',):
            raise AttributeError(name)
        info = self.__dict__.get('info', {})
        if name in info:
            return info[name]
        raise AttributeError(name)

    @property
    def camera(self):
        self._refresh_loaded()
        return bool(self.info.get('camera')) and not self.dead

    @property
    def cards_on_chip(self):
        self._refresh_loaded()
        return bool(self.info.get('cards')) and not self.dead

    @property
    def dolphin_on_chip(self):
        self._refresh_loaded()
        return bool(self.info.get('dolphin')) and not self.dead

    def loading_now(self):
        self._refresh_loaded()  # ask the child (at most once a second): without this a station nobody polls kept
        # "still loading" for good, and ChipWatch skipped its heartbeat and temperature readings
        if self.__dict__.get('dead'):
            return False  # 12-05c: a dead child loads nothing (its last flags said 'loading', and the heartbeat skipped it for good)
        info = self.__dict__.get('info') or {}
        return bool(info.get('loading')) or 'loading' in (info.get('camera_error'), info.get('cards_error'), info.get('dolphin_error'))

    def _refresh_loaded(self):
        """Staged start: while a model is still loading in the child, ask it (at most once a second, never waiting for the
        slot) which ones are in, so the camera, the cards and Dolphin move to the chip as soon as their model is there.
        12-05c: the ask runs on its own thread, one at a time, and the caller waits LOADED_WAIT_S for it at most. It ran
        in the caller's thread: a child that had stopped answering held a health poll (or a camera frame, or a turn's
        Dolphin) for the ask's whole budget, 15 s. A child that runs out of that budget is killed as before (_ask); the
        heartbeat, the USB tick and the next health poll then find it dead and report it (FallbackBackend.primary_dead)."""
        info = self.__dict__.get('info') or {}
        if self.__dict__.get('dead') or not (info.get('loading') or 'loading' in (info.get('camera_error'), info.get('cards_error'),
                                                                                   info.get('dolphin_error'))):
            return
        with self._loaded_lock:
            ask, now = self._loaded_ask, time.monotonic()
            if (ask is not None and ask.is_alive()) or now - self._loaded_at < 1.0:
                return  # an ask is on its way, or the last one was under a second ago: the flags we have
            self._loaded_at = now
            ask = self._loaded_ask = threading.Thread(target=self._ask_loaded, name='chip-loaded', daemon=True)
            ask.start()
        ask.join(LOADED_WAIT_S)

    def _ask_loaded(self):
        try:
            got = self._ask('loaded')
        except Exception:
            return  # busy: asked again in a second. Hung or gone: _ask has killed the child, self.dead says so
        if isinstance(got, dict):
            self.info.update(got)

    def kill(self, why):
        """Kill the child without asking it to release (FallbackBackend._let_go, 12-05c: the stick is off USB)."""
        self._kill(why)

    def _kill(self, why):
        if self.dead:
            return  # 12-05c: already killed (a call in flight sees its pipe close when another thread kills): the first reason stays
        self.dead, self.why_dead = True, why
        self.kills += 1
        print(f'UGen300 child killed: {why}', file=sys.stderr, flush=True)
        try:
            self.proc.kill()  # measured safe on HailoRT 5.3.2 / Windows: way 3 in hailo_exit_modes.json
            self.proc.join(5)
        except Exception:
            pass

    def _ask(self, method, *args, **kw):
        if self.dead:
            raise ChipGone(f'UGen300 process gone ({self.why_dead}); released')
        wait = WAIT_S.get(method, 15.0)
        if method in CAMERA_CALLS and self.speech_waiting:
            self.camera_yielded += 1
            raise ChipBusy('device busy: a speech call is waiting')
        first = method not in CAMERA_CALLS and method not in ('health', 'thermal', 'loaded')
        if first:
            with self._waiting_lock:
                self.speech_waiting += 1
        try:
            got = self.slot.acquire(timeout=wait) if wait > 0 else self.slot.acquire(blocking=False)
        finally:
            if first:
                with self._waiting_lock:
                    self.speech_waiting -= 1
        if not got:
            raise ChipBusy('device busy')
        try:
            if self.dead:
                raise ChipGone(f'UGen300 process gone ({self.why_dead}); released')
            cid = next(self.ids)
            budget = self.budgets.get(method, 8.0)
            if method in ('transcribe_samples', 'dolphin') and args and hasattr(args[0], '__len__') and not isinstance(args[0], str):
                budget += 0.5 * len(args[0]) / 16000  # long replies (20-30 s) get more time on the chip
            try:
                self.conn.send((cid, method, args, kw))
                if not self.conn.poll(budget):
                    self._kill(f'{method} gave no answer in {budget:.1f} s')
                    raise ChipHung(self.why_dead)
                rid, ok, out = self.conn.recv()
                if rid != cid:  # one call at a time, so this cannot happen; if it does the pipe is out of step for good
                    self._kill(f'{method} got the answer to call {rid!r}, not {cid}')
                    raise ChipGone(f'UGen300 process answered out of step ({self.why_dead}); released')
            except (EOFError, BrokenPipeError, ConnectionError, OSError) as exc:
                self._kill(f'child ended during {method}: {exc!r}')
                raise ChipGone(f'UGen300 process ended ({exc!r}); released') from None
            self.calls += 1
            if ok:
                if method not in ('thermal', 'health'):
                    self.last_call = time.monotonic()  # only a call the chip answered counts as a heartbeat
                return out
            name, msg, timed_out = out
            if timed_out:
                raise TimeoutError(f'{name}: {msg}')
            if name == 'NotOnChip':
                from .hailo import NotOnChip
                raise NotOnChip(msg)
            raise ChipCallError(f'{name}: {msg}')
        finally:
            self.slot.release()

    def intent(self, text, *args, **kw):
        return self._ask('intent', text, *args, **kw)

    def transcribe_samples(self, *args, **kw):
        return self._ask('transcribe_samples', *args, **kw)

    def raw_intent(self, *args, **kw):
        return self._ask('raw_intent', *args, **kw)

    def detect(self, bgr):
        return self._ask('detect', bgr)

    def card_tiles(self, tiles):
        """v2 card tiles (BGR uint8 640x640) -> boxes per tile, in tile pixels (card_v2.nms_boxes)."""
        return self._ask('card_tiles', tiles)

    def dolphin(self, samples):
        """Dolphin-base on the chip (12-04): {'text', 'masked', 'chip_s', 'secs', ...}; ChipBusy past WAIT_S['dolphin']."""
        return self._ask('dolphin', samples)

    def thermal(self):
        return self._ask('thermal')

    def health(self):
        """A health poll never waits for the chip: a busy slot returns the last answer, and while models load the
        poll is skipped and the flags are the last ones the child gave (_refresh_loaded waits LOADED_WAIT_S at most).
        A child that has the slot to itself and still gives no answer in 3 s is hung, and is killed like any other
        call that runs out of its budget (_ask); the answer then says alive: false (12-05c)."""
        state = {'process': {'pid': self.info.get('pid'), 'alive': not self.dead, 'why_dead': self.why_dead,
                             'calls': self.calls, 'start_s': self.info.get('start_s'), 'one_call_at_a_time': True,
                             'cards_on_chip': self.cards_on_chip, 'cards_error': self.info.get('cards_error'),
                             'cards_chunk': self.info.get('cards_chunk'),
                             'dolphin_on_chip': self.dolphin_on_chip, 'dolphin_error': self.info.get('dolphin_error'),
                             'camera_yielded_to_speech': self.camera_yielded,
                             'staged': self.info.get('staged'), 'loading': self.info.get('loading'), 'load_s': self.info.get('load_s')}}
        if not self.dead and self.loading_now():
            state['process']['health_skipped'] = 'models still loading'  # never kill a child for a slow answer while it loads
            self._refresh_loaded()
        elif not self.dead:
            try:
                self.last_health = self._ask('health')
                got = self.last_health.pop('chip_loaded', None) if isinstance(self.last_health, dict) else None
                if got:  # staged start: Dolphin / people / cards joined (or failed) after 'ready'
                    self.info.update(got)
                    state['process'].update(cards_on_chip=self.cards_on_chip, cards_error=self.info.get('cards_error'),
                                            cards_chunk=self.info.get('cards_chunk'), dolphin_on_chip=self.dolphin_on_chip,
                                            dolphin_error=self.info.get('dolphin_error'), loading=self.info.get('loading'),
                                            load_s=self.info.get('load_s'))
            except ChipBusy:
                pass
            except Exception as exc:
                state['process']['health_error'] = repr(exc)[:200]
        if self.dead:  # 12-05c: killed inside this poll, or by an ask on another thread since the first lines above
            state['process'].update(alive=False, why_dead=self.why_dead, cards_on_chip=False, dolphin_on_chip=False, loading=False)
        return {**self.last_health, **state}

    def release(self):
        if self.dead:
            return
        got = self.slot.acquire(timeout=RELEASE_S)  # let a call in flight finish first
        try:
            try:
                self.conn.send((0, 'release', (), {}))
                if self.conn.poll(RELEASE_S):
                    self.conn.recv()
                self.proc.join(5)
            except Exception:
                pass
            if self.proc.is_alive():
                self._kill('release gave no answer')
            self.dead, self.why_dead = True, self.why_dead or 'released'
        finally:
            if got:
                self.slot.release()


HOT_C = float(os.environ.get('ROBINSAVE_CHIP_HOT_C', '75'))  # under 85 °C, where a Hailo M.2 card in a closed case began to throttle
COOL_C = HOT_C - 5


class ChipWatch:
    """Between turns: every `every_s` ask the chip child its temperature. That is also the heartbeat:
    a chip that died while nobody spoke is replaced before the next participant talks.
    Hot (>= HOT_C, or HailoRT says throttling is on): the camera counts go to the CPU until it cools to COOL_C,
    so speech and the classifier keep the chip. Every reading is kept for the session log (last 2 hours)."""

    def __init__(self, backend, every_s=10.0, keep=720, idle_s=5.0):
        self.backend, self.every_s, self.keep, self.idle_s = backend, every_s, keep, idle_s
        self.log, self.hot, self.missed, self.errors_in_row = [], False, 0, 0
        # the known-answer check keeps its own count: a temperature reading between two probes must not clear it
        self.probe_errors, self.probe_ref, self.probe_clip, self.inference_ok, self.probes, self.probe_note = 0, None, None, None, 0, None
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name='chip-watch', daemon=True)
        self.thread.start()
        # 12-04 rehearsal: a pull was noticed at once while the camera counted (a call failed) but up to ~20 s later when
        # nobody spoke (two 10 s heartbeats). A USB scan every usb_s (it lists devices, it does not open the stick) finds
        # it within ~2 s: two scans in a row without the stick = pulled. ROBINSAVE_USB_WATCH_S=0 turns it off.
        self.usb_s = float(os.environ.get('ROBINSAVE_USB_WATCH_S', '1.0'))
        self.usb_missing, self.usb_pulls = 0, 0
        if self.usb_s > 0 and getattr(backend, 'stick_present', None) is not None:
            self.usb_thread = threading.Thread(target=self._run_usb, name='chip-usb-watch', daemon=True)
            self.usb_thread.start()

    def _run_usb(self):
        while not self._stop.wait(self.usb_s):
            self.usb_tick()

    def found_dead(self):
        """12-05c: the child is dead and nobody has said so (FallbackBackend.primary_dead): the restart starts now."""
        report = getattr(self.backend, 'primary_dead', None)
        return bool(callable(report) and report())

    def usb_tick(self):
        fb = self.backend
        scan = getattr(fb, 'stick_present', None)
        if self.found_dead() or fb.primary_failed or scan is None:  # a dead child with the stick on USB is not a pull
            self.usb_missing = 0
            return
        chip = fb.primary  # 12-06: the child this scan is about (primary_down ignores a report about an older one)
        try:
            present = scan()
        except Exception:
            present = None
        present = True if present is None else bool(present)  # cannot tell: leave it to the heartbeat
        self.usb_missing = 0 if present else self.usb_missing + 1
        if self.usb_missing >= 2:
            self.usb_missing = 0
            self.usb_pulls += 1
            fb.primary_down(ChipGone('UGen300 not on USB (scan)'), chip)

    def _run(self):
        while not self._stop.wait(self.every_s):
            self.tick()

    def tick(self):
        fb = self.backend
        if fb.primary_failed:
            return
        # 12-05c: first, a child that is already dead. One killed inside the staged start's 'loaded' ask kept saying
        # "loading", so the line below skipped it at every tick and the station stayed on a dead chip until someone spoke.
        if self.found_dead():
            self.missed += 1
            return
        # 12-06: one child for the whole tick. A failure seen on it is reported about it (primary_down(exc, chip)), so
        # an error of the old child that arrives after a restart cannot take the new one down.
        chip = fb.primary
        loading = getattr(chip, 'loading_now', None)
        if callable(loading) and loading():
            return  # staged start: a model is being configured; the USB scan still catches a pull
        self.ticks = getattr(self, 'ticks', 0) + 1
        # 12-01 notebook: the room camera counts every 1.5 s, so "wait until idle" meant no temperature reading and no
        # heartbeat during a whole call. Temperature is a ~1 ms control call: read it every tick (a busy slot skips it).
        # Only the known-answer inference below waits for an idle chip: it holds the one call slot for a reply's
        # length, so it runs when nobody has used the chip for 3 x idle_s (15 s), i.e. between calls, not inside one.
        idle = time.monotonic() - getattr(chip, 'last_call', 0.0) >= 3 * self.idle_s
        if idle and self.ticks % 6 == 0 and PROBE_ON and not self.probe(fb):
            return
        try:
            t = chip.thermal()
        except ChipBusy:
            return  # a participant's turn is on the chip: that is a heartbeat too
        except (ChipHung, ChipGone) as exc:
            self.missed += 1
            fb.primary_down(exc, chip)
            return
        except Exception as exc:  # the child answered but the device did not (e.g. a pulled stick): twice in a row = gone
            # 12-06b: twice in a row on ONE child. An error left over from the child before made the first error of a
            # new one its second.
            if getattr(self, '_errors_of', None) is not chip:
                self.errors_in_row, self._errors_of = 0, chip
            self.errors_in_row += 1
            self.log = (self.log + [{'error': repr(exc)[:200], 'at': time.strftime('%Y-%m-%d %H:%M:%S')}])[-self.keep:]
            if self.errors_in_row >= 2:
                self.missed += 1
                self.errors_in_row = 0
                fb.primary_down(exc, chip)
            return
        self.errors_in_row = 0
        self.log = (self.log + [t])[-self.keep:]
        top = t.get('max_c')
        if top is not None and top >= HOT_C or t.get('throttling_on'):
            self.hot = True
        elif top is not None and top <= COOL_C and not t.get('throttling_on'):
            self.hot = False

    def probe(self, fb):
        """Known-answer check, about once a minute on an idle chip: the chip's ear hears one bundled clip of our own
        (prototype/assets/audio/zh_clinic_opening.mp3, a synthetic caller line read from disk) and must write what this chip
        process wrote the first time. A real sentence, so the right answer is never empty: a device that returns wrong
        data without raising is caught, which the old probe (a noise frame through the person detector, [] == [])
        could not do. "The same" allows a fifth of the characters to differ (backends.text_gap). Two wrong or failed
        probes in a row replace the child; the count is the probe's own (a temperature reading does not reset it).
        Not an error: the slot is busy, the ear is not on the chip, or the chip heard nothing the first time (then
        there is no reference and known_answer_ok stays None, with the reason). Returns False when the child was replaced."""
        from . import text_gap
        chip = fb.primary
        try:
            if self.probe_clip is None:
                self.probe_clip = _probe_clip()
            if self.probe_clip is False:
                self.probe_note = 'no reference clip'
                return True
            heard = ((chip.transcribe_samples(self.probe_clip, 'zh') or {}).get('text') or '').strip()
            self.probes += 1
            if self.probe_ref is None or self.probe_ref[0] is not chip:
                if not heard:
                    self.inference_ok, self.probe_note = None, 'no reference: the chip heard nothing in the reference clip'
                    return True
                self.probe_ref = (chip, heard)  # first answer of this chip process is the reference
            elif text_gap(heard, self.probe_ref[1]) > 0.2:
                raise ChipCallError('known-answer check: the chip heard the reference clip differently')
            self.inference_ok, self.probe_errors, self.probe_note = True, 0, None
        except (ChipHung, ChipGone) as exc:
            self.missed += 1
            fb.primary_down(exc, chip)
            return False
        except Exception as exc:
            if type(exc).__name__ == 'NotOnChip':
                self.inference_ok, self.probe_note = None, 'the ear is not on the chip: ' + str(exc)[:120]
                return True
            if is_timeout(exc):
                return True  # busy (a participant's turn took the chip) or slow: ask again in a minute
            self.inference_ok = False
            # twice in a row on ONE child, as the temperature errors in tick() (12-06b): a failed check of the child before
            # must not make the first failed check of a new one its second
            if getattr(self, '_probe_errors_of', chip) is not chip:
                self.probe_errors = 0
            self.probe_errors, self._probe_errors_of = self.probe_errors + 1, chip
            self.log = (self.log + [{'error': 'probe: ' + repr(exc)[:190], 'at': time.strftime('%Y-%m-%d %H:%M:%S')}])[-self.keep:]
            if self.probe_errors >= 2:
                self.missed += 1
                self.probe_errors, self.probe_ref = 0, None
                fb.primary_down(exc, chip)
                return False
        return True

    def summary(self):
        temps = [t['max_c'] for t in self.log if t.get('max_c') is not None]
        return {'readings': len(self.log), 'now_c': temps[-1] if temps else None, 'max_c': max(temps) if temps else None,
                'hot_now': self.hot, 'hot_c': HOT_C, 'throttled_readings': sum(1 for t in self.log if t.get('throttling_on')),
                'heartbeat_found_dead': self.missed, 'usb_scan_found_pulled': getattr(self, 'usb_pulls', 0), 'known_answer_ok': self.inference_ok, 'known_answer_checks': self.probes, 'known_answer_note': self.probe_note, 'last_error': next((t['error'] for t in reversed(self.log) if 'error' in t), None)}

    def stop(self):
        self._stop.set()


PROBE_ON = os.environ.get('ROBINSAVE_CHIP_PROBE', '1') != '0'  # 0: no known-answer check (temperature and USB scan stay)


def _probe_clip():
    """The reference clip for ChipWatch.probe as 16 kHz float32 samples, or False when it cannot be read (no probe
    then: a missing file must not look like a failing chip)."""
    from pathlib import Path
    try:
        from .common import decode_audio
        clip = Path(__file__).resolve().parents[1] / 'prototype' / 'assets' / 'audio' / 'zh_clinic_opening.mp3'
        return decode_audio(clip.read_bytes())
    except Exception as exc:
        print(f'known-answer check off: the reference clip could not be read: {exc!r}', file=sys.stderr, flush=True)
        return False


def off_reason(fb, watch=None):
    """Why a camera call is not on the chip right now, in the count's own words (room.OFF_WORDS): 'unplugged' (no stick
    on USB), 'restarting' (the child is gone and a new one is on its way), 'hot', or None (the chip is up: busy).
    12-06: chip_state() also says 'gave_up'. The count keeps the word it had for it, 'restarting': room.OFF_WORDS and
    the page's jBy() know four words, and an unknown one would read as "the CPU for good" (room.cpu_this_once)."""
    state = fb.chip_state() if hasattr(fb, 'chip_state') else ('restarting' if fb.primary_failed else 'up')
    if state != 'up':
        return 'restarting' if state == 'gave_up' else state
    if not getattr(fb.primary, 'camera', False):
        return 'restarting'  # the child died a moment ago and is not marked failed yet
    if watch is not None and watch.hot:
        return 'hot'
    return None


class ChipDetector:
    """Room camera on the chip child. While the chip is down or restarting, every count goes to the CPU
    (a timeout to FallbackDetector, so the camera is never handed to the CPU for good); a hung count also
    tells the backend to replace the child.
    No `live` attribute, on purpose: room.RoomCounter.every_frame() is then False, so a count finds people once
    (on the chip) and reads the cards in every frame. Every split-C count time was measured that way; re-finding
    people in all five frames would hold the chip five times as long against the second ear and Dolphin."""
    lock_mode = 'one call at a time'

    def __init__(self, backend, watch=None):
        self.backend = backend  # FallbackBackend whose primary is a ChipProcess
        self.watch = watch      # ChipWatch: while the chip is hot, counts go to the CPU

    @property
    def name(self):
        return 'YOLOX-Tiny (UGen300, Hailo-10H, child process)'

    def off_reason(self):
        return off_reason(self.backend, self.watch)

    def generation(self):
        """Which chip child this is: FallbackDetector gives a failed camera back to a new one."""
        return self.backend.recoveries

    def __call__(self, bgr):
        from . import room
        fb = self.backend
        chip = fb.primary
        if fb.primary_failed or getattr(chip, 'dead', False):
            raise TimeoutError('UGen300 restarting')
        if not getattr(chip, 'camera', False):
            # 12-06b: asked again. A child killed between the check above and this one (the 'loaded' ask behind
            # chip.camera can be the call that kills it) has no camera either, and that was said as "not on this chip
            # process": the CPU for good, until the next child. It is a restart.
            if fb.primary_failed or getattr(chip, 'dead', False) or chip is not fb.primary:
                raise TimeoutError('UGen300 restarting')
            why = (getattr(chip, 'info', None) or {}).get('camera_error')
            if why == 'loading':  # staged start: this frame on the CPU, the chip is asked again at the next one
                raise TimeoutError('UGen300 restarting: person detector still loading')
            raise room.DeviceGone('person detector is not on this chip process: ' + str(why))
        if self.watch is not None and self.watch.hot:
            raise TimeoutError('UGen300 hot: camera on the CPU until it cools')
        try:
            out = chip.detect(bgr)
            self.errors = 0
            return out
        except (ChipHung, ChipGone) as exc:
            fb.primary_down(exc, chip)
            raise TimeoutError(f'UGen300 restarting: {exc}') from None
        except TimeoutError:
            raise  # busy: the CPU counts this one
        except Exception as exc:  # FallbackDetector would give the camera to the CPU for good; this restarts instead
            # 12-06c: the count is about ONE chip child (as ChipWatch's). It outlived a restart, so one error on child 1
            # and one on child 2 condemned child 2 after a single error.
            of = (chip, getattr(fb, 'recoveries', 0))
            if getattr(self, '_errors_of', None) != of:
                self.errors, self._errors_of = 0, of
            self.errors = getattr(self, 'errors', 0) + 1
            if self.errors >= 2 or fb.stick_missing():  # no stick on USB: not a model error, the child goes at once
                self.errors = 0
                fb.primary_down(exc, chip)
            raise TimeoutError(f'camera on the chip failed: {exc}') from None


class ChipCardDetector:
    """The v2 card detector on the chip child (split C), used by card_v2.CardFinder through room.FallbackDetector with
    the CPU ONNX as the spare. One frame = its 9 tiles (card_v2.cut), sent in chunks, one call each (ROBINSAVE_CARD_CHUNK
    tiles a call, default 1; the older ROBINSAVE_CHIP_CARD_TILES still wins if set), merged here (card_v2.merge), so the
    result is the in-process HailoCardDetector's. Between two calls a waiting speech call takes the chip (ChipProcess._ask).
    Busy (speech on the chip or waiting for it), hot, restarting, still loading, or a hung / gone / pulled chip: a
    timeout, so that frame is read on the CPU and the chip is asked again next frame (the child is replaced as for
    ChipDetector). An error of the card model itself counts: two in a row hand the cards to the CPU for that chip
    process (FallbackDetector); a new child, e.g. after a re-plug, gets them back (generation). An error while the
    stick is off USB is the stick, not the model: the child is replaced."""
    lock_mode = 'one call at a time'
    name = 'card YOLOX-Tiny v2 (UGen300, Hailo-10H, child process)'

    def __init__(self, backend, watch=None, tiles_per_call=None):
        self.backend = backend  # FallbackBackend whose primary is a ChipProcess
        self.watch = watch
        from . import card_v2
        self.per_call = max(1, int(tiles_per_call or os.environ.get('ROBINSAVE_CHIP_CARD_TILES') or card_v2.chunk_setting()))
        self.passes = 0

    @property
    def live(self):
        fb = self.backend
        return (not fb.primary_failed and bool(getattr(fb.primary, 'cards_on_chip', False))
                and not (self.watch is not None and self.watch.hot))

    def off_reason(self):
        return off_reason(self.backend, self.watch)

    def generation(self):
        """Which chip child this is: FallbackDetector gives failed cards back to a new one."""
        return self.backend.recoveries

    def __call__(self, bgr):
        from . import card_v2, room, stick_gone
        fb = self.backend
        chip = fb.primary
        if fb.primary_failed or getattr(chip, 'dead', False):
            raise TimeoutError('UGen300 restarting')
        if not getattr(chip, 'cards_on_chip', False):
            if fb.primary_failed or getattr(chip, 'dead', False) or chip is not fb.primary:   # 12-06b: as in ChipDetector
                raise TimeoutError('UGen300 restarting')
            info = getattr(chip, 'info', None) or {}
            if 'loading' in (info.get('cards_error'), info.get('camera_error')):
                raise TimeoutError('UGen300 restarting: card detector still loading')
            raise room.DeviceGone('card model v2 is not on this chip process: ' + str(info.get('cards_error')))
        if self.watch is not None and self.watch.hot:
            raise TimeoutError('UGen300 hot: cards on the CPU until it cools')
        tiles, meta, size, f = card_v2.cut(bgr)
        self.passes = len(tiles)
        per = []
        try:
            for i in range(0, len(tiles), self.per_call):
                per.extend(chip.card_tiles(tiles[i:i + self.per_call]))
        except (ChipHung, ChipGone) as exc:
            fb.primary_down(exc, chip)
            raise TimeoutError(f'UGen300 restarting: {exc}') from None
        except TimeoutError:
            raise  # busy: the CPU reads this frame
        except Exception as exc:
            # the stick itself is gone (HailoRT says so, or a USB scan finds no stick): replace the child, not the card model
            if stick_gone(exc) or fb.stick_missing():
                fb.primary_down(exc, chip)
                raise TimeoutError(f'UGen300 restarting: {exc}') from None
            raise
        return card_v2.merge(per, meta, size, f)
