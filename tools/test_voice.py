"""Browser microphone -> on-device ASR -> participant-confirmed text -> intent -> caller reply.
Input is synthetic speech (Windows SAPI) fed to the page microphone by tools/fake_mic.py. Needs the CPU server.
"""
import json
import subprocess
import tempfile
import time
from pathlib import Path

import imageio_ffmpeg
import win32com.client
from playwright.sync_api import sync_playwright, expect

from fake_mic import init_script

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.gettempdir()) / 'robinsave_voice'
TMP.mkdir(exist_ok=True)
v = win32com.client.Dispatch('SAPI.SpVoice')
vs = v.GetVoices()
v.Voice = next(vs.Item(i) for i in range(vs.Count) if 'Zira' in vs.Item(i).GetDescription())
v.Rate = -1
st = win32com.client.Dispatch('SAPI.SpFileStream')
st.Format.Type = 22
st.Open(str(TMP / 'raw.wav'), 3, False)
v.AudioOutputStream = st
v.Speak('I will call the number on the back of my card myself.', 0)
st.Close()
wav = TMP / 'mic.wav'
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-i', str(TMP / 'raw.wav'), '-af', 'adelay=300,apad=pad_dur=0.6', '-ar', '48000', '-ac', '1',
                '-c:a', 'pcm_s16le', str(wav)], check=True, capture_output=True)
report = {'input': 'synthetic English reply (Windows SAPI); no participant', 'checks': []}
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    c = b.new_context(viewport={'width': 1440, 'height': 900}, permissions=['microphone'], bypass_csp=True)
    page = c.new_page()
    page.add_init_script(init_script(wav))
    page.goto('http://127.0.0.1:8873/?lang=en', wait_until='networkidle')
    page.locator('[data-case=shopping]').click()
    page.locator('#consent-check').check()
    page.locator('#consent-go').click()
    page.locator('#answer').click()
    expect(page.locator('#record')).to_be_enabled(timeout=10000)
    page.wait_for_timeout(1000)
    page.locator('#record').click()
    page.wait_for_timeout(5200)
    page.locator('#record').click()
    expect(page.locator('#reply')).not_to_have_value('', timeout=60000)
    transcript = page.locator('#reply').input_value()
    assert 'card' in transcript.lower(), transcript
    assert page.locator('.message.user').count() == 0
    report['transcription'] = transcript
    report['checks'].append('Speech is transcribed on the device into editable, unsent text')
    page.locator('#send').click()
    expect(page.locator('.message.caller')).to_have_count(2, timeout=60000)
    report['checks'].append('Confirmed text is interpreted and the caller answers with an authored line')
    page.locator('#record').click()
    page.wait_for_timeout(500)
    page.locator('#stop').click()
    assert page.evaluate('micStream === null')
    assert page.locator('#conversation').inner_text() == ''
    report['checks'].append('Stop while recording closes the microphone and clears the session')
    c.close()
    b.close()
report['passed'] = True
report['date'] = time.strftime('%Y-%m-%d')
(ROOT / 'evaluation' / 'results' / 'voice_acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=2))
