"""Rehearsal recorder (12-04): the team pulls and replugs the UGen300 during judge-mode runs; this only watches.
Polls the running station's /api/health every 0.5 s and writes each chip state change with its time, so nobody needs a
stopwatch. Per pull: seconds from 'unplugged' seen to 'restarting' (stick back in), from 'restarting' to 'up' (after the
replug), the station's own last_recovery_s, and who served the ear, Dolphin and the cards meanwhile.
  python tools/rehearsal_log.py --tag ux310uq          (Ctrl+C or --minutes to stop; result is written on every change)
Output: evaluation/results/rehearsal_unplug_<tag>.json. Nothing is changed in the station.

12-05c (hand-off 39): the chip fallback changed what /api/health says while the chip is down, tested with a stand-in
chip only. So each change now also records what the station says about itself (restarting, gave_up, process.alive,
process.loading, speech_on_chip, ears.on_chip, room_cards.on_chip_now, heartbeat_found_dead, usb_scan_found_pulled),
and every poll is checked for one answer contradicting another:
  * the chip is not 'up' and serving says UGen300, or speech_on_chip / ears.on_chip is true;
  * the chip is 'up' and process.alive is false;
  * the chip is down, nobody has given up, and restarting stays false for more than 2 s.
The file gets `contradictions` (must be empty), per pull the seconds until every model is back on the chip
(all_models_after_replug_s: up, process.loading false), and a `summary`: the states seen, the highest recoveries,
heartbeat_found_dead and usb_scan_found_pulled, the slowest health answer, and every answer that took over 1 s.

12-05: after_replug_s_median is the true median (the mean of the two middle values when the number of pulls is even).
Until then it was the upper of the two middle values: rehearsal_unplug_ux310uq_v6.json stores 10.6 s where the median of
its ten pulls is 10.5 s. That file is left as the notebook wrote it; the median of its pulls, by this rule, is in
rehearsal_unplug_ux310uq_v6_median.json:
  python tools/rehearsal_log.py --median-of evaluation/results/rehearsal_unplug_ux310uq_v6.json

12-07: --median-of takes several files and --out names the pooled file: the hand pulls of 12-06 on the notebook are in
five files (one per step of hand-off 39 and the filmed t3), and the README quotes their pooled median:
  python tools/rehearsal_log.py --out rehearsal_unplug_ux310uq_1206_pooled.json --median-of
      evaluation/results/rehearsal_unplug_ux310uq_v8_idle_pull.json evaluation/results/rehearsal_unplug_ux310uq_v8_turns.json
      evaluation/results/rehearsal_unplug_ux310uq_v8_stage.json evaluation/results/rehearsal_unplug_ux310uq_v9_quick_replug.json
      evaluation/results/rehearsal_unplug_ux310uq_v8_idle_pull_t3.json

12-06: fallback.state has a fourth word, 'gave_up' (down, the stick on USB, the restart loop stopped; until then such a
chip said 'restarting' with restarting: false). It is not a contradiction; 'gave_up' next to gave_up: false or
restarting: true is. A stick pulled after giving up says 'unplugged' and, plugged back, 'gave_up' for a moment before
'restarting': either word after 'unplugged' is the replug."""
import argparse
import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLOW_S = 1.0            # a health answer slower than this is listed (until 12-05c a poll could wait 15 s for a loading child)
NOT_RESTARTING_S = 2.0  # how long "down, not given up, restarting false" may last (the flag is set a moment after the failure)
KEY = ('state', 'serving', 'dolphin', 'restarting', 'gave_up', 'process_alive', 'process_loading', 'speech_on_chip',
       'ears_on_chip', 'cards_on_chip_now')   # a change in any of these is a new event


