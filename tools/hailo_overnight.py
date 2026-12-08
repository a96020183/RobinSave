"""Run 8.4: burn the station in overnight, the chip in its throw-away child process (ROBINSAVE_CHIP_PROCESS=1).

    python tools/hailo_overnight.py --until "2026-11-30 11:30"        # paced rounds, the last 30 min at full speed
    python tools/hailo_overnight.py --hours 8

The station as server.py builds it (no measurement overrides): load_backend('auto', chip_camera=True), ChipWatch, and
the room camera as FallbackDetector(ChipDetector, CPU detector). One round = one Mandarin clip from evaluation/clips
heard, its transcript labelled, and one card count of docs/group_tv_room_count.jpg (people once, cards in 5 frames, as
RoomCounter.count). A round starts every 20 s (the rest of the 20 s is the pause of a real session); in the last 30
minutes rounds run back to back. Every 10 s the chip temperature is read through the station's own thermal() call
(between rounds, also at full speed). Every failure, restart, hedge and recovery time is kept.
Sleep: the system is kept awake with SetThreadExecutionState (display may still turn off) for as long as this runs;
the stored power settings are only recorded, never changed, so nothing needs undoing afterwards.
Writes evaluation/results/hailo_overnight.json every 5 minutes and at the end; the full 10 s temperature log goes to
work/hailo_overnight_temps.csv. Ends with a normal release and the Kernel-PnP export for VID_0B05&PID_1D6F.
"""
import argparse
import ctypes
import json
import os
import statistics
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta

from hailo_harness import CLIPS, RES, ROOT, device_state, kernel_pnp_events, write, zh_clips
from hailo_meta import HOST_NOTE, meta

OUT = RES / 'hailo_overnight.json'
TEMPS = ROOT / 'work' / 'hailo_overnight_temps.csv'
FRAME = ROOT / 'docs' / 'group_tv_room_count.jpg'
PERIOD_S = 20.0
FULL_SPEED_LAST_S = 30 * 60
THERMAL_EVERY_S = 10.0
SAVE_EVERY_S = 300.0


def power_settings():
    out = {}
    for name, sub, setting in (('sleep_after_s', 'SUB_SLEEP', 'STANDBYIDLE'), ('hibernate_after_s', 'SUB_SLEEP', 'HIBERNATEIDLE'),
                               ('display_off_after_s', 'SUB_VIDEO', 'VIDEOIDLE')):
        try:
            txt = subprocess.run(['powercfg', '/query', 'SCHEME_CURRENT', sub, setting], capture_output=True, text=True,
                                 encoding='mbcs', errors='replace', timeout=20).stdout
            vals = [int(ln.split(':')[-1].strip(), 16) for ln in txt.splitlines() if '0x' in ln.split(':')[-1]]
            out[name] = {'ac': vals[-2], 'dc': vals[-1]} if len(vals) >= 2 else txt[-200:]
        except Exception as exc:
            out[name] = repr(exc)[:120]
    return out


def keep_awake(on):
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    if sys.platform == 'win32':
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


