"""The Stage II workload on a deliberately small CPU budget: what the UGen300 is meant to take off the host.

The process is pinned to N physical cores of the desktop i5 (no hyper-threading siblings; --cores 2 or 4) and
every model gets N threads. On the same synthetic Mandarin/English clips as the benchmark (evaluation/clips):
  turn       one participant turn: Whisper-Small transcribes (station settings), Qwen2.5-1.5B labels the reply
  turn_base  the same turn with Whisper-Base, the model the CPU prototype runs today
  count      one card count: 5 camera frames at 1080p; people found once (YOLOX-Tiny, 3 tiles), cards read in all 5
  overlap    a card count started at a random moment inside a turn (the volunteer counts while someone speaks)
  host       what the host still does per turn and per count when the three models run on the UGen300:
             audio decoding, 16 kHz windows, guards and label parsing; tile letterboxing and the colour reading
For every turn the process CPU time is recorded too (core-seconds: how much of the host the models take).
This is not a measurement of an N-series kit, and background load from other applications is recorded, not
controlled. Run: python evaluation/kit_budget.py --cores 2  (then --cores 4); results merge into kit_budget.json
"""
import argparse
import json
import random
import statistics
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import faster_whisper  # noqa: E402,F401  (on Windows, load before llama_cpp or llama init crashes)
from backends.common import decide, decode_audio, normalize_transcript, parse_label, speech_chunks  # noqa: E402
from backends.cpu import CpuBackend, SmallStt  # noqa: E402
from backends import room  # noqa: E402

CLIPS = ROOT / 'evaluation' / 'clips'
HOLD = json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
OUT = ROOT / 'evaluation' / 'results' / 'kit_budget.json'


def is_right(pred, expected):
    """A reply may accept more than one label (a list, or 'A|B'), as evaluation/benchmark.py scores it."""
    return pred in (expected if isinstance(expected, list) else str(expected).split('|'))


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def lat(xs, nd=2):
    return {'n': len(xs), 'median_s': round(statistics.median(xs), nd), 'p95_s': round(pct(xs, 0.95), nd), 'max_s': round(max(xs), nd)}


