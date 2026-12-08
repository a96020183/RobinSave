"""Run 4.2 and 4.6: all three models resident on one UGen300, called in turn for many rounds.

    python tools/hailo_soak.py --mode current    # 4.2: as the station runs today (see below)
    python tools/hailo_soak.py --mode serial     # 4.6: every chip call in one queue, one at a time

One round = one Mandarin clip heard on the Whisper-Small HEF, its transcript labelled by Qwen on the chip (the deployed
path: labeller + guards + YES/NO check), and one card count of docs/group_tv_room_count.jpg on YOLOX-Tiny (people once,
cards in 5 frames, as RoomCounter.count). Modes:
  current  the station's code as server.py wires it: the camera lock mode is chosen by room.overlap_check (server
           --camera-lock auto), and the count runs on its own thread while the clip is being heard, as a count during a
           vote can; a count refused because the device is busy is counted as busy, not as an error.
  serial   one thread, the camera on the shared lock: transcribe, then label, then count, never two calls at once.
Recorded per mode: errors per call, busy refusals, device-gone events, restarts (after 3 chip errors in a row the backend
is released normally and loaded again, once per error streak), the stick's Windows state before and after, and the
Kernel-PnP events for VID_0B05&PID_1D6F during the run (1010 = the stick dropped off). Results merge into
evaluation/results/hailo_soak.json under the mode's name. Qwen stays on the chip even if its start-up gate fails
(tools/hailo_harness.py). The run ends with a normal release.
"""
import argparse
import statistics
import threading
import time
import traceback

from hailo_harness import CLIPS, RES, ROOT, chip_qwen, device_state, kernel_pnp_events, write, zh_clips
from hailo_meta import meta

OUT = RES / 'hailo_soak.json'
FRAME = ROOT / 'docs' / 'group_tv_room_count.jpg'


def stats(xs):
    if not xs:
        return None
    xs = sorted(xs)
    return {'n': len(xs), 'median_s': round(statistics.median(xs), 3), 'p95_s': round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3),
            'max_s': round(xs[-1], 3)}


