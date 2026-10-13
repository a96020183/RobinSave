"""Turn the team's informal older-adult trial into evaluation/results/senior_trial.json.

Inputs (all optional, all anonymous), in work/senior_trial/:
  senior_voice_check_*.csv   exported by prototype/voice-check.html (also picked up from Downloads)
  試玩紀錄.csv               one row per older adult, from the paper record sheet
  一句話回饋.txt             one quote per line: 角色｜一句話｜可公開(是/否)
Only aggregates and quotes marked 可公開=是 are written. Run with --dry-run to print without writing.
Then rebuild the deck: python tools/build_deck.py && python tools/export_deck.py
"""
import csv
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN = Path(os.environ.get('SENIOR_TRIAL_DIR', ROOT / 'work' / 'senior_trial'))  # override only for tests
IN.mkdir(parents=True, exist_ok=True)
OUT = Path(os.environ.get('SENIOR_TRIAL_OUT', ROOT / 'evaluation' / 'results' / 'senior_trial.json'))

if 'SENIOR_TRIAL_DIR' not in os.environ:
    for f in (Path.home() / 'Downloads').glob('senior_voice_check_*.csv'):
        if not (IN / f.name).exists():
            shutil.copy2(f, IN / f.name)


def rows(path):
    with open(path, encoding='utf-8-sig', newline='') as fh:
        return [r for r in csv.DictReader(fh)]


voice = [r for f in sorted(IN.glob('senior_voice_check_*.csv')) for r in rows(f) if not r.get('skipped') and not r.get('error')]
people = sorted({(r['code'], r.get('age', ''), r.get('lang', '')) for r in voice})
fl = lambda v: float(v) if v not in (None, '') else None
cb = [fl(r['cer_base']) for r in voice if fl(r.get('cer_base')) is not None]
cs = [fl(r['cer_small']) for r in voice if fl(r.get('cer_small')) is not None]
mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
out = {'kind': 'informal usability and speech check with older adults; not a study; consent read aloud; no names, audio or transcripts kept',
       'imported': time.strftime('%Y-%m-%d %H:%M')}
if voice:
    out['voice_check'] = {'people': len(people), 'phrases': len(voice), 'cer_base': mean(cb), 'cer_small': mean(cs),
                          'phrases_with_small': len(cs), 'intent_correct': sum(int(r.get('intent_ok') or 0) for r in voice),
                          'by_language': dict(Counter(p[2] for p in people)), 'by_age': dict(Counter(p[1] for p in people))}

usage_file = IN / '試玩紀錄.csv'
if usage_file.exists():
    u = [r for r in rows(usage_file) if (r.get('代號') or '').strip()]
    if u:
        count = lambda col: dict(Counter((r.get(col) or '').strip() for r in u if (r.get(col) or '').strip()))
        out['usability'] = {'people': len(u), 'heard': count('聽得清楚'), 'input': count('想怎麼回答'), 'completed': count('完成一通'),
                            'feeling': count('感覺'), 'come_back': count('下次還想來'), 'language': count('平常講'),
                            'session': {k: (u[0].get(k) or '').strip() for k in ('日期', '地點類型', '形式', '在場人數')}}

quote_file = IN / '一句話回饋.txt'
if quote_file.exists():
    qs = []
    for line in quote_file.read_text(encoding='utf-8-sig').splitlines():
        parts = [x.strip() for x in line.replace('|', '｜').split('｜')]
        if len(parts) >= 3 and parts[2] == '是' and parts[1]:
            qs.append({'role': parts[0], 'quote': parts[1]})
    out['quotes'] = qs[:4]

has_data = 'voice_check' in out or 'usability' in out
print(json.dumps(out, ensure_ascii=False, indent=2))
if '--dry-run' in sys.argv:
    print('dry run: nothing written')
elif has_data:
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print('written', OUT)
else:
    print('no trial data found in', IN)
