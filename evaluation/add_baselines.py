"""Add the rules-only baseline and Wilson 95% intervals to benchmark_v2.json (no model calls).

Rules-only = the authored guards alone (what the station does with no model): the
guard label if one fires, otherwise OTHER. Compared with the deployed v2.2 pipeline
on the same held-out replies, this shows what the on-device language model adds.
"""
import csv
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends.common import explicit_guard  # noqa: E402

RES = ROOT / 'evaluation' / 'results'


def wilson(k, n, z=1.96):
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


b = json.loads((RES / 'benchmark_v2.json').read_text(encoding='utf-8'))
rows = list(csv.DictReader((RES / 'intent_results_v2_2.csv').open(encoding='utf-8-sig')))
out = {}
for name in ('dev', 'holdout', 'holdout2', 'holdout3'):
    items = [r for r in rows if r['set'] == name and r['variant'] == 'selfcheck']
    if not items:
        continue
    ok = 0
    money = [0, 0]
    for r in items:
        exp = r['expected'].split('|')
        g = explicit_guard(r['text']) or 'OTHER'
        ok += g in exp
        if r['expected'] == 'COMPLY':
            money[1] += 1
            money[0] += g == 'COMPLY'
    sc = b['intent'][name]['selfcheck']
    out[name] = {'n': len(items), 'rules_only_correct': ok, 'rules_only_money_moments': f'{money[0]}/{money[1]}',
                 'pipeline_correct': sc['final_correct'], 'pipeline_money_moments': sc['money_moment_recall'],
                 'pipeline_accuracy_wilson95': wilson(sc['final_correct'], sc['n']),
                 'rules_only_accuracy_wilson95': wilson(ok, len(items))}
b['rules_only_baseline'] = out
h1, h2 = b['holdout1_frozen_v2_0'], b['holdout2_frozen_v2_1']
h1['accuracy_wilson95'] = wilson(h1['final_correct'], h1['n'])
h2['accuracy_wilson95'] = wilson(h2['final_correct'], h2['n'])
mk, mn = map(int, b['intent']['holdout3']['selfcheck']['money_moment_recall'].split('/'))
b['intent']['holdout3']['selfcheck']['money_moment_wilson95'] = wilson(mk, mn)
(RES / 'benchmark_v2.json').write_text(json.dumps(b, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(out, indent=1))
