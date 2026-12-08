"""Before the UGen300 arrives: does a 4-bit model that behaves like the HEF keep the accuracy?

Hailo compiles Qwen2.5-1.5B-Instruct to A8W4 (4-bit weights, group-wise). The closest CPU stand-in is llama.cpp's
Q4_0 GGUF (4-bit, block-wise). This runs all 248 held-out replies through the station's exact pipeline twice,
with the settings of the Hailo path (free decoding, strict parser, temperature 0.1, seed 17, ≤ 6 tokens; YES/NO
check ≤ 3 tokens; authored guards): once with Q4_K_M (our Stage I model) and once with Q4_0 (the stand-in).
Paired comparison with an exact McNemar test. A stand-in, not the HEF: the real parity test is Stage II.
Run: python evaluation/hef_standin.py   (writes evaluation/results/hef_standin.json)
"""
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from backends.common import confirm_messages, decide, messages, parse_label  # noqa: E402
from benchmark import HOLD, HOLD2, HOLD3, acceptable  # noqa: E402

OUT = ROOT / 'evaluation' / 'results' / 'hef_standin.json'
MODELS = {'Q4_K_M (Stage I)': 'qwen2.5-1.5b-instruct-q4_k_m.gguf', 'Q4_0 (A8W4 stand-in)': 'qwen2.5-1.5b-instruct-q4_0.gguf'}


def load(name, threads=4):
    import faster_whisper  # noqa: F401  on Windows llama.cpp needs the runtime faster-whisper loads first
    from llama_cpp import Llama
    return Llama(model_path=str(ROOT / 'models' / 'qwen' / name), n_gpu_layers=0, n_ctx=1536, n_threads=threads,
                 verbose=False, seed=17, chat_format='chatml')


def ask(llm, msgs, max_tokens):
    r = llm.create_chat_completion(messages=msgs, max_tokens=max_tokens, temperature=0.1, seed=17)
    return r['choices'][0]['message']['content']


def first_token(out):
    import re
    m = re.search(r'[A-Za-z_]+', out)
    return m.group(0).upper() if m else ''


def run(llm, items):
    rows = []
    for it in items:
        raw = parse_label(ask(llm, messages(it['text']), 6))
        final, _ = decide(it['text'], raw, lambda t: first_token(ask(llm, confirm_messages(t), 3)) == 'YES')
        rows.append({'id': it['id'], 'expected': acceptable(it), 'final': final, 'ok': final in acceptable(it)})
    return rows


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def main():
    sets = {'holdout1': HOLD, 'holdout2': HOLD2, 'holdout3': HOLD3}
    items = [it for s in sets.values() for it in s]
    res = {}
    for label, name in MODELS.items():
        llm = load(name)
        t = time.perf_counter()
        res[label] = run(llm, items)
        print(label, sum(r['ok'] for r in res[label]), '/', len(items), round(time.perf_counter() - t), 's', flush=True)
        del llm
    a, b = res['Q4_K_M (Stage I)'], res['Q4_0 (A8W4 stand-in)']
    only_a = sum(x['ok'] and not y['ok'] for x, y in zip(a, b))
    only_b = sum(y['ok'] and not x['ok'] for x, y in zip(a, b))
    comply_ids = {it['id'] for it in items if 'COMPLY' in acceptable(it)}
    out = {
        'what': __doc__.split('\n')[2].strip() + ' Paired run on all held-out replies with the Hailo-path decoding settings.',
        'replies': len(items),
        'settings': 'free decoding + strict parser, temperature 0.1, seed 17, max 6 tokens (+ YES/NO max 3), authored guards',
        'models': {k: {'correct': sum(r['ok'] for r in v), 'accuracy': round(sum(r['ok'] for r in v) / len(v), 4),
                       'money_moments': f"{sum(r['final'] == 'COMPLY' for r in v if r['id'] in comply_ids)}/{len(comply_ids)}",
                       'false_rewinds': sum(r['final'] == 'COMPLY' and 'COMPLY' not in r['expected'] for r in v)}
                   for k, v in res.items()},
        'discordant': {'only_q4_k_m_right': only_a, 'only_q4_0_right': only_b},
        'mcnemar_exact_p': round(mcnemar_exact(only_a, only_b), 4),
        'per_set': {s: {k: f"{sum(r['ok'] for r in v if r['id'] in {it['id'] for it in sets[s]})}/{len(sets[s])}" for k, v in res.items()} for s in sets},
        'date': time.strftime('%Y-%m-%d'),
        'note': "Q4_0 approximates, but is not, Hailo's A8W4 group-wise HEF: llama.cpp quantises activations to 8 bits on the fly per block, while the HEF's 8-bit activations are calibrated statically, which may cost more. Stage II repeats this on the UGen300.",
    }
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
