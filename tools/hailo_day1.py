"""First hour with the UGen300: record what the deck could only plan. Writes evaluation/results/hailo_day1.json.

Run on the kit (Linux, HailoRT 5.x, models from tools/prepare_hailo_models.py), with the UGen300 plugged in:
    python tools/hailo_day1.py
It records, in this order, and keeps going if one step fails (each step reports its own error):
  1. device: `hailortcli fw-control identify`, the HailoRT Python version (match the HEFs to it)
  2. load:   seconds to load each HEF on one shared VDevice (round-robin scheduler)
  3. context: size of each saved classifier context; restore-vs-full-prompt time on 20 dev replies
  4. speech: the Mandarin clips through Whisper-Small.hef and Whisper-Base.hef: CER, Latin-only
             outputs (the language bug reported on Hailo's forum) and time per reply; Whisper-Small also
             with 10 s windows instead of 6 s (the HEF pads every window to 10 s)
  4b. abort: how fast a generation stops when the host gives up (does leaving the token loop stop the chip?)
  5. camera: YOLOX-Tiny per frame alone, and right after an LLM turn (the cost of switching models)
  6. host:   RAM and CPU cores used by this process during the turns
Nothing is uploaded. Clips are the synthetic ones shipped in evaluation/clips; the step stops if none are found.
"""
import json
import platform
import statistics
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
OUT = ROOT / 'evaluation' / 'results' / 'hailo_day1.json'
HEF = ROOT / 'models' / 'hailo'
report = {'date': time.strftime('%Y-%m-%d %H:%M'), 'host': platform.platform(), 'steps': {}}


def step(name):
    def wrap(fn):
        t = time.perf_counter()
        try:
            report['steps'][name] = {'ok': True, **(fn() or {})}
        except Exception as exc:
            report['steps'][name] = {'ok': False, 'error': repr(exc), 'trace': traceback.format_exc()[-800:]}
        report['steps'][name]['seconds'] = round(time.perf_counter() - t, 1)
        OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        print(name, 'ok' if report['steps'][name]['ok'] else 'FAILED', flush=True)
        return fn
    return wrap


def med(xs):
    return round(statistics.median(xs), 3) if xs else None


def p95(xs):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3) if xs else None


@step('device')
def _device():
    def cli(*args):  # hailortcli may not be on the venv's PATH; VDevice() below is what the station needs
        try:
            return subprocess.run(['hailortcli', *args], capture_output=True, text=True, timeout=20)
        except FileNotFoundError:
            return subprocess.CompletedProcess(args, 127, '', 'hailortcli not on PATH')
    out = cli('fw-control', 'identify')
    scan = cli('scan')
    import hailo_platform
    vd = hailo_platform.VDevice()  # what the station opens; identify can fail over USB while this works
    vd.release()
    if 'Device Architecture' not in out.stdout and not scan.stdout.strip() and out.returncode != 127:
        raise RuntimeError('no device: ' + (out.stdout + out.stderr + scan.stdout)[-400:])
    return {'identify': out.stdout.strip()[-1200:], 'scan': scan.stdout.strip()[-400:],
            'hailo_platform': getattr(hailo_platform, '__version__', '?')}


@step('bare_models')
def _bare_models():
    """Each HEF alone through the bare API, before the adapter: if the adapter fails, these numbers still exist."""
    import hailo_platform as hp
    from hailo_platform import genai
    res = {}
    for name, make, call in (
            ('Whisper-Small.hef', lambda vd, p: genai.Speech2Text(vd, p),
             lambda m: m.generate_all_segments(audio_data=np.zeros(16000, dtype='<f4'), task=genai.Speech2TextTask.TRANSCRIBE, language='zh', timeout_ms=12000)),
            ('Qwen2.5-1.5B-Instruct.hef', lambda vd, p: genai.LLM(vd, p),
             lambda m: m.generate_all(prompt=[{'role': 'user', 'content': '你好'}], max_generated_tokens=4))):
        path = HEF / name
        if not path.exists():
            res[name] = 'missing'
            continue
        vd = hp.VDevice()
        try:
            t = time.perf_counter()
            m = make(vd, str(path))
            load = time.perf_counter() - t
            t = time.perf_counter()
            call(m)
            entry = {'load_s': round(load, 1), 'first_call_s': round(time.perf_counter() - t, 2)}
            if hasattr(m, 'save_context'):
                t = time.perf_counter()
                blob = m.save_context()
                m.load_context(blob)
                entry.update({'context_bytes': len(blob) if hasattr(blob, '__len__') else None,
                              'save_and_load_s': round(time.perf_counter() - t, 3)})
            m.release()
            res[name] = entry
        except Exception as exc:
            res[name] = {'error': repr(exc)[:300]}
        finally:
            vd.release()
    return res


