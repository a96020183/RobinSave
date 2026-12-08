"""Run 9.2: one machine, three ways to split the work, each in a simulated 20-minute group session.

    python tools/hailo_three_arms.py --tune                 # pick the CPU thread counts first (arm A, short runs)
    python tools/hailo_three_arms.py --arm A|B|C [--minutes 20] [--limited]

Session: a round starts every 20 s. The elder speaks (a Mandarin clip from evaluation/clips, as long as the clip: the
station only records), then the station hears it and labels it; the rest of the 20 s is the pause of a real session.
All the time the camera counts cards on docs/group_tv_room_count.jpg as fast as it can (every frame: people found in
3 tiles, then the cards), on its own thread.
  A  all on the CPU: Paraformer ear + llama.cpp classifier + ONNX YOLOX counting; thread counts from --tune
  B  today's code: the chip child (ROBINSAVE_CHIP_PROCESS=1) holds Whisper-Small, Qwen and YOLOX; the warm CPU spare and
     hedging as load_backend builds them. Qwen is kept on the chip (ROBINSAVE_CHIP_FAKE=hailo_harness:chip_qwen): the
     station itself would move the classifier to the CPU after the chip's failed self-test
  S  B as shipped (added 11/30): the same child without the override, so the classifier is on the main CPU and the
     chip hears and counts; what the station does today with this chip
  C  judge B's split: Paraformer ear and the classifier on the CPU; the chip child holds YOLOX (continuous counting) and
     Whisper-Base HEF as a second ear that hears every reply at the same time as the CPU ear. A count that finds the
     chip busy (second ear running) is done on the CPU, as FallbackDetector does
Per arm: elder-finished-to-label time (median, p95, max, rounds over 4 s), camera frames per second overall / while
the elder speaks / while the station works, host CPU % (mean, peak, per phase), who served each count. C also: the two
ears' agreement, and the CPU ear's error rate when they agree vs disagree, over all 71 clips with their references.
--limited: the main process (and its child) pinned to logical cores 0 and 1, CPU models on 1-2 threads. On this
notebook 0 and 1 are the two threads of ONE physical core (found after the run), so this is a very tight CPU.
--cores 0,2: pinned to one thread on each of the two physical cores, the same model threads: a smaller CPU budget.
This notebook has only 4 logical cores, so the test plan's "4 threads on 4 cores" would limit nothing; neither setting
is an N150 (4 physical E-cores).
--tune --cores 0,2 (or --tune --limited): A's threads tuned for that pinning (TUNE_PINNED, cut short after
TUNE_BUDGET_S), saved as tuning_cores02 / tuning_cores01; then --arm A --cores 0,2 --tuned runs with them (key A_cores02_tuned).
--diag --cores 0,2: A for 8 rounds with the camera OFF (key diag_cores02), to tell whether the nonstop CPU counting is
what slows the pinned A down.
Results merge into evaluation/results/hailo_three_arms.json under the arm's name. i7-7500U notebook numbers.
"""
import argparse
import json
import os
import statistics
import threading
import time
import traceback

import psutil

from hailo_harness import CLIPS, HEF, RES, ROOT, write, zh_clips
from hailo_meta import meta

OUT = RES / 'hailo_three_arms.json'
FRAME = ROOT / 'docs' / 'group_tv_room_count.jpg'
PERIOD_S = 20.0
TUNE = [{'llm': 4, 'pf': 2, 'yolo': 2}, {'llm': 4, 'pf': 1, 'yolo': 1}, {'llm': 3, 'pf': 1, 'yolo': 2}, {'llm': 2, 'pf': 2, 'yolo': 2}]
LIMITED = {'llm': 2, 'pf': 1, 'yolo': 1}
# 11/30 night: A pinned to 2 logical cores with LIMITED took ~70 s a label (llama.cpp's 2 threads and the camera that
# never stops, on 2 cores). The test plan asks for A's threads tuned first, so pinned runs get their own short tuning.
TUNE_PINNED = [{'llm': 1, 'pf': 1, 'yolo': 1}, {'llm': 2, 'pf': 1, 'yolo': 1}, {'llm': 1, 'pf': 2, 'yolo': 1}]
TUNE_BUDGET_S = 240  # a pinned setting that has not finished its 8 rounds by then is cut short (it lost anyway)


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return {'n': len(xs), 'median': round(statistics.median(xs), 3), 'p95': round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3),
            'max': round(xs[-1], 3)}


