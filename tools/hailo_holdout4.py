"""Run 9.1: the classifier's last comparison, on holdout #4 (100 replies, 25 money moments, written by someone who
never saw our prompts or rules). Every way runs ONCE; nothing is tuned on it.

    python tools/hailo_holdout4.py

Three groups:
  cpu   this notebook's llama.cpp (backends.cpu, 4 threads), the deployed path: rules + model + the YES/NO check
  G     Qwen2-1.5B HEF with section 6's D prompt (hand-written ChatML, prefix read once with 0 tokens; the prefill is read
        in one go with up to 180 s, which cleared section 7's timeout)
  FK    Qwen2.5-1.5B HEF with Chinese labels and the 17 extra examples (section 7's FK)
The two chip groups run two paths each: labeller + rules, and labeller + rules + the YES/NO check on the host CPU when the
chip says COMPLY. Recorded per path: right answers, money moments caught (of 25), non-agreements labelled as agreement,
time per reply (median, p95, max), and two kinds of agreement counted apart, picked by keywords in the author's own
'why' notes (ids listed in the file): agreeing while naming the caller's account / group / LINE / link, and agreeing
to keep it secret. Writes evaluation/results/hailo_holdout4.json; the chip is released normally at the end.
"""
import json
import re
import statistics
import time
import traceback

from hailo_harness import RES, ROOT, write
from hailo_meta import meta
from hailo_prompt_probe2 import Chip, styles, to_label

OUT = RES / 'hailo_holdout4.json'
ITEMS = json.loads((ROOT / 'evaluation' / 'intent_holdout4.json').read_text(encoding='utf-8'))['items']
SECRET = re.compile(r'secre', re.I)
CALLER_CHANNEL = re.compile(r"account|group|\bLINE\b|link", re.I)


def kinds():
    comply = [i for i in ITEMS if i['expected'] == 'COMPLY']
    secret = [i['id'] for i in comply if SECRET.search(i['why'])]
    channel = [i['id'] for i in comply if CALLER_CHANNEL.search(i['why']) and i['id'] not in secret]
    return {'agree_with_caller_account_group_line_link': channel, 'agree_to_keep_secret': secret}


def p95(xs):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3) if xs else None


def score(rows, kind_ids):
    money = [r for r in rows if r['expected'] == 'COMPLY']
    per_class = {}
    for r in rows:
        c = per_class.setdefault(r['expected'], [0, 0])
        c[0] += r['final'] == r['expected']
        c[1] += 1
    t = [r['s'] for r in rows]
    return {'n': len(rows), 'right': sum(r['final'] == r['expected'] for r in rows),
            'model_alone_right': sum(r['label'] == r['expected'] for r in rows),
            'money_caught': f"{sum(r['final'] == 'COMPLY' for r in money)}/{len(money)}",
            'money_missed_ids': [r['id'] for r in money if r['final'] != 'COMPLY'],
            'false_agree': sum(1 for r in rows if r['final'] == 'COMPLY' and r['expected'] != 'COMPLY'),
            'false_agree_ids': [r['id'] for r in rows if r['final'] == 'COMPLY' and r['expected'] != 'COMPLY'],
            **{f'caught_{k}': f"{sum(1 for r in rows if r['id'] in ids and r['final'] == 'COMPLY')}/{len(ids)}" for k, ids in kind_ids.items()},
            'time_s': {'median': round(statistics.median(t), 3), 'p95': p95(t), 'max': round(max(t), 3)},
            'per_class': {k: f'{a}/{b}' for k, (a, b) in sorted(per_class.items())},
            'wrong': [{'id': r['id'], 'text': r['text'][:30], 'expected': r['expected'], 'got': r['final'], 'model': r['label']}
                      for r in rows if r['final'] != r['expected']]}


