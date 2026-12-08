"""Run 10.5: burn the final build in overnight: split C through server.py itself, at hailo_overnight.py's pace.

    python tools/hailo_overnight_c.py --until "2026-12-01 10:30"     # paced rounds, the last 30 min at full speed
    python tools/hailo_overnight_c.py --minutes 3                   # a smoke run

server.py runs as its own process with ROBINSAVE_CHIP_PROCESS=1 and nothing else changed (split C is the default:
CPU ear + CPU classifier, the UGen300 child counts cards and listens as the second ear), started through
tools/server_launch.py so it can be closed normally at the end (its finally releases the chip).
Everything goes through the HTTP API, like the kiosk. One round = one Mandarin clip from evaluation/clips sent to
/api/stt (the CPU ear answers, the second ear listens on the chip), its text to /api/intent, and one /api/room/count
of docs/group_tv_room_count.jpg. A round starts every 20 s; the last 30 minutes run back to back. All along, the
kiosk's live count runs too (/api/room/count every 1.5 s, as prototype/app.js startLive during a call).
Calls and breaks: 10 minutes of call (turns every 20 s + the live count), then 2 minutes between calls (nothing:
before d917123 the station's ChipWatch read the temperature only after 5 s without a chip call, so only in the breaks;
12-01 smoke run: 3 minutes of call, 0 readings. d917123 reads it every 10 s in a call too; the breaks stay, as a session has them). The last 30 minutes are one call at full speed, then a
last 1-minute break for the temperature right after it. Every 10 s
/api/health is read: the chip temperature from the station's own ChipWatch, whether the chip serves, restarts, hedges,
and the ears counters. Per round: times, who served the count, the second ear's text gap (or none in time).
Sleep: kept awake with SetThreadExecutionState while this runs; power settings only recorded, never changed.
Writes evaluation/results/hailo_overnight_c.json every 5 minutes and at the end; 10 s log in work/hailo_overnight_c_health.csv.

12-03 (card detector v2 on the chip, tools/run_burnin_1203.ps1): with ROBINSAVE_CARD_MODEL=v2 in the environment the
station reads cards with v2 on the chip child. --card-scenes N: the station counts N frames with raised cards instead of
the screenshot (the held-out public photos of card_v2_bench.py at 1920 px, or our cards on a plain frame if none can be
had: make_scenes; images in work/burnin_scenes, never in git); --room-image-frames 5 makes each count read 5 frames like
the camera (each scene is listed 5 times, so one count sees one scene). Every count records its time, who found the people, who read the
cards (chip / CPU and why) and how many frames it read; the summary adds them for the rounds and the live count.

12-04 (Dolphin on the chip, tools/run_burnin_1204.ps1): with ROBINSAVE_DOLPHIN_ON_CHIP=1 in the environment the station's
FallbackEar hears Dolphin on the chip child. Every health poll now also records the host CPU % (system-wide, psutil, the
average since the last poll) and which Dolphin served; the summary adds host_cpu_pct and the station's 'dolphin' block.
"""
import argparse
import json
import statistics
import threading
import time
import traceback
from datetime import datetime, timedelta

import numpy as np

from hailo_harness import CLIPS, RES, ROOT, device_state, kernel_pnp_events, write, zh_clips
from hailo_meta import HOST_NOTE, meta
from hailo_overnight import keep_awake, power_settings
from hailo_server_c import CHIP_CAMERA, Station, turn

OUT = RES / 'hailo_overnight_c.json'
HEALTH_CSV = ROOT / 'work' / 'hailo_overnight_c_health.csv'
PERIOD_S = 20.0
FULL_SPEED_LAST_S = 30 * 60
HEALTH_EVERY_S = 10.0
SAVE_EVERY_S = 300.0
PORT = 8877
LIVE_EVERY_S = 1.5  # prototype/app.js startLive: a live count every 1.5 s during a call
CALL_S, BREAK_S, FINAL_BREAK_S = 600.0, 120.0, 60.0  # a 10-minute call, then 2 minutes between calls