class Phase:
    def __init__(self):
        self.now = 'idle'
        self.spans = {'speaking': 0.0, 'working': 0.0, 'idle': 0.0}
        self.t = time.perf_counter()

    def set(self, name):
        now = time.perf_counter()
        self.spans[self.now] += now - self.t
        self.now, self.t = name, now


class CpuSampler(threading.Thread):
    def __init__(self, phase):
        super().__init__(daemon=True)
        self.phase, self.samples, self.stop = phase, [], threading.Event()
        psutil.cpu_percent(None)

    def run(self):
        while not self.stop.wait(0.5):
            self.samples.append((self.phase.now, psutil.cpu_percent(None)))

    def summary(self):
        allv = [v for _, v in self.samples]
        out = {'mean_pct': round(statistics.mean(allv), 1) if allv else None, 'peak_pct': max(allv) if allv else None}
        for ph in ('speaking', 'working', 'idle'):
            v = [x for p, x in self.samples if p == ph]
            out[f'{ph}_mean_pct'] = round(statistics.mean(v), 1) if v else None
        return out


class Tagged:
    """A detector that remembers who served its last call (chip or CPU)."""

    def __init__(self, primary, spare=None, served_of=None):
        self.primary, self.spare, self.served_of, self.last = primary, spare, served_of, None

    def __call__(self, bgr):
        from backends.chip_process import ChipBusy
        if self.spare is None:
            out = self.primary(bgr)
            self.last = self.served_of() if self.served_of else 'cpu'
            return out
        try:  # arm C: the chip if its one call slot is free, else the CPU for this frame
            out = self.primary(bgr)
            self.last = 'chip'
            return out
        except ChipBusy:
            self.last = 'cpu (chip busy)'
        except Exception as exc:
            self.last = 'cpu (chip error)'
            self.error = repr(exc)[:160]
        return self.spare(bgr)


class Camera(threading.Thread):
    def __init__(self, detector, frame, phase, fps_cap=None):
        super().__init__(daemon=True)
        self.det, self.frame, self.phase = detector, frame, phase
        self.frames, self.errors, self.stop = [], 0, threading.Event()
        self.period = 1.0 / fps_cap if fps_cap else 0.0  # A' (12-01): counting capped at 3 frames a second

    def run(self):
        from backends import room
        while not self.stop.is_set():
            t0 = time.perf_counter()
            try:
                room.count_frame(self.frame, self.det)
                self.frames.append((self.phase.now, time.perf_counter() - t0, self.det.last))
            except Exception:
                self.errors += 1
                time.sleep(0.05)
            if self.period:
                self.stop.wait(max(0.0, t0 + self.period - time.perf_counter()))

    def summary(self, phase_spans, wall):
        out = {'frames': len(self.frames), 'fps_overall': round(len(self.frames) / wall, 2) if wall else None, 'errors': self.errors}
        for ph in ('speaking', 'working', 'idle'):
            n = sum(1 for p, _, _ in self.frames if p == ph)
            out[f'fps_while_{ph}'] = round(n / phase_spans[ph], 2) if phase_spans.get(ph) else None
        served = {}
        for _, _, s in self.frames:
            served[str(s)] = served.get(str(s), 0) + 1
        out['served_by'] = served
        out['frame_s'] = stats([s for _, s, _ in self.frames])
        return out


def _camera_child(stop, conn, threads, frame_path, root):
    """A' (12-01): the CPU counting in its own process (it inherits the parent's core pinning on Windows)."""
    import sys as _sys
    _sys.path.insert(0, root)
    from backends import room
    det = room.CpuPersonDetector(threads=threads)
    frame = room.imread(frame_path)
    conn.send(('ready', None))
    while not stop.is_set():
        t0 = time.perf_counter()
        try:
            room.count_frame(frame, det)
            conn.send(('f', time.perf_counter() - t0))
        except Exception as exc:
            conn.send(('e', repr(exc)[:120]))
            time.sleep(0.05)
    conn.send(('end', None))


