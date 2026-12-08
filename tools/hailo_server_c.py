"""Run 10.3: split C through server.py itself, as the station ships it (12-01 build: ROBINSAVE_CHIP_PROCESS=1 makes
the chip a second ear + the camera, ROBINSAVE_CHIP_ROLE defaults to second-ear).

    python tools/hailo_server_c.py [--kills 3] [--manual-unplug 2] [--port 8875]

server.py runs as its own process, started the way the test plan says,
    ROBINSAVE_CHIP_PROCESS=1 python server.py --backend auto --room-image docs/group_tv_room_count.jpg
through tools/server_launch.py, which only adds a normal stop from outside (a stop file -> KeyboardInterrupt in the
main thread, as Ctrl+C: server.py's finally releases the chip; no signal reaches the UGen300 child).
One setting differs from the station, for the measurement:
  ROBINSAVE_CHIP_MAX_RESTARTS=50   five chip failures in ten minutes are the test, not a broken stick (default 3)
Everything goes through the HTTP API, like the kiosk:
  start-up   the child's own start-up seconds (/api/health chip.process.start_s) and launch-to-ready
  health     /api/health split, ears, chip, chip_watch as served
  camera     a loop calls /api/room/count back to back all session long and logs who served each count
  kill x3    a Mandarin turn (/api/stt, then /api/intent on its text) starts; 0.25 s in (the second ear is on the chip)
             the child is killed from outside (TerminateProcess on chip.process.pid, checked to be server.py's child)
  unplug x2  by hand: turns back to back until Windows loses the stick ('>>> UNPLUG k'), the person plugs it back in
Per run: did the turn answer (status, text, label, seconds, second ear), when the station was back on the chip, when the
camera was back on the chip, the counts while it was down. Writes evaluation/results/hailo_server_c.json.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import psutil

from hailo_harness import CLIPS, RES, ROOT, device_state, write, zh_clips
from hailo_meta import meta
from hailo_recovery import present

OUT = RES / 'hailo_server_c.json'
FRAME = ROOT / 'docs' / 'group_tv_room_count.jpg'
KILL_AFTER_S = 0.25
CHIP_CAMERA = 'Hailo-10H'  # the chip detector's name; the CPU spare's '(UGen300 busy)' must not count as the chip
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Station:
    def __init__(self, port, log, test_restarts=True, room_image=None, image_frames=1):
        self.port = port
        self.stop_file = ROOT / 'work' / f'server_c_{port}.stop'
        self.stop_file.unlink(missing_ok=True)
        env = {**os.environ, 'ROBINSAVE_CHIP_PROCESS': '1', 'PYTHONIOENCODING': 'utf-8',
               'PYTHONUNBUFFERED': '1'}
        for k in ('ROBINSAVE_CHIP_FAKE', 'ROBINSAVE_CHIP_ROLE', 'ROBINSAVE_CONFIRM', 'ROBINSAVE_ASK_AGAIN', 'ROBINSAVE_EAR'):
            env.pop(k, None)  # the station's defaults
        env.pop('ROBINSAVE_CHIP_MAX_RESTARTS', None)
        if test_restarts:  # the kill / unplug test fails the chip 5 times in ten minutes on purpose
            env['ROBINSAVE_CHIP_MAX_RESTARTS'] = '50'
        self.cmd = [sys.executable, str(ROOT / 'tools' / 'server_launch.py'), '--stop-file', str(self.stop_file),
                    '--backend', 'auto', '--room-image', room_image or str(FRAME.relative_to(ROOT)), '--port', str(port)]
        if image_frames and image_frames > 1:  # 12-03 burn-in: still images read 5 a count, as the camera's frames
            self.cmd += ['--room-image-frames', str(image_frames)]
        self.t_launch = time.perf_counter()
        self.proc = subprocess.Popen(self.cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)

    def http(self, method, path, body=None, headers=None, timeout=90):
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', data=body, method=method, headers=headers or {})
        try:
            with _opener.open(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b'{}')
            except ValueError:
                return e.code, {}
        except Exception as exc:
            return None, {'error': repr(exc)[:200]}

    def health(self):
        return self.http('GET', '/api/health', timeout=30)[1]

    def chip(self, h=None):
        return (h or self.health()).get('chip') or {}

    def on_chip(self, h=None):
        c = self.chip(h)
        return c.get('serving') == 'UGen300' and (c.get('process') or {}).get('alive') is True

    def wait(self, cond, timeout, every=0.5):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            if self.proc.poll() is not None:
                return None
            try:
                if cond():
                    return round(time.perf_counter() - t0, 1)
            except Exception:
                pass
            time.sleep(every)
        return None

    def close(self):
        """Normal stop: server.py gets KeyboardInterrupt and releases the chip in its finally."""
        self.stop_file.write_text('stop', encoding='utf-8')
        try:
            code = self.proc.wait(90)
        except subprocess.TimeoutExpired:
            code = None
        self.stop_file.unlink(missing_ok=True)
        return code


def turn(st, wav, box, t0):
    """One elder turn as the kiosk does it: /api/stt with the recording, then /api/intent on the text."""
    s1, r1 = st.http('POST', '/api/stt', wav, {'Content-Type': 'application/octet-stream', 'X-Practice-Language': 'zh'})
    t1 = time.perf_counter()
    box.update(stt_status=s1, stt_s=round(t1 - t0, 3), text=r1.get('text'), second_ear=r1.get('second_ear'),
               ears_gap=r1.get('ears_gap'), ears_disagree=r1.get('ears_disagree'), stt_engine=r1.get('stt_engine', r1.get('backend')),
               stt_error=r1.get('error'))
    if s1 == 200 and r1.get('text'):
        s2, r2 = st.http('POST', '/api/intent', json.dumps({'text': r1['text'][:240]}).encode('utf-8'), {'Content-Type': 'application/json'})
        box.update(intent_status=s2, intent=r2.get('intent', r2.get('label')), intent_by=r2.get('backend'), guard=r2.get('guard_applied'), intent_error=r2.get('error'))
        if r2.get('second_ear') is not None:  # d917123 (12-01): the second ear is joined to the label, not the transcript
            box.update(second_ear=r2['second_ear'], ears_gap=r2.get('ears_gap'), ears_disagree=r2.get('ears_disagree'), second_ear_with='intent')
        elif box.get('second_ear') is not None:
            box['second_ear_with'] = 'stt'
    box['turn_s'] = round(time.perf_counter() - t0, 3)
    box['answered'] = s1 == 200 and bool(r1.get('text')) and box.get('intent_status') == 200
    return box


class Camera(threading.Thread):
    """The room camera counting all session long through /api/room/count; logs (time, who served, seconds, status)."""

    def __init__(self, st):
        super().__init__(daemon=True)
        self.st, self.log, self.stop = st, [], threading.Event()

    def run(self):
        while not self.stop.is_set():
            t0 = time.perf_counter()
            s, r = self.st.http('POST', '/api/room/count', b'{}', {'Content-Type': 'application/json'}, timeout=60)
            self.log.append((t0, str(r.get('served_by') or r.get('error')), round(time.perf_counter() - t0, 3), s))
            if s != 200:
                time.sleep(0.5)

    def between(self, a, b):
        part = [x for x in self.log if a <= x[0] < b]
        out = {}
        for _, who, _, _ in part:
            out[who] = out.get(who, 0) + 1
        return out

    def first_chip_after(self, t):
        return next((x[0] for x in self.log if x[0] >= t and CHIP_CAMERA in x[1] and x[3] == 200), None)


def summarize_camera(cam, t_from, t_to):
    part = [x for x in cam.log if t_from <= x[0] < t_to]
    secs = sorted(x[2] for x in part if x[3] == 200)
    wall = max(1e-6, t_to - t_from)
    by = {}
    for _, who, _, _ in part:
        by[who] = by.get(who, 0) + 1
    return {'counts': len(part), 'counts_per_s': round(len(part) / wall, 2), 'served_by': by,
            'count_s_median': statistics.median(secs) if secs else None, 'count_s_p95': secs[min(len(secs) - 1, int(0.95 * (len(secs) - 1)))] if secs else None}


def kill_runs(st, cam, report, wavs, n):
    runs = report.setdefault('kill', [])
    for i in range(n):
        rec = {'run': i + 1, 'time': time.strftime('%H:%M:%S')}
        rec['waited_for_chip_s'] = st.wait(st.on_chip, 300)
        if rec['waited_for_chip_s'] is None:
            rec['error'] = 'the station was not back on the chip within 300 s'
            runs.append(rec)
            break
        time.sleep(5)  # the camera on the chip again, a breath between runs
        h = st.health()
        c = st.chip(h)
        pid = (c.get('process') or {}).get('pid')
        rec0 = (c.get('fallback') or {}).get('recoveries', 0)
        child = psutil.Process(pid)
        # the venv's python.exe is a redirector that starts the real python: server.py is the launched process or its
        # child, and the chip process is server.py's child (12-01: the first check looked one level up only and refused)
        ancestry = [p.pid for p in child.parents()[:2]]
        if st.proc.pid not in ancestry or 'python' not in child.name().lower() or 'spawn_main' not in ' '.join(child.cmdline()):
            rec['error'] = f'pid {pid} is not server.py\'s chip child (ancestors {ancestry}, launched {st.proc.pid}): not killed'
            runs.append(rec)
            write(OUT, report)
            print('kill refused:', rec['error'], flush=True)
            break
        wav = wavs[i % len(wavs)]
        box, t0 = {'clip': wav[0]}, time.perf_counter()
        th = threading.Thread(target=turn, args=(st, wav[1], box, t0))
        th.start()
        time.sleep(KILL_AFTER_S)
        t_kill = time.perf_counter()
        child.kill()  # TerminateProcess: the chip process dies mid-call, as a hung or crashed chip would
        rec['killed_pid'], rec['killed_at_s_into_turn'] = pid, round(t_kill - t0, 2)
        th.join(120)
        rec['turn'] = box
        back = st.wait(lambda: (st.chip().get('fallback') or {}).get('recoveries', 0) > rec0 and st.on_chip(), 300)
        rec['back_on_chip_after_kill_s'] = round(time.perf_counter() - t_kill, 1) if back is not None else None
        h = st.health()
        rec['fallback'] = st.chip(h).get('fallback')
        rec['child_start_s'] = (st.chip(h).get('process') or {}).get('start_s')
        time.sleep(3)
        t_cam = cam.first_chip_after(t_kill)
        rec['camera_back_on_chip_after_kill_s'] = round(t_cam - t_kill, 1) if t_cam else None
        rec['counts_while_down'] = cam.between(t_kill, t_kill + (rec['back_on_chip_after_kill_s'] or 0))
        rec['next_turns'] = []
        for w in wavs[i + 1:i + 4]:  # the first turns after the chip is back: does the second ear hear again?
            after = {'clip': w[0]}
            turn(st, w[1], after, time.perf_counter())
            rec['next_turns'].append(after)
            time.sleep(1)
        rec['second_ear_back'] = [a.get('second_ear') is not None for a in rec['next_turns']]
        runs.append(rec)
        write(OUT, report)
        print('kill', i + 1, '| turn answered', box.get('answered'), box.get('turn_s'), 's', repr(box.get('text'))[:30],
              'second ear', box.get('second_ear') is not None, '| back on chip after', rec['back_on_chip_after_kill_s'],
              's | camera back after', rec['camera_back_on_chip_after_kill_s'], 's | second ear back', rec['second_ear_back'], flush=True)


def manual_unplug_runs(st, cam, report, wavs, n, wait_s=1800):
    runs = report.setdefault('manual_unplug', [])
    for i in range(n):
        rec = {'run': i + 1, 'time': time.strftime('%H:%M:%S')}
        rec['waited_for_chip_s'] = st.wait(st.on_chip, 600)
        if rec['waited_for_chip_s'] is None:
            rec['error'] = 'the station was not back on the chip within 600 s'
            runs.append(rec)
            break
        rec0 = (st.chip().get('fallback') or {}).get('recoveries', 0)
        seen = {}

        def poll():
            while 'stop' not in seen:
                here = present()
                now = time.perf_counter()
                if not here and 'gone' not in seen:
                    seen['gone'] = now
                if here and 'gone' in seen and 'back' not in seen:
                    seen['back'] = now
                time.sleep(0.3)
        threading.Thread(target=poll, daemon=True).start()
        print(f'>>> UNPLUG {i + 1}', flush=True)
        (ROOT / 'work' / 'server_c_prompt.txt').write_text(f'UNPLUG {i + 1} {time.strftime("%H:%M:%S")}', encoding='utf-8')
        t_ask = time.perf_counter()
        turns, k = [], 0
        while time.perf_counter() - t_ask < wait_s:
            wav = wavs[k % len(wavs)]
            k += 1
            box, t0 = {'clip': wav[0], 'started': time.perf_counter()}, time.perf_counter()
            turn(st, wav[1], box, t0)
            turns.append(box)
            if 'gone' in seen and sum(1 for b in turns if b['started'] > seen['gone']) >= 2:
                break
        if 'gone' not in seen:
            seen['stop'] = 1
            rec['error'] = f'the stick was not unplugged within {wait_s} s'
            runs.append(rec)
            break
        g = seen['gone']
        for b in turns:
            b['start_vs_unplug_s'] = round(b.pop('started') - g, 2)
        rec['unplug_seen_after_ask_s'] = round(g - t_ask, 1)
        rec['turn_in_flight_at_unplug'] = next((b for b in reversed(turns) if b['start_vs_unplug_s'] <= 0), None)
        rec['turns_around_unplug'] = [b for b in turns if b['start_vs_unplug_s'] > -6]
        rec['turns_lost'] = sum(1 for b in rec['turns_around_unplug'] if not b.get('answered'))
        (ROOT / 'work' / 'server_c_prompt.txt').write_text(f'PLUG {i + 1} {time.strftime("%H:%M:%S")}', encoding='utf-8')
        t_plug_ask = time.perf_counter()
        while 'back' not in seen and time.perf_counter() - t_plug_ask < wait_s:
            time.sleep(0.3)
        if 'back' not in seen:
            seen['stop'] = 1
            rec['error'] = f'the stick did not come back within {wait_s} s'
            runs.append(rec)
            break
        b = seen['back']
        rec['off_s'] = round(b - g, 1)
        back = st.wait(lambda: (st.chip().get('fallback') or {}).get('recoveries', 0) > rec0 and st.on_chip(), 600)
        seen['stop'] = 1
        rec['back_on_chip_after_plug_s'] = round(time.perf_counter() - b, 1) if back is not None else None
        h = st.health()
        rec['fallback'] = st.chip(h).get('fallback')
        rec['child_start_s'] = (st.chip(h).get('process') or {}).get('start_s')
        time.sleep(3)
        t_cam = cam.first_chip_after(b)
        rec['camera_back_on_chip_after_plug_s'] = round(t_cam - b, 1) if t_cam else None
        rec['counts_while_unplugged'] = cam.between(g, b)
        after = {'clip': wavs[0][0]}
        turn(st, wavs[0][1], after, time.perf_counter())
        rec['next_turn'] = after
        rec['second_ear_back'] = after.get('second_ear') is not None
        rec['device'] = device_state()
        runs.append(rec)
        write(OUT, report)
        (ROOT / 'work' / 'server_c_prompt.txt').write_text(f'DONE {i + 1} {time.strftime("%H:%M:%S")}', encoding='utf-8')
        t = rec['turn_in_flight_at_unplug'] or {}
        print('manual', i + 1, '| turn in flight answered', t.get('answered'), t.get('turn_s'), 's | lost', rec['turns_lost'],
              '| back after plug', rec['back_on_chip_after_plug_s'], 's | camera back', rec['camera_back_on_chip_after_plug_s'],
              's | second ear back', rec['second_ear_back'], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--kills', type=int, default=3)
    ap.add_argument('--manual-unplug', type=int, default=2)
    ap.add_argument('--port', type=int, default=8875)
    ap.add_argument('--out', default=None, help='another results file (12-01: the kills ran in a second session)')
    args = ap.parse_args()
    global OUT
    if args.out:
        OUT = ROOT / args.out
    try:  # which build this ran on (the first runs, on 12-01, did not record it)
        commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        commit = None
    report = {'meta': meta(), 'what': 'split C through server.py itself, as the station ships it, measured over its HTTP API', 'commit': commit,
              'settings': {'ROBINSAVE_CHIP_PROCESS': '1', 'ROBINSAVE_CHIP_MAX_RESTARTS': '50 (station default 3; the test fails the chip 5 times)',
                           'kill_after_s_into_turn': KILL_AFTER_S}}
    clips = zh_clips()[:10]
    wavs = [(c['id'], (CLIPS / (c['id'] + '.wav')).read_bytes()) for c in clips]
    log = open(ROOT / 'work' / f'server_c_{args.port}.log', 'w', encoding='utf-8')
    st = Station(args.port, log)
    report['command'] = ' '.join(st.cmd[2:])
    write(OUT, report)
    cam = None
    try:
        # start-up: kiosk up (rules) -> models loaded -> chip child ready
        up = st.wait(lambda: st.http('GET', '/api/health', timeout=5)[0] == 200, 120, every=0.2)
        loaded = st.wait(lambda: not st.health().get('loading'), 600, every=0.5)
        on = st.wait(st.on_chip, 300, every=0.5)
        h = st.health()
        report['startup'] = {'http_up_s': up, 'launch_to_models_loaded_s': round(time.perf_counter() - st.t_launch, 1) if loaded is not None else None,
                             'launch_to_on_chip_s': round(time.perf_counter() - st.t_launch, 1) if on is not None else None,
                             'child_start_s': (st.chip(h).get('process') or {}).get('start_s'), 'load_error': h.get('load_error')}
        report['health_at_start'] = h
        write(OUT, report)
        print('startup', report['startup'], flush=True)
        if on is None:
            raise RuntimeError('the station never served from the chip')
        cam = Camera(st)
        cam.start()
        t_warm = time.perf_counter()
        warm = []
        for c in wavs[:6]:  # ordinary turns first: the second ear and the camera as a session sees them
            box = {'clip': c[0]}
            turn(st, c[1], box, time.perf_counter())
            warm.append(box)
            time.sleep(2)
        report['ordinary_turns'] = warm
        report['camera_ordinary'] = summarize_camera(cam, t_warm, time.perf_counter())
        report['health_after_ordinary_turns'] = {k: v for k, v in st.health().items() if k in ('split', 'ears', 'chip', 'chip_watch', 'serving', 'stt_model', 'llm_model', 'room_detector')}
        write(OUT, report)
        print('ordinary', [(b.get('turn_s'), b.get('ears_gap')) for b in warm], report['camera_ordinary'], flush=True)
        kill_runs(st, cam, report, wavs, args.kills)
        if args.manual_unplug:
            manual_unplug_runs(st, cam, report, wavs, args.manual_unplug)
        report['health_at_end'] = st.health()
        report['camera_whole_session'] = summarize_camera(cam, cam.log[0][0] if cam.log else 0, time.perf_counter())
        short = lambda who: 'chip' if CHIP_CAMERA in who else 'cpu (chip busy)' if 'busy' in who else 'cpu (chip failed)' if 'failed' in who else who[:40]  # noqa: E731
        report['camera_log'] = {'columns': ['s_after_launch', 'served_by', 'count_s', 'http_status'],
                                'rows': [[round(t - st.t_launch, 2), short(w), s, code] for t, w, s, code in cam.log]}
    except Exception as exc:
        import traceback
        report['error'] = {'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1500:]}
        print('error', repr(exc), flush=True)
    finally:
        if cam is not None:
            cam.stop.set()
            cam.join(70)
        report['close'] = {'server_exit_code': st.close()}
        time.sleep(2)
        report['close']['device_after'] = device_state()
        write(OUT, report)
        log.close()
        print('Wrote', OUT, report['close'], flush=True)


if __name__ == '__main__':
    main()
