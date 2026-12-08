"""Desk estimate of a spoken turn on the UGen300 from Hailo's published decode rates (not a measurement).

For each Mandarin reply in held-out set #1 (the 71 synthetic clips): speech-to-text tokens = characters x 1.0-1.5
(Whisper's byte-level tokens for Chinese), decoded at the GenAI zoo's rate for Whisper-Small (10.61 tokens/s) or
Whisper-Base (25.32 tokens/s); then Qwen2.5-1.5B: 0.37 s to first token + 6 label tokens at 7.35 tokens/s.
Encoder time and the occasional YES/NO check are left out: day 1 measures them. Also gives the worst case the deck
names: a full 6 s Mandarin window of about 40 tokens.
Run: python evaluation/hef_latency_estimate.py   (writes evaluation/results/hef_latency_estimate.json)
"""
import json
import statistics
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / 'evaluation' / 'clips'
RATES = {'Whisper-Small': 10.61, 'Whisper-Base': 25.32}  # tokens/s, hailo_model_zoo_genai MODELS.rst [S23]
QWEN = 0.37 + 6 / 7.35


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


items = [it for it in json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
         if it['lang'] == 'zh' and (CLIPS / (it['id'] + '.wav')).exists()]
secs = []
for it in items:
    with wave.open(str(CLIPS / (it['id'] + '.wav'))) as w:
        secs.append(w.getnframes() / w.getframerate())
chars = [len(''.join(ch for ch in it['text'] if '㐀' <= ch <= '鿿')) for it in items]
out = {'what': __doc__.strip().split('\n')[0], 'clips': len(items), 'audio_s': {'median': round(statistics.median(secs), 1), 'max': round(max(secs), 1)},
       'characters': {'median': statistics.median(chars), 'max': max(chars)}, 'qwen_s': round(QWEN, 2), 'models': {},
       'full_6s_window_40_tokens_s': {m: round(40 / r + QWEN, 1) for m, r in RATES.items()},
       'not_included': 'encoder time, audio transfer over USB, the YES/NO check on replies that look like agreement',
       'date': time.strftime('%Y-%m-%d')}
for m, r in RATES.items():
    lo = [c * 1.0 / r + QWEN for c in chars]
    hi = [c * 1.5 / r + QWEN for c in chars]
    out['models'][m] = {'median_s': [round(statistics.median(lo), 1), round(statistics.median(hi), 1)],
                        'p95_s': [round(pct(lo, 0.95), 1), round(pct(hi, 0.95), 1)], 'max_s': [round(max(lo), 1), round(max(hi), 1)]}
(ROOT / 'evaluation' / 'results' / 'hef_latency_estimate.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(out, ensure_ascii=False, indent=1))