class CameraProcess(threading.Thread):
    """Same reports as Camera; the counting runs in a spawned process, this thread only collects its frames."""

    def __init__(self, threads, frame_path, phase):
        import multiprocessing as mp
        super().__init__(daemon=True)
        self.phase, self.frames, self.errors, self.stop = phase, [], 0, threading.Event()
        ctx = mp.get_context('spawn')
        self.mp_stop = ctx.Event()
        self.conn, child = ctx.Pipe(duplex=False)
        self.proc = ctx.Process(target=_camera_child, args=(self.mp_stop, child, threads, str(frame_path), str(ROOT)), daemon=True)
        self.proc.start()
        child.close()
        if not self.conn.poll(180) or self.conn.recv()[0] != 'ready':
            raise RuntimeError('camera process did not start')

    def run(self):
        while not self.stop.is_set():
            if self.conn.poll(0.2):
                kind, v = self.conn.recv()
                if kind == 'f':
                    self.frames.append((self.phase.now, v, 'cpu (own process)'))
                elif kind == 'e':
                    self.errors += 1
        self.mp_stop.set()
        self.proc.join(15)

    summary = Camera.summary


def make_camera(arm, frame, phase):
    if getattr(arm, 'own_camera', None) is not None:  # 12-03 (tw_second_ear_arms.py --cards v2): the arm brings its own camera
        return arm.own_camera(phase)
    mode = getattr(arm, 'camera_mode', 'inproc')
    if mode == 'process':
        return CameraProcess(arm.cfg['yolo'], FRAME, phase)
    # kiosk (12-01): the kiosk's live count, one count every 1.5 s (prototype/app.js startLive); on the CPU a count finds
    # people once (3 YOLOX passes) and reads the cards, which is one count_frame here
    return Camera(arm.det, frame, phase, fps_cap={'rate3': 3, 'kiosk': 1 / 1.5}.get(mode))


class ArmA:
    def __init__(self, cfg, camera_mode='inproc'):
        from backends import room
        from backends.cpu import CpuBackend, ParaformerStt
        self.cfg, self.camera_mode = cfg, camera_mode
        self.ear = ParaformerStt(threads=cfg['pf'])
        self.cls = CpuBackend(threads=cfg['llm'], stt=False)
        self.det = Tagged(room.CpuPersonDetector(threads=cfg['yolo']))

    def turn(self, samples):
        heard = self.ear.transcribe_samples(samples, 'zh')
        lab = self.cls.intent(heard['text'] or '')
        return {'text': heard['text'], 'intent': lab['intent'], 'stt_by': 'cpu', 'intent_by': 'cpu'}

    def release(self):
        self.cls.release()


class ArmB:
    def __init__(self, cfg):
        os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
        os.environ['ROBINSAVE_CHIP_FAKE'] = 'hailo_harness:chip_qwen'
        from backends import load_backend, room
        from backends.chip_process import ChipDetector, ChipWatch
        self.fb = load_backend('auto', threads=cfg['llm'], chip_camera=True)
        self.watch = ChipWatch(self.fb)
        fd = room.FallbackDetector(ChipDetector(self.fb, self.watch), room.CpuPersonDetector(threads=cfg['yolo']))
        self.det = Tagged(fd, served_of=lambda: 'chip' if 'UGen300' in str(fd.served) and 'busy' not in str(fd.served) and 'failed' not in str(fd.served) else 'cpu')
        t = time.perf_counter()
        while self.fb.spare is None and time.perf_counter() - t < 240:
            time.sleep(0.5)

    def turn(self, samples):
        heard = self.fb.transcribe_samples(samples, 'zh')
        lab = self.fb.intent(heard['text'] or '')
        return {'text': heard['text'], 'intent': lab['intent'], 'stt_by': heard.get('backend'), 'intent_by': lab.get('backend')}

    def release(self):
        self.watch.stop()
        self.fb.release()


