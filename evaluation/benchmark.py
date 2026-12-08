"""RobinSave CPU benchmark (Stage I). Run with the AI venv while the station server is stopped.

Measures, on this host only:
  1. Intent accuracy on dev + frozen held-out sets for three variants: few-shot with a
     label grammar (CPU path), few-shot free decoding + strict parser (what the
     Hailo-10H path can do; no grammar there), and zero-shot free decoding.
  2. Safety-critical errors: missed "money moments" (COMPLY) and false rewinds.
  3. Whisper-Base on synthetic speech (3 zh-TW voices + 1 en voice): CER/WER with and
     without the domain prompt, plus speech->intent accuracy.
  4. CPU thread scaling (6/4/2 threads): per-turn latency, CPU cores busy, host RAM.
Synthetic, authored inputs: an engineering benchmark, not a participant study.
"""
import csv
import gc
import os
import json
import platform
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends.common import SYSTEM, decide, parse_label, decode_audio  # noqa: E402
from backends import load_backend  # noqa: E402
from backends.cpu import CpuBackend  # noqa: E402
BACKEND = os.environ.get('ROBINSAVE_BACKEND', 'cpu')  # 'hailo' for the Stage II A/B on the same corpus

RES = ROOT / 'evaluation' / 'results'
CLIPS = ROOT / 'evaluation' / 'clips'  # synthetic Windows-voice clips, shipped so the kit can replay them
RES.mkdir(parents=True, exist_ok=True)
CLIPS.mkdir(parents=True, exist_ok=True)
PROC = psutil.Process()
DEV = json.loads((ROOT / 'evaluation' / 'intent_dev.json').read_text(encoding='utf-8'))['items']
HOLD = json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
HOLD2 = json.loads((ROOT / 'evaluation' / 'intent_holdout2.json').read_text(encoding='utf-8'))['items']
HOLD3 = json.loads((ROOT / 'evaluation' / 'intent_holdout3.json').read_text(encoding='utf-8'))['items']


def acceptable(item):
    e = item['expected']
    return e if isinstance(e, list) else [e]


def pct(sorted_values, q):
    return sorted_values[min(len(sorted_values) - 1, int(round(q * (len(sorted_values) - 1))))]


def lat(values):
    v = sorted(values)
    return {'median_ms': round(statistics.median(v), 1), 'p95_ms': round(pct(v, .95), 1), 'mean_ms': round(statistics.mean(v), 1)}


def zero_shot(be, text):
    """Same system prompt without the few-shot turns, free decoding (shows what the examples add)."""
    with be.lock:
        r = be.llm.create_chat_completion(messages=[{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': text}],
                                          max_tokens=8, temperature=0)
    return parse_label(r['choices'][0]['message']['content'])


def run_intents(be, items, variant):
    rows = []
    for it in items:
        t0 = time.perf_counter()
        raw = zero_shot(be, it['text']) if variant == 'zeroshot' else be.raw_intent(it['text'], variant == 'constrained')
        final, guarded = decide(it['text'], raw, be.confirm_comply if variant == 'selfcheck' else None)
        ms = (time.perf_counter() - t0) * 1000
        guard = final if guarded else ''
        ok = acceptable(it)
        rows.append({'variant': variant, 'id': it['id'], 'lang': it['lang'], 'text': it['text'], 'expected': '|'.join(ok),
                     'raw_model': raw, 'guard': guard or '', 'final': final, 'raw_correct': raw in ok,
                     'final_correct': final in ok, 'latency_ms': round(ms, 1)})
    return rows


def score(rows):
    n = len(rows)
    comply = [r for r in rows if r['expected'] == 'COMPLY']
    caller = [r for r in rows if r['expected'] == 'VERIFY_CALLER']
    false_rewind = [r for r in rows if r['final'] == 'COMPLY' and 'COMPLY' not in r['expected'].split('|')]
    per_class = {}
    for r in rows:
        k = r['expected'] if '|' not in r['expected'] else 'MIXED'
        c = per_class.setdefault(k, [0, 0])
        c[0] += r['final_correct']
        c[1] += 1
    return {'n': n, 'raw_model_correct': sum(r['raw_correct'] for r in rows),
            'final_correct': sum(r['final_correct'] for r in rows),
            'final_accuracy': round(sum(r['final_correct'] for r in rows) / n, 4),
            'raw_accuracy': round(sum(r['raw_correct'] for r in rows) / n, 4),
            'guard_applied': sum(bool(r['guard']) for r in rows),
            'money_moment_recall': f"{sum(r['final'] == 'COMPLY' for r in comply)}/{len(comply)}",
            'caller_channel_recall': f"{sum(r['final'] == 'VERIFY_CALLER' for r in caller)}/{len(caller)}",
            'false_rewinds': len(false_rewind), 'false_rewind_ids': [r['id'] for r in false_rewind],
            'per_class': {k: f'{a}/{b}' for k, (a, b) in sorted(per_class.items())},
            'errors': [{'id': r['id'], 'text': r['text'], 'expected': r['expected'], 'got': r['final']} for r in rows if not r['final_correct']],
            'latency': lat([r['latency_ms'] for r in rows])}


def write_csv(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


# ---------- synthetic speech for ASR ----------
VOICES = ['Hanhan', 'Yating', 'Zhiwei']


def make_clips(items):
    zh = [it for it in items if it['lang'] == 'zh']
    jobs = []
    for i, it in enumerate(zh):
        v = VOICES[i % 3]
        it['voice'] = v
        text = it['text'].replace('<', ' ').replace('&', ' ')
        jobs.append({'ssml': "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-TW'>"
                             f"<voice name='Microsoft {v}'>{text}</voice></speak>", 'out': str((CLIPS / (it['id'] + '.wav')).resolve())})
    (CLIPS / 'jobs.json').write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'tools' / 'tts_winrt.ps1'),
                    '-Jobs', str(CLIPS / 'jobs.json')], check=True, capture_output=True)
    import win32com.client
    sapi = win32com.client.Dispatch('SAPI.SpVoice')
    voices = sapi.GetVoices()
    sapi.Voice = next(voices.Item(i) for i in range(voices.Count) if 'Zira' in voices.Item(i).GetDescription())
    for it in items:
        if it['lang'] != 'en':
            continue
        it['voice'] = 'Zira'
        stream = win32com.client.Dispatch('SAPI.SpFileStream')
        stream.Format.Type = 22
        stream.Open(str(CLIPS / (it['id'] + '.wav')), 3, False)
        sapi.AudioOutputStream = stream
        sapi.Speak(it['text'], 0)
        stream.Close()