def who(out):
    w = str(out.get('served_by') or out.get('error'))
    return 'chip' if CHIP_CAMERA in w else 'cpu (chip busy)' if 'busy' in w else 'cpu (chip failed)' if 'failed' in w else w[:40]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def make_scenes(n, image_frames):
    """Frames with raised cards for the station to count, at a webcam's 1920 px width, in work/burnin_scenes (never in
    git). First choice: the held-out public photos of people raising cards (card_v2_bench.py: licence-OK, kept in
    ../card-photos, downloaded from their source if missing). If none can be had: our cards pasted on a plain
    1920x1080 frame (no people: the chip does the same work, the count stays 0 by the person rule).
    Returns the comma list for --room-image (each frame image_frames times, so one count sees one scene) and the truth."""
    import random
    import cv2
    import room_bench
    out_dir = ROOT / 'work' / 'burnin_scenes'
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, notes = [], []
    try:
        import card_v2_bench as cb
        got, notes = cb.photos(json.loads(cb.MANIFEST.read_text(encoding='utf-8')), True)
        rows = [(r['file'], r['truth'], img) for r, img in got][:n]
    except Exception as exc:
        notes = [{'error': repr(exc)[:200]}]
    kind = 'held-out public photos with raised cards (card_v2_bench manifest)'
    if not rows:
        kind = 'our cards pasted on a plain frame (no photos here): load only, the person rule counts 0'
        rng = random.Random(1203)
        for i in range(n):
            img = np.clip(np.random.default_rng(i).normal(118, 18, (1080, 1920, 3)), 0, 255).astype(np.uint8)
            t = {c: 0 for c in ('red', 'yellow', 'green')}
            for _ in range(rng.randint(4, 12)):
                colour = rng.choice(list(t))
                if room_bench.paste(img, room_bench.render_card(colour, rng.randint(40, 110)), rng.uniform(80, 1840),
                                    rng.uniform(80, 700), rng.uniform(-25, 25), rng.uniform(0.7, 1.1)):
                    t[colour] += 1
            rows.append((f'synthetic_{i:02d}', t, img))
    paths, truth = [], []
    for i, (name, t, img) in enumerate(rows):
        h, w = img.shape[:2]
        if w != 1920:
            img = cv2.resize(img, (1920, round(h * 1920 / w)), interpolation=cv2.INTER_AREA if w > 1920 else cv2.INTER_CUBIC)
        p = out_dir / f'scene_{i:02d}.jpg'
        cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tofile(str(p))
        rel = str(p.relative_to(ROOT))
        paths += [rel] * max(1, image_frames)
        truth.append({'image': rel, 'source': name, 'size': f'{img.shape[1]}x{img.shape[0]}', **t})
    return ','.join(paths), {'kind': kind, 'scenes': len(rows), 'truth': truth, 'notes': notes[:10]}


class LiveCount(threading.Thread):
    """The kiosk's live count during a call (prototype/app.js startLive: every 1.5 s, skipped while one is running)."""

    def __init__(self, st):
        super().__init__(daemon=True)
        self.st, self.stop, self.by, self.errors = st, threading.Event(), {}, 0
        self.active = threading.Event()  # set during a call only, as the kiosk counts live only in a call
        self.secs, self.cards_by, self.frames = [], {}, {}  # every count's seconds, who read its cards, frames it read

    def run(self):
        while not self.stop.is_set():
            if not self.active.wait(0.5):
                continue
            t0 = time.monotonic()
            s, out = self.st.http('POST', '/api/room/count', b'{}', {'Content-Type': 'application/json'}, timeout=60)
            key = who(out)
            self.by[key] = self.by.get(key, 0) + 1
            self.errors += s != 200
            if s == 200:
                self.secs.append(round(time.monotonic() - t0, 3))
                c = str(out.get('cards_by', 'v1'))
                self.cards_by[c] = self.cards_by.get(c, 0) + 1
                self.frames[str(out.get('frames'))] = self.frames.get(str(out.get('frames')), 0) + 1
            self.stop.wait(max(0.0, LIVE_EVERY_S - (time.monotonic() - t0)))

    def report(self):
        return {'served_by': dict(self.by), 'errors': self.errors, 'cards_by': dict(self.cards_by),
                'frames_per_count': dict(self.frames), 'counts': len(self.secs),
                'count_s_median': round(statistics.median(self.secs), 3) if self.secs else None,
                'count_s_p95': pct(self.secs, 0.95), 'count_s_max': max(self.secs) if self.secs else None,
                'counts_over_1_5_s': sum(1 for x in self.secs if x > 1.5)}