class ArmS(ArmB):
    """B as shipped: the same child, but no measurement override. The chip's failed self-test sends the classifier to the
    main process's CPU (NotOnChip), so the chip hears (Whisper-Small) and counts (YOLOX), the CPU labels."""

    def __init__(self, cfg):
        os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
        os.environ.pop('ROBINSAVE_CHIP_FAKE', None)
        from backends import load_backend, room
        from backends.chip_process import ChipDetector, ChipWatch
        self.fb = load_backend('auto', threads=cfg['llm'], chip_camera=True)
        self.watch = ChipWatch(self.fb)
        fd = room.FallbackDetector(ChipDetector(self.fb, self.watch), room.CpuPersonDetector(threads=cfg['yolo']))
        self.det = Tagged(fd, served_of=lambda: 'chip' if 'UGen300' in str(fd.served) and 'busy' not in str(fd.served) and 'failed' not in str(fd.served) else 'cpu')
        t = time.perf_counter()
        while self.fb.spare is None and time.perf_counter() - t < 240:
            time.sleep(0.5)


class ArmC:
    def __init__(self, cfg, ear='paraformer', ear_threads=None):
        os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
        os.environ.pop('ROBINSAVE_CHIP_FAKE', None)
        from backends import room
        from backends.chip_process import ChipProcess
        from backends.cpu import CpuBackend, ParaformerStt
        # the chip child: Whisper-Base as the second ear, no LLM on the chip (a missing HEF sends the classifier off the
        # chip at start-up), YOLOX for the camera
        self.chip = ChipProcess({'stt_hef': str(HEF / 'Whisper-Base.hef'), 'llm_hef': str(HEF / 'no-llm-on-the-chip.hef')}, camera=True)
        if ear == 'paraformer' and ear_threads is None:
            self.ear = ParaformerStt(threads=cfg['pf'])  # 11-30 runs: the tuned thread count
        elif ear == 'paraformer':
            self.ear = ParaformerStt(threads=ear_threads)
        else:  # run 11.3 (12-01): the product's Mandarin + Taiwanese ears
            from backends.cpu import SherpaEar
            self.ear = SherpaEar(ear, threads=ear_threads or 4)
        self.ear_kind, self.ear_threads = ear, ear_threads
        self.cls = CpuBackend(threads=cfg['llm'], stt=False)
        self.det = Tagged(self.chip.detect, room.CpuPersonDetector(threads=cfg['yolo']))

    def second_ear(self, samples, box):
        t = time.perf_counter()
        try:
            r = self.chip.transcribe_samples(samples, 'zh')
            box.update(text=r.get('text'), by=r.get('backend'))
        except Exception as exc:
            box['error'] = repr(exc)[:160]
        box['s'] = time.perf_counter() - t

    def turn(self, samples):
        box, t0 = {}, time.perf_counter()
        th = threading.Thread(target=self.second_ear, args=(samples, box), daemon=True)
        th.start()  # both ears hear the reply at the same time
        heard = self.ear.transcribe_samples(samples, 'zh')
        lab = self.cls.intent(heard['text'] or '')
        t_label = time.perf_counter() - t0
        th.join(20)
        return {'text': heard['text'], 'intent': lab['intent'], 'stt_by': 'cpu', 'intent_by': 'cpu', 'ear_s': round(heard.get('elapsed_ms', 0) / 1000, 3),
                'second_text': box.get('text'),
                'second_by': box.get('by'), 'second_error': box.get('error'), 'second_s': round(box.get('s', 0), 3),
                'label_with_second_ear_s': round(max(t_label, box.get('s', 0)), 3)}

    def release(self):
        self.chip.release()
        self.cls.release()