class Burn:
    def __init__(self, end_at):
        from backends import load_backend, room
        from backends.chip_process import ChipDetector, ChipWatch
        from backends.common import decode_audio
        self.room = room
        self.end_at = end_at
        self.full_from = end_at - timedelta(seconds=FULL_SPEED_LAST_S)
        t = time.perf_counter()
        self.fb = load_backend('auto', threads=2, chip_camera=True)
        self.start_s = round(time.perf_counter() - t, 1)
        self.watch = ChipWatch(self.fb)
        self.cam = room.FallbackDetector(ChipDetector(self.fb, self.watch), room.CpuPersonDetector())
        self.frame = room.imread(FRAME)
        self.clips = zh_clips()
        self.audio = {c['id']: decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()) for c in self.clips}
        self.rounds, self.temps, self.events = [], [], []
        self.last_thermal = 0.0
        self.state = {'primary_failed': False, 'recoveries': 0}

    def thermal(self):
        """The station's own temperature call, logged every 10 s whatever the pace."""
        if time.monotonic() - self.last_thermal < THERMAL_EVERY_S:
            return
        self.last_thermal = time.monotonic()
        row = {'at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'serving': 'host CPU' if self.fb.primary_failed else 'UGen300',
               'watch_hot': self.watch.hot}
        if not self.fb.primary_failed:
            try:
                t = self.fb.primary.thermal()
                row.update({k: t.get(k) for k in ('ts0_c', 'ts1_c', 'max_c', 'throttling_on', 'throttling_error', 'temperature_error')})
            except Exception as exc:
                row['error'] = repr(exc)[:160]
        self.temps.append(row)
        with TEMPS.open('a', encoding='utf-8') as f:
            f.write(','.join(str(row.get(k, '')) for k in ('at', 'serving', 'max_c', 'ts0_c', 'ts1_c', 'watch_hot', 'throttling_on', 'error')) + '\n')

    def watch_state(self):
        """Note every change: chip lost, chip back (with its recovery time), gave up, hedges."""
        fb = self.fb
        if fb.primary_failed and not self.state['primary_failed']:
            self.events.append({'at': datetime.now().strftime('%H:%M:%S'), 'event': 'chip lost', 'why': fb.last_failure})
        if fb.recoveries > self.state['recoveries']:
            self.events.append({'at': datetime.now().strftime('%H:%M:%S'), 'event': 'chip back', 'recovery_s': fb.last_recovery_s})
        if getattr(fb, 'gave_up', False) and not self.state.get('gave_up'):
            self.events.append({'at': datetime.now().strftime('%H:%M:%S'), 'event': 'gave up: staying on the CPU'})
        self.state = {'primary_failed': fb.primary_failed, 'recoveries': fb.recoveries, 'gave_up': getattr(fb, 'gave_up', False)}

    def timed(self, fn):
        t = time.perf_counter()
        try:
            return fn(), round(time.perf_counter() - t, 3), None
        except Exception as exc:
            return None, round(time.perf_counter() - t, 3), repr(exc)[:160]

    def one_round(self, n):
        c = self.clips[n % len(self.clips)]
        r = {'n': n, 'at': datetime.now().strftime('%H:%M:%S'), 'full_speed': datetime.now() >= self.full_from}
        heard, r['stt_s'], err = self.timed(lambda: self.fb.transcribe_samples(self.audio[c['id']], 'zh'))
        r['stt_by'] = (heard or {}).get('backend')
        if err:
            r['stt_error'] = err
        text = (heard or {}).get('text') or c['text']
        lab, r['intent_s'], err = self.timed(lambda: self.fb.intent(text))
        r['intent_by'] = (lab or {}).get('backend')
        if err:
            r['intent_error'] = err
        def count():
            people = self.room.people_in(self.frame, self.cam)
            served = self.cam.served
            self.room.median_counts([self.room.count_frame(self.frame, self.cam, None, people) for _ in range(5)])
            return served
        served, r['count_s'], err = self.timed(count)
        r['count_by'] = 'chip' if served and 'UGen300' in served and 'busy' not in served and 'failed' not in served else 'cpu'
        if err:
            r['count_error'] = err
        r['turn_s'] = round(r['stt_s'] + r['intent_s'], 3)
        return r

    def summary(self):
        rs = self.rounds
        temps = [t['max_c'] for t in self.temps if t.get('max_c') is not None]
        lost = [e for e in self.events if e['event'] == 'chip lost']
        back = [e['recovery_s'] for e in self.events if e['event'] == 'chip back' and e.get('recovery_s') is not None]
        curve, bucket = [], None
        for t in self.temps:  # one point every 5 minutes: the highest reading in that window
            key = t['at'][:15] + str(int(t['at'][15]) // 5 * 5)
            if t.get('max_c') is None:
                continue
            if bucket and bucket['at'] == key:
                bucket['max_c'] = max(bucket['max_c'], t['max_c'])
            else:
                bucket = {'at': key, 'max_c': t['max_c']}
                curve.append(bucket)
        turns = sorted(r['turn_s'] for r in rs)
        fb = self.fb.health().get('fallback', {})
        return {
            'rounds': len(rs), 'full_speed_rounds': sum(r['full_speed'] for r in rs),
            'disconnects': len(lost), 'recoveries': len(back),
            'recovery_s_mean': round(statistics.mean(back), 1) if back else None, 'recovery_s_max': max(back) if back else None,
            'hedged': fb.get('hedged'), 'gave_up': fb.get('gave_up'), 'on_host_cpu': fb.get('on_host_cpu'),
            'answered_by': {k: {v: sum(1 for r in rs if r.get(k) == v) for v in sorted({str(r.get(k)) for r in rs})} for k in ('stt_by', 'intent_by', 'count_by')},
            'errors': {k: sum(1 for r in rs if k in r) for k in ('stt_error', 'intent_error', 'count_error')},
            'turn_s_median': round(statistics.median(turns), 2) if turns else None,
            'turn_s_p95': turns[min(len(turns) - 1, int(round(0.95 * (len(turns) - 1))))] if turns else None,
            'turn_s_max': turns[-1] if turns else None, 'turns_over_4_s': sum(1 for t in turns if t > 4),
            'temperature_c': {'max': max(temps) if temps else None, 'mean': round(statistics.mean(temps), 1) if temps else None,
                              'readings': len(temps), 'hot_threshold_c': self.watch.summary().get('hot_c'),
                              'readings_at_or_over_threshold': sum(1 for t in self.temps if t.get('watch_hot'))},
            'throttling': {'readings_on': sum(1 for t in self.temps if t.get('throttling_on')),
                           'readable': not any('not supported' in str(t.get('throttling_error')) for t in self.temps)},
            'temperature_curve_5min': curve,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--until', help='"YYYY-MM-DD HH:MM" local time')
    ap.add_argument('--hours', type=float)
    args = ap.parse_args()
    os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
    end_at = datetime.strptime(args.until, '%Y-%m-%d %H:%M') if args.until else datetime.now() + timedelta(hours=args.hours or 8)
    (ROOT / 'work').mkdir(exist_ok=True)
    TEMPS.write_text('at,serving,max_c,ts0_c,ts1_c,watch_hot,throttling_on,error\n', encoding='utf-8')
    report = {'meta': meta(), 'planned_end': end_at.strftime('%Y-%m-%d %H:%M'), 'period_s': PERIOD_S,
              'full_speed_last_min': FULL_SPEED_LAST_S // 60, 'power_settings_unchanged': power_settings(),
              'keep_awake': 'SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) while this runs; display may turn off',
              'host_note': HOST_NOTE + '; USB-C gives 1.5 A', 'errors': []}
    write(OUT, report)
    keep_awake(True)
    t_start = time.time()
    b = None
    try:
        b = Burn(end_at)
        report['start'] = {'load_backend_s': b.start_s, 'child': {k: b.fb.primary.info.get(k) for k in ('pid', 'start_s', 'llm_model', 'stt_model', 'camera')}}
        b.fb.health()
        t = time.perf_counter()
        while b.fb.spare is None and time.perf_counter() - t < 240:
            time.sleep(0.5)
        report['start']['spare_ready_after_s'] = round(time.perf_counter() - t, 1)
        write(OUT, report)
        n, last_save = 0, time.monotonic()
        while datetime.now() < end_at:
            t_round = time.monotonic()
            try:
                b.rounds.append(b.one_round(n))
            except Exception as exc:
                b.rounds.append({'n': n, 'at': datetime.now().strftime('%H:%M:%S'), 'round_error': repr(exc)[:200], 'turn_s': 0.0, 'full_speed': False})
            n += 1
            b.watch_state()
            b.thermal()
            if time.monotonic() - last_save > SAVE_EVERY_S:
                report['summary'] = b.summary()
                report['events'] = b.events
                write(OUT, report)
                last_save = time.monotonic()
            if datetime.now() < b.full_from:  # the pause of a real session, temperature still read every 10 s
                while time.monotonic() - t_round < PERIOD_S and datetime.now() < end_at:
                    time.sleep(0.5)
                    b.watch_state()
                    b.thermal()
    except Exception as exc:
        report['errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1500:]})
    finally:
        if b is not None:
            report['summary'] = b.summary()
            report['events'] = b.events
            report['watch'] = b.watch.summary()
            report['rounds_compact'] = [[r.get('at'), r.get('stt_by'), r.get('stt_s'), r.get('intent_by'), r.get('intent_s'), r.get('count_by'),
                                         r.get('count_s'), int(bool(r.get('full_speed')))] for r in b.rounds]
            report['rounds_compact_columns'] = ['at', 'stt_by', 'stt_s', 'intent_by', 'intent_s', 'count_by', 'count_s', 'full_speed']
            report['round_errors'] = [r for r in b.rounds if any(k in r for k in ('stt_error', 'intent_error', 'count_error', 'round_error'))][:50]
            b.watch.stop()
            t = time.perf_counter()
            b.fb.release()
            report['release_s'] = round(time.perf_counter() - t, 1)
        keep_awake(False)
        report['ended'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        time.sleep(3)
        report['device_end'] = device_state()
        report['kernel_pnp_1010'] = kernel_pnp_events(t_start, ids=(1010,))
        report['kernel_pnp_all_for_stick'] = kernel_pnp_events(t_start, ids=None)
        write(OUT, report)
        print('Wrote', OUT, json.dumps(report.get('summary', {}), ensure_ascii=False)[:400], flush=True)


if __name__ == '__main__':
    main()
