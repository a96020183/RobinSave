"""The kit's Mandarin ear on the same synthetic older-adult stress clips as elder_speech_stress.py.

Reuses the mixed clips in work/elder_speech (room_mic ≈ 7 dB SNR, handset ≈ 17 dB SNR; slowed, lower-pitched
Windows voices; NOT older adults) and scores them the same way: CER against the written phrase, then the station's
action (repeat rule, Qwen label, written guards). Adds Paraformer-zh rows to evaluation/results/elder_speech_stress.json.
Run: .venv/Scripts/python.exe evaluation/elder_paraformer.py   (after elder_speech_stress.py has made the clips)
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from backends.common import decide, decode_audio  # noqa: E402
from benchmark import edit_distance, norm_zh  # noqa: E402

W = ROOT / 'work' / 'elder_speech'
OUT = ROOT / 'evaluation' / 'results' / 'elder_speech_stress.json'
items = json.loads((ROOT / 'evaluation' / 'elder_style_sim.json').read_text(encoding='utf-8'))['items']
CONDITIONS = ('room_mic', 'handset')
missing = [f"{it['id']}_{c}.wav" for it in items for c in CONDITIONS if not (W / f"{it['id']}_{c}.wav").exists()]
if missing:
    sys.exit(f'run evaluation/elder_speech_stress.py first; missing {missing[:3]}')

import opencc  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402,F401  (import before llama_cpp on Windows)
from backends.cpu import CpuBackend, ParaformerStt  # noqa: E402
cc = opencc.OpenCC('t2s')
ear = ParaformerStt(threads=2)
hyps = {(c, it['id']): ear.transcribe_samples(decode_audio((W / f"{it['id']}_{c}.wav").read_bytes()), 'zh')['text']
        for c in CONDITIONS for it in items}

js = ("const E=require('./prototype/engine.js');const t=JSON.parse(process.argv[1]);"
      "process.stdout.write(JSON.stringify(t.map(x=>E.isRepeatRequest(x))))")
be = CpuBackend(threads=4)
rows = []
for cond in CONDITIONS:
    texts = [hyps[(cond, it['id'])] for it in items]
    rep = json.loads(subprocess.run(['node', '-e', js, json.dumps(texts, ensure_ascii=False)], cwd=ROOT, check=True,
                                    capture_output=True, text=True, encoding='utf-8').stdout)
    errs = units = ok = false_money = missed_money = 0
    for it, hyp, r in zip(items, texts, rep):
        ref = norm_zh(it['text'], cc)
        errs += edit_distance(ref, norm_zh(hyp, cc))
        units += len(ref)
        final = 'REPEAT' if r else ('OTHER' if not hyp else decide(hyp, be.raw_intent(hyp), be.confirm_comply)[0])
        ok += final in it['expected']
        false_money += final == 'COMPLY' and 'COMPLY' not in it['expected']
        missed_money += it['expected'] == ['COMPLY'] and final != 'COMPLY'
    rows.append({'condition': cond, 'model': 'paraformer', 'setting': 'kit_ear', 'clips': len(items), 'cer': round(errs / units, 4),
                 'station_action_acceptable': ok, 'false_money_moments': false_money, 'missed_money_moments': missed_money})
    print(json.dumps(rows[-1]), flush=True)

out = json.loads(OUT.read_text(encoding='utf-8'))
out['results'] = [r for r in out['results'] if r['model'] != 'paraformer'] + rows
out['paraformer_date'] = time.strftime('%Y-%m-%d %H:%M')
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print('saved')