def session(arm, minutes, clips, audio, paced=True):
    from backends import room
    phase = Phase()
    frame = room.imread(FRAME)
    cam, cpu = make_camera(arm, frame, phase), CpuSampler(phase)
    cam.start()
    cpu.start()
    rounds, t_start = [], time.perf_counter()
    end = t_start + minutes * 60
    k = 0
    try:
        while time.perf_counter() < end:
            t_round = time.perf_counter()
            c = clips[k % len(clips)]
            samples = audio[c['id']]
            phase.set('speaking')
            time.sleep(len(samples) / 16000)  # the elder speaks; the station records
            phase.set('working')
            t0 = time.perf_counter()
            try:
                r = arm.turn(samples)
            except Exception as exc:
                r = {'error': repr(exc)[:200]}
            r.update(clip=c['id'], label_s=round(time.perf_counter() - t0, 3), audio_s=round(len(samples) / 16000, 2))
            rounds.append(r)
            phase.set('idle')
            k += 1
            if paced:
                while time.perf_counter() - t_round < PERIOD_S and time.perf_counter() < end:
                    time.sleep(0.1)
    finally:
        phase.set('idle')
        cam.stop.set()
        cpu.stop.set()
        cam.join(10)
    wall = time.perf_counter() - t_start
    labels = [r['label_s'] for r in rounds if 'error' not in r]
    out = {'minutes': round(wall / 60, 1), 'rounds': len(rounds), 'errors': sum('error' in r for r in rounds),
           'label_after_speech_s': stats(labels), 'rounds_over_4_s': sum(1 for x in labels if x > 4),
           'camera': cam.summary(phase.spans, wall), 'host_cpu': cpu.summary(),
           'phase_seconds': {k2: round(v, 1) for k2, v in phase.spans.items()},
           'answered_by': {key: {str(v): sum(1 for r in rounds if r.get(key) == v) for v in {r.get(key) for r in rounds}} for key in ('stt_by', 'intent_by')}}
    return out, rounds


def agreement(rows, clips_by_id):
    """C: the two ears' distance per clip, and the CPU ear's CER when they agree vs disagree."""
    import opencc
    from benchmark import edit_distance, norm_zh
    cc = opencc.OpenCC('t2s')
    per = []
    for r in rows:
        if r.get('second_text') is None or r.get('text') is None:
            continue
        a, b = norm_zh(r['text'], cc), norm_zh(r['second_text'], cc)
        ref = norm_zh(clips_by_id[r['clip']]['text'], cc)
        per.append({'clip': r['clip'], 'ears_distance': edit_distance(a, b) / max(1, len(a)), 'cpu_errors': edit_distance(ref, a), 'ref_len': len(ref)})
    out = {'clips': len(per)}
    for thr in (0.0, 0.1, 0.2, 0.3):
        agree = [p for p in per if p['ears_distance'] <= thr]
        dis = [p for p in per if p['ears_distance'] > thr]
        cer = lambda ps: round(sum(p['cpu_errors'] for p in ps) / max(1, sum(p['ref_len'] for p in ps)), 4) if ps else None  # noqa: E731
        out[f'disagree_if_distance_over_{thr}'] = {'disagree': len(dis), 'agree': len(agree), 'cpu_ear_cer_when_agree': cer(agree),
                                                   'cpu_ear_cer_when_disagree': cer(dis)}
    out['per_clip'] = [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in p.items()} for p in per]
    return out


def keep_awake(on):
    """While an arm runs, Windows must not sleep (11/30: the notebook slept at 14:07 in the middle of an arm)."""
    import ctypes
    import sys
    if sys.platform == 'win32':
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))


def main():
    keep_awake(True)
    try:
        _main()
    finally:
        keep_awake(False)