class Soak:
    def __init__(self, mode, rounds):
        self.mode, self.rounds = mode, rounds
        self.lat = {'transcribe': [], 'intent': [], 'count': []}
        self.errors = {'transcribe': [], 'intent': [], 'count': []}
        self.busy = {'transcribe': 0, 'intent': 0, 'count': 0}
        self.restarts, self.streak, self.counts, self.labels = [], 0, [], {}
        self.be = self.det = None

    def load(self):
        from backends import room
        t = time.perf_counter()
        self.be = chip_qwen(warm_up=False)
        with self.be.device_call(10.0):  # YOLOX joins while no speech or classifier call runs, as server.py does
            self.det = room.HailoPersonDetector(backend=self.be)
        load = {'load_s': round(time.perf_counter() - t, 1), 'start_up_gate': self.be.gate, 'snapshots': sorted(self.be.snapshots),
                'llm_on_chip': self.be.llm is not None, 'stt_on_chip': self.be.stt is not None}
        if self.mode == 'current':
            from backends.common import decode_audio
            clip = ROOT / 'prototype' / 'assets' / 'audio' / 'zh_clinic_opening.mp3'
            speech = decode_audio(clip.read_bytes()) if clip.exists() else None
            load['camera_lock'] = room.overlap_check(self.be, self.det, speech=speech)
        else:
            self.det.lock_mode = 'shared'
            load['camera_lock'] = {'mode': 'shared', 'why': 'serial mode: one call at a time'}
        return load

    def release(self):
        if self.be is not None:
            self.be.release()  # also unconfigures the attached detector
        self.be = self.det = None

    def call(self, kind, fn):
        from backends import is_timeout
        t = time.perf_counter()
        try:
            out = fn()
            self.lat[kind].append(time.perf_counter() - t)
            self.streak = 0
            return out
        except Exception as exc:
            if is_timeout(exc):
                self.busy[kind] += 1
                return None
            self.errors[kind].append({'t': time.strftime('%H:%M:%S'), 'error': repr(exc)[:200]})
            self.streak += 1
            return None

    def count(self, frame):
        from backends import room
        people = room.people_in(frame, self.det)
        return room.median_counts([room.count_frame(frame, self.det, None, people) for _ in range(5)])

    def round(self, i, clip, samples, frame):
        if self.mode == 'serial':
            heard = self.call('transcribe', lambda: self.be.transcribe_samples(samples, 'zh'))
            text = (heard or {}).get('text') or clip['text']
            label = self.call('intent', lambda: self.be.intent(text))
            got = self.call('count', lambda: self.count(frame))
        else:
            box = {}
            th = threading.Thread(target=lambda: box.update(c=self.call('count', lambda: self.count(frame))), daemon=True)
            th.start()  # the count starts while the clip is being heard
            heard = self.call('transcribe', lambda: self.be.transcribe_samples(samples, 'zh'))
            text = (heard or {}).get('text') or clip['text']
            label = self.call('intent', lambda: self.be.intent(text))
            th.join(timeout=60)
            got = box.get('c')
        if got is not None:
            self.counts.append({k: got[k] for k in got if k not in ('ms_per_frame', 'frames')})
        if label is not None:
            self.labels.setdefault(clip['id'], set()).add(label['intent'])
        return heard, label, got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=('current', 'serial'), required=True)
    ap.add_argument('--rounds', type=int, default=100)
    args = ap.parse_args()
    from backends import room
    from backends.common import decode_audio
    import json
    report = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    run = report[args.mode] = {'meta': meta(), 'rounds_planned': args.rounds, 'device_before': device_state()}
    write(OUT, report)
    clips = zh_clips()
    audio = {c['id']: decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()) for c in clips}
    frame = room.imread(FRAME)
    s = Soak(args.mode, args.rounds)
    t_start, t0 = time.time(), time.perf_counter()
    done = 0
    try:
        run['load'] = s.load()
        write(OUT, report)
        for i in range(args.rounds):
            clip = clips[i % len(clips)]
            s.round(i, clip, audio[clip['id']], frame)
            done = i + 1
            if s.streak >= 3:  # the chip keeps failing: a normal release and a fresh load, as an operator would restart the station
                when = time.strftime('%H:%M:%S')
                s.release()
                try:
                    s.load()
                    s.restarts.append({'t': when, 'after_round': done, 'reload': 'ok'})
                    s.streak = 0
                except Exception as exc:
                    s.restarts.append({'t': when, 'after_round': done, 'reload': repr(exc)[:200]})
                    run['stopped'] = f'reload failed after round {done}'
                    break
            if done % 10 == 0:
                print(args.mode, done, 'rounds', {k: len(v) for k, v in s.errors.items()}, flush=True)
                run['progress'] = {'rounds_done': done, 'errors': {k: len(v) for k, v in s.errors.items()}}
                write(OUT, report)
    except Exception as exc:
        run['fatal'] = {'after_round': done, 'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1200:]}
    finally:
        wall = time.perf_counter() - t0
        try:
            t = time.perf_counter()
            s.release()
            run['release_s'] = round(time.perf_counter() - t, 1)
        except Exception as exc:
            run['release_error'] = repr(exc)[:200]
        time.sleep(3)
        unstable = {k: sorted(v) for k, v in s.labels.items() if len(v) > 1}
        count_variants = {json.dumps(c, sort_keys=True) for c in s.counts}
        run.update({
            'rounds_done': done, 'wall_s': round(wall, 1),
            'latency': {k: stats(v) for k, v in s.lat.items()},
            'errors': {k: len(v) for k, v in s.errors.items()}, 'error_samples': {k: v[:5] for k, v in s.errors.items() if v},
            'busy_refusals': s.busy, 'restarts': s.restarts,
            'same_clip_different_label': unstable,
            'count_results_seen': [json.loads(c) for c in sorted(count_variants)][:10],
            'device_after': device_state(),
            'kernel_pnp_1010': kernel_pnp_events(t_start, ids=(1010,)),
            'kernel_pnp_all_for_stick': kernel_pnp_events(t_start, ids=None),
            'disconnects': None,
        })
        run['disconnects'] = len([e for e in run['kernel_pnp_1010'] if 'error' not in e])
        write(OUT, report)
        print('Wrote', OUT, args.mode, 'rounds', done, 'errors', run['errors'], 'disconnects', run['disconnects'], flush=True)


if __name__ == '__main__':
    main()