BE = {}


@step('load')
def _load():
    from backends.hailo import HailoBackend
    t = time.perf_counter()
    BE['hb'] = HailoBackend(stt_hef=HEF / 'Whisper-Small.hef')  # a failed self-test keeps Whisper on the chip
    return {'whisper_small_plus_qwen_with_self_test_s': round(time.perf_counter() - t, 1), 'self_test': BE['hb'].self_test,
            'classifier': 'UGen300' if BE['hb'].llm is not None else 'host CPU', 'startup': BE['hb'].startup}


@step('context')
def _context():
    import backends.hailo as hm
    from backends.common import messages
    hb = BE['hb']
    if hb.llm is None:
        return {'skipped': 'classifier runs on the host CPU after its self-test'}
    sizes = {k: (len(v) if hasattr(v, '__len__') else None) for k, v in hb.snapshots.items()}
    usage = None
    if hasattr(hb.llm, 'get_context_usage_size'):
        usage = hb.llm.get_context_usage_size()
    dev = json.loads((ROOT / 'evaluation' / 'intent_dev.json').read_text(encoding='utf-8'))['items'][:20]
    restore, full, usage_after = [], [], []
    for it in dev:
        t = time.perf_counter()
        hb._ask('intent', lambda x: messages(x, structured=hm.STRUCTURED), it['text'], 6)
        restore.append(time.perf_counter() - t)
        if hasattr(hb.llm, 'get_context_usage_size'):  # a restored turn should sit at prefix + reply, never grow
            usage_after.append(hb.llm.get_context_usage_size())
    saved = hb.snapshots.pop('intent', None)
    try:
        for it in dev:
            t = time.perf_counter()
            hb._ask('intent', lambda x: messages(x, structured=hm.STRUCTURED), it['text'], 6)
            full.append(time.perf_counter() - t)
    finally:
        if saved is not None:
            hb.snapshots['intent'] = saved
    return {'snapshot_bytes': sizes, 'context_usage': usage, 'context_usage_after_each_restored_turn': usage_after,
            'max_context_capacity': hb.llm.max_context_capacity() if hasattr(hb.llm, 'max_context_capacity') else None,
            'restore_median_s': med(restore), 'restore_p95_s': p95(restore),
            'full_prompt_median_s': med(full), 'full_prompt_p95_s': p95(full)}


@step('prompt_format')
def _prompt_format():
    import backends.hailo as hm
    from backends.common import CONFIRM_FEWSHOT, FEWSHOT, confirm_messages, messages
    hb = BE['hb']
    if hb.llm is None:
        return {'skipped': 'classifier runs on the host CPU after its self-test'}
    dev = json.loads((ROOT / 'evaluation' / 'intent_dev.json').read_text(encoding='utf-8'))['items'][:20]
    out, default = {}, hm.STRUCTURED
    try:
        for listed in (False, True):  # plain strings (Hailo's formatter for LLMs) vs content lists
            hm.STRUCTURED = listed
            hb._snapshot('intent', lambda t: messages(t, structured=listed), FEWSHOT)
            hb._snapshot('confirm', lambda t: confirm_messages(t, structured=listed), CONFIRM_FEWSHOT)
            right = sum(hb.raw_intent(it['text']) in (it['expected'] if isinstance(it['expected'], list) else str(it['expected']).split('|')) for it in dev)
            out['lists' if listed else 'strings'] = f'{right}/{len(dev)}'
    except Exception as exc:
        out['error'] = repr(exc)
    finally:
        hm.STRUCTURED = default
        hb._snapshot('intent', lambda t: messages(t, structured=default), FEWSHOT)
        hb._snapshot('confirm', lambda t: confirm_messages(t, structured=default), CONFIRM_FEWSHOT)
    return out


