"""RobinSave station server. Loopback only; no telemetry or cloud inference. Nothing is written to disk unless the
trial kit starts it with --save-dir (consented voice-check recordings and result CSVs, for the team's own analysis).

  python server.py                    rules mode (no AI dependency)
  python server.py --backend cpu      Stage I: CPU Whisper-Base + Qwen2.5-1.5B (alias: --ai)
  python server.py --backend cpu-kit  the product with no UGen300: the CPU side of split C alone (Paraformer, then
                                      Dolphin-small when Paraformer's text is empty or means nothing; Qwen GGUF +
                                      written rules; cards on the CPU with --camera). Never looks for the stick.
                                      What --backend auto runs on a machine without HailoRT.
  python server.py --backend auto     the product (split C). The host CPU hears (Paraformer, then Dolphin) and labels
                                      (Qwen GGUF + written rules). The ASUS UGen300 / Hailo-10H, in a child process,
                                      runs the Taiwanese second ear's encoder, Dolphin-base, the person detector and
                                      the card detector (--camera). The CPU takes each of these over while the stick
                                      is pulled, hung or still loading, and gives it back when the stick is there
                                      again; a station started without the stick picks it up when it is plugged in.
  python server.py --backend hailo    the same, but start-up fails if the UGen300 is not there
ROBINSAVE_CHIP_PROCESS=0 with auto / hailo: the older single-process backend (11-29: speech and classifier HEFs and
YOLOX in this process; backends/hailo.py). The measured station is the default.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from collections import defaultdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from backends.common import JOBS, decode_audio, sensitive

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "prototype"
CASES = ('investment', 'shopping', 'family', 'police', 'refund', 'otp', 'clinic')
TALLY_KEYS = ('heldFirm', 'hungUp', 'verified', 'verdictCorrect')


def _room_votes(v):
    """Optional camera count at the money moment: three small integers, nothing else."""
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) != {'red', 'yellow', 'green'} or \
            not all(isinstance(v[k], int) and not isinstance(v[k], bool) and 0 <= v[k] <= 200 for k in v):
        raise ValueError('invalid room votes')
    return v


class HostCpu:
    """Whole-machine CPU % for /api/health (the stage screen's "Host CPU"): psutil sampled every 0.5 s in a background
    thread, reported as the median of the last ~5 s. None until the first sample, or without psutil."""

    def __init__(self, every_s=0.5, keep=10):
        self.every_s, self.keep, self.samples = every_s, keep, []
        self._lock, self._thread = threading.Lock(), None

    def start(self):
        with self._lock:
            if self._thread is not None:
                return
            try:
                import psutil
            except Exception:
                self._thread = False  # no psutil: the screen shows a dash
                return
            psutil.cpu_percent(interval=None)  # the first reading is meaningless; it sets the reference

            def run():
                while True:
                    time.sleep(self.every_s)
                    pct = psutil.cpu_percent(interval=None)
                    with self._lock:
                        self.samples = (self.samples + [pct])[-self.keep:]
            self._thread = threading.Thread(target=run, name='host-cpu', daemon=True)
            self._thread.start()

    def pct(self):
        self.start()
        with self._lock:
            s = sorted(self.samples)
        if not s:
            return None
        n = len(s)
        return round(s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2, 1)


HOST_CPU = HostCpu()


def camera_on_chip_child(room_counter, chip_fb):
    """Split C: put the room camera, and the v2 cards, behind the chip child process. Returns the ChipWatch
    (heartbeat and temperature) for that child.
    The chip detectors are installed whenever the child is asked to load those models (chip_fb.chip_models), not
    only when they are already in: with the staged start the child says 'ready' first and loads them afterwards,
    and the station may even have started without the stick. Until a model is in, a frame is read on the CPU for
    that frame and the chip is asked again at the next one (ChipDetector, ChipCardDetector)."""
    from backends import room
    from backends.chip_process import ChipCardDetector, ChipDetector, ChipWatch
    watch = ChipWatch(chip_fb)
    wants = getattr(chip_fb, 'chip_models', None) or {}
    if room_counter is None or not wants.get('camera'):
        return watch
    room_counter.detector = room.FallbackDetector(ChipDetector(chip_fb, watch), room_counter.detector)
    print('Room camera on the UGen300 child process (CPU detector as spare).', flush=True)
    if room_counter.cards is not None:  # the v2 card detector: on the child next to the person detector
        if wants.get('cards'):
            room_counter.cards.use_chip(ChipCardDetector(chip_fb, watch))
            print('Card detector v2 on the UGen300 child process (CPU ONNX as spare).', flush=True)
        else:
            print('Card detector v2 stays on the CPU: no card HEF for the chip child (planb_hef/card_v2).', flush=True)
    return watch


class Tally:
    """Anonymous in-memory counters for the facilitator console. No text, audio, names or identity.
    Group sessions add the head count, and (with the camera) how many red / yellow / green cards
    the room raised when the caller asked for money."""
    def __init__(self):
        self.lock = threading.Lock()
        self.by_case = defaultdict(lambda: {'sessions': 0, 'group': 0, **{k: 0 for k in TALLY_KEYS}})
        self.events = 0
        self.attendance = 0
        self.money_votes = []  # [{'red', 'yellow', 'green'}] per scam call, in order

    def add(self, rec):
        if set(rec) == {'attendance'}:
            n = rec['attendance']
            if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 200:
                raise ValueError('invalid attendance')
            with self.lock:
                self.events += 1
                self.attendance += n
            return
        if rec.get('caseId') not in CASES or not all(isinstance(rec.get(k), bool) for k in TALLY_KEYS):
            raise ValueError('invalid tally')
        room = _room_votes(rec.get('roomMoney'))
        with self.lock:
            if room and sum(room.values()):
                self.money_votes.append(dict(room))
            b = self.by_case[rec['caseId']]
            b['sessions'] += 1
            b['group'] += int(rec.get('group') is True)
            for k in TALLY_KEYS:
                b[k] += int(rec[k])

    def snapshot(self):
        with self.lock:
            return {'sessions': sum(b['sessions'] for b in self.by_case.values()),
                    'events': self.events, 'attendance': self.attendance,
                    'money_votes': [dict(v) for v in self.money_votes],
                    'by_case': {k: dict(v) for k, v in self.by_case.items()}}


class InferenceFailed(Exception):
    """A local model raised while answering: 503, so the page falls back to its rules or to typing. Kept apart from
    bad input (400): a KeyError inside a backend must not be reported as "Invalid input"."""


def infer(call, *args):
    try:
        return call(*args)
    except Exception as exc:
        raise InferenceFailed(repr(exc)[:200]) from exc


def fell_back_to_cpu(ai):
    """/api/health fell_back_to_cpu: is the chip's work on the CPU spare now?
    12-06: split C (backends.SplitBackend) has no fell_back of its own, so this was always false there. Its chip side
    is a FallbackBackend: true from the moment that one marks its chip failed (primary_failed) until a new chip
    process has taken over, whether or not a turn has been answered by the spare meanwhile. The single-process
    FallbackBackend keeps its own fell_back; a CPU-only backend has neither and says false."""
    chip = getattr(ai, '__dict__', {}).get('chip')  # the instance's own attribute: SplitBackend passes others on to its CPU side
    failed = getattr(chip, 'primary_failed', None)
    if isinstance(failed, bool):
        return failed
    return bool(getattr(ai, 'fell_back', False))


class Handler(SimpleHTTPRequestHandler):
    ai = None
    small = None      # optional Whisper-Small for the voice check (--compare-small)
    paraformer = None  # optional Paraformer-zh for the voice check, if its model is installed
    loading = False   # models still loading: the page already works in rules mode
    load_error = None
    port = 8873
    tally = Tally()
    room = None       # optional camera vote counter (--camera / --room-image)
    chip_watch = None  # ChipWatch when the UGen300 runs in a child process (the default with --backend auto / hailo)
    room_error = None
    save_dir = None   # trial kit only (--save-dir): consented recordings and result CSVs are written here
    SAVE_NAME = re.compile(r'(voice|senior_voice_check|room_check|robinsave_aggregate)[A-Za-z0-9_-]{0,60}\.(webm|ogg|wav|csv)')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def log_message(self, *args):
        pass  # Do not log request data or participant content.

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'microphone=(self), camera=(), geolocation=()')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        super().end_headers()

    def allowed(self):
        hosts = ('127.0.0.1:' + str(self.port), 'localhost:' + str(self.port))
        if self.headers.get('Host') not in hosts:
            return False
        origin = self.headers.get('Origin')
        return not origin or origin in tuple('http://' + h for h in hosts)

    def json_response(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def health(self):
        ai = self.ai
        # 12-06b: the backend is asked first. Its health() is what marks a chip child found dead as failed, so
        # fell_back_to_cpu read before it said "on the chip" in the very answer that said the chip was down.
        inner = {}
        if ai is not None:  # rules mode (models loading, or none): there is no backend to ask
            try:
                inner = ai.health()
            except Exception as exc:  # 12-06: said in the answer (it was swallowed and the page saw a healthy station)
                inner = {'health_error': f'{type(exc).__name__}: {exc}'[:200]}
        out = {'engine': 'local-ai' if ai else 'rules', 'llm': bool(ai), 'stt': bool(ai),
               'device': getattr(ai, 'device', None),
               'device_means': 'where the classifier runs; what runs on the UGen300: split, room_detector, room_cards, dolphin, job_where',
               'stt_model': getattr(ai, 'stt_model', None),
               'llm_model': getattr(ai, 'llm_model', None), 'fell_back_to_cpu': fell_back_to_cpu(ai),
               'loading': Handler.loading, 'load_error': Handler.load_error, 'stt_compare': Handler.small is not None, 'stt_compare_paraformer': Handler.paraformer is not None,
               'room': Handler.room is not None, 'room_detector': getattr(getattr(Handler.room, 'detector', None), 'name', None),
               'room_lock': getattr(getattr(getattr(Handler.room, 'detector', None), 'primary', None), 'lock_mode', None),
               'room_error': Handler.room_error, 'save_dir': Handler.save_dir is not None,
               'room_cards': Handler.room.cards_state() if Handler.room is not None else None}
        if Handler.chip_watch is not None:
            out['chip_watch'] = Handler.chip_watch.summary()
        out.update(inner)
        # stage screen: whole-machine CPU %, and each job's recent time (ms) and where its last run was (chip / cpu)
        out['host_cpu_pct'] = HOST_CPU.pct()
        out['job_ms'], out['job_where'] = JOBS.snapshot()
        return out

    def save_trial_file(self, data):
        """Trial kit only: write one consented recording or one result CSV into --save-dir. Off by default."""
        if Handler.save_dir is None:
            return self.json_response(503, {'error': 'Saving is off'})
        name = self.headers.get('X-File-Name', '')
        if not Handler.SAVE_NAME.fullmatch(name):
            return self.json_response(400, {'error': 'Invalid file name'})
        if name.endswith('.csv') and len(data) > 512 * 1024:
            return self.json_response(413, {'error': 'Invalid payload size'})
        Handler.save_dir.mkdir(parents=True, exist_ok=True)
        (Handler.save_dir / name).write_bytes(data)
        return self.json_response(200, {'ok': True, 'saved': name})

    def do_GET(self):
        if not self.allowed():
            return self.json_response(403, {'error': 'Loopback access only'})
        path = urlsplit(self.path).path
        if path == '/api/health':
            return self.json_response(200, self.health())
        if path == '/api/tally':
            return self.json_response(200, self.tally.snapshot())
        if path not in ('/', '/index.html', '/style.css', '/app.js', '/engine.js', '/voice-check.html', '/voice-check.js', '/voice-check.css',
                        '/judge_mock.json') and \
                not re.fullmatch(r'/assets/audio/[a-zA-Z0-9_]+\.mp3', path):
            return self.json_response(404, {'error': 'Not found'})
        return super().do_GET()

    def do_POST(self):
        if not self.allowed():
            return self.json_response(403, {'error': 'Loopback access only'})
        path = urlsplit(self.path).path
        max_size = 5 * 1024 * 1024 if path in ('/api/stt', '/api/trial/save') else 4096
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.json_response(400, {'error': 'Invalid length'})
        if not 0 < length <= max_size:
            return self.json_response(413, {'error': 'Invalid payload size'})
        self.connection.settimeout(30)
        data = self.rfile.read(length)
        try:
            if path == '/api/tally':
                self.tally.add(json.loads(data))
                return self.json_response(200, {'ok': True})
            if path == '/api/trial/save':
                return self.save_trial_file(data)
            if path in ('/api/room/baseline', '/api/room/count'):
                if Handler.room is None:
                    return self.json_response(503, {'error': 'No camera; start with --camera'})
                try:
                    out = Handler.room.baseline() if path.endswith('baseline') else Handler.room.count()
                except RuntimeError as exc:
                    return self.json_response(503, {'error': str(exc)})
                return self.json_response(200, out)
            if not self.ai:
                return self.json_response(503, {'error': 'Start the server with --backend cpu-kit or auto'})
            if path == '/api/intent':
                text = json.loads(data).get('text', '')
                if not isinstance(text, str) or not 0 < len(text) <= 240:
                    return self.json_response(400, {'error': 'Use 1 to 240 characters'})
                if sensitive(text):
                    return self.json_response(400, {'error': 'Remove possible personal identifiers'})
                return self.json_response(200, infer(self.ai.intent, text))
            if path == '/api/stt':
                language = self.headers.get('X-Practice-Language', 'zh')
                if language not in ('zh', 'en'):
                    language = 'zh'
                engine = self.ai
                if self.headers.get('X-Model') == 'small':
                    if Handler.small is None:
                        return self.json_response(503, {'error': 'Whisper-Small not loaded; start with --compare-small'})
                    engine = Handler.small
                elif self.headers.get('X-Model') == 'paraformer':
                    if Handler.paraformer is None or language != 'zh':
                        return self.json_response(503, {'error': 'Paraformer not loaded (Mandarin only); install models/paraformer'})
                    engine = Handler.paraformer
                samples = decode_audio(data)  # a recording that cannot be decoded, or is too long, is bad input (400)
                return self.json_response(200, infer(engine.transcribe_samples, samples, language))
            return self.json_response(404, {'error': 'Not found'})
        except InferenceFailed:
            return self.json_response(503, {'error': 'Local inference unavailable; use typed practice'})
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.json_response(400, {'error': 'Invalid input'})
        except Exception:
            return self.json_response(503, {'error': 'Local inference unavailable; use typed practice'})


def rules_mode_notice(exc, backend, python=None):
    """What the console says when the models did not load and the station stays in rules mode. One line among the
    start-up lines was easy to miss: started with a Python that has no AI packages (bare `python` instead of the
    environment from docs/SETUP_UGEN300_WINDOWS.md), the station looked fine and had no speech and no classifier."""
    if isinstance(exc, ImportError):
        hint = ('This Python (' + (python or sys.executable) + ') lacks a package the ' + backend + ' backend needs.\n'
                'Start the station with the environment from docs/SETUP_UGEN300_WINDOWS.md:\n'
                '  .\\.venv-hailo\\Scripts\\python.exe server.py --backend auto      (with the UGen300)\n'
                '  .\\.venv\\Scripts\\python.exe server.py --backend cpu-kit         (CPU only)')
    elif isinstance(exc, FileNotFoundError):
        hint = ('A model file is missing. Fetch the CPU models with the same Python (docs/SETUP_UGEN300_WINDOWS.md, step 3):\n'
                '  ' + (python or sys.executable) + ' tools/prepare_models.py')
    else:
        hint = 'Setup, step by step: docs/SETUP_UGEN300_WINDOWS.md.'
    bar = '=' * 78
    return ('\n' + bar + '\nRULES MODE: the models did not load (--backend ' + backend + '). The drill runs, with no speech input,\n'
            'no classifier and nothing on the UGen300.\nModel loading failed; staying in rules mode: ' + repr(exc) + '\n' + hint + '\n'
            '/api/health says the same: engine "rules", load_error "' + type(exc).__name__ + '".\n' + bar + '\n')


def load_failed_notice(exc, backend, serving, python=None):
    """What the console says when a start-up step raised. 12-05f: Handler.ai is set before Paraformer, the Mandarin
    check and --compare-small; when one of those failed, the console printed the RULES MODE block while the models
    were serving. serving: the models were loaded and Handler.ai is set."""
    if not serving:
        return rules_mode_notice(exc, backend, python)
    bar = '-' * 78
    return ('\n' + bar + '\nThe models are loaded and serving (--backend ' + backend + '); this is NOT rules mode.\n'
            'A start-up step after them failed, and the station runs without it: ' + repr(exc) + '\n' + bar + '\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--backend', choices=('rules', 'cpu', 'cpu-kit', 'hailo', 'auto'), default='rules',
                        help='rules: no AI. cpu: the Stage I station (Whisper-Base + Qwen). cpu-kit: the product without the '
                             'UGen300 (Paraformer, Dolphin-small, Qwen). auto: the product, UGen300 when it is there. '
                             'hailo: the same, but fail without the UGen300')
    parser.add_argument('--ai', action='store_true', help='alias for --backend cpu')
    parser.add_argument('--threads', type=int, default=6, help='CPU threads for the cpu backend')
    parser.add_argument('--port', type=int, default=8873)
    parser.add_argument('--wait', action='store_true', help='load models before serving (benchmarks, tests)')
    parser.add_argument('--compare-small', action='store_true', help='also load Whisper-Small (and Paraformer, if installed) for the older-adult voice check')
    parser.add_argument('--ear', choices=('whisper', 'paraformer'), default='whisper',
                        help='paraformer: every Mandarin reply goes to Paraformer on the host CPU only, with no second ear on the chip (older trial setting). Default: the backend decides (split C: Paraformer first, Dolphin as the fallback ear)')
    parser.add_argument('--camera', type=int, default=None, help='webcam index for counting raised vote cards (opened only while counting)')
    parser.add_argument('--room-image', default=None, help='count cards in still images instead of a camera, comma-separated, used in turn (demo, tests)')
    parser.add_argument('--room-image-frames', type=int, default=1,
                        help='still images read per count, in turn, at the pace of the camera (burn-ins: 5, as the camera; default 1)')
    parser.add_argument('--camera-lock', choices=('auto', 'shared', 'scheduler'), default='auto',
                        help='chip detector: wait for the one host lock (shared), let HailoRT schedule it next to speech (scheduler), or test on the chip at start-up (auto)')
    parser.add_argument('--save-dir', default=None,
                        help='trial kit only: folder for consented voice-check recordings and result CSVs (off by default)')
    args = parser.parse_args()
    backend = 'cpu' if args.ai and args.backend == 'rules' else args.backend
    Handler.port = args.port
    if args.save_dir:
        Handler.save_dir = Path(args.save_dir).resolve()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    HOST_CPU.start()  # a few samples are in before the first health poll
    if args.camera is not None or args.room_image:
        try:
            from backends import room
            if not room.available():
                raise RuntimeError('the card count needs opencv-python-headless, onnxruntime and '
                                   'models/vision/yolox_tiny_hailo.onnx (tools/prepare_models.py fetches it)')
            Handler.room = room.RoomCounter(camera=args.camera or 0, image=args.room_image, image_frames=args.room_image_frames)
            print('Room vote counter on: ' + Handler.room.detector.name + ' (counts only, no frames kept)', flush=True)
            if Handler.room.cards is not None:  # the v2 card detector (default; ROBINSAVE_CARD_MODEL=v1 turns it off)
                print('Cards read by ' + Handler.room.cards.name + ' inside the same rules (card model v2).', flush=True)
        except Exception as exc:
            Handler.room_error = type(exc).__name__
            print('Room vote counter off: ' + repr(exc), flush=True)
    if backend != 'rules':
        # The kiosk shows the station at once (rules mode); the AI switches on when its models are warm.
        def load():
            from backends import load_backend
            print('Loading local models (' + backend + '). No cloud inference.', flush=True)
            try:
                on_chip_ok = os.environ.get('ROBINSAVE_CAMERA_ON_CHIP', '1') != '0'  # 0: keep YOLOX on the CPU
                Handler.ai = load_backend(backend, threads=args.threads, mandarin_check=args.ear != 'paraformer',
                                          chip_camera=Handler.room is not None and on_chip_ok)
                hb = getattr(Handler.ai, 'primary', Handler.ai)
                chip_fb = getattr(Handler.ai, 'chip', None) or (Handler.ai if getattr(Handler.ai, 'remake_primary', None) is not None else None)
                if chip_fb is not None:  # chip in a child process (split C, or the chip as the ear)
                    hb = chip_fb.primary
                    Handler.chip_watch = camera_on_chip_child(Handler.room, chip_fb)
                if Handler.room is not None and hasattr(hb, 'device_call') and on_chip_ok:  # UGen300 up: third model, same VDevice
                    from backends import room
                    try:
                        with hb.device_call(10.0):  # configure YOLOX while no speech or classifier call runs
                            on_chip = room.HailoPersonDetector(backend=hb)
                        if args.camera_lock == 'scheduler':
                            on_chip.lock_mode = 'scheduler'
                        elif args.camera_lock == 'auto':  # the chip decides: whole counts timed during a classifier call and a speech window
                            clip = ROOT / 'prototype' / 'assets' / 'audio' / 'zh_clinic_opening.mp3'
                            speech = None
                            if clip.exists():
                                from backends.common import decode_audio
                                speech = decode_audio(clip.read_bytes())
                            hb.startup['camera_lock'] = room.overlap_check(hb, on_chip, speech=speech)
                        Handler.room.detector = room.FallbackDetector(on_chip, Handler.room.detector)
                        print('Room camera on the UGen300 (CPU detector as spare), lock mode ' + on_chip.lock_mode + '.', flush=True)
                    except Exception as exc:
                        print('Room camera stays on the CPU: ' + repr(exc), flush=True)
                    if Handler.room.cards is not None:  # the v2 card detector: on the UGen300 too when its HEF is there
                        try:
                            from backends import card_v2
                            if not card_v2.HEF.exists():
                                raise FileNotFoundError(card_v2.HEF.name)
                            with hb.device_call(10.0):
                                cards_on_chip = card_v2.HailoCardDetector(backend=hb)
                            people_det = getattr(Handler.room.detector, 'primary', None)  # same lock mode as the person detector
                            cards_on_chip.lock_mode = getattr(people_det, 'lock_mode', 'shared') if getattr(people_det, 'lock_mode', None) in room.LOCK_MODES else 'shared'
                            Handler.room.cards.use_chip(cards_on_chip)
                            print('Card detector v2 on the UGen300 (CPU ONNX as spare).', flush=True)
                        except Exception as exc:
                            print('Card detector v2 stays on the CPU: ' + repr(exc), flush=True)
                if args.ear == 'paraformer':
                    from backends.cpu import EarSwitch, ParaformerStt
                    try:
                        Handler.ai = EarSwitch(Handler.ai, ParaformerStt(threads=min(2, args.threads)))
                    except Exception as exc:  # no Paraformer model: Mandarin stays on the backend, which now gets its Mandarin check
                        print('Paraformer not loaded, Mandarin stays on the backend: ' + repr(exc), flush=True)
                        if hasattr(hb, '_mandarin_startup_check'):
                            hb.mandarin_check = True
                            hb._mandarin_startup_check()
                if args.compare_small:
                    from backends.cpu import SmallStt
                    try:
                        Handler.small = SmallStt(threads=min(4, args.threads))
                    except Exception as exc:  # optional: the voice check then compares nothing; the station serves as it is
                        print('Whisper-Small not loaded for the voice check: ' + repr(exc), flush=True)
                    try:
                        from backends.cpu import ParaformerStt
                        Handler.paraformer = ParaformerStt(threads=min(2, args.threads))
                    except Exception as exc:  # optional: the voice check still compares Base and Small
                        print('Paraformer not loaded for the voice check: ' + repr(exc), flush=True)
            except Exception as exc:
                if Handler.ai is None:   # nothing serves: rules mode, and /api/health says why
                    Handler.load_error = type(exc).__name__
                print(load_failed_notice(exc, backend, serving=Handler.ai is not None), flush=True)
            finally:
                Handler.loading = False
        Handler.loading = True
        if args.wait:
            load()
        else:
            threading.Thread(target=load, name='model-loader', daemon=True).start()
    print('RobinSave: http://127.0.0.1:' + str(args.port) + ' | ' + backend.upper(), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if Handler.ai is not None and hasattr(Handler.ai, 'release'):
            Handler.ai.release()  # free the accelerator (VDevice/LLM/Speech2Text) on shutdown


if __name__ == '__main__':
    main()
