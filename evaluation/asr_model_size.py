"""Whisper-Base vs Whisper-Small on CPU: Mandarin accuracy and time per reply.

Why: older adults' speech is much harder than our synthetic voices (SeniorTalk reports
64% CER for Whisper-Base zero-shot on speakers aged 75-85, 28.7% for a fine-tuned
Whisper-Small). Hailo ships Whisper-Small for Hailo-10H. This measures what moving up
to Small would cost a CPU-only host. Same clips, settings and scoring as benchmark.py.
Run: .venv/Scripts/python.exe evaluation/asr_model_size.py
"""
import json
import statistics
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from backends.common import ASR_PROMPT, decode_audio, normalize_transcript  # noqa: E402
from benchmark import CLIPS, edit_distance, norm_zh  # noqa: E402

items = [it for it in json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items'] if it['lang'] == 'zh']
items = [it for it in items if (CLIPS / (it['id'] + '.wav')).exists()]


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def run(model, threads, prompt=True, beam=3):
    import opencc
    from faster_whisper import WhisperModel
    cc = opencc.OpenCC('t2s')
    stt = WhisperModel(str(ROOT / 'models' / model), device='cpu', compute_type='int8', cpu_threads=threads, local_files_only=True)
    stt.transcribe(decode_audio((CLIPS / (items[0]['id'] + '.wav')).read_bytes()), language='zh', beam_size=3)
    errs, units, ms, rtf = 0, 0, [], []
    psutil.cpu_percent(None)
    for it in items:
        samples = decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes())
        t0 = time.perf_counter()
        segs, _ = stt.transcribe(samples, language='zh', beam_size=beam, vad_filter=True, initial_prompt=ASR_PROMPT.get('zh') if prompt else None)
        text = normalize_transcript(''.join(s.text for s in segs).strip(), 'zh')
        dt = (time.perf_counter() - t0) * 1000
        ref = norm_zh(it['text'], cc)
        errs += edit_distance(ref, norm_zh(text, cc))
        units += len(ref)
        ms.append(dt)
        rtf.append(dt / 1000 / (len(samples) / 16000))
    load = psutil.cpu_percent(None)
    del stt
    return {'model': model, 'threads': threads, 'setting': 'domain prompt, beam 3' if prompt else 'no prompt, beam 1 (like the HEF path)', 'clips': len(items), 'cer': round(errs / units, 4),
            'median_ms': round(statistics.median(ms)), 'p95_ms': round(pct(ms, 0.95)), 'median_rtf': round(statistics.median(rtf), 3),
            'system_cpu_percent_mean': load}


results = []
for model in ('whisper-base', 'whisper-small'):
    for threads in (4, 2):
        r = run(model, threads)
        results.append(r)
        print(json.dumps(r), flush=True)
    r = run(model, 4, prompt=False, beam=1)  # the HEF takes no initial prompt and decodes greedily
    results.append(r)
    print(json.dumps(r), flush=True)
out = {'date': time.strftime('%Y-%m-%d %H:%M'), 'host': 'Intel i5-12400 desktop, CPU only, other applications running (not controlled)',
       'clips': 'held-out set #1 Mandarin replies, 3 synthetic zh-TW Windows voices (not older adults)', 'settings': 'faster-whisper INT8, beam 3, VAD, domain prompt',
       'results': results,
       'reference': 'SeniorTalk (arXiv 2503.16578, Table 6): Whisper-Base CER 64.02% zero-shot / 38.17% fine-tuned; Whisper-Small 55.83% / 28.69% on speakers aged 75-85'}
# Earlier runs are kept by hand in evaluation/results/asr_model_size.json ('runs'); this writes the latest run alone.
(ROOT / 'work' / 'asr_model_size_latest.json').write_text(json.dumps(out, indent=2), encoding='utf-8')
print('saved')
