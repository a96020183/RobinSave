"""Render every authored line in prototype/engine.js with voices that run on this PC.

zh-TW: Windows OneCore voices Hanhan / Yating / Zhiwei (tools/tts_winrt.ps1).
en-US: Piper neural voices trained on public-domain recordings (tools/tts_piper.py,
       run in work/piper_venv), plus Windows SAPI Zira for two roles.
Caller and call-back lines get a telephone-band EQ. No cloned voices, no cloud TTS,
no participant recordings. Output: prototype/assets/audio/{lang}_{key}.mp3
"""
import json
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape

import imageio_ffmpeg
import win32com.client

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'work' / 'audio_raw'
OUT = ROOT / 'prototype' / 'assets' / 'audio'
PIPER_PY = ROOT / 'work' / 'piper_venv' / 'Scripts' / 'python.exe'
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()

lines = json.loads(subprocess.run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').allLines()))"],
                                  cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)

# role: (zh voice, zh pitch, zh rate, en engine spec)
CAST = {
    'scammer_m': ('Zhiwei', '0%', '1.0', ('piper', 'en_US-norman-medium', 0.88)),
    'scammer_f': ('Yating', '0%', '1.02', ('zira', 1.0, 2)),
    'young_m': ('Zhiwei', '+12%', '1.1', ('piper', 'en_US-bryce-medium', 0.88)),
    'grandson_real': ('Zhiwei', '+6%', '1.0', ('piper', 'en_US-john-medium', 0.95)),
    'officer': ('Zhiwei', '-8%', '0.95', ('piper', 'en_US-john-medium', 0.95)),
    'prosecutor': ('Hanhan', '-6%', '0.95', ('zira', 0.92, 1)),
    'hotline': ('Yating', '0%', '0.95', ('piper', 'en_GB-cori-high', 0.95)),
    'bank_real': ('Hanhan', '0%', '0.95', ('piper', 'en_GB-cori-high', 0.95)),
    'clinic': ('Hanhan', '0%', '0.95', ('piper', 'en_GB-cori-high', 0.97)),
}


def role_for(key):
    case = key.split('_')[0]
    if key.endswith('cb_independent'):
        return {'investment': 'hotline', 'police': 'hotline', 'shopping': 'bank_real', 'refund': 'hotline',
                'otp': 'bank_real', 'family': 'grandson_real', 'clinic': 'clinic'}[case]
    if case == 'investment':
        return 'scammer_m'
    if case == 'shopping':
        return 'scammer_m' if key.endswith(('final', 'persist', 'cb_caller')) else 'scammer_f'
    if case == 'family':
        return 'young_m'
    if case == 'refund':
        return 'scammer_f'
    if case == 'otp':
        return 'scammer_m'
    if case == 'police':
        return 'prosecutor' if key.endswith(('final', 'cb_caller')) else 'officer'
    return 'clinic'


def ffmpeg(args):
    subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y'] + args, check=True)


# zh-TW via OneCore
jobs = []
for item in lines:
    voice, pitch, rate, _ = CAST[role_for(item['key'])]
    ssml = ("<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-TW'>"
            f"<voice name='Microsoft {voice}'><prosody pitch='{pitch}' rate='{rate}'>{escape(item['line']['zh'])}</prosody></voice></speak>")
    jobs.append({'ssml': ssml, 'out': str((RAW / ('zh_' + item['key'] + '.wav')).resolve())})
(RAW / 'zh_jobs.json').write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'tools' / 'tts_winrt.ps1'),
                '-Jobs', str(RAW / 'zh_jobs.json')], check=True)

# en-US via Piper (batch) and SAPI Zira
piper_jobs, shift = [], {}
sapi = win32com.client.Dispatch('SAPI.SpVoice')
voices = sapi.GetVoices()
sapi.Voice = next(voices.Item(i) for i in range(voices.Count) if 'Zira' in voices.Item(i).GetDescription())
for item in lines:
    spec = CAST[role_for(item['key'])][3]
    out = RAW / ('en_' + item['key'] + '.wav')
    if spec[0] == 'piper':
        piper_jobs.append({'text': item['line']['en'], 'out': str(out.resolve()), 'voice': spec[1], 'length_scale': spec[2]})
    else:
        stream = win32com.client.Dispatch('SAPI.SpFileStream')
        stream.Format.Type = 22
        stream.Open(str(out), 3, False)
        sapi.AudioOutputStream = stream
        sapi.Rate = spec[2]
        sapi.Speak(escape(item['line']['en']), 8)
        stream.Close()
        shift[item['key']] = spec[1]
(RAW / 'en_piper_jobs.json').write_text(json.dumps(piper_jobs, ensure_ascii=False), encoding='utf-8')
subprocess.run([str(PIPER_PY), str(ROOT / 'tools' / 'tts_piper.py'), str(RAW / 'en_piper_jobs.json')], check=True)

PHONE = 'highpass=f=260,lowpass=f=3600,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,loudnorm=I=-17:TP=-2:LRA=7'
for old in OUT.glob('*.wav'):
    old.unlink()
for item in lines:
    for lang in ('zh', 'en'):
        chain = PHONE
        f = shift.get(item['key'], 1.0) if lang == 'en' else 1.0
        if f != 1.0:
            chain = f'aresample=22050,asetrate=22050*{f},aresample=22050,atempo={1 / f:.4f},' + PHONE
        ffmpeg(['-i', str(RAW / (lang + '_' + item['key'] + '.wav')), '-af', 'adelay=150,' + chain, '-ac', '1', '-ar', '22050',
                '-c:a', 'libmp3lame', '-b:a', '56k', str(OUT / (lang + '_' + item['key'] + '.mp3'))])
meta = {'kind': 'Synthetic speech generated on this PC; fictional authored scripts',
        'zh_voices': 'Microsoft Hanhan / Yating / Zhiwei (Windows OneCore)',
        'en_voices': 'Piper neural TTS voices trained on public-domain LibriVox data (norman, john, bryce, cori); Microsoft Zira (SAPI) for two roles',
        'post_processing': 'telephone-band EQ, compression, loudness normalisation', 'participant_audio': False,
        'voice_cloning': False, 'cloud_tts': False, 'clips': len(lines) * 2}
(OUT / 'audio_manifest.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
print('rendered', len(lines) * 2, 'clips')
