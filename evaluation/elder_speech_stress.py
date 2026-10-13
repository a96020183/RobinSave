"""Speech stress test on the simulated older-adult phrasings (evaluation/elder_style_sim.json).

Synthetic, NOT older adults: three zh-TW Windows voices read each phrase slowed down and
lower-pitched, then mixed with background chatter (the app's own caller clips, like a TV in
the room) and a little noise. Compares Whisper-Base (station setting: domain prompt, beam 3)
with Whisper-Small and Base in the HEF-like setting (no prompt, greedy), and checks whether the
station still reads the intent correctly from what it heard.
Run: .venv/Scripts/python.exe evaluation/elder_speech_stress.py
"""
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from backends.common import ASR_PROMPT, decide, decode_audio, normalize_transcript  # noqa: E402
from benchmark import edit_distance, norm_zh  # noqa: E402

W = ROOT / 'work' / 'elder_speech'
W.mkdir(parents=True, exist_ok=True)
FF = os.environ.get('FFMPEG') or __import__('imageio_ffmpeg').get_ffmpeg_exe()  # FFMPEG=path if this env lacks imageio-ffmpeg
items = json.loads((ROOT / 'evaluation' / 'elder_style_sim.json').read_text(encoding='utf-8'))['items']
VOICES = [('Hanhan', '-12%'), ('Yating', '-15%'), ('Zhiwei', '-10%')]

jobs = []
for i, it in enumerate(items):
    v, pitch = VOICES[i % 3]
    it['voice'] = v
    jobs.append({'ssml': "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-TW'>"
                         f"<voice name='Microsoft {v}'><prosody rate='0.78' pitch='{pitch}'>{it['text']}</prosody></voice></speak>",
                 'out': str((W / f"{it['id']}_clean.wav").resolve())})
(W / 'jobs.json').write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'tools' / 'tts_winrt.ps1'), '-Jobs', str(W / 'jobs.json')],
               check=True, capture_output=True)
random.seed(7)
tv = sorted((ROOT / 'prototype' / 'assets' / 'audio').glob('zh_*_opening.mp3'))
# Speech ≈ -21 dB; background talk ≈ -17.5 dB before scaling. 0.28 -> ≈ 7 dB SNR (laptop mic, TV across the room);
# 0.09 -> ≈ 17 dB SNR (handset at the mouth, the kit's design).
CONDITIONS = {'room_mic': 0.28, 'handset': 0.09}
for it in items:
    bg = random.choice(tv)
    for cond, vol in CONDITIONS.items():
        subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(W / f"{it['id']}_clean.wav"), '-stream_loop', '-1', '-i', str(bg),
                        '-f', 'lavfi', '-i', 'anoisesrc=color=pink:amplitude=0.02:sample_rate=16000',
                        '-filter_complex', f'[0:a]aresample=16000,apad=pad_dur=0.4[s];[1:a]aresample=16000,volume={vol}[b];[2:a]volume=1[n];'
                                           '[s][b][n]amix=inputs=3:duration=first:normalize=0,lowpass=f=6000[out]',
                        '-map', '[out]', '-ac', '1', '-ar', '16000', str(W / f"{it['id']}_{cond}.wav")], check=True)

import opencc  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402
cc = opencc.OpenCC('t2s')
models = {'base': WhisperModel(str(ROOT / 'models' / 'whisper-base'), device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True),
          'small': WhisperModel(str(ROOT / 'models' / 'whisper-small'), device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)}
SETTINGS = [('base', 'station', True, 3), ('base', 'hef_like', False, 1), ('small', 'hef_like', False, 1)]
hyps = {}
for cond in CONDITIONS:
    for model, name, prompt, beam in SETTINGS:
        for it in items:
            samples = decode_audio((W / f"{it['id']}_{cond}.wav").read_bytes())
            segs, _ = models[model].transcribe(samples, language='zh', beam_size=beam, vad_filter=True, condition_on_previous_text=False,
                                               initial_prompt=ASR_PROMPT.get('zh') if prompt else None)
            hyps[(cond, model, name, it['id'])] = normalize_transcript(''.join(s.text for s in segs).strip(), 'zh')
del models

from backends.cpu import CpuBackend  # noqa: E402
js = ("const E=require('./prototype/engine.js');const t=JSON.parse(process.argv[1]);"
      "process.stdout.write(JSON.stringify(t.map(x=>E.isRepeatRequest(x))))")
be = CpuBackend(threads=4)
results = []
for cond, (model, name, _, _) in [(c, x) for c in CONDITIONS for x in SETTINGS]:
    texts = [hyps[(cond, model, name, it['id'])] for it in items]
    rep = json.loads(subprocess.run(['node', '-e', js, json.dumps(texts, ensure_ascii=False)], cwd=ROOT, check=True,
                                    capture_output=True, text=True, encoding='utf-8').stdout)
    errs = units = ok = 0
    false_money = missed_money = 0
    for it, hyp, r in zip(items, texts, rep):
        ref = norm_zh(it['text'], cc)
        errs += edit_distance(ref, norm_zh(hyp, cc))
        units += len(ref)
        if r:
            final = 'REPEAT'
        elif not hyp:
            final = 'OTHER'
        else:
            final, _ = decide(hyp, be.raw_intent(hyp), be.confirm_comply)
        ok += final in it['expected']
        false_money += final == 'COMPLY' and 'COMPLY' not in it['expected']
        missed_money += it['expected'] == ['COMPLY'] and final != 'COMPLY'
    results.append({'condition': cond, 'model': model, 'setting': name, 'clips': len(items), 'cer': round(errs / units, 4),
                    'station_action_acceptable': ok, 'false_money_moments': false_money, 'missed_money_moments': missed_money})
    print(json.dumps(results[-1]), flush=True)
out = {'date': time.strftime('%Y-%m-%d %H:%M'),
       'kind': 'synthetic stress test: AI-written older-adult phrasings read by slowed, lower-pitched Windows voices with background talk (≈7 dB SNR room mic, ≈17 dB handset) and noise; NOT older adults; Hokkien words are read with Mandarin pronunciation',
       'results': results}
(ROOT / 'evaluation' / 'results' / 'elder_speech_stress.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print('saved')
