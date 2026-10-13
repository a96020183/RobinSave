"""Design QA on simulated older-adult phrasings (evaluation/elder_style_sim.json).

AI-written phrasings, not participants: this finds failure modes before a real trial.
For each item it records what the station would do: REPEAT (replay the caller's last line,
decided in prototype/engine.js before any model call) or the intent label from the same
pipeline as the station (model + authored guards + YES/NO self-check).
Run: .venv/Scripts/python.exe evaluation/elder_sim.py [label]   e.g. label = before / after
Writes evaluation/results/elder_style_sim_<label>.json
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends.common import decide  # noqa: E402
from backends.cpu import CpuBackend  # noqa: E402

label = sys.argv[1] if len(sys.argv) > 1 else 'run'
data = json.loads((ROOT / 'evaluation' / 'elder_style_sim.json').read_text(encoding='utf-8'))
items = data['items']
texts = json.dumps([it['text'] for it in items], ensure_ascii=False)
js = ("const E=require('./prototype/engine.js');const t=JSON.parse(process.argv[1]);"
      "process.stdout.write(JSON.stringify(t.map(x=>E.isRepeatRequest?E.isRepeatRequest(x):false)))")
repeat = json.loads(subprocess.run(['node', '-e', js, texts], cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)

be = CpuBackend(threads=4)
rows = []
for it, rep in zip(items, repeat):
    if rep:
        final, raw, guarded = 'REPEAT', None, False
    else:
        raw = be.raw_intent(it['text'])
        final, guarded = decide(it['text'], raw, be.confirm_comply)
    rows.append({'id': it['id'], 'persona': it['persona'], 'text': it['text'], 'expected': it['expected'], 'final': final,
                 'raw_model': raw, 'guard': guarded, 'ok': final in it['expected']})
comply_items = [r for r in rows if r['expected'] == ['COMPLY']]
summary = {
    'label': label, 'date': time.strftime('%Y-%m-%d %H:%M'),
    'kind': 'AI-written simulated older-adult phrasings; development set used to find and fix failure modes; not participants, not held-out',
    'n': len(rows), 'acceptable': sum(r['ok'] for r in rows),
    'repeat_handled': f"{sum(r['final'] == 'REPEAT' for r in rows if r['expected'] == ['REPEAT'])}/{sum(r['expected'] == ['REPEAT'] for r in rows)}",
    'clear_agreements_caught': f"{sum(r['final'] == 'COMPLY' for r in comply_items)}/{len(comply_items)}",
    'false_money_moments': sum(r['final'] == 'COMPLY' and 'COMPLY' not in r['expected'] for r in rows),
    'failures': [{k: r[k] for k in ('id', 'text', 'expected', 'final')} for r in rows if not r['ok']],
    'rows': rows,
}
(ROOT / 'evaluation' / 'results' / f'elder_style_sim_{label}.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in summary.items() if k != 'rows'}, ensure_ascii=False, indent=2))
