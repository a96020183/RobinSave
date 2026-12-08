"""The strongest host-only rival: Intel's own OpenVINO GenAI on the same two pinned desktop cores.

Whisper-Small (OpenVINO INT8) + Qwen2.5-1.5B-Instruct (OpenVINO INT4 or INT8 weights, prefix caching on) run the same participant
turn as evaluation/kit_budget.py: transcribe the clip, label the reply with the same prompt and parser, ask the
YES/NO check when the guards need it. Same 110 synthetic clips, same two physical cores, greedy decoding.
Reports latency, core-seconds per turn, Mandarin character error rate and intent accuracy, so the UGen300 has a
fair CPU baseline to beat in Stage II. A desktop i5, not the kit's N-series CPU.

Models: Hugging Face OpenVINO/whisper-small-int8-ov and OpenVINO/Qwen2.5-1.5B-Instruct-int4-ov or -int8-ov.
--f32 ("tuned") sets f32 inference and KV-cache precision and turns off dynamic activation quantization; without it,
the OpenVINO CPU defaults apply. OpenVINO cannot
load from a non-ASCII path on Windows, so pass ASCII folders:
    python evaluation/openvino_arm.py --whisper C:/ov/whisper-small-int8-ov --qwen C:/ov/Qwen2.5-1.5B-Instruct-int4-ov
(needs openvino-genai 2026.x, numpy, psutil, av, opencc-python-reimplemented; writes evaluation/results/openvino_arm.json)
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends.common import confirm_messages, decide, decode_audio, messages, normalize_transcript, parse_label  # noqa: E402

CLIPS = ROOT / 'evaluation' / 'clips'
HOLD = json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
OUT = ROOT / 'evaluation' / 'results' / 'openvino_arm.json'


def is_right(pred, expected):
    """A reply may accept more than one label (a list, or 'A|B'), as evaluation/benchmark.py scores it."""
    return pred in (expected if isinstance(expected, list) else str(expected).split('|'))


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def norm_zh(s, cc):  # as evaluation/benchmark.py
    return re.sub(r'[\s\W_]+', '', cc.convert(s)).replace('一六五', '165')


def edit_distance(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, y in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (x != y))
    return d[len(b)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--whisper', required=True)
    ap.add_argument('--qwen', required=True)
    ap.add_argument('--cores', type=int, default=2)
    ap.add_argument('--label', default='int4', help='results are kept per label (int4, int8 ...)')
    ap.add_argument('--compare', action='store_true', help='the fair A/B: least-busy cores, per-core load logged, results in fair_ab.json')
    ap.add_argument('--live-process', action='store_true', help='run evaluation/live_load.py (the camera re-finding people at 5 fps) on other cores meanwhile')
    ap.add_argument('--f32', action='store_true', help='tuned: full f32 inference and KV-cache precision, no dynamic activation quantization')
    a = ap.parse_args()
    import openvino_genai as ov_genai
    import opencc
    me = psutil.Process()
    logical, physical = psutil.cpu_count(), psutil.cpu_count(logical=False)
    step = logical // physical if physical else 1
    cores = [k * step for k in range(a.cores)]
    pick_log = {}
    if a.compare:
        sys.path.insert(0, str(ROOT / 'evaluation'))
        from cores import pick_cores, core_load
        cores, pick_log = pick_cores(a.cores)
    me.cpu_affinity(cores)
    psutil.cpu_percent(None)
    time.sleep(3)
    background = psutil.cpu_percent(None)
    props = {'INFERENCE_NUM_THREADS': a.cores}
    stt = ov_genai.WhisperPipeline(a.whisper, 'CPU', **props)
    if a.f32:  # the CPU defaults lower precision; with our prompt that costs about ten replies in 110
        props.update({'INFERENCE_PRECISION_HINT': 'f32', 'KV_CACHE_PRECISION': 'f32', 'DYNAMIC_QUANTIZATION_GROUP_SIZE': 0})
    sc = ov_genai.SchedulerConfig()
    sc.enable_prefix_caching = True  # the CPU twin of the HEF's saved prompt: the long few-shot prefix is reused
    sc.cache_size = 1
    llm = ov_genai.LLMPipeline(a.qwen, 'CPU', scheduler_config=sc, **props)
    tok = llm.get_tokenizer()

    def chat(msgs, max_new):
        prompt = tok.apply_chat_template(msgs, add_generation_prompt=True)
        cfg = ov_genai.GenerationConfig()
        cfg.max_new_tokens, cfg.do_sample = max_new, False
        if hasattr(cfg, 'apply_chat_template'):
            cfg.apply_chat_template = False  # the prompt above is already templated
        return str(llm.generate(prompt, cfg))

    def confirm(text):
        return 'YES' in chat(confirm_messages(text), 3).upper()

    def hear(samples, lang):
        cfg = stt.get_generation_config()
        cfg.language, cfg.task, cfg.num_beams = f'<|{lang}|>', 'transcribe', 1
        return normalize_transcript(str(stt.generate(samples.astype(np.float32).tolist(), cfg)).strip(), lang)

    def cpu_s():
        t = me.cpu_times()
        return t.user + t.system

    sample = [it for it in HOLD if (CLIPS / (it['id'] + '.wav')).exists()]
    clips = {it['id']: decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes()) for it in sample}
    cc = opencc.OpenCC('t2s')
    hear(clips[sample[0]['id']], sample[0]['lang'])
    chat(messages('我不要轉帳'), 8)  # warm-up
    child = det_stats = None
    if a.live_process:  # the camera in its own process on other cores, as a CPU-only kit would run it
        import subprocess
        stats = ROOT / 'work' / 'live_load_stats_ov.json'
        if stats.exists():
            stats.unlink()
        child = subprocess.Popen([str(ROOT / '.venv' / 'Scripts' / 'python.exe'), str(ROOT / 'evaluation' / 'live_load.py'), '--cores', str(a.cores),
                                  '--exclude', ','.join(map(str, cores)), '--stats', str(stats)])
        for _ in range(120):
            if stats.exists():
                break
            time.sleep(0.5)
        time.sleep(3)
    if a.compare:
        core_load(cores)
    walls, cpus, stt_ms, right, errs, units, per_item, zh_walls, empty = [], [], [], 0, 0, 0, {}, [], 0
    for it in sample:
        t, c = time.perf_counter(), cpu_s()
        text = hear(clips[it['id']], it['lang'])
        t_stt = time.perf_counter() - t
        empty += not text.strip()
        raw = parse_label(chat(messages(text), 8))  # the transcript only: an empty one is scored as heard
        final, _ = decide(text, raw, confirm)
        walls.append(time.perf_counter() - t)
        if it['lang'] == 'zh':
            zh_walls.append(walls[-1])
        cpus.append(cpu_s() - c)
        stt_ms.append(1000 * t_stt)
        per_item[it['id']] = final
        right += is_right(final, it['expected'])
        if it['lang'] == 'zh':
            ref = norm_zh(it['text'], cc)
            errs += edit_distance(ref, norm_zh(text, cc))
            units += len(ref)
    if child is not None:
        det_stats = json.loads(stats.read_text(encoding='utf-8'))
        child.terminate()
        child.wait(timeout=30)
    load_during = core_load(cores) if a.compare else None
    typed = sum(is_right(decide(it['text'], parse_label(chat(messages(it['text']), 8)), confirm)[0], it['expected']) for it in sample)
    out = {'what': 'OpenVINO GenAI on the same pinned desktop cores: Whisper-Small INT8 + Qwen2.5-1.5B-Instruct per turn',
           'models': [Path(a.whisper).name, Path(a.qwen).name], 'pinned_logical_cpus': cores,
           'threads': a.cores, 'background_cpu_percent_before': background, 'clips': len(sample),
           'turn': {'median_s': round(statistics.median(walls), 2), 'p95_s': round(pct(walls, 0.95), 2), 'max_s': round(max(walls), 2)},
           'turn_mandarin': {'median_s': round(statistics.median(zh_walls), 2), 'p95_s': round(pct(zh_walls, 0.95), 2)},
           'empty_transcripts': empty, 'weights': 'INT8' if 'int8' in Path(a.qwen).name.lower() else 'INT4',
           'precision': 'tuned: f32 inference and KV cache, no dynamic quantization' if a.f32 else 'OpenVINO CPU defaults',
           'speech_median_ms': round(statistics.median(stt_ms)), 'core_seconds_per_turn': round(statistics.median(cpus), 2),
           'zh_cer': round(errs / max(1, units), 4), 'intent_right': f'{right}/{len(sample)}', 'typed_intent_right': f'{typed}/{len(sample)}',
           'note': ('Tuned: f32 inference and KV cache, no dynamic quantization. ' if a.f32 else 'Untuned: OpenVINO CPU defaults. ')
                   + 'Our prompt and parser through the OpenVINO chat template, greedy decoding.',
           'date': time.strftime('%Y-%m-%d %H:%M'), 'cpu': __import__('platform').processor(),
           **({'live_count_process': det_stats} if det_stats else {})}
    if a.compare:
        cmp_file = ROOT / 'evaluation' / 'results' / 'fair_ab.json'
        fa = json.loads(cmp_file.read_text(encoding='utf-8')) if cmp_file.exists() else {}
        fa[f'openvino_{a.label}_{a.cores}core'] = {**out, 'core_load_during': load_during, **pick_log, 'per_item': per_item}
        cmp_file.write_text(json.dumps(fa, indent=2), encoding='utf-8')
    allr = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    if 'runs' not in allr:
        allr = {'runs': {}}
    allr['runs'][a.label] = out
    OUT.write_text(json.dumps(allr, indent=2), encoding='utf-8')
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