def norm_zh(s, cc):
    return re.sub(r'[\s\W_]+', '', cc.convert(s)).replace('一六五', '165')


def edit_distance(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, y in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (x != y))
    return d[len(b)]


def words(s):
    return re.sub(r"[^a-z0-9' ]+", ' ', s.lower()).split()


def run_asr(be, items):
    import opencc
    cc = opencc.OpenCC('t2s')
    rows = []
    for it in items:
        data = (CLIPS / (it['id'] + '.wav')).read_bytes()
        samples = decode_audio(data)
        dur = len(samples) / 16000
        out = {}
        for prompt in (False, True):
            r = be.transcribe_samples(samples, it['lang'], prompt=prompt)
            out[prompt] = r
        hyp = out[True]['text']
        if it['lang'] == 'zh':
            ref_n, err = norm_zh(it['text'], cc), {}
            for p in (False, True):
                err[p] = edit_distance(ref_n, norm_zh(out[p]['text'], cc)) / max(1, len(ref_n))
            units = len(ref_n)
            traditional = cc.convert(hyp) != hyp or not re.search(r'[一-鿿]', hyp)
        else:
            ref_w, err = words(it['text']), {}
            for p in (False, True):
                err[p] = edit_distance(ref_w, words(out[p]['text'])) / max(1, len(ref_w))
            units, traditional = len(ref_w), None
        rows.append({'id': it['id'], 'lang': it['lang'], 'voice': it.get('voice'), 'reference': it['text'],
                     'hyp_no_prompt': out[False]['text'], 'hyp_domain_prompt': hyp,
                     'error_rate_no_prompt': round(err[False], 4), 'error_rate_domain_prompt': round(err[True], 4),
                     'units': units, 'audio_s': round(dur, 2), 'asr_ms': out[True]['elapsed_ms'],
                     'rtf': round(out[True]['elapsed_ms'] / 1000 / dur, 3), 'traditional_script': traditional,
                     'expected': '|'.join(acceptable(it))})
    return rows


def weighted(rows, key):
    return round(sum(r[key] * r['units'] for r in rows) / max(1, sum(r['units'] for r in rows)), 4)


class Sampler:
    """Samples system-wide CPU% while a workload runs."""
    def __init__(self):
        self.values, self.stop = [], threading.Event()

    def __enter__(self):
        psutil.cpu_percent(None)
        self.t = threading.Thread(target=self.loop, daemon=True)
        self.t.start()
        return self

    def loop(self):
        while not self.stop.wait(0.25):
            self.values.append(psutil.cpu_percent(None))

    def __exit__(self, *a):
        self.stop.set()
        self.t.join()


