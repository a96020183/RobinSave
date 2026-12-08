"""Run 4.7 (speech half): the CPU baseline for the chip's Mandarin numbers in hailo_day1.json, on this notebook.

    python tools/hailo_cpu_asr_baseline.py

Same 71 synthetic Mandarin clips and the same CER as tools/hailo_day1.py (OpenCC s2twp output, Traditional->Simplified
and punctuation removed before the edit distance). Whisper on the CPU with no prompt and beam 1, as the chip runs it:
  product_path  backends.cpu settings (faster-whisper VAD, condition_on_previous_text off) with prompt=False, beam=1
  chip_windows  the chip's own windows: backends.common.speech_chunks at ZH_WINDOW_S (6 s), each window decoded alone
for Whisper-Base and Whisper-Small (int8, 2 threads), plus Paraformer-zh, the station's host ear. Host CPU per clip is
system-wide busy CPU-seconds minus an idle baseline. Whisper-Small (Systran/faster-whisper-small) is downloaded to
models/whisper-small if missing; its revision is recorded. The chip is not used.
Writes evaluation/results/hailo_cpu_asr_baseline.json.
"""
import os
import statistics
import time
import traceback

import psutil

from hailo_harness import CLIPS, RES, ROOT, write, zh_clips
from hailo_meta import meta

OUT = RES / 'hailo_cpu_asr_baseline.json'


def busy_cpu():
    t = psutil.cpu_times()
    return sum(t) - t.idle - getattr(t, 'iowait', 0.0)


def ensure_small():
    folder = ROOT / 'models' / 'whisper-small'
    from huggingface_hub import HfApi, snapshot_download
    rev = HfApi().model_info('Systran/faster-whisper-small').sha
    if not (folder / 'model.bin').exists():
        snapshot_download('Systran/faster-whisper-small', revision=rev, local_dir=folder,
                          allow_patterns=['*.bin', '*.json', '*.txt', 'README.md', 'LICENSE*'])
    return rev


def main():
    import opencc
    from faster_whisper import WhisperModel
    from backends.common import decode_audio, normalize_transcript, speech_chunks
    from backends.hailo import ZH_WINDOW_S
    from benchmark import edit_distance, norm_zh
    cc = opencc.OpenCC('t2s')
    items = zh_clips()
    audio = {it['id']: decode_audio((CLIPS / (it['id'] + '.wav')).read_bytes()) for it in items}
    report = {'meta': meta(device=False), 'clips': len(items), 'arms': {}, 'errors': [],
              'chip_reference': 'evaluation/results/hailo_day1.json steps.speech (Whisper HEFs, 6 s windows, language zh)'}
    try:
        report['whisper_small_revision'] = ensure_small()
    except Exception as exc:
        report['errors'].append({'where': 'whisper-small download', 'error': repr(exc)[:300]})
    c0, w0 = busy_cpu(), time.perf_counter()
    time.sleep(15)
    idle = (busy_cpu() - c0) / (time.perf_counter() - w0)
    report['host_idle_cpu_s_per_s'] = round(idle, 3)

    def score(name, hear):
        errs = units = 0
        times, cpu = [], []
        for it in items:
            c0, t = busy_cpu(), time.perf_counter()
            text = normalize_transcript(hear(audio[it['id']]), 'zh')
            dt = time.perf_counter() - t
            times.append(dt)
            cpu.append(max(0.0, busy_cpu() - c0 - idle * dt))
            ref = norm_zh(it['text'], cc)
            errs += edit_distance(ref, norm_zh(text, cc))
            units += len(ref)
        report['arms'][name] = {'cer': round(errs / max(1, units), 4), 'median_s': round(statistics.median(times), 3),
                                'p95_s': round(sorted(times)[int(round(0.95 * (len(times) - 1)))], 3),
                                'host_cpu_s_per_clip_median': round(statistics.median(cpu), 3)}
        print(name, report['arms'][name], flush=True)
        write(OUT, report)

    os.environ['HF_HUB_OFFLINE'] = '1'
    for size in ('base', 'small'):
        folder = ROOT / 'models' / f'whisper-{size}'
        if not (folder / 'model.bin').exists():
            report['errors'].append({'where': f'whisper-{size}', 'error': 'model missing'})
            continue
        try:
            m = WhisperModel(str(folder), device='cpu', compute_type='int8', cpu_threads=2, local_files_only=True)

            def product(x, m=m):
                segs, _ = m.transcribe(x, language='zh', beam_size=1, vad_filter=True, condition_on_previous_text=False,
                                       initial_prompt=None)
                return ''.join(s.text for s in segs).strip()

            def windows(x, m=m):
                out = []
                for c in speech_chunks(x, max_s=ZH_WINDOW_S):
                    segs, _ = m.transcribe(c, language='zh', beam_size=1, vad_filter=False, condition_on_previous_text=False,
                                           initial_prompt=None)
                    out.append(''.join(s.text for s in segs))
                return ''.join(out).strip()
            score(f'whisper-{size} cpu · product_path · no prompt · beam 1', product)
            score(f'whisper-{size} cpu · chip_windows {ZH_WINDOW_S:g} s · no prompt · beam 1', windows)
            del m
        except Exception as exc:
            report['errors'].append({'where': f'whisper-{size}', 'error': repr(exc)[:300], 'trace': traceback.format_exc()[-800:]})
    try:
        from backends.cpu import ParaformerStt
        pf = ParaformerStt(threads=2)
        score('paraformer-zh cpu (station host ear)', lambda x: pf.transcribe_samples(x, 'zh')['text'])
    except Exception as exc:
        report['errors'].append({'where': 'paraformer', 'error': repr(exc)[:300]})
    write(OUT, report)
    print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    main()
