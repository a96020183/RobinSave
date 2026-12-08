"""Voice the Mandarin lines with ElevenLabs (eleven_v3), so the call sounds like a person on a LINE call.

This is the last version of the script: each line is generated whole, in one request (v3 makes its own natural pauses;
it does not use previous_text). Of the shipped clips it made the investment opening, its interrupt replies and the 165
reply. Most shipped lines were made earlier, with a version of this script that is not in the repository: eleven_v4,
the line split into sentences with pauses between them. The record of the shipped clips is the manifest next to them
(prototype/assets/audio/audio_manifest.json, zh_voices); a new run of this script would not reproduce them.
Then a faint line hiss and a LINE-call EQ (wider than an old landline) are added.
Spoken text = the line in prototype/engine.js without the on-screen marker 「（演練）」, plus, for a few lines, a v3
audio tag such as [sighs] (TAGS below). Tags are never part of the on-screen text.

The audio is made once here and shipped as files. The product plays them offline;
nothing is sent anywhere at run time. Only our own fictional scripts are sent to ElevenLabs.

History: the Mandarin clips in prototype/assets/audio were generated with this script (and its earlier versions)
before 2026-11-24. That day ElevenLabs sent the account a policy notice about these scam-call scripts and blocked the
cloned voice. No clip has been generated with ElevenLabs since; main() stops unless ROBINSAVE_ALLOW_ELEVENLABS=1.
tools/make_audio.py renders every line again with offline Windows and Piper voices, for anyone who prefers no
cloud-made audio.

Voices. The casting of the shipped clips is recorded next to them, in prototype/assets/audio/audio_manifest.json:
one voice is a team member's own clone, used with her agreement for the 165 anti-fraud hotline lines only; every
scam role is an ElevenLabs stock voice. role_for() below follows that. Which stock voice spoke each female scam line
(shopping and refund "customer service", the fake prosecutor) was not recorded, so SCAM_F is a stand-in and a new run
would not reproduce those clips. No new run is planned: nothing has been generated with ElevenLabs since 2026-11-24.
  clone    clone    the 165 hotline: the call-back to the hotline in the investment, police and refund calls
  chun     stock    林經理, the investment caller (LIN below: change that one line to recast him)
  shusita  stock    stand-in for the female scam roles (SCAM_F below; not necessarily the voice in the shipped clips)
  kuoyu    stock    shopping "supervisor", fake bank officer (otp)
  juin     stock    fake police officer            roy    stock   fake grandson
  heidi    stock    the real bank, the clinic, the closing line
  ameng    stock    the real grandson

Key: read at run time from the environment variable ELEVENLABS_API_KEY only. It is never written to a file or printed.
Output: prototype/assets/audio/zh_{key}.mp3 (English clips are left alone).
  python tools/make_audio_eleven.py                 # all Mandarin lines (only new or changed text is sent)
  python tools/make_audio_eleven.py --only investment_cb_independent --role shusita --out <dir>   # try another voice
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'work' / 'audio_raw_eleven'
OUT = ROOT / 'prototype' / 'assets' / 'audio'
FF = imageio_ffmpeg.get_ffmpeg_exe()
MODEL = 'eleven_v3'
# a LINE voice call: wider band than a landline, light compression
LINE_CALL = 'highpass=f=110,lowpass=f=7000,acompressor=threshold=-22dB:ratio=2.5:attack=8:release=120,loudnorm=I=-17:TP=-2:LRA=8'

V = {
    'chun': 'ZhxuUPFU7Hvp3p8qIPQP',      # natural adult male: 林經理 (investment)
    'kuoyu': 'Z9RJEkFYQw307BCQULDR',     # composed male: shopping "supervisor", fake bank (otp)
    'ameng': '6nHtrY0bdH4FDasnUelr',     # conversational male: the real grandson
    'juin': '7Sk22fdUzAroSHJkVoXB',      # mature male: fake officer
    'roy': 'XXxvxx0YUt8icTEFE3c6',       # young male: fake grandson
    'heidi': 'VxvaAVYtYEzvFuQlcvAc',     # warm calm female: the real bank, the clinic, the closing line
    'shusita': 'iCrb0E1mQG2baVhfLIGF',   # stand-in for the female scam roles (SCAM_F); also for listening tests
    'clone': '7mEHJpbH19CdSzBqwYPI',      # team member's consented clone: the 165 hotline lines only
}
SETTINGS = {'clone': {'stability': 0.5, 'similarity_boost': 0.9}}
DEFAULT_SETTINGS = {'stability': 0.5, 'similarity_boost': 0.8}
LIN = 'chun'   # the voice of 林經理 (every investment scam line): recast him here
SCAM_F = 'shusita'   # the female scam roles; the stock voice of the shipped clips was not recorded
HOTLINE = ('investment', 'police', 'refund')   # the calls whose call-back goes to the 165 hotline (engine.js callback.independent)
# v3 audio tags, used sparingly where a real caller would sigh or laugh. Spoken only.
TAGS = {'investment_r1_YES_a': '[laughs] ', 'investment_slot_scam_a': '[laughs] ', 'investment_r4_REFUSE_a': '[sighs] ', 'investment_impatient_a': '[sighs] '}


def role_for(key):
    case = key.split('_')[0]
    if key.endswith(('cb_independent', 'cb_named')):   # the trusted side of the call-back
        if case in HOTLINE:
            return 'clone'   # the 165 hotline: the only lines in the cloned voice
        return {'shopping': 'heidi', 'otp': 'heidi', 'family': 'ameng', 'clinic': 'heidi'}[case]
    if case == 'investment':
        return LIN
    if case == 'shopping':
        return 'kuoyu' if key.endswith(('final', 'persist', 'cb_caller')) else SCAM_F
    if case == 'family':
        return 'roy'
    if case == 'refund':
        return SCAM_F
    if case == 'otp':
        return 'kuoyu'
    if case == 'police':
        return SCAM_F if key.endswith(('final', 'cb_caller')) else 'juin'
    return 'heidi'   # the clinic (a real reminder) and the closing line


def spoken(key, text):
    """What is said: no on-screen marker, plus this line's audio tag if it has one."""
    return TAGS.get(key, '') + text.replace('（演練）', '')


