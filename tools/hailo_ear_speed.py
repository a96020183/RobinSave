"""Run 11.2: the ears alone on this notebook. Each ear hears the 71 Mandarin clips of evaluation/clips once.

    python tools/hailo_ear_speed.py [--ears paraformer,qwen3,dolphin] [--threads 2,4]

Ears: Paraformer-zh (the station's ear today) and the two sherpa-onnx ears the 12-01 build can switch to
(ROBINSAVE_EAR=qwen3 | dolphin, backends.cpu.SherpaEar, models in models/asr_tw). Per ear and thread count: the
seconds per reply (median, p95, max; the first clip is a warm-up and not counted), the host CPU while it hears (mean,
peak, sampled every 0.25 s), the process memory after loading, and, as a cross-check against the desktop's table, the
character error rate on the 71 references (Simplified-folded, as hailo_three_arms.agreement). Nothing else runs on the
chip or the CPU meanwhile. i7-7500U notebook numbers. Writes evaluation/results/hailo_ear_speed.json.
"""
import argparse
import gc
import statistics
import threading
import time

import psutil

from hailo_harness import CLIPS, RES, write, zh_clips
from hailo_meta import meta

OUT = RES / 'hailo_ear_speed.json'


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return {'n': len(xs), 'median': round(statistics.median(xs), 3), 'p95': round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3),
            'max': round(xs[-1], 3)}


class CpuSampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.samples, self.stop = [], threading.Event()
        psutil.cpu_percent(None)

    def run(self):
        while not self.stop.wait(0.25):
            self.samples.append(psutil.cpu_percent(None))


def load(kind, threads):
    from backends.cpu import ParaformerStt, SherpaEar
    return ParaformerStt(threads=threads) if kind == 'paraformer' else SherpaEar(kind, threads=threads)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ears', default='paraformer,qwen3,dolphin')
    ap.add_argument('--threads', default='2,4')
    args = ap.parse_args()
    import opencc
    from backends.common import decode_audio
    from benchmark import edit_distance, norm_zh
    cc = opencc.OpenCC('t2s')
    clips = zh_clips()
    audio = {c['id']: decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()) for c in clips}
    report = {'meta': meta(device=False), 'what': '71 Mandarin clips, each ear once per thread count; nothing else running',
              'clip_seconds': stats([len(a) / 16000 for a in audio.values()]), 'runs': []}
    proc = psutil.Process()
    for kind in args.ears.split(','):
        for threads in (int(t) for t in args.threads.split(',')):
            rec = {'ear': kind, 'threads': threads}
            try:
                t = time.perf_counter()
                rss0 = proc.memory_info().rss
                ear = load(kind, threads)
                rec['load_s'] = round(time.perf_counter() - t, 1)
                rec['rss_added_mb'] = round((proc.memory_info().rss - rss0) / 2 ** 20)
                rec['model'] = getattr(ear, 'stt_model', kind)
                ear.transcribe_samples(audio[clips[0]['id']], 'zh')  # warm-up, not counted
                cpu = CpuSampler()
                cpu.start()
                secs, errs, ref_len = [], 0, 0
                for c in clips:
                    t = time.perf_counter()
                    text = ear.transcribe_samples(audio[c['id']], 'zh')['text'] or ''
                    secs.append(time.perf_counter() - t)
                    ref = norm_zh(c['text'], cc)
                    errs += edit_distance(ref, norm_zh(text, cc))
                    ref_len += len(ref)
                cpu.stop.set()
                cpu.join(2)
                rec.update(reply_s=stats(secs), seconds_per_audio_second=round(sum(secs) / sum(len(audio[c['id']]) / 16000 for c in clips), 3),
                           host_cpu={'mean_pct': round(statistics.mean(cpu.samples), 1) if cpu.samples else None,
                                     'peak_pct': max(cpu.samples) if cpu.samples else None},
                           mandarin_cer=round(errs / max(1, ref_len), 4), clips=len(clips))
                del ear
                gc.collect()
            except Exception as exc:
                rec['error'] = repr(exc)[:300]
            report['runs'].append(rec)
            write(OUT, report)
            print(kind, threads, rec.get('reply_s'), 'cpu', rec.get('host_cpu'), 'cer', rec.get('mandarin_cer'), rec.get('error', ''), flush=True)


if __name__ == '__main__':
    main()