def _main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', choices=('A', 'B', 'C', 'S'))
    ap.add_argument('--minutes', type=float, default=20)
    ap.add_argument('--limited', action='store_true')
    ap.add_argument('--cores', help='pin to these logical cores, e.g. 0,2 (one thread on each physical core); CPU models on 1-2 threads')
    ap.add_argument('--tune', action='store_true', help='with --cores/--limited: tune for that pinning (TUNE_PINNED)')
    ap.add_argument('--tuned', action='store_true', help='with --cores/--limited: use the threads that pinning\'s tuning picked; key gets _tuned')
    ap.add_argument('--ear', choices=('paraformer', 'qwen3', 'dolphin'), default=None, help='arm C (run 11.3): the CPU ear; key gets _ear<kind>')
    ap.add_argument('--ear-threads', type=int, default=None, help='threads for --ear (default: 2 when pinned, else 4)')
    ap.add_argument('--diag', action='store_true', help='with --cores/--limited: A for 8 rounds with the camera OFF (key diag_coresXY)')
    ap.add_argument('--camera', choices=('inproc', 'process', 'rate3', 'kiosk'), default='inproc', help="arm A' (12-01): CPU counting in its own process, capped at 3 frames/s, or one count every 1.5 s as the kiosk; key and tuning get _camproc / _cam3fps / _camkiosk")
    args = ap.parse_args()
    from backends.common import decode_audio
    report = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    clips = zh_clips()
    audio = {c['id']: decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()) for c in clips}
    # On this notebook logical cores 0/1 are one physical core and 2/3 the other (GetLogicalProcessorInformation):
    # --limited (0,1) is ONE physical core with hyper-threading; --cores 0,2 is two physical cores, one thread each.
    cores = [int(c) for c in args.cores.split(',')] if args.cores else ([0, 1] if args.limited else None)
    if cores:
        psutil.Process().cpu_affinity(cores)  # children started later inherit it
    cam_suffix = {'inproc': '', 'process': '_camproc', 'rate3': '_cam3fps', 'kiosk': '_camkiosk'}[args.camera]
    tune_key = 'tuning' + ('_cores' + ''.join(map(str, cores)) if cores else '') + cam_suffix
    if args.diag:
        # 11/30 night: A on 2 pinned cores stayed ~36 s a label even with tuned threads, while C on the same cores
        # (camera on the chip) took 1.5 s. Same 8 rounds with the CPU camera off: is the nonstop CPU counting the cause?
        diag = report['diag' + tune_key[len('tuning'):]] = {'meta': meta(device=False), 'pinned_logical_cores': cores,
                                                             'what': 'arm A, 8 rounds back to back per setting, camera OFF (compare tuning_* with it on)', 'runs': []}
        for cfg in TUNE_PINNED[:2]:
            try:
                arm = ArmA(cfg, args.camera)
                s = tune_run(arm, clips[:8], audio, budget_s=TUNE_BUDGET_S, camera=False)
                arm.release()
                diag['runs'].append({'cfg': cfg, 'camera': 'off', 'rounds': s['rounds'], 'cut_short': s['cut_short'],
                                     'label_after_speech_s': s['label_after_speech_s'], 'host_cpu': s['host_cpu']})
                print('diag', cfg, s['label_after_speech_s'], flush=True)
            except Exception as exc:
                diag['runs'].append({'cfg': cfg, 'error': repr(exc)[:200]})
            write(OUT, report)
        return
    if args.tune:
        tune = report[tune_key] = {'meta': meta(device=False), 'what': 'arm A, 8 rounds back to back per setting with the camera counting',
                                   'pinned_logical_cores': cores, 'runs': []}
        if cores:
            tune['budget_s'] = TUNE_BUDGET_S
        for cfg in (TUNE_PINNED if cores else TUNE):
            try:
                arm = ArmA(cfg, args.camera)
                s = tune_run(arm, clips[:8], audio, budget_s=TUNE_BUDGET_S if cores else None)
                arm.release()
                tune['runs'].append({'cfg': cfg, 'rounds': s['rounds'], 'cut_short': s['cut_short'],
                                     'label_after_speech_s': s['label_after_speech_s'], 'camera_fps_while_working': s['camera']['fps_while_working'],
                                     'camera_fps_overall': s['camera']['fps_overall'], 'host_cpu': s['host_cpu']})
                print('tune', cfg, s['label_after_speech_s'], 'cam fps', s['camera']['fps_overall'], 'cut short' if s['cut_short'] else '', flush=True)
            except Exception as exc:
                tune['runs'].append({'cfg': cfg, 'error': repr(exc)[:200]})
            write(OUT, report)
        ok = [r for r in tune['runs'] if 'error' not in r]
        best = min(ok, key=lambda r: (r['cut_short'], round(r['label_after_speech_s']['p95'], 1), -(r['camera_fps_overall'] or 0)))
        tune['best'] = best['cfg']
        tune['rule'] = 'a setting not cut short, then the lowest p95 label time (to 0.1 s), then the highest camera rate'
        write(OUT, report)
        print('best', best['cfg'], flush=True)
        return
    if cores:
        cfg = report.get(tune_key, {}).get('best', LIMITED) if args.tuned else LIMITED
    else:
        cfg = report.get('tuning', {}).get('best', TUNE[0])
    key = args.arm + ('_cores' + ''.join(map(str, cores)) if args.cores else '_limited' if args.limited else '') + ('_tuned' if args.tuned and cores else '') + cam_suffix
    if args.arm == 'C' and args.ear:
        key += '_ear' + args.ear
    entry = report[key] = {'meta': meta(), 'cfg': cfg, 'pinned_logical_cores': cores,
                           'physical_cores_used': len({c // 2 for c in cores}) if cores else 2,
                           'core_map': 'logical 0,1 = physical core 0; logical 2,3 = physical core 1', 'errors': []}
    write(OUT, report)
    arm = None
    try:
        t = time.perf_counter()
        if args.arm == 'A':
            arm = ArmA(cfg, args.camera)
        elif args.arm == 'C' and args.ear:
            arm = ArmC(cfg, args.ear, args.ear_threads or (2 if cores else 4))
            entry.update(ear=args.ear, ear_threads=arm.ear_threads, ear_model=getattr(arm.ear, 'stt_model', args.ear))
        else:
            arm = {'B': ArmB, 'C': ArmC, 'S': ArmS}[args.arm](cfg)
        entry['start_s'] = round(time.perf_counter() - t, 1)
        s, rows = session(arm, args.minutes, clips, audio)
        entry.update(s)
        if args.arm == 'C':
            entry['label_with_second_ear_s'] = stats([r['label_with_second_ear_s'] for r in rows if 'label_with_second_ear_s' in r])
            entry['second_ear_s'] = stats([r['second_s'] for r in rows if r.get('second_s')])
            entry['cpu_ear_s'] = stats([r['ear_s'] for r in rows if r.get('ear_s')])
            entry['second_ear_errors'] = sum(1 for r in rows if r.get('second_error'))
            done = {r['clip'] for r in rows}
            for c in clips:  # the clips the 20 minutes did not reach: both ears, untimed, for the agreement over all 71
                if c['id'] not in done:
                    r = arm.turn(audio[c['id']])
                    r['clip'] = c['id']
                    rows.append(r)
            entry['ears_agreement'] = agreement(rows, {c['id']: c for c in clips})
        entry['rounds_detail'] = [{k: r.get(k) for k in ('clip', 'audio_s', 'label_s', 'ear_s', 'intent', 'stt_by', 'intent_by', 'second_s', 'second_by', 'error')} for r in rows]
        print(key, 'label', entry.get('label_after_speech_s'), 'cam', entry['camera']['fps_overall'], 'cpu', entry['host_cpu'], flush=True)
    except Exception as exc:
        entry['errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1500:]})
    finally:
        if arm is not None:
            try:
                arm.release()
            except Exception as exc:
                entry['errors'].append({'where': 'release', 'error': repr(exc)[:200]})
        write(OUT, report)
        print('Wrote', OUT, key, flush=True)


def tune_run(arm, clips, audio, budget_s=None, camera=True):
    """Tuning: these clips back to back (no pause), the camera counting all along; stops after budget_s if given.
    camera=False (--diag): the same rounds with the camera not counting at all."""
    from backends import room
    phase = Phase()
    cam, cpu = make_camera(arm, room.imread(FRAME), phase), CpuSampler(phase)
    if camera:
        cam.start()
    cpu.start()
    labels, t_start, cut = [], time.perf_counter(), False
    for c in clips:
        if budget_s and labels and time.perf_counter() - t_start > budget_s:
            cut = True
            break
        phase.set('speaking')
        time.sleep(len(audio[c['id']]) / 16000)
        phase.set('working')
        t0 = time.perf_counter()
        arm.turn(audio[c['id']])
        labels.append(time.perf_counter() - t0)
        phase.set('idle')
    cam.stop.set()
    cpu.stop.set()
    if camera:
        cam.join(10)
    wall = time.perf_counter() - t_start
    return {'rounds': len(labels), 'cut_short': cut, 'label_after_speech_s': stats(labels), 'camera': cam.summary(phase.spans, wall),
            'host_cpu': cpu.summary()}


if __name__ == '__main__':
    main()