def host():
    try:
        name = subprocess.run(['powershell', '-NoProfile', '-Command', '(Get-CimInstance Win32_Processor).Name'],
                              capture_output=True, text=True).stdout.strip()
    except Exception:
        name = platform.processor()
    return {'cpu': name, 'logical_cpus': psutil.cpu_count(), 'physical_cores': psutil.cpu_count(logical=False),
            'ram_gb': round(psutil.virtual_memory().total / 2**30, 1), 'os': platform.platform(), 'python': platform.python_version()}


def background_cpu(seconds=3):
    psutil.cpu_percent(None)
    time.sleep(seconds)
    return psutil.cpu_percent(None)


def main():
    sections = set((sys.argv[1] if len(sys.argv) > 1 else 'accuracy,scaling').split(','))
    out = RES / 'benchmark_v2.json'
    summary = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {}
    summary.update({'kind': 'engineering benchmark on authored synthetic inputs; not a participant study',
                    'host': host(), 'gpu_used': False})
    if 'accuracy' in sections:
        accuracy(summary)
    if 'intent' in sections:
        intent_section(summary)
    if 'scaling' in sections:
        scaling_section(summary)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print('done', flush=True)


def accuracy(summary):
    summary['accuracy_run'] = {'date': time.strftime('%Y-%m-%d %H:%M'), 'background_cpu_percent_before': background_cpu()}
    rss0 = PROC.memory_info().rss
    t0 = time.perf_counter()
    be = CpuBackend(threads=6)
    summary['model_load_s_6_threads'] = round(time.perf_counter() - t0, 2)
    summary['host_ram_for_models_mb'] = round((PROC.memory_info().rss - rss0) / 2**20)

    # 1-2. Intent
    all_rows = []
    summary['intent'] = {}
    for name, items in (('dev', DEV), ('holdout', HOLD), ('holdout2', HOLD2)):
        summary['intent'][name] = {}
        for variant in ('constrained', 'unconstrained', 'zeroshot'):
            rows = run_intents(be, items, variant)
            for r in rows:
                r['set'] = name
            all_rows += rows
            summary['intent'][name][variant] = score(rows)
            print(name, variant, summary['intent'][name][variant]['final_correct'], '/', len(rows),
                  summary['intent'][name][variant]['latency'], flush=True)
    write_csv(RES / 'intent_results_v2.csv', all_rows)
    (RES / 'benchmark_v2.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

    # 3. ASR on synthetic speech
    make_clips(HOLD)
    asr_rows = run_asr(be, HOLD)
    for r in asr_rows:
        res = be.intent(r['hyp_domain_prompt']) if r['hyp_domain_prompt'] else {'intent': 'OTHER'}
        r['spoken_intent'] = res['intent']
        r['spoken_intent_correct'] = res['intent'] in r['expected'].split('|')
    write_csv(RES / 'asr_results_v2.csv', asr_rows)
    zh = [r for r in asr_rows if r['lang'] == 'zh']
    en = [r for r in asr_rows if r['lang'] == 'en']
    summary['asr'] = {
        'clips': len(asr_rows), 'zh_voices': VOICES, 'en_voice': 'Zira',
        'zh_cer_no_prompt': weighted(zh, 'error_rate_no_prompt'), 'zh_cer_domain_prompt': weighted(zh, 'error_rate_domain_prompt'),
        'en_wer_no_prompt': weighted(en, 'error_rate_no_prompt'), 'en_wer_domain_prompt': weighted(en, 'error_rate_domain_prompt'),
        'zh_traditional_script_share': round(sum(bool(r['traditional_script']) for r in zh) / len(zh), 3),
        'asr_latency': lat([r['asr_ms'] for r in asr_rows]), 'median_audio_s': statistics.median(r['audio_s'] for r in asr_rows),
        'median_rtf': statistics.median(r['rtf'] for r in asr_rows),
        'spoken_intent_correct': f"{sum(r['spoken_intent_correct'] for r in asr_rows)}/{len(asr_rows)}",
        'text_intent_correct_same_items': summary['intent']['holdout']['unconstrained']['final_correct'],
        'note': 'ASR clips are the 110 holdout #1 replies spoken by synthetic voices',
        'cer_method': 'zh: characters after Traditional->Simplified normalisation and punctuation removal; en: words'}
    print('asr', json.dumps(summary['asr'], ensure_ascii=False), flush=True)
    del be
    gc.collect()


# This benchmark (11-29) measures the single-process backends: with BACKEND=hailo the speech and classifier HEFs are
# called in this process. The station's default is the chip child process (split C), where the classifier is on the
# host CPU, so the older backend is asked for explicitly.
os.environ.setdefault('ROBINSAVE_CHIP_PROCESS', '0')


def intent_section(summary):
    """v2.2 run: deployed path = few-shot + guards + COMPLY self-check ('selfcheck')."""
    summary['intent_run_v2_2'] = {'date': time.strftime('%Y-%m-%d %H:%M'), 'background_cpu_percent_before': background_cpu()}
    be = load_backend(BACKEND, threads=6) if BACKEND == 'cpu' else load_backend(BACKEND)
    wanted = [x for x in (sys.argv[2].split(',') if len(sys.argv) > 2 else ['dev', 'holdout', 'holdout2', 'holdout3'])]
    sets = {'dev': DEV, 'holdout': HOLD, 'holdout2': HOLD2, 'holdout3': HOLD3}
    out_csv = RES / 'intent_results_v2_2.csv'
    rows_all = list(csv.DictReader(out_csv.open(encoding='utf-8-sig'))) if out_csv.exists() else []
    rows_all = [r for r in rows_all if r['set'] not in wanted]
    summary.setdefault('intent', {})
    for name, items in ((n, sets[n]) for n in wanted):
        summary['intent'][name] = {}
        for variant in (('unconstrained', 'selfcheck', 'zeroshot') if BACKEND == 'cpu' else ('unconstrained', 'selfcheck')):
            rows = run_intents(be, items, variant)
            for r in rows:
                r['set'] = name
            rows_all += rows
            summary['intent'][name][variant] = score(rows)
            print(name, variant, summary['intent'][name][variant]['final_correct'], '/', len(rows), flush=True)
        write_csv(out_csv, rows_all)
        (RES / 'benchmark_v2.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    del be
    gc.collect()


def scaling_section(summary):
    # 4. Thread scaling: one participant turn = transcribe a reply + interpret it.
    if not any((CLIPS / (it['id'] + '.wav')).exists() for it in HOLD):
        make_clips(HOLD)
    idle = background_cpu()
    summary['scaling_run'] = {'date': time.strftime('%Y-%m-%d %H:%M'), 'background_cpu_percent_before': idle}
    sample = [it for it in HOLD if (CLIPS / (it['id'] + '.wav')).exists()][::4]
    clips = {it['id']: decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes()) for it in sample}
    scaling = []
    for threads in ((6, 4, 2) if BACKEND == 'cpu' else (0,)):
        rss0 = PROC.memory_info().rss
        t0 = time.perf_counter()
        be = CpuBackend(threads=threads) if BACKEND == 'cpu' else load_backend(BACKEND)
        load = time.perf_counter() - t0
        turn, asr_ms, intent_ms = [], [], []
        cpu0, w0 = PROC.cpu_times(), time.perf_counter()
        with Sampler() as s:
            for it in sample:
                a = be.transcribe_samples(clips[it['id']], it['lang'])
                b = be.intent(a['text'] or it['text'])
                asr_ms.append(a['elapsed_ms'])
                intent_ms.append(b['elapsed_ms'])
                turn.append(a['elapsed_ms'] + b['elapsed_ms'])
        cpu1, w1 = PROC.cpu_times(), time.perf_counter()
        busy = ((cpu1.user - cpu0.user) + (cpu1.system - cpu0.system)) / (w1 - w0)
        scaling.append({'threads': threads, 'turns': len(sample), 'load_s': round(load, 2),
                        'machine_turn': lat(turn), 'asr': lat(asr_ms), 'intent': lat(intent_ms),
                        'process_cores_busy': round(busy, 2), 'system_cpu_percent_mean': round(statistics.mean(s.values), 1) if s.values else None,
                        'host_ram_for_models_mb': round((PROC.memory_info().rss - rss0) / 2**20)})
        print('threads', scaling[-1], flush=True)
        del be
        gc.collect()
    summary['scaling'] = scaling
    summary['notes'] = ['Thread caps on one i5-12400 emulate a smaller CPU budget; they are not measurements of a different PC.',
                        'Machine turn = Whisper transcription + intent inference; excludes participant review time and audio playback.',
                        'Synthetic Windows voices are clearer than older adults on a phone; real-speech accuracy must be measured in the pilot.',
                        'No UGen300/Hailo-10H measurement is included; vendor figures are cited separately in the deck.']


if __name__ == '__main__':
    main()
