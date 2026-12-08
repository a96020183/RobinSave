"""Run 4.3 (+ the classifier half of 4.7): Qwen2.5-1.5B on the UGen300 against the frozen holdouts #2 and #3.

    python tools/hailo_intent_holdout.py            # the chip, then the same prompts on this notebook's CPU
    python tools/hailo_intent_holdout.py --no-cpu   # the chip only

Writes evaluation/results/hailo_intent_holdout.json:
  chip           the deployed path ('selfcheck': few-shot labeller + guards + the YES/NO check on a model COMPLY) and
                 the labeller alone ('unconstrained'), scored with evaluation/benchmark.py score(); format errors (the reply
                 is not exactly one label / YES / NO); missed money moments (expected COMPLY, final not COMPLY); turns the
                 chip did not answer.
  ttft           first token after restoring the labeller's saved context, and the restore itself, on 30 replies.
  host_cpu       system-wide busy CPU-seconds per classification minus an idle baseline (hailo_day1.py's instrument).
  prompt_format  the two prefill checks and 20 dev replies with plain-string and content-list prompts.
  cpu_same_host  the same prompts and items through backends.cpu on this notebook (llama.cpp, 2 threads as the kit's spare).
  cpu_reference  the numbers already in evaluation/results (i5-12400; holdout #2 was run with the v2.1 prompt).
Qwen stays on the chip even if its start-up gate fails (tools/hailo_harness.py): this measures the chip; it does not
decide where the station runs the classifier.
"""
import argparse
import csv
import re
import statistics
import time
import traceback

import psutil

from hailo_harness import RES, ROOT, chip_qwen, device_state, write
from hailo_meta import meta

OUT = RES / 'hailo_intent_holdout.json'
SETS = ('holdout2', 'holdout3')


def med(xs):
    return round(statistics.median(xs), 3) if xs else None


def p95(xs):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3) if xs else None


def busy_cpu():
    t = psutil.cpu_times()
    return sum(t) - t.idle - getattr(t, 'iowait', 0.0)


def idle_rate(seconds=20):
    c0, w0 = busy_cpu(), time.perf_counter()
    time.sleep(seconds)
    return (busy_cpu() - c0) / (time.perf_counter() - w0)


def format_errors(log):
    """Replies that are not exactly one label (labeller) or YES/NO (check); None = the chip gave no reply."""
    from backends.common import INTENTS
    exact = {'intent': re.compile(r'\s*(%s)\s*[.。]?\s*' % '|'.join(INTENTS)), 'confirm': re.compile(r'\s*(YES|NO)\s*[.。]?\s*', re.I)}
    out = {'calls': len(log), 'no_reply': 0, 'not_exact': 0, 'examples': []}
    for name, raw, err in log:
        if raw is None:
            out['no_reply'] += 1
            out['examples'].append({'persona': name, 'error': err})
        elif not exact[name].fullmatch(raw):
            out['not_exact'] += 1
            if len(out['examples']) < 12:
                out['examples'].append({'persona': name, 'raw': raw[:60]})
    return out


def run_set(be, items, variant, chip=True):
    from benchmark import run_intents, score
    if chip:
        be.raw_log.clear()
        failed0 = be.no_cpu.calls
    c0, w0 = busy_cpu(), time.perf_counter()
    rows = run_intents(be, items, variant)
    cpu_s, wall_s = busy_cpu() - c0, time.perf_counter() - w0
    s = score(rows)
    missed = [r['id'] for r in rows if 'COMPLY' in r['expected'].split('|') and r['final'] != 'COMPLY']
    s.update({'money_moment_misses': len(missed), 'money_moment_miss_ids': missed, 'wall_s': round(wall_s, 1),
              'busy_cpu_s': round(cpu_s, 1)})
    if chip:
        s['format'] = format_errors(be.raw_log)
        s['chip_did_not_answer'] = be.no_cpu.calls - failed0
    return s, rows


def ttft(be, items):
    from backends.hailo import _user
    if 'intent' not in be.snapshots:
        return {'skipped': 'no saved labeller context on the chip'}
    restore, first, total = [], [], []
    for it in items:
        with be.device_call(10):
            t0 = time.perf_counter()
            be.llm.load_context(be.snapshots['intent'])
            t1 = time.perf_counter()
            kw = dict(prompt=_user(it['text']), temperature=0.1, seed=17, max_generated_tokens=6)
            if getattr(be, '_do_sample_ok', True):
                kw['do_sample'] = False
            t_first = None
            with be.llm.generate(**kw) as gen:
                for _ in gen:
                    if t_first is None:
                        t_first = time.perf_counter()
            t2 = time.perf_counter()
        restore.append(t1 - t0)
        if t_first is not None:
            first.append(t_first - t1)
        total.append(t2 - t0)
    return {'replies': len(items), 'restore_median_s': med(restore), 'restore_p95_s': p95(restore),
            'ttft_after_restore_median_s': med(first), 'ttft_after_restore_p95_s': p95(first),
            'restore_plus_ttft_median_s': round(med(restore) + med(first), 3) if first else None,
            'whole_reply_median_s': med(total), 'whole_reply_p95_s': p95(total),
            'note': 'TTFT = first streamed token after load_context(saved labeller context) returned; max 6 tokens per reply'}