@step('speech')
def _speech():
    import opencc
    from backends.common import decode_audio, normalize_transcript, speech_chunks
    from backends.hailo import wrong_language, ZH_WINDOW_S
    from benchmark import CLIPS, edit_distance, norm_zh
    cc = opencc.OpenCC('t2s')
    items = [it for it in json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
             if it['lang'] == 'zh' and (CLIPS / (it['id'] + '.wav')).exists()]
    if not items:
        raise RuntimeError(f'no Mandarin clips in {CLIPS}: a CER on zero clips would read as 0.0')
    hb, out = BE['hb'], {}
    for name, window in (('Whisper-Small.hef', ZH_WINDOW_S), ('Whisper-Base.hef', ZH_WINDOW_S), ('Whisper-Small.hef', 10.0)):
        path = HEF / name
        if not path.exists():
            out[name] = 'missing'
            continue
        own = hb.stt is None or Path(getattr(hb, 'stt_chain', ['cpu'])[0]).name != name  # reuse the loaded Small HEF
        try:  # a second Speech2Text next to the first is not guaranteed: a refusal must not lose the results so far
            stt = hb.genai.Speech2Text(hb.vdevice, str(path)) if own else hb.stt
        except Exception as exc:
            out[f'{name} · {window:g} s windows'] = {'error': repr(exc)[:300]}
            continue
        errs = units = latin = 0
        times = []
        try:
            for it in items:
                samples = decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes())
                t = time.perf_counter()
                with hb.device_call(10):
                    text = ''.join(s.text for c in speech_chunks(samples, max_s=window)
                                   for s in stt.generate_all_segments(audio_data=np.asarray(c, dtype='<f4'), task=hb.task,
                                                                      language='zh', timeout_ms=12000))
                times.append(time.perf_counter() - t)
                latin += wrong_language(text, 'zh')
                ref = norm_zh(it['text'], cc)
                errs += edit_distance(ref, norm_zh(normalize_transcript(text, 'zh'), cc))
                units += len(ref)
        finally:
            if own:
                stt.release()
        out[f'{name} · {window:g} s windows'] = {'clips': len(items), 'cer': round(errs / max(1, units), 4), 'latin_only_outputs': latin,
                                                  'median_s': med(times), 'p95_s': p95(times)}
    return out


@step('abort')
def _abort():
    from backends.hailo import _user
    hb = BE['hb']
    if hb.llm is None:
        return {'skipped': 'classifier runs on the host CPU after its self-test'}
    import backends.hailo as hm
    system = 'Answer in detail.'
    prompt = [{'role': 'system', 'content': [{'type': 'text', 'text': system}] if hm.STRUCTURED else system}] + _user('請用三百字說明為什麼不能把帳號密碼告訴陌生人。')
    with hb.device_call(10):
        hb.llm.clear_context()
    t = time.perf_counter()
    try:
        hb._generate(prompt, 300, 0.5)  # the host gives up after 0.5 s
    except TimeoutError:
        pass
    hb.job.result(timeout=60)  # when does the device actually stop? 300 tokens at 7.35/s would take ~41 s
    stopped_after = time.perf_counter() - t
    t = time.perf_counter()
    hb.intent('我不要轉帳')  # the next turn must still work
    return {'generation_stopped_after_s': round(stopped_after, 2), 'next_turn_s': round(time.perf_counter() - t, 2),
            'note': 'well above 0.5 s means leaving the token loop does not stop decoding on the device'}


def _during(call, det, frame, max_s=30.0):
    """Time detector calls while `call` runs on another thread; a count refused because the device was busy is counted."""
    import threading
    lat, busy, err = [], 0, {}

    def run():
        try:
            call()
        except Exception as exc:
            err['call_error'] = repr(exc)[:200]
    th = threading.Thread(target=run, daemon=True)
    t_start = time.perf_counter()
    th.start()
    while th.is_alive() and time.perf_counter() - t_start < max_s:
        t0 = time.perf_counter()
        try:
            det(frame)
            lat.append(time.perf_counter() - t0)
        except Exception as exc:  # busy, or a HailoRT error: count it, keep the numbers measured so far
            from backends import is_timeout
            if is_timeout(exc):
                busy += 1
            else:
                err.setdefault('detector_errors', []).append(repr(exc)[:120])
    th.join(timeout=max_s)
    out = {'call_s': round(time.perf_counter() - t_start, 2), 'counts': len(lat), 'counts_refused_busy': busy, **err}
    if lat:
        out.update(count_median_s=med(lat), count_max_s=round(max(lat), 3))
    return out