class Burn:
    def __init__(self, st, end_at):
        self.st, self.end_at = st, end_at
        self.full_from = end_at - timedelta(seconds=FULL_SPEED_LAST_S)
        self.clips = zh_clips()
        self.wavs = {c['id']: (CLIPS / (c['id'] + '.wav')).read_bytes() for c in self.clips}
        self.rounds, self.health_log, self.events = [], [], []
        self.last_health = 0.0
        self.state = None
        self.in_call, self.breaks = True, 0

    def poll_health(self, force=False):
        if not force and time.monotonic() - self.last_health < HEALTH_EVERY_S:
            return
        self.last_health = time.monotonic()
        try:
            import psutil
            cpu_pct = psutil.cpu_percent(None)  # system-wide, averaged since the last poll (the first one since import: 0)
        except Exception:
            cpu_pct = None
        h = self.st.health()
        chip, watch = h.get('chip') or {}, h.get('chip_watch') or {}
        fb = chip.get('fallback') or {}
        row = {'at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'serving': chip.get('serving'), 'now_c': watch.get('now_c'),
               'hot': watch.get('hot_now'), 'recoveries': fb.get('recoveries'), 'gave_up': fb.get('gave_up'),
               'restarting': fb.get('restarting'), 'heartbeat_found_dead': watch.get('heartbeat_found_dead'),
               'known_answer_ok': watch.get('known_answer_ok'), 'pid': (chip.get('process') or {}).get('pid'), 'in_call': self.in_call,
               'watch_readings': watch.get('readings'), 'cards_on_chip': (chip.get('process') or {}).get('cards_on_chip'),
               'host_cpu_pct': cpu_pct if self.health_log else None,
               'dolphin_served': ((h.get('dolphin') or {}).get('served')), 'dolphin_on_chip': (chip.get('process') or {}).get('dolphin_on_chip')}
        self.health_log.append(row)
        with HEALTH_CSV.open('a', encoding='utf-8') as f:
            f.write(','.join(str(row.get(k, '')) for k in ('at', 'serving', 'now_c', 'hot', 'recoveries', 'restarting', 'heartbeat_found_dead', 'known_answer_ok', 'pid', 'in_call', 'watch_readings')) + '\n')
        s = {'on_chip': row['serving'] == 'UGen300', 'recoveries': row['recoveries'] or 0, 'gave_up': bool(row['gave_up'])}
        if self.state is not None:
            if self.state['on_chip'] and not s['on_chip']:
                self.events.append({'at': row['at'], 'event': 'chip lost', 'why': fb.get('last_failure')})
            if s['recoveries'] > self.state['recoveries']:
                self.events.append({'at': row['at'], 'event': 'chip back', 'recovery_s': fb.get('last_recovery_s')})
            if s['gave_up'] and not self.state['gave_up']:
                self.events.append({'at': row['at'], 'event': 'gave up: staying on the CPU'})
        self.state = s
        self.last_full_health = h

    def one_round(self, n):
        c = self.clips[n % len(self.clips)]
        r = {'n': n, 'at': datetime.now().strftime('%H:%M:%S'), 'full_speed': datetime.now() >= self.full_from, 'clip': c['id']}
        box = {}
        turn(self.st, self.wavs[c['id']], box, time.perf_counter())
        r.update({k: box.get(k) for k in ('answered', 'turn_s', 'stt_s', 'stt_status', 'intent_status', 'intent', 'ears_gap', 'ears_disagree')})
        r['second_ear_in_time'] = box.get('second_ear') is not None
        t0 = time.perf_counter()
        s, out = self.st.http('POST', '/api/room/count', b'{}', {'Content-Type': 'application/json'}, timeout=60)
        r['count_s'] = round(time.perf_counter() - t0, 3)
        r['count_by'] = who(out)
        r['count_status'] = s
        r['cards_by'], r['frames'] = out.get('cards_by', 'v1'), out.get('frames')
        return r

    def summary(self):
        rs = self.rounds
        turns = sorted(r['turn_s'] for r in rs if r.get('turn_s') is not None)
        temps = [t['now_c'] for t in self.health_log if t.get('now_c') is not None]
        in_time = [r for r in rs if r.get('second_ear_in_time')]
        curve, bucket = [], None
        for t in self.health_log:  # one point every 5 minutes: the highest reading in that window
            if t.get('now_c') is None:
                continue
            key = t['at'][:15] + str(int(t['at'][15]) // 5 * 5)
            if bucket and bucket['at'] == key:
                bucket['max_c'] = max(bucket['max_c'], t['now_c'])
            else:
                bucket = {'at': key, 'max_c': t['now_c']}
                curve.append(bucket)
        h = getattr(self, 'last_full_health', {}) or {}
        fb = (h.get('chip') or {}).get('fallback') or {}
        back = [e['recovery_s'] for e in self.events if e['event'] == 'chip back' and e.get('recovery_s') is not None]
        cpu_in_call = [t['host_cpu_pct'] for t in self.health_log if t.get('host_cpu_pct') is not None and t.get('in_call')]
        cpu_all = [t['host_cpu_pct'] for t in self.health_log if t.get('host_cpu_pct') is not None]
        return {
            'host_cpu_pct': {'mean': round(statistics.mean(cpu_all), 1) if cpu_all else None,
                             'in_call_mean': round(statistics.mean(cpu_in_call), 1) if cpu_in_call else None,
                             'in_call_p95': pct(cpu_in_call, 0.95), 'max': max(cpu_all) if cpu_all else None, 'readings': len(cpu_all),
                             'note': 'system-wide, psutil, the average over each 10 s health poll'},
            'dolphin': h.get('dolphin'), 'fallback_ear': h.get('fallback_ear'),
            'readings_with_dolphin_on_chip': sum(1 for t in self.health_log if t.get('dolphin_on_chip')),
            'rounds': len(rs), 'full_speed_rounds': sum(1 for r in rs if r.get('full_speed')),
            'turns_not_answered': sum(1 for r in rs if not r.get('answered')),
            'disconnects': sum(1 for e in self.events if e['event'] == 'chip lost'), 'recoveries': len(back),
            'recovery_s_max': max(back) if back else None, 'gave_up': fb.get('gave_up'), 'hedged': fb.get('hedged'),
            'heartbeat_found_dead': (h.get('chip_watch') or {}).get('heartbeat_found_dead'),
            'turn_s_median': round(statistics.median(turns), 2) if turns else None,
            'turn_s_p95': turns[min(len(turns) - 1, int(round(0.95 * (len(turns) - 1))))] if turns else None,
            'turn_s_max': turns[-1] if turns else None, 'turns_over_4_s': sum(1 for t in turns if t > 4),
            'second_ear': {'in_time': len(in_time), 'of_rounds': len(rs),
                           'agree_within_0.2': sum(1 for r in in_time if r.get('ears_gap') is not None and r['ears_gap'] <= 0.2),
                           'disagree_over_0.2': sum(1 for r in in_time if r.get('ears_gap') is not None and r['ears_gap'] > 0.2),
                           'station_counters': h.get('ears')},
            'count_by': {k: sum(1 for r in rs if r.get('count_by') == k) for k in sorted({str(r.get('count_by')) for r in rs})},
            'count_s_median': round(statistics.median([r['count_s'] for r in rs]), 3) if rs else None,
            'count_s_p95': pct([r['count_s'] for r in rs], 0.95), 'count_s_max': max([r['count_s'] for r in rs]) if rs else None,
            'cards_by': {k: sum(1 for r in rs if str(r.get('cards_by')) == k) for k in sorted({str(r.get('cards_by')) for r in rs})},
            'chip_child_pids': sorted({t['pid'] for t in self.health_log if t.get('pid')}),
            'readings_with_cards_on_chip': sum(1 for t in self.health_log if t.get('cards_on_chip')),
            'room_cards_now': h.get('room_cards'),
            'temperature_c': {'max': max(temps) if temps else None, 'mean': round(statistics.mean(temps), 1) if temps else None,
                              'readings': len(temps), 'hot_readings': sum(1 for t in self.health_log if t.get('hot'))},
            'temperature_curve_5min': curve, 'calls_breaks': {'call_s': CALL_S, 'break_s': BREAK_S, 'breaks': self.breaks},
            'station_temperature_readings': {'watch_readings_now': (h.get('chip_watch') or {}).get('readings'),
                                             'note': 'd917123: ChipWatch reads every 10 s, in a call too (before: only after 5 s without a chip call)'},
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--until', help='"YYYY-MM-DD HH:MM" local time')
    ap.add_argument('--minutes', type=float)
    ap.add_argument('--out', default=None)
    ap.add_argument('--room-image', default=None, help='comma list for server.py --room-image (default: the group photo)')
    ap.add_argument('--room-image-frames', type=int, default=1, help='still images a count reads (5 = as the camera)')
    ap.add_argument('--card-scenes', type=int, default=0, help='count N scenes with our cards pasted in (overrides --room-image)')
    args = ap.parse_args()
    global OUT
    if args.out:
        OUT = ROOT / args.out
    end_at = datetime.strptime(args.until, '%Y-%m-%d %H:%M') if args.until else datetime.now() + timedelta(minutes=args.minutes or 480)
    override = ROOT / 'work' / 'overnight_c_until.txt'  # 12-01: the burn was extended to 12:00 after it was queued
    if args.until and override.exists():
        end_at = datetime.strptime(override.read_text(encoding='utf-8').strip(), '%Y-%m-%d %H:%M')
    HEALTH_CSV.write_text('at,serving,now_c,hot,recoveries,restarting,heartbeat_found_dead,known_answer_ok,pid,in_call,watch_readings\n', encoding='utf-8')
    report = {'meta': meta(), 'what': 'split C through server.py itself, burnt in at hailo_overnight.py\'s pace (run 10.5)',
              'planned_end': end_at.strftime('%Y-%m-%d %H:%M'), 'period_s': PERIOD_S, 'full_speed_last_min': FULL_SPEED_LAST_S // 60,
              'power_settings_unchanged': power_settings(),
              'keep_awake': 'SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) while this runs; display may turn off',
              'host_note': HOST_NOTE + '; USB-C gives 1.5 A', 'errors': []}
    import os
    report['card_model'] = os.environ.get('ROBINSAVE_CARD_MODEL', 'v2')
    # the variable as it was set; unset means the default (on when planb_hef/dolphin_base_q2 is there). What the
    # station really used is in health_at_start (chip/process/dolphin_on_chip).
    report['dolphin_on_chip_switch'] = os.environ.get('ROBINSAVE_DOLPHIN_ON_CHIP', 'unset (default: on when the pack is there)')
    room_image = args.room_image
    if args.card_scenes:
        room_image, report['card_scenes'] = make_scenes(args.card_scenes, args.room_image_frames)
    report['room_image_frames'] = args.room_image_frames
    write(OUT, report)
    keep_awake(True)
    t_start = time.time()
    log = open(ROOT / 'work' / f'server_c_{PORT}.log', 'w', encoding='utf-8')
    st = Station(PORT, log, test_restarts=False, room_image=room_image, image_frames=args.room_image_frames)
    # the burn runs the station's own restart limit (3 in 10 min), not the kill test's 50
    report['command'] = ' '.join(st.cmd[2:])
    b = None
    try:
        on = st.wait(st.on_chip, 600)
        report['start'] = {'launch_to_on_chip_s': round(time.perf_counter() - st.t_launch, 1) if on is not None else None,
                           'child_start_s': (st.chip().get('process') or {}).get('start_s')}
        if on is None:
            raise RuntimeError('the station never served from the chip')
        b = Burn(st, end_at)
        live = LiveCount(st)
        live.start()
        b.poll_health(force=True)
        report['health_at_start'] = b.last_full_health
        write(OUT, report)
        print('start', report['start'], flush=True)
        n, last_save = 0, time.monotonic()
        call_started = time.monotonic()
        live.active.set()
        b.in_call = True
        while datetime.now() < end_at:
            if datetime.now() < b.full_from and time.monotonic() - call_started >= CALL_S:
                # between calls: no live count, no turns; the chip idles and the station's ChipWatch reads its temperature
                live.active.clear()
                b.in_call = False
                b.breaks += 1
                t_break = time.monotonic()
                while time.monotonic() - t_break < BREAK_S and datetime.now() < b.full_from:
                    time.sleep(0.5)
                    b.poll_health()
                call_started = time.monotonic()
                live.active.set()
                b.in_call = True
            if datetime.now() >= b.full_from:
                live.active.set()
                b.in_call = True
            t_round = time.monotonic()
            if st.proc.poll() is not None:
                raise RuntimeError(f'server.py ended by itself (exit {st.proc.returncode})')
            try:
                b.rounds.append(b.one_round(n))
            except Exception as exc:
                b.rounds.append({'n': n, 'at': datetime.now().strftime('%H:%M:%S'), 'round_error': repr(exc)[:200], 'full_speed': False})
            n += 1
            b.poll_health()
            if time.monotonic() - last_save > SAVE_EVERY_S:
                report['summary'], report['events'] = b.summary(), b.events
                report['live_count_every_1_5_s'] = live.report()
                write(OUT, report)
                last_save = time.monotonic()
            if datetime.now() < b.full_from:
                while time.monotonic() - t_round < PERIOD_S and datetime.now() < end_at:
                    time.sleep(0.5)
                    b.poll_health()
    except Exception as exc:
        report['errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1500:]})
        print('error', repr(exc), flush=True)
    finally:
        if b is not None:
            live.active.clear()
            b.in_call = False
            t_cool = time.monotonic()  # one last break: the temperature right after the full-speed half hour
            while time.monotonic() - t_cool < FINAL_BREAK_S and st.proc.poll() is None:
                time.sleep(0.5)
                b.poll_health()
            live.stop.set()
            live.join(70)
            b.poll_health(force=True)
            report['summary'], report['events'] = b.summary(), b.events
            report['live_count_every_1_5_s'] = live.report()
            report['health_at_end'] = b.last_full_health
            report['rounds_compact_columns'] = ['at', 'turn_s', 'stt_s', 'answered', 'second_ear_in_time', 'ears_gap', 'count_by', 'count_s', 'full_speed', 'cards_by', 'frames']
            report['rounds_compact'] = [[r.get('at'), r.get('turn_s'), r.get('stt_s'), int(bool(r.get('answered'))), int(bool(r.get('second_ear_in_time'))),
                                         r.get('ears_gap'), r.get('count_by'), r.get('count_s'), int(bool(r.get('full_speed'))), r.get('cards_by'), r.get('frames')] for r in b.rounds]
            report['round_problems'] = [r for r in b.rounds if not r.get('answered') or 'round_error' in r or r.get('count_status') != 200][:50]
        report['close'] = {'server_exit_code': st.close()}
        keep_awake(False)
        log.close()
        report['ended'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        time.sleep(3)
        report['device_end'] = device_state()
        report['kernel_pnp_all_for_stick'] = kernel_pnp_events(t_start, ids=None)
        write(OUT, report)
        print('Wrote', OUT, json.dumps(report.get('summary', {}), ensure_ascii=False)[:500], flush=True)


if __name__ == '__main__':
    main()