def frame():
    rng = np.random.default_rng(1)
    img = np.clip(rng.normal(115, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
    import cv2
    for k in range(12):  # a few coloured patches so the card reader has work to do
        x, y = 120 + 140 * k, 300 + 40 * (k % 3)
        cv2.rectangle(img, (x, y), (x + 60, y + 86), [(47, 36, 224), (0, 196, 255), (74, 160, 17)][k % 3], -1)
    return img


class HostSide:
    """What the host still does per detector pass when YOLOX-Tiny runs on the UGen300: letterbox + RGB."""
    name = 'host side only'

    def __call__(self, bgr):
        img, _ = room.letterbox(bgr)
        np.ascontiguousarray(img[:, :, ::-1])
        return np.zeros((0, 5), np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cores', type=int, default=2)
    ap.add_argument('--host-only', action='store_true', help='re-measure only the host share (no models loaded)')
    ap.add_argument('--load-seconds', type=float, default=0, help='evaluation/host_ui.py: just keep the cores busy this long')
    ap.add_argument('--live', action='store_true', help='a live count during the vote: the camera at 5 fps while speech turns run')
    ap.add_argument('--live-process', action='store_true', help='the live count in its own process on --cores other cores (evaluation/live_load.py)')
    ap.add_argument('--threads', type=int, default=None, help='threads per speech/LLM model (default: --cores)')
    ap.add_argument('--det-threads', type=int, default=None, help='threads for the CPU person detector (default: --cores)')
    ap.add_argument('--transcripts', default=None, help='score the classifier on stored transcripts (paraformer_arm.json), Mandarin only')
    ap.add_argument('--compare', action='store_true', help='the fair A/B with openvino_arm.py: greedy, no prompt, least-busy cores, scored')
    ap.add_argument('--accuracy', action='store_true', help='intent right and Mandarin CER through speech, same clips as openvino_arm.py')
    ap.add_argument('--load-kind', choices=('models', 'host'), default='models',
                    help='models: Small + Qwen turns on the CPU; host: only the host share left with the UGen300')
    a = ap.parse_args()
    me = psutil.Process()
    logical = psutil.cpu_count()
    physical = psutil.cpu_count(logical=False)
    step = logical // physical if physical else 1
    sys.path.insert(0, str(ROOT / 'evaluation'))
    from cores import pick_cores, core_load
    cores, pick_log = pick_cores(a.cores)  # the least-busy physical cores; their load is logged
    me.cpu_affinity(cores)
    psutil.cpu_percent(None)
    time.sleep(3)
    background = psutil.cpu_percent(None)

    sample = [it for it in HOLD if (CLIPS / (it['id'] + '.wav')).exists()]
    raw = {it['id']: (CLIPS / (it['id'] + '.wav')).read_bytes() for it in sample}
    clips = {k: decode_audio(v) for k, v in raw.items()}
    a.threads, a.det_threads = a.threads or a.cores, a.det_threads or a.cores
    det = room.CpuPersonDetector(threads=a.det_threads)
    img = frame()
    people = room.people_in(img, det)

    def cpu_s():
        t = me.cpu_times()
        return t.user + t.system

    def turn(it, stt):
        t, c = time.perf_counter(), cpu_s()
        r = stt.transcribe_samples(clips[it['id']], it['lang'])
        be.intent(r['text'])
        return time.perf_counter() - t, cpu_s() - c

    def count():
        t = time.perf_counter()
        ppl = room.people_in(img, det)  # as RoomCounter.count
        room.median_counts([room.count_frame(img, det, None, ppl) for _ in range(5)])
        return time.perf_counter() - t

    def host_turn(it):
        t, c = time.perf_counter(), cpu_s()
        s = decode_audio(raw[it['id']])
        [np.asarray(ch, dtype='<f4') for ch in speech_chunks(s, max_s=6.0 if it['lang'] == 'zh' else 10.0)]
        text = normalize_transcript(it['text'], it['lang'])
        decide(text, parse_label(it['expected']), lambda _t: False)
        return time.perf_counter() - t, cpu_s() - c

    def host_count():
        t, c = time.perf_counter(), cpu_s()
        room.people_in(img, HostSide())
        room.median_counts([room.count_frame(img, None, None, people) for _ in range(5)])
        return time.perf_counter() - t, cpu_s() - c

    def host_share():
        """Host work per turn and per count with the models on the UGen300. Each call is shorter than the
        Windows CPU-clock tick (~16 ms), so CPU time is summed over all repetitions and divided."""
        c, t = cpu_s(), time.perf_counter()
        for it in sample:
            host_turn(it)
        turn_cpu, turn_wall = (cpu_s() - c) / len(sample), (time.perf_counter() - t) / len(sample)
        c, t = cpu_s(), time.perf_counter()
        for _ in range(20):
            host_count()
        count_cpu, count_wall = (cpu_s() - c) / 20, (time.perf_counter() - t) / 20
        return {'turn_ms_mean': round(1000 * turn_wall, 1), 'turn_core_seconds_mean': round(turn_cpu, 4),
                'count_ms_mean': round(1000 * count_wall, 1), 'count_core_seconds_mean': round(count_cpu, 3)}

    if a.load_seconds and a.load_kind == 'host':  # the work that stays on the host when the models run on the UGen300
        end, k = time.time() + a.load_seconds, 0
        while time.time() < end:
            host_turn(sample[k % len(sample)])
            if k % 4 == 3:
                host_count()  # roughly one count every few turns
            k += 1
            time.sleep(0.02)  # turns arrive one at a time; the host waits for the chip in between
        return
    if a.host_only:
        summary = json.loads(OUT.read_text(encoding='utf-8'))
        host_share()  # warm-up
        summary['runs'][str(a.cores)]['host_only'] = host_share()
        OUT.write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(summary['runs'][str(a.cores)]['host_only'], indent=2))
        return
    be = CpuBackend(threads=a.threads)
    small = SmallStt(threads=a.threads)
    if a.live_process:  # a CPU-only kit's best layout: the camera in its own process on its own cores
        import subprocess
        stats = ROOT / 'work' / 'live_load_stats.json'
        stats.unlink(missing_ok=True) if hasattr(stats, 'unlink') else None
        base = [turn(it, small)[0] for it in sample[:40]]
        child = subprocess.Popen([sys.executable, str(ROOT / 'evaluation' / 'live_load.py'), '--cores', str(a.cores),
                                  '--exclude', ','.join(map(str, cores)), '--stats', str(stats)])
        try:
            for _ in range(120):
                if stats.exists():
                    break
                time.sleep(0.5)
            time.sleep(3)
            walls = [turn(it, small)[0] for it in sample[:40]]
            det_stats = json.loads(stats.read_text(encoding='utf-8'))
        finally:
            child.terminate()
            child.wait(timeout=30)
        out = {'turn_without_live': lat(base), 'turn_with_live_process': lat(walls), 'detector_process': det_stats,
               'config': {'speech_cores': cores, 'model_threads': a.threads, 'detector_cores': det_stats['pinned_logical_cpus'],
                          'detector_threads': a.cores, 'background_cpu_percent_before': background, 'date': time.strftime('%Y-%m-%d %H:%M'),
                          'what': 'Whisper-Small + Qwen (llama.cpp) turns on these cores; YOLOX-Tiny re-finding people every frame at 5 fps in a separate process on other cores'}}
        summary = json.loads(OUT.read_text(encoding='utf-8'))
        summary['runs'][str(a.cores)]['live_process'] = out
        OUT.write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(out, indent=2))
        return
    if a.live:  # what a live count (cards counted continuously while the room votes) costs on the CPU
        stop = threading.Event()
        frames = {'n': 0}

        def live(fresh):
            ppl = room.people_in(img, det)
            while not stop.is_set():
                t0 = time.perf_counter()
                if fresh:  # find the people again in every frame (people move, stand, lean)
                    ppl = room.people_in(img, det)
                room.count_frame(img, det, None, ppl)
                frames['n'] += 1
                time.sleep(max(0.0, 0.2 - (time.perf_counter() - t0)))  # 5 frames a second
        out = {}
        for fresh in (True, False):
            frames['n'] = 0
            stop.clear()
            c0, t0 = cpu_s(), time.perf_counter()
            th = threading.Thread(target=live, args=(fresh,))
            th.start()
            time.sleep(10)
            stop.set()
            th.join()
            el = time.perf_counter() - t0
            alone = {'fps': round(frames['n'] / el, 1), 'cores_busy': round((cpu_s() - c0) / el, 2)}
            frames['n'] = 0
            stop.clear()
            th = threading.Thread(target=live, args=(fresh,))
            t0 = time.perf_counter()
            th.start()
            walls = [turn(it, small)[0] for it in sample[:40]]
            stop.set()
            th.join()
            out['people_every_frame' if fresh else 'people_once'] = {'live_alone': alone, 'turn_with_live': lat(walls),
                                                                    'fps_during_turns': round(frames['n'] / (time.perf_counter() - t0), 1)}
        base = [turn(it, small)[0] for it in sample[:40]]
        out['turn_without_live'] = lat(base)
        out['config'] = {'cores': a.cores, 'model_threads': a.threads, 'detector_threads': a.det_threads,
                         'oversubscribed': a.threads + a.det_threads > a.cores, 'background_cpu_percent_before': background,
                         'date': time.strftime('%Y-%m-%d %H:%M')}
        summary = json.loads(OUT.read_text(encoding='utf-8'))
        key = 'live_count' if (a.threads, a.det_threads) == (a.cores, a.cores) else f'live_count_{a.threads}x{a.det_threads}'
        summary['runs'][str(a.cores)][key] = out
        OUT.write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(out, indent=2))
        return
    if a.transcripts:  # the split: Paraformer hears on the host, the classifier labels what it heard
        pf = json.loads(Path(a.transcripts).read_text(encoding='utf-8'))[f'{a.cores}core']
        zh = [it for it in sample if it['lang'] == 'zh' and it['id'] in pf['transcripts']]
        from backends.common import normalize_transcript as _nt
        right_pf = sum(is_right(be.intent(_nt(pf['transcripts'][it['id']], 'zh'))['intent'], it['expected']) for it in zh)
        right_ws = sum(is_right(be.intent(small.transcribe_samples(clips[it['id']], 'zh', prompt=False, beam=1)['text'])['intent'], it['expected']) for it in zh)
        pf['split_intent_right_zh'] = f'{right_pf}/{len(zh)}'
        pf['whisper_small_intent_right_zh'] = f'{right_ws}/{len(zh)}'
        # the split's host side, timed: Paraformer hears, Qwen labels, both on these cores (what stays on the host in Mandarin mode)
        from backends.cpu import ParaformerStt
        ear = ParaformerStt(threads=a.cores)
        ear.transcribe_samples(clips[zh[0]['id']], 'zh')
        walls, c0 = [], cpu_s()
        for it in zh:
            t0 = time.perf_counter()
            be.intent(ear.transcribe_samples(clips[it['id']], 'zh')['text'])
            walls.append(time.perf_counter() - t0)
        pf['split_turn_host'] = {**lat(walls), 'core_seconds_per_turn': round((cpu_s() - c0) / len(zh), 2),
                                 'what': 'Paraformer + llama.cpp Qwen on the host, Mandarin clips'}
        allp = json.loads(Path(a.transcripts).read_text(encoding='utf-8'))
        allp[f'{a.cores}core'] = pf
        Path(a.transcripts).write_text(json.dumps(allp, indent=2, ensure_ascii=False), encoding='utf-8')
        print({'paraformer + Qwen': pf['split_intent_right_zh'], 'Whisper-Small + Qwen': pf['whisper_small_intent_right_zh']})
        return
    if a.compare:  # same decoding as openvino_arm.py and the HEF: greedy, no initial prompt
        import re
        import opencc
        cc = opencc.OpenCC('t2s')
        norm = lambda x: re.sub(r'[\s\W_]+', '', cc.convert(x)).replace('一六五', '165')  # noqa: E731

        def dist(x, y):
            d = list(range(len(y) + 1))
            for i, cx in enumerate(x, 1):
                prev, d[0] = d[0], i
                for j, cy in enumerate(y, 1):
                    prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (cx != cy))
            return d[len(y)]
        small.transcribe_samples(clips[sample[0]['id']], sample[0]['lang'], prompt=False, beam=1)
        core_load(cores)
        walls, cpus, right, errs, units, per_item, zh_walls, empty = [], [], 0, 0, 0, {}, [], 0
        for it in sample:
            t, c = time.perf_counter(), cpu_s()
            text = small.transcribe_samples(clips[it['id']], it['lang'], prompt=False, beam=1)['text']
            empty += not text.strip()
            pred = be.intent(text)['intent']  # the transcript only: an empty one is scored as heard
            per_item[it['id']] = pred
            right += is_right(pred, it['expected'])
            walls.append(time.perf_counter() - t)
            if it['lang'] == 'zh':
                zh_walls.append(walls[-1])
            cpus.append(cpu_s() - c)
            if it['lang'] == 'zh':
                ref = norm(it['text'])
                errs, units = errs + dist(ref, norm(text)), units + len(ref)
        res = {'stack': 'faster-whisper Small INT8 (greedy, no prompt) + llama.cpp Qwen2.5-1.5B Q4_K_M', 'cores': a.cores,
               'turn': lat(walls), 'turn_mandarin': lat(zh_walls), 'empty_transcripts': empty,
               'core_seconds_per_turn': round(statistics.median(cpus), 2), 'intent_right': f'{right}/{len(sample)}',
               'zh_cer': round(errs / max(1, units), 4), 'core_load_during': core_load(cores), **pick_log, 'per_item': per_item,
               'date': time.strftime('%Y-%m-%d %H:%M')}
        cmp_file = ROOT / 'evaluation' / 'results' / 'fair_ab.json'
        allr = json.loads(cmp_file.read_text(encoding='utf-8')) if cmp_file.exists() else {}
        allr[f'llama_cpp_{a.cores}core'] = res
        cmp_file.write_text(json.dumps(allr, indent=2), encoding='utf-8')
        print(json.dumps(res, indent=2))
        return
    if a.accuracy:  # the same turn as openvino_arm.py, scored: faster-whisper Small + llama.cpp Q4_K_M
        import re
        import opencc
        cc = opencc.OpenCC('t2s')
        norm = lambda x: re.sub(r'[\s\W_]+', '', cc.convert(x)).replace('一六五', '165')  # noqa: E731

        def dist(x, y):
            d = list(range(len(y) + 1))
            for i, cx in enumerate(x, 1):
                prev, d[0] = d[0], i
                for j, cy in enumerate(y, 1):
                    prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (cx != cy))
            return d[len(y)]
        right = errs = units = 0
        for it in sample:
            text = small.transcribe_samples(clips[it['id']], it['lang'])['text']
            right += is_right(be.intent(text)['intent'], it['expected'])
            if it['lang'] == 'zh':
                ref = norm(it['text'])
                errs, units = errs + dist(ref, norm(text)), units + len(ref)
        typed = sum(is_right(be.intent(it['text'])['intent'], it['expected']) for it in sample)
        summary = json.loads(OUT.read_text(encoding='utf-8'))
        summary['runs'][str(a.cores)]['through_speech'] = {'intent_right': f'{right}/{len(sample)}', 'zh_cer': round(errs / max(1, units), 4),
                                                           'typed_intent_right': f'{typed}/{len(sample)}',
                                                           'settings': 'Whisper-Small beam 3 with the domain prompt (station settings)'}
        OUT.write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(summary['runs'][str(a.cores)]['through_speech'])
        return
    if a.load_seconds:  # back-to-back Small + Qwen turns, as when the models run on the CPU
        print('LOAD_READY', flush=True)
        end, k = time.time() + a.load_seconds, 0
        while time.time() < end:
            turn(sample[k % len(sample)], small)
            k += 1
        return
    turn(sample[0], small)
    turn(sample[0], be)
    count()  # warm-up
    core_load(cores)
    res = {k: [] for k in ('turn', 'turn_cpu', 'base', 'base_cpu', 'count', 'ov_turn', 'ov_count', 'host_turn', 'host_turn_cpu',
                           'host_count', 'host_count_cpu')}
    for it in sample:
        w, c = turn(it, small)
        res['turn'].append(w)
        res['turn_cpu'].append(c)
    for it in sample:
        w, c = turn(it, be)
        res['base'].append(w)
        res['base_cpu'].append(c)
    for _ in range(20):
        res['count'].append(count())
    rng = random.Random(7)
    med_turn = statistics.median(res['turn'])
    for it in sample:
        out = {}
        delay = rng.uniform(0, med_turn)

        def late_count():
            time.sleep(delay)
            out['c'] = count()
        th = threading.Thread(target=late_count)
        th.start()
        res['ov_turn'].append(turn(it, small)[0])
        th.join()
        res['ov_count'].append(out['c'])
    run = {
        'pinned_logical_cpus': cores, 'core_load_during': core_load(cores), 'per_logical_cpu_percent_before': pick_log['per_logical_cpu_percent_before'],
        'threads_per_model': a.cores, 'background_cpu_percent_before': background,
        'clips': len(sample), 'date': time.strftime('%Y-%m-%d %H:%M'),
        'turn': lat(res['turn']), 'turn_base': lat(res['base']), 'count': lat(res['count']),
        'turn_while_counting': lat(res['ov_turn']), 'count_while_turn': lat(res['ov_count']),
        'core_seconds_per_turn': round(statistics.median(res['turn_cpu']), 2),
        'core_seconds_per_turn_base': round(statistics.median(res['base_cpu']), 2),
        'host_only': host_share(),
    }
    run['cores_busy_during_turns'] = round(run['core_seconds_per_turn'] / run['turn']['median_s'], 2)
    summary = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    if 'runs' not in summary:
        summary = {'runs': {}}
    summary['runs'][str(a.cores)] = run
    summary.update({
        'what': 'Whisper-Small + Qwen2.5-1.5B per turn and YOLOX-Tiny per card count on pinned physical cores of a desktop i5, '
                'N threads per model; plus the host-only work that stays on the host when the models run on the UGen300',
        'cpu': __import__('platform').processor(), 'logical_cpus': logical, 'physical_cores': physical,
        'note': 'A desktop i5-12400 limited to 2 or 4 cores, not an N-series kit; Stage II measures the kit itself with and without the UGen300.',
    })
    two = summary['runs'].get('2', run)  # the slides quote the two-core run
    summary.update({k: two[k] for k in ('turn', 'count', 'turn_while_counting', 'count_while_turn', 'cores_busy_during_turns',
                                        'background_cpu_percent_before', 'clips', 'date')})
    OUT.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(run, indent=2))


if __name__ == '__main__':
    main()