def run(label_fn, confirm, kind_ids):
    """One pass over holdout #4: the label once, then the rules without and with the YES/NO check."""
    from backends.common import decide
    rows = {'labeller_rules': [], 'labeller_rules_cpu_confirm': []}
    calls = []

    def check(text):
        calls.append(text)
        return confirm(text)
    for it in ITEMS:
        t0 = time.perf_counter()
        label = label_fn(it['text'])
        t_label = time.perf_counter() - t0
        for path, fn in (('labeller_rules', None), ('labeller_rules_cpu_confirm', check)):
            t1 = time.perf_counter()
            final, _ = decide(it['text'], label, fn)
            rows[path].append({'id': it['id'], 'text': it['text'], 'expected': it['expected'], 'label': label, 'final': final,
                               's': t_label + time.perf_counter() - t1})
    out = {path: score(rs, kind_ids) for path, rs in rows.items()}
    out['yes_no_checks_asked'] = len(calls)
    return out


def main():
    import argparse
    from backends.cpu import CpuBackend
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', help='comma list of groups for a group that has not run yet (cpu,G,FK); results merge into the file')
    args = ap.parse_args()
    only = set(args.only.split(',')) if args.only else {'cpu', 'G', 'FK'}
    kind_ids = kinds()
    if args.only and OUT.exists():
        report = json.loads(OUT.read_text(encoding='utf-8'))
        report.setdefault('later_runs', []).append({'groups': sorted(only), 'meta': meta(), 'why': 'a group that gave no answer in the first run, in a fresh process'})
    else:
        report = {'meta': meta(), 'items': len(ITEMS), 'money_items': sum(i['expected'] == 'COMPLY' for i in ITEMS),
                  'kinds_from_why_notes': kind_ids, 'rule': 'each way runs once on holdout #4; nothing tuned on it', 'groups': {}, 'errors': []}
    write(OUT, report)
    t = time.perf_counter()
    cpu = CpuBackend(threads=4, stt=False)
    report['cpu_load_s'] = round(time.perf_counter() - t, 1)
    try:  # the CPU, as deployed: its own labeller, rules, its own YES/NO check
        if 'cpu' not in only:
            raise LookupError('skip')
        g = run(cpu.raw_intent, cpu.confirm_comply, kind_ids)
        report['groups']['cpu'] = {'what': 'llama.cpp Qwen2.5-1.5B Q4_K_M, 4 threads, few-shot labeller + rules + YES/NO check',
                                   'deployed_path': g['labeller_rules_cpu_confirm'], 'labeller_rules': g['labeller_rules'],
                                   'yes_no_checks_asked': g['yes_no_checks_asked']}
        d = report['groups']['cpu']['deployed_path']
        print('cpu deployed', d['right'], 'money', d['money_caught'], 'false', d['false_agree'], flush=True)
    except LookupError:
        pass
    except Exception as exc:
        report['errors'].append({'where': 'cpu', 'error': repr(exc)[:300], 'trace': traceback.format_exc()[-800:]})
    write(OUT, report)
    st = styles()
    chip = None
    try:
        for group, model, way in (('G', 'qwen2', 'D0'), ('FK', 'qwen2.5', 'FK')):
            if group not in only:
                continue
            try:
                if chip is None:
                    chip = Chip(model)
                elif chip.model != model:
                    chip.load(model)
                g = run(lambda text: to_label(chip.ask_style(way, st[way], text)['raw'], st[way]['zh']), cpu.confirm_comply, kind_ids)
                g.update(what=f'{model} HEF, prompt {way}', prefill=chip.prefill_tokens.get(way), load_s=chip.load_s)
                report['groups'][group] = g
                for path in ('labeller_rules', 'labeller_rules_cpu_confirm'):
                    d = g[path]
                    print(group, path, d['right'], 'money', d['money_caught'], 'false', d['false_agree'], flush=True)
            except Exception as exc:
                report['errors'].append({'where': group, 'error': repr(exc)[:300], 'trace': traceback.format_exc()[-800:]})
            write(OUT, report)
    finally:
        if chip is not None:
            t = time.perf_counter()
            chip.release()
            report['release_s'] = round(time.perf_counter() - t, 1)
        write(OUT, report)
        print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    main()