def api_key():
    k = os.environ.get('ELEVENLABS_API_KEY', '').strip()
    if not k:
        sys.exit('No ElevenLabs key: set the environment variable ELEVENLABS_API_KEY.')
    return k


def tts(role, text):
    """One whole line -> raw mp3 (cached by voice, model, settings and text). Returns (path, characters sent)."""
    voice = V.get(role, role)
    body = {'text': text, 'model_id': MODEL, 'language_code': 'zh', 'voice_settings': SETTINGS.get(role, DEFAULT_SETTINGS)}
    tag = hashlib.sha1(json.dumps([voice, body], ensure_ascii=False).encode('utf-8')).hexdigest()[:16]
    out = RAW / f'{tag}.mp3'
    if out.exists():
        return out, 0
    for attempt in range(5):
        req = urllib.request.Request(f'https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128',
                                     data=json.dumps(body).encode('utf-8'),
                                     headers={'xi-api-key': api_key(), 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'}, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                out.write_bytes(r.read())
            return out, len(text)
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode('utf-8', 'replace')
            if e.code not in (429, 500, 502, 503) or attempt == 4:
                raise SystemExit(f'ElevenLabs {e.code}: {detail}')
        except OSError:
            if attempt == 4:
                raise
        time.sleep(3 * (attempt + 1))


def ffmpeg(args):
    subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y'] + args, check=True)


def finish(raw, dest):
    """Raw speech -> the shipped clip: a faint hiss, the LINE-call EQ, 24 kHz mono."""
    graph = '[0:a]aresample=44100,aformat=channel_layouts=mono,apad=pad_dur=0.05[speech];' \
            'anoisesrc=color=pink:amplitude=0.003:sample_rate=44100[hiss];' \
            '[speech][hiss]amix=inputs=2:duration=first:normalize=0,adelay=150,' + LINE_CALL + '[out]'
    ffmpeg(['-i', str(raw), '-filter_complex', graph, '-map', '[out]', '-ac', '1', '-ar', '24000', '-c:a', 'libmp3lame', '-b:a', '64k', str(dest)])


def render_all(jobs, workers=3):
    """jobs: [(key, role, text, dest)]. Speech is fetched a few at a time, then every clip is finished. Returns characters sent."""
    def one(job):
        key, role, text, dest = job
        raw, used = tts(role, text)
        return key, raw, dest, used
    total = 0
    with ThreadPoolExecutor(workers) as pool:
        for n, (key, raw, dest, used) in enumerate(pool.map(one, jobs), 1):
            finish(raw, dest)
            total += used
            if used or n % 50 == 0 or n == len(jobs):
                print(f'{n}/{len(jobs)} {key}' + (f' ({used} characters)' if used else ''), flush=True)
    return total


def main():
    # 2026-11-24: ElevenLabs sent the account a policy notice about the scam-call scripts generated here and blocked
    # the cloned voice. Nothing has been generated since. A run needs ROBINSAVE_ALLOW_ELEVENLABS=1.
    if os.environ.get('ROBINSAVE_ALLOW_ELEVENLABS') != '1':
        sys.exit('Stopped: ElevenLabs sent a policy notice about these scripts on 2026-11-24. Nothing was sent. '
                 'Set ROBINSAVE_ALLOW_ELEVENLABS=1 to run it anyway, or use tools/make_audio.py (offline voices).')
    RAW.mkdir(parents=True, exist_ok=True)
    lines = json.loads(subprocess.run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').allLines()))"],
                                      cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)
    args = sys.argv[1:]
    only = args[args.index('--only') + 1].split(',') if '--only' in args else None
    voice_override = args[args.index('--role') + 1] if '--role' in args else None
    out_dir = Path(args[args.index('--out') + 1]) if '--out' in args else OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    for item in lines:
        key = item['key']
        if only and key not in only:
            continue
        role = voice_override or role_for(key)
        name = f'zh_{key}.mp3' if out_dir == OUT else f'{key}_{role}.mp3'
        jobs.append((key, role, spoken(key, item['line']['zh']), out_dir / name))
    total = render_all(jobs)
    if out_dir == OUT and not only:
        manifest = OUT / 'audio_manifest.json'
        meta = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
        meta.update({
            'kind': 'Synthetic speech; fictional authored scripts',
            'zh_voices': f'ElevenLabs ({MODEL}), generated once before shipping, one whole line per request. '
                         'Played from local files; nothing is sent at run time.',
            'post_processing': 'faint line hiss, LINE-call EQ (110 Hz to 7 kHz), light compression, loudness normalisation, 24 kHz mono',
            'voice_cloning': '165 hotline lines only: the consented clone of a teammate (the demo-video narrator); all other roles are stock voices',
            'cloud_tts': 'zh clips generated once with ElevenLabs (team paid plan); en clips generated locally; no cloud calls at run time',
        })
        manifest.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding='utf-8')
    print('characters sent:', total)


if __name__ == '__main__':
    main()
