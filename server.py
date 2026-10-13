"""RobinSave station server. Loopback only; no telemetry, persistence or cloud inference.

  python server.py                    rules mode (no AI dependency)
  python server.py --backend cpu      Stage I: CPU Whisper-Base + Qwen2.5-1.5B (alias: --ai)
  python server.py --backend hailo    Stage II: same models on ASUS UGen300 / Hailo-10H
  python server.py --backend auto     UGen300 if present, otherwise CPU (switches to CPU if the stick is pulled)
"""
import argparse
import json
import re
import threading
from collections import defaultdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from backends.common import decode_audio, sensitive

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "prototype"
CASES = ('investment', 'shopping', 'family', 'police', 'refund', 'otp', 'clinic')
TALLY_KEYS = ('heldFirm', 'hungUp', 'verified', 'verdictCorrect')


class Tally:
    """Anonymous in-memory counters for the facilitator console. No text, audio, names or identity.
    Group sessions add one number: the head count the volunteer types in."""
    def __init__(self):
        self.lock = threading.Lock()
        self.by_case = defaultdict(lambda: {'sessions': 0, 'group': 0, **{k: 0 for k in TALLY_KEYS}})
        self.events = 0
        self.attendance = 0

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
        with self.lock:
            b = self.by_case[rec['caseId']]
            b['sessions'] += 1
            b['group'] += int(rec.get('group') is True)
            for k in TALLY_KEYS:
                b[k] += int(rec[k])

    def snapshot(self):
        with self.lock:
            return {'sessions': sum(b['sessions'] for b in self.by_case.values()),
                    'events': self.events, 'attendance': self.attendance,
                    'by_case': {k: dict(v) for k, v in self.by_case.items()}}


class Handler(SimpleHTTPRequestHandler):
    ai = None
    small = None      # optional Whisper-Small for the voice check (--compare-small)
    loading = False   # models still loading: the page already works in rules mode
    load_error = None
    port = 8873
    tally = Tally()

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
        out = {'engine': 'local-ai' if ai else 'rules', 'llm': bool(ai), 'stt': bool(ai),
               'device': getattr(ai, 'device', None), 'stt_model': getattr(ai, 'stt_model', None),
               'llm_model': getattr(ai, 'llm_model', None), 'fell_back_to_cpu': bool(getattr(ai, 'fell_back', False)),
               'loading': Handler.loading, 'load_error': Handler.load_error, 'stt_compare': Handler.small is not None}
        try:
            out.update(ai.health())
        except Exception:
            pass
        return out

    def do_GET(self):
        if not self.allowed():
            return self.json_response(403, {'error': 'Loopback access only'})
        path = urlsplit(self.path).path
        if path == '/api/health':
            return self.json_response(200, self.health())
        if path == '/api/tally':
            return self.json_response(200, self.tally.snapshot())
        if path not in ('/', '/index.html', '/style.css', '/app.js', '/engine.js', '/voice-check.html', '/voice-check.js') and \
                not re.fullmatch(r'/assets/audio/[a-zA-Z0-9_]+\.mp3', path):
            return self.json_response(404, {'error': 'Not found'})
        return super().do_GET()

    def do_POST(self):
        if not self.allowed():
            return self.json_response(403, {'error': 'Loopback access only'})
        path = urlsplit(self.path).path
        max_size = 5 * 1024 * 1024 if path == '/api/stt' else 4096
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
            if not self.ai:
                return self.json_response(503, {'error': 'Start the server with --backend cpu or hailo'})
            if path == '/api/intent':
                text = json.loads(data).get('text', '')
                if not isinstance(text, str) or not 0 < len(text) <= 240:
                    return self.json_response(400, {'error': 'Use 1 to 240 characters'})
                if sensitive(text):
                    return self.json_response(400, {'error': 'Remove possible personal identifiers'})
                return self.json_response(200, self.ai.intent(text))
            if path == '/api/stt':
                language = self.headers.get('X-Practice-Language', 'zh')
                if language not in ('zh', 'en'):
                    language = 'zh'
                engine = self.ai
                if self.headers.get('X-Model') == 'small':
                    if Handler.small is None:
                        return self.json_response(503, {'error': 'Whisper-Small not loaded; start with --compare-small'})
                    engine = Handler.small
                return self.json_response(200, engine.transcribe_samples(decode_audio(data), language))
            return self.json_response(404, {'error': 'Not found'})
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.json_response(400, {'error': 'Invalid input'})
        except Exception:
            return self.json_response(503, {'error': 'Local inference unavailable; use typed practice'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--backend', choices=('rules', 'cpu', 'hailo', 'auto'), default='rules')
    parser.add_argument('--ai', action='store_true', help='alias for --backend cpu')
    parser.add_argument('--threads', type=int, default=6, help='CPU threads for the cpu backend')
    parser.add_argument('--port', type=int, default=8873)
    parser.add_argument('--wait', action='store_true', help='load models before serving (benchmarks, tests)')
    parser.add_argument('--compare-small', action='store_true', help='also load Whisper-Small for the older-adult voice check')
    args = parser.parse_args()
    backend = 'cpu' if args.ai and args.backend == 'rules' else args.backend
    Handler.port = args.port
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    if backend != 'rules':
        # The kiosk shows the station at once (rules mode); the AI switches on when its models are warm.
        def load():
            from backends import load_backend
            print('Loading local models (' + backend + '). No cloud inference.', flush=True)
            try:
                Handler.ai = load_backend(backend, threads=args.threads)
                if args.compare_small:
                    from backends.cpu import SmallStt
                    Handler.small = SmallStt(threads=min(4, args.threads))
            except Exception as exc:
                Handler.load_error = type(exc).__name__
                print('Model loading failed; staying in rules mode: ' + repr(exc), flush=True)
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