def median(xs):
    """The median: the middle value, or the mean of the two middle values when there is an even number of them."""
    s = sorted(xs)
    if not s:
        return None
    n = len(s)
    return s[n // 2] if n % 2 else round((s[n // 2 - 1] + s[n // 2]) / 2, 3)


def median_of(path):
    """Write <file>_median.json next to a stored rehearsal file: its pulls' seconds and their median by median()."""
    path = Path(path)
    d = json.loads(path.read_text(encoding='utf-8'))
    secs = [p['after_replug_s'] for p in d['pulls'] if p.get('after_replug_s') is not None]
    out = {'what': 'median of after_replug_s over the pulls of a stored rehearsal file (tools/rehearsal_log.py --median-of)',
           'source': path.name, 'rule': 'mean of the two middle values when the number of pulls is even',
           'stored_after_replug_s_median': d.get('after_replug_s_median'),
           'stored_rule': 'upper of the two middle values (tools/rehearsal_log.py before 2026-12-05)',
           'after_replug_s': secs, 'n': len(secs), 'after_replug_s_median': median(secs)}
    dest = path.with_name(path.stem + '_median.json')
    with open(dest, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return dest, out


def pooled_median(paths, dest):
    """Write dest (a name in evaluation/results, or a path): the pulls of several stored rehearsal files together, each
    file's seconds kept apart, and the median, lowest and highest of all of them (after_replug_s, and the seconds until
    every model was back, all_models_after_replug_s)."""
    files, secs, models = [], [], []
    for path in map(Path, paths):
        d = json.loads(path.read_text(encoding='utf-8'))
        s = [p['after_replug_s'] for p in d['pulls'] if p.get('after_replug_s') is not None]
        m = [p['all_models_after_replug_s'] for p in d['pulls'] if p.get('all_models_after_replug_s') is not None]
        files.append({'file': path.name, 'note': d.get('note'), 'after_replug_s': s, 'all_models_after_replug_s': m,
                      'contradictions': len(d.get('contradictions') or []),
                      'gave_up_seen': (d.get('summary') or {}).get('gave_up_seen')})
        secs += s
        models += m
    out = {'what': 'after_replug_s of several stored rehearsal files together (tools/rehearsal_log.py --median-of with --out)',
           'rule': 'mean of the two middle values when the number of pulls is even',
           'measured_from': 'rehearsal_log first seeing the station say restarting after a pull (the station saw the stick back on USB)',
           'files': files, 'n': len(secs), 'after_replug_s_median': median(secs),
           'after_replug_s_min': min(secs) if secs else None, 'after_replug_s_max': max(secs) if secs else None,
           'all_models_after_replug_s_median': median(models),
           'all_models_after_replug_s_max': max(models) if models else None,
           'contradictions': sum(f['contradictions'] for f in files),
           'gave_up_seen': any(f['gave_up_seen'] for f in files)}
    dest = Path(dest)
    if dest.parent == Path('.'):
        dest = ROOT / 'evaluation/results' / dest
    with open(dest, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return dest, out


def health(url):
    with urllib.request.urlopen(url, timeout=2) as r:
        return json.loads(r.read().decode('utf-8'))


def snap(h):
    c = h.get('chip') or {}
    fb = c.get('fallback') or h.get('fallback') or {}
    proc, watched, ears = c.get('process') or {}, h.get('chip_watch') or {}, h.get('ears') or {}
    cards = h.get('room_cards') or h.get('cards') or {}
    return {'state': fb.get('state'), 'serving': c.get('serving') or h.get('serving'),
            'last_recovery_s': fb.get('last_recovery_s'), 'recoveries': fb.get('recoveries'),
            'job_where': h.get('job_where'), 'job_ms': h.get('job_ms'), 'host_cpu_pct': h.get('host_cpu_pct'),
            'dolphin': (h.get('dolphin') or {}).get('serving'),
            'cards_by': cards.get('counts_by'),
            # 12-05c: what the fallback says about itself
            'restarting': fb.get('restarting'), 'gave_up': fb.get('gave_up'), 'primary_failed': fb.get('primary_failed'),
            'last_failure': fb.get('last_failure'),
            'process_alive': proc.get('alive'), 'process_loading': proc.get('loading'), 'why_dead': proc.get('why_dead'),
            'speech_on_chip': c.get('speech_on_chip'), 'ears_on_chip': ears.get('on_chip'), 'ears_why_off': ears.get('why_off'),
            'cards_on_chip_now': cards.get('on_chip_now'),
            'heartbeat_found_dead': watched.get('heartbeat_found_dead'),
            'usb_scan_found_pulled': watched.get('usb_scan_found_pulled')}


def contradictions(s):
    """One answer of /api/health contradicting another in the same poll: [(kind, sentence)]. 'not restarting' counts
    only when it lasts (watch() waits NOT_RESTARTING_S before it reports it)."""
    out, state = [], s.get('state')
    if state is None:
        return out
    if state != 'up':
        if s.get('serving') == 'UGen300':
            out.append(('serving', f'serving says UGen300 while the chip is {state}'))
        if s.get('speech_on_chip') is True:
            out.append(('speech_on_chip', f'speech_on_chip is true while the chip is {state}'))
        if s.get('ears_on_chip') is True:
            out.append(('ears_on_chip', f'ears.on_chip is true while the chip is {state}'))
        if s.get('restarting') is False and not s.get('gave_up'):
            out.append(('not restarting', f'the chip is {state}, nobody gave up, and restarting is false'))
        if state == 'gave_up' and (s.get('gave_up') is False or s.get('restarting') is True):   # 12-06: the state's own word
            out.append(('gave up', f"the chip is 'gave_up' while gave_up is {s.get('gave_up')} and restarting is {s.get('restarting')}"))
    elif s.get('process_alive') is False:
        out.append(('process dead', "the chip is 'up' while process.alive is false"))
    return out


def pulls(events):
    out, cur = [], None
    for e in events:
        s = e['state']
        if s == 'unplugged' and cur is None:
            cur = {'unplugged_at': e['t']}
        elif s in ('restarting', 'gave_up') and cur is not None and 'replugged_at' not in cur:  # the stick is on USB again
            cur['replugged_at'] = e['t']
        elif s == 'up' and cur is not None:
            cur['up_at'] = e['t']
            cur['out_s'] = round(cur.get('replugged_at', e['t']) - cur['unplugged_at'], 1)
            cur['after_replug_s'] = round(e['t'] - cur.get('replugged_at', e['t']), 1) if 'replugged_at' in cur else None
            cur['off_chip_s_seen'] = round(e['t'] - cur['unplugged_at'], 1)
            cur['station_last_recovery_s'] = e['snap'].get('last_recovery_s')
            out.append(cur)
            cur = None
    for p in out:  # 12-05c: when every model was back (staged start: 'up' comes first, the other models after it)
        nxt = min((q['unplugged_at'] for q in out if q['unplugged_at'] > p['up_at']), default=float('inf'))
        ready = next((e for e in events if p['up_at'] <= e['t'] < nxt and e['state'] == 'up'
                      and e['snap'].get('process_loading') is False), None)
        p['all_models_at'] = ready['t'] if ready else None
        p['all_models_after_replug_s'] = round(ready['t'] - p['replugged_at'], 1) if ready and 'replugged_at' in p else None
        p['cards_on_chip_now_then'] = ready['snap'].get('cards_on_chip_now') if ready else None
    return out, cur


def summarise(events, polls, errors, slowest, slow, minutes):
    snaps = [e['snap'] for e in events]

    def top(key):
        vals = [s[key] for s in snaps if isinstance(s.get(key), (int, float)) and not isinstance(s.get(key), bool)]
        return max(vals) if vals else None
    return {'minutes': round(minutes, 1), 'polls': polls, 'poll_errors': errors,
            'states_seen': sorted({s['state'] for s in snaps if s.get('state')}),
            'recoveries_max': top('recoveries'), 'heartbeat_found_dead_max': top('heartbeat_found_dead'),
            'usb_scan_found_pulled_max': top('usb_scan_found_pulled'), 'gave_up_seen': any(s.get('gave_up') for s in snaps),
            'health_s_max': round(slowest, 2) if polls else None, 'health_answers_over_1_s': slow}


def watch(read, path, minutes, note=None, now=time.time, sleep=time.sleep,
          clock=lambda: datetime.now().strftime('%H:%M:%S'), say=print):
    """Poll read() (returns a health dict or raises) until the minutes are over or Ctrl+C; write path on every change."""
    events, last, t0, errors, polls = [], None, now(), 0, 0
    found, down_since, slowest, slow = [], None, 0.0, []

    def save():
        done, open_pull = pulls(events)
        out = {'what': 'judge-mode rehearsal: chip state changes while the team pulls and replugs the UGen300',
               'note': note, 'pulls': done, 'pull_in_progress': open_pull, 'n_pulls': len(done),
               'after_replug_s_median': median(p['after_replug_s'] for p in done if p['after_replug_s'] is not None), 'poll_errors': errors,
               'contradictions': found,
               'summary': summarise(events, polls, errors, slowest, slow, (now() - t0) / 60),
               'events': events}
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        return out

    try:
        while now() - t0 < minutes * 60:
            began = now()
            try:
                s = snap(read())
            except Exception:
                errors += 1
                sleep(0.5)
                continue
            took, t = now() - began, round(now() - t0, 2)
            polls += 1
            changed = False
            slowest = max(slowest, took)
            if took > SLOW_S:
                slow.append({'t': t, 'clock': clock(), 'secs': round(took, 2), 'state': s['state']})
                changed = True
            now_bad = contradictions(s)
            kinds = {kind for kind, _ in now_bad}
            down_since = (down_since if down_since is not None else t) if 'not restarting' in kinds else None
            for kind, sentence in now_bad:
                if kind == 'not restarting' and t - down_since <= NOT_RESTARTING_S:
                    continue
                if not any(c['open'] and c['kind'] == kind for c in found):
                    found.append({'t': t, 'clock': clock(), 'kind': kind, 'what': sentence, 'snap': s, 'open': True})
                    say('CONTRADICTION', sentence)
                    changed = True
            for c in found:   # one that has ended is closed, so it is reported again if it comes back
                if c['open'] and c['kind'] not in kinds:
                    c['open'], c['ended_t'], changed = False, t, True
            key = tuple(s.get(k) for k in KEY)
            if key != last:
                events.append({'t': t, 'clock': clock(), 'state': s['state'], 'snap': s})
                say(events[-1]['clock'], s['state'], s['serving'], 'dolphin:', s['dolphin'], 'restarting:', s['restarting'],
                    'alive:', s['process_alive'], 'loading:', s['process_loading'])
                last, changed = key, True
            if changed:
                save()
            sleep(0.5)
    except KeyboardInterrupt:
        pass
    return save()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='http://127.0.0.1:8873/api/health')
    ap.add_argument('--tag', default='ux310uq')
    ap.add_argument('--minutes', type=float, default=120)
    ap.add_argument('--note', default=None, help='one line about this run, kept in the file (which step; hand pull or software pull)')
    ap.add_argument('--median-of', default=None, nargs='+', metavar='FILE',
                    help="only write FILE_median.json: the median of a stored file's pulls (several files: --out, pooled)")
    ap.add_argument('--out', default=None, help='with --median-of: the pooled file of several stored files')
    a = ap.parse_args()
    if a.median_of and (a.out or len(a.median_of) > 1):
        if not a.out:
            ap.error('several files need --out')
        dest, out = pooled_median(a.median_of, a.out)
        print('saved', dest, '| pulls', out['n'], '| median', out['after_replug_s_median'],
              '| range', out['after_replug_s_min'], '-', out['after_replug_s_max'])
        return
    if a.median_of:
        dest, out = median_of(a.median_of[0])
        print('saved', dest, '| median', out['after_replug_s_median'], '| stored', out['stored_after_replug_s_median'])
        return
    path = ROOT / 'evaluation/results' / f'rehearsal_unplug_{a.tag}.json'
    print('watching', a.url, '->', path, flush=True)
    out = watch(lambda: health(a.url), path, a.minutes, note=a.note, say=lambda *x: print(*x, flush=True))
    print('saved', path, '| pulls', out['n_pulls'], '| contradictions', len(out['contradictions']),
          '| summary', json.dumps(out['summary'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