@step('camera')
def _camera():
    from backends import room
    hb = BE['hb']
    t = time.perf_counter()
    with hb.device_call(10):  # YOLOX joins the GenAI models only here, so a co-residency crash cannot hide earlier steps
        BE['det'] = det = room.HailoPersonDetector(backend=hb)
    load_s = time.perf_counter() - t
    frame = np.clip(np.random.default_rng(1).normal(115, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
    det(frame)
    alone, after_llm = [], []
    for _ in range(20):
        t = time.perf_counter()
        det(frame)
        alone.append(time.perf_counter() - t)
    for _ in range(10):
        hb.intent('我不要轉帳')
        t = time.perf_counter()
        det(frame)
        after_llm.append(time.perf_counter() - t)
    t = time.perf_counter()
    people = room.people_in(frame, det)  # as RoomCounter.count: people once, cards in all 5 frames
    room.median_counts([room.count_frame(frame, det, None, people) for _ in range(5)])
    one_count_s = round(time.perf_counter() - t, 2)
    # The lock question. A live count during a vote needs counts while someone speaks: scheduler mode (the detector's
    # own lock only, HailoRT interleaves) against today's shared host lock, during a classifier call and a speech window.
    from backends.common import decode_audio
    from benchmark import CLIPS
    wavs = sorted(CLIPS.glob('*.wav'))
    samples = decode_audio(wavs[0].read_bytes()) if wavs else np.zeros(16000 * 5, np.float32)
    overlap = {'scheduler_mode_gate': room.overlap_check(hb, det, frame, budget_s=0.9, speech=samples)}
    det.lock_mode = 'scheduler'
    overlap['scheduler_mode_during_speech_window'] = _during(lambda: hb.transcribe_samples(samples, 'zh'), det, frame)
    det.lock_mode = 'shared'
    overlap['shared_lock_during_classifier'] = _during(lambda: hb.intent('我不要轉帳'), det, frame)
    overlap['shared_lock_during_speech_window'] = _during(lambda: hb.transcribe_samples(samples, 'zh'), det, frame)
    return {'yolox_load_s': round(load_s, 1), 'detector_alone_median_s': med(alone), 'detector_after_llm_median_s': med(after_llm),
            'detector_after_llm_p95_s': p95(after_llm), 'one_count_5_frames_s': one_count_s,
            'overlap': overlap, 'go_no_go': 'scheduler mode passes when a the work of a whole 5-frame count during a classifier call and a speech window stays within 0.9 s (1.5 s with capture) and the labels are unchanged'}


@step('host')
def _host():
    import psutil
    me = psutil.Process()
    from backends.common import decode_audio
    from benchmark import CLIPS
    hb = BE['hb']

    def cpu():  # system-wide busy CPU-seconds: our process, HailoRT's threads or service, the USB driver and the kernel
        t = psutil.cpu_times()
        return sum(t) - t.idle - getattr(t, 'iowait', 0.0)
    c0, w0 = cpu(), time.perf_counter()
    time.sleep(30)  # idle baseline: whatever else the kit does per second (desktop, browser) is subtracted
    idle_rate = (cpu() - c0) / (time.perf_counter() - w0)
    # whole turns as the station runs them (speech on the HEF + label + YES/NO when needed): host CPU-seconds per turn,
    # the same unit as fair_ab.json core_seconds_per_turn, so the go/no-go compares like with like
    items = [it for it in json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
             if (CLIPS / (it['id'] + '.wav')).exists()][:40]
    per = []
    for it in items:
        samples = decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes())
        c0, w0 = cpu(), time.perf_counter()
        r = hb.transcribe_samples(samples, it['lang'])
        hb.intent(r['text'])
        per.append(max(0.0, cpu() - c0 - idle_rate * (time.perf_counter() - w0)))
    out = {'rss_mb': round(me.memory_info().rss / 2**20), 'turns': len(per), 'idle_cpu_s_per_s': round(idle_rate, 3),
           'host_cpu_s_per_turn_median': med(per), 'host_cpu_s_per_turn_p95': p95(per),
           'method': 'system-wide busy CPU minus an idle baseline: the same instrument for every arm'}
    if 'det' in BE:  # one live count on the chip: 5 frames, people re-found in each
        from backends import room
        frame = np.clip(np.random.default_rng(1).normal(115, 25, (1080, 1920, 3)), 0, 255).astype(np.uint8)
        c0, w0 = cpu(), time.perf_counter()
        for _ in range(5):
            room.count_frame(frame, BE['det'])
        out['host_cpu_s_per_count'] = round(max(0.0, cpu() - c0 - idle_rate * (time.perf_counter() - w0)), 3)
    return out


if 'hb' in BE:
    BE['hb'].release()
print('Wrote', OUT)
