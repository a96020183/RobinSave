"""Generate the demo narration with ElevenLabs (the team's own paid account).

Sends ONLY the twelve English narration sentences from tools/build_video.py to the
ElevenLabs text-to-speech API, using a premade (stock) voice: no voice cloning.
Key: environment variable ELEVENLABS_API_KEY, or the file work/elevenlabs_key.txt
(work/ is never packaged or synced). Output: work/narration_custom/<key>.mp3 + SOURCE.txt
Usage: python tools/tts_elevenlabs.py [--voice NAME] [--list]
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work' / 'narration_custom'
OUT.mkdir(parents=True, exist_ok=True)
API = 'https://api.elevenlabs.io/v1'
MODEL = sys.argv[sys.argv.index('--model') + 1] if '--model' in sys.argv else 'eleven_multilingual_v2'
SIMILARITY = float(sys.argv[sys.argv.index('--similarity') + 1]) if '--similarity' in sys.argv else 0.75


def key():
    k = os.environ.get('ELEVENLABS_API_KEY')
    kf = os.environ.get('ELEVENLABS_KEY_FILE')  # read at run time; never copied into the project
    if not k and kf and Path(kf).exists():
        k = Path(kf).read_text(encoding='utf-8-sig').strip()
    for f in (ROOT / 'work' / 'elevenlabs_key.txt', ROOT / 'work' / 'EKEY.txt'):
        if not k and f.exists():
            k = f.read_text(encoding='utf-8-sig').strip()
    if not k:
        sys.exit('No API key: put it in work/elevenlabs_key.txt or the ELEVENLABS_API_KEY variable.')
    return k


def call(path, body=None, accept='application/json'):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode('utf-8') if body is not None else None,
                                 headers={'xi-api-key': key(), 'Content-Type': 'application/json', 'Accept': accept},
                                 method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


src = (ROOT / 'tools' / 'build_video.py').read_text(encoding='utf-8')
ns = {}
exec(src[src.index('NARR = {'):src.index('CAPTION = dict(NARR)')], {}, ns)
NARR = ns['NARR']

import urllib.error  # noqa: E402
try:
    tier = json.loads(call('/user/subscription')).get('tier', 'unknown')
except urllib.error.HTTPError:
    tier = 'not checked (key has no user_read permission; the team reports a paid membership)'
print('ElevenLabs plan:', tier)
if tier == 'free':
    sys.exit('Free plan: its licence does not cover commercial use (the award licence needs it). Use a paid plan.')
# Public premade voices (no cloning); used directly when the key cannot list voices.
PREMADE = [{'name': 'Sarah', 'voice_id': 'EXAVITQu4vr4xnSDxMaL', 'labels': {'gender': 'female', 'accent': 'american'}},
           {'name': 'Rachel', 'voice_id': '21m00Tcm4TlvDq8ikWAM', 'labels': {'gender': 'female', 'accent': 'american'}},
           {'name': 'Alice', 'voice_id': 'Xb7hH8MSUJpSbSDYk0k2', 'labels': {'gender': 'female', 'accent': 'british'}}]
try:
    voices = [v for v in json.loads(call('/voices'))['voices'] if v.get('category') == 'premade']
except urllib.error.HTTPError:
    voices = PREMADE
if '--list' in sys.argv:
    for v in voices:
        print(v['name'], '|', v.get('labels', {}))
    sys.exit()
want = sys.argv[sys.argv.index('--voice') + 1] if '--voice' in sys.argv else None
if '--voice-id' in sys.argv:  # a voice the team chose in ElevenLabs (stock or Voice Library; never a non-consenting real person)
    vid = sys.argv[sys.argv.index('--voice-id') + 1]
    voices = [{'name': sys.argv[sys.argv.index('--voice-name') + 1] if '--voice-name' in sys.argv else vid, 'voice_id': vid, 'labels': {}}] + voices
    want = voices[0]['name']
pick = next((v for v in voices if want and v['name'].lower() == want.lower()), None)
if not pick:  # a warm, clear American female narrator by default
    def score(v):
        lab = v.get('labels', {})
        return (lab.get('gender') == 'female') + (lab.get('accent') == 'american') + ('narrat' in str(lab).lower()) + ('warm' in str(lab).lower())
    pick = voices[0] if voices is PREMADE else max(voices, key=score)
print('Voice:', pick['name'], pick.get('labels', {}))
only = sys.argv[sys.argv.index('--only') + 1].split(',') if '--only' in sys.argv else list(NARR)
for k, text in [(k, NARR[k]) for k in only]:
    audio = call(f"/text-to-speech/{pick['voice_id']}?output_format=mp3_44100_128",
                 {'text': text, 'model_id': MODEL, 'voice_settings': {'stability': 0.5, 'similarity_boost': SIMILARITY}},
                 accept='audio/mpeg')
    (OUT / f'{k}.mp3').write_bytes(audio)
    print('wrote', k, len(audio), 'bytes')
    time.sleep(0.4)
(OUT / 'SOURCE.txt').write_text(
    f"ElevenLabs text-to-speech, voice '{pick['name']}' ({pick['voice_id']}), model {MODEL}, plan '{tier}', generated {time.strftime('%Y-%m-%d')} "
    f"by the team's own account. Only the twelve narration sentences were sent.\n", encoding='utf-8')
print('done: run tools/build_video.py to rebuild the video')
