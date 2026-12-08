"""The ear for older voices: Paraformer-large (Mandarin, non-autoregressive) on the host CPU.

Published results on speakers aged 75–85 (SeniorTalk) put Paraformer far ahead of Whisper, and it has no Hailo
build. If the UGen300 carries the classifier and the camera, the kit's CPU is free for this model. This script
measures it on our 71 synthetic Mandarin clips, on the least-busy desktop cores: character error rate, time per
reply and CPU-seconds per reply. Model: sherpa-onnx's int8 export of Paraformer-zh (2024-03-09), Simplified output.
    python evaluation/paraformer_arm.py --model <folder with model.int8.onnx and tokens.txt> [--cores 2]
(needs sherpa-onnx, numpy, psutil, av, opencc-python-reimplemented; writes evaluation/results/paraformer_arm.json)
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from backends.common import decode_audio  # noqa: E402
from cores import pick_cores, core_load  # noqa: E402

CLIPS = ROOT / 'evaluation' / 'clips'
HOLD = json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
OUT = ROOT / 'evaluation' / 'results' / 'paraformer_arm.json'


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
    ap.add_argument('--model', required=True)
    ap.add_argument('--cores', type=int, default=2)
    a = ap.parse_args()
    import opencc
    import sherpa_onnx
    me = psutil.Process()
    cores, pick_log = pick_cores(a.cores)
    me.cpu_affinity(cores)
    m = Path(a.model)
    rec = sherpa_onnx.OfflineRecognizer.from_paraformer(paraformer=str(m / 'model.int8.onnx'), tokens=str(m / 'tokens.txt'),
                                                        num_threads=a.cores, sample_rate=16000, feature_dim=80,
                                                        decoding_method='greedy_search')
    cc = opencc.OpenCC('t2s')
    items = [it for it in HOLD if it['lang'] == 'zh' and (CLIPS / (it['id'] + '.wav')).exists()]
    clips = {it['id']: decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes()) for it in items}

    def hear(samples):
        st = rec.create_stream()
        st.accept_waveform(16000, samples)
        rec.decode_stream(st)
        return st.result.text

    hear(clips[items[0]['id']])  # warm-up
    core_load(cores)
    walls, errs, units, heard = [], 0, 0, {}
    c_all = sum(me.cpu_times()[:2])  # each reply is shorter than a CPU-clock tick: CPU time is summed over the batch
    for it in items:
        t0 = time.perf_counter()
        text = hear(clips[it['id']])
        heard[it['id']] = text
        walls.append(time.perf_counter() - t0)
        ref = norm_zh(it['text'], cc)
        errs += edit_distance(ref, norm_zh(text, cc))
        units += len(ref)
    out = {'what': 'Paraformer-zh (sherpa-onnx int8, 2024-03-09) on the host CPU, 71 synthetic Mandarin clips',
           'cores': a.cores, 'clips': len(items), 'zh_cer': round(errs / max(1, units), 4),
           'per_reply': {'median_s': round(statistics.median(walls), 3), 'p95_s': round(pct(walls, 0.95), 3)},
           'cpu_seconds_per_reply': round((sum(me.cpu_times()[:2]) - c_all) / len(items), 3), 'core_load_during': core_load(cores), **pick_log,
           'transcripts': heard,
           'note': 'Synthetic voices, not older adults. Published SeniorTalk results (ages 75–85) are the reason to test it.',
           'date': time.strftime('%Y-%m-%d %H:%M')}
    allr = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    allr[f'{a.cores}core'] = out
    OUT.write_text(json.dumps(allr, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: v for k, v in out.items() if k != 'transcripts'}, indent=2))


if __name__ == '__main__':
    main()