def prompt_format(be, dev):
    import backends.hailo as hm
    from backends.common import CONFIRM_FEWSHOT, FEWSHOT, confirm_messages, messages
    default, out = hm.STRUCTURED, {}
    saved = dict(be.snapshots)
    try:
        for listed in (False, True):
            hm.STRUCTURED = listed
            got = {}
            for name, builder, shots in (('intent', lambda t: messages(t, structured=listed), FEWSHOT),
                                         ('confirm', lambda t: confirm_messages(t, structured=listed), CONFIRM_FEWSHOT)):
                be.snapshots.pop(name, None)
                try:
                    be._snapshot(name, builder, shots)
                    got[name + '_prefill'] = 'ok'
                except Exception as exc:
                    got[name + '_prefill'] = repr(exc)[:200]
            right = sum(be.raw_intent(it['text']) in (it['expected'] if isinstance(it['expected'], list) else [it['expected']]) for it in dev)
            got['dev20_labeller_raw_correct'] = f'{right}/{len(dev)}'
            out['lists' if listed else 'strings'] = got
    finally:
        hm.STRUCTURED = default
        be.snapshots.clear()
        be.snapshots.update(saved)  # back to what the measurements above used
    out['default'] = 'lists' if default else 'strings'
    return out


def cpu_reference():
    """The existing CPU numbers (not this notebook): holdout #3 from v2.2, holdout #2 from v2.1."""
    from benchmark import score
    ref = {}
    for fname, wanted, prompt in (('intent_results_v2_2.csv', 'holdout3', 'v2.2'), ('intent_results_v2.1.csv', 'holdout2', 'v2.1')):
        rows = [r for r in csv.DictReader((RES / fname).open(encoding='utf-8-sig')) if r['set'] == wanted]
        for r in rows:
            r['raw_correct'] = r['raw_correct'] == 'True'
            r['final_correct'] = r['final_correct'] == 'True'
            r['latency_ms'] = float(r['latency_ms'])
        for variant in sorted({r['variant'] for r in rows}):
            s = score([r for r in rows if r['variant'] == variant])
            missed = [r['id'] for r in rows if r['variant'] == variant and 'COMPLY' in r['expected'].split('|') and r['final'] != 'COMPLY']
            ref.setdefault(wanted, {})[variant] = {k: s[k] for k in ('n', 'final_correct', 'raw_model_correct', 'money_moment_recall',
                                                                     'false_rewinds', 'latency')}
            ref[wanted][variant].update(money_moment_misses=len(missed), source=f'evaluation/results/{fname}', prompt=prompt)
    import json
    bench = json.loads((RES / 'benchmark_v2.json').read_text(encoding='utf-8'))
    ref['host'] = bench.get('host')
    ref['holdout2_frozen_v2_1'] = bench.get('holdout2_frozen_v2_1')
    return ref


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-cpu', action='store_true')
    args = ap.parse_args()
    import benchmark
    items = {'holdout2': benchmark.HOLD2, 'holdout3': benchmark.HOLD3}
    report = {'meta': meta(), 'sets': {k: len(v) for k, v in items.items()}, 'chip': {}, 'errors': []}
    write(OUT, report)
    be = None
    try:
        t = time.perf_counter()
        be = chip_qwen(warm_up=False)
        report['chip_start'] = {'load_s': round(time.perf_counter() - t, 1), 'start_up_gate': be.gate,
                                'self_test': be.self_test, 'snapshots': sorted(be.snapshots), 'startup': be.startup,
                                'station_would_run_classifier_on': 'host CPU' if be.gate else 'UGen300'}
        write(OUT, report)
        report['host_idle_cpu_s_per_s'] = round(idle_rate(), 3)
        for name in SETS:
            report['chip'][name] = {}
            for variant in ('unconstrained', 'selfcheck'):
                s, _ = run_set(be, items[name], variant)
                n_calls = s['format']['calls'] or 1
                s['host_cpu_s_per_classifier_call'] = round(max(0.0, s['busy_cpu_s'] - report['host_idle_cpu_s_per_s'] * s['wall_s']) / n_calls, 3)
                report['chip'][name][variant] = s
                print(name, variant, s['final_correct'], '/', s['n'], 'format', s['format']['not_exact'], 'money missed', s['money_moment_misses'], flush=True)
                write(OUT, report)
        report['ttft'] = ttft(be, (items['holdout2'] + items['holdout3'])[:30])
        write(OUT, report)
        import json
        dev = json.loads((ROOT / 'evaluation' / 'intent_dev.json').read_text(encoding='utf-8'))['items'][:20]
        report['prompt_format'] = prompt_format(be, dev)
    except Exception as exc:
        report['errors'].append({'where': 'chip', 'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1200:]})
    finally:
        if be is not None:
            t = time.perf_counter()
            be.release()  # a normal ending: the next process must find the device free
            report['release_s'] = round(time.perf_counter() - t, 1)
        report['device_after_release'] = device_state()
        write(OUT, report)
    if not args.no_cpu:
        try:
            from backends.cpu import CpuBackend
            t = time.perf_counter()
            cpu = CpuBackend(threads=2, stt=False)
            report['cpu_same_host'] = {'load_s': round(time.perf_counter() - t, 1), 'threads': 2,
                                       'note': 'llama.cpp Q4_K_M GGUF on this notebook (i7-7500U), the same prompts and items'}
            for name in SETS:
                report['cpu_same_host'][name] = {}
                for variant in ('unconstrained', 'selfcheck'):
                    s, _ = run_set(cpu, items[name], variant, chip=False)
                    report['cpu_same_host'][name][variant] = s
                    print('cpu', name, variant, s['final_correct'], '/', s['n'], flush=True)
                    write(OUT, report)
        except Exception as exc:
            report['errors'].append({'where': 'cpu_same_host', 'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1200:]})
    try:
        report['cpu_reference'] = cpu_reference()
    except Exception as exc:
        report['errors'].append({'where': 'cpu_reference', 'error': repr(exc)[:300]})
    write(OUT, report)
    print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    main()
