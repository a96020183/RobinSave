"""Acceptance check for the older-adult voice check page (prototype/voice-check.html).

Synthetic zh-TW voices read the six phrases into the page's microphone (WebAudio stand-in);
the real path runs after that: MediaRecorder -> /api/stt (Base, and Small with --compare-small)
-> /api/intent. Checks the summary shows numbers only, and that the CSV keeps what each ear heard.
With --save-dir (the trial kit): ticks the recording consent and checks that the six recordings and the CSV
land in that folder, the same folder the server was started with.
Needs the server on :8873 with the CPU backend. Not a measurement of older adults.
  python tools/test_voice_check.py [--save-dir work/voice_check/save]
"""
import argparse
import csv
import io
import base64
import json
import subprocess
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument('--save-dir', default=None)
SAVE = Path(ap.parse_args().save_dir).resolve() if ap.parse_args().save_dir else None
W = ROOT / 'work' / 'voice_check'
W.mkdir(parents=True, exist_ok=True)
PHRASES = ['你是誰？', '我不需要，謝謝。', '我要自己打一六五問清楚。', '我先掛電話了。', '我自己打給我兒子問。', '好，我現在去轉帳。']
jobs = [{'ssml': "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-TW'>"
                 f"<voice name='Microsoft Yating'><prosody rate='0.9'>{t}</prosody></voice></speak>", 'out': str((W / f'p{i + 1}.wav').resolve())}
        for i, t in enumerate(PHRASES)]
jobs.append({'ssml': jobs[0]['ssml'].replace(PHRASES[0], '今天天氣很好，我們來試試看。'), 'out': str((W / 'p0.wav').resolve())})
(W / 'jobs.json').write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'tools' / 'tts_winrt.ps1'), '-Jobs', str(W / 'jobs.json')],
               check=True, capture_output=True)
clips = [base64.b64encode((W / f'p{i}.wav').read_bytes()).decode('ascii') for i in range(7)]  # p0 = the test sentence
MIC = """
(() => {
  const clips = %s; let next = 0;
  navigator.mediaDevices.getUserMedia = async () => {
    const ctx = new AudioContext({sampleRate: 48000});
    const buf = await (await fetch('data:audio/wav;base64,' + clips[next++ %% clips.length])).arrayBuffer();
    const audio = await ctx.decodeAudioData(buf);
    const src = ctx.createBufferSource(); src.buffer = audio;
    const dest = ctx.createMediaStreamDestination(); src.connect(dest); src.start();
    window.__clipSeconds = audio.duration;
    dest.stream.getTracks().forEach(t => { const stop = t.stop.bind(t); t.stop = () => { stop(); try { src.stop(); ctx.close(); } catch (e) {} }; });
    return dest.stream;
  };
})();
""" % json.dumps(clips)

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required'])
    c = b.new_context(viewport={'width': 1280, 'height': 900}, bypass_csp=True, permissions=['microphone'], accept_downloads=True)
    page = c.new_page()
    errors, outside = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: outside.append(r.url) if not r.url.startswith('http://127.0.0.1:8873/') and not r.url.startswith('data:') else None)
    page.add_init_script(MIC)
    page.goto('http://127.0.0.1:8873/voice-check.html', wait_until='networkidle')
    expect(page.locator('#engine')).to_contain_text('準備好了', timeout=180000)
    # the teammate's own test sentence first (clip p0)
    page.locator('#micBtn').click()
    page.wait_for_timeout(400)
    page.wait_for_timeout(int(page.evaluate('window.__clipSeconds || 2') * 1000) + 600)
    page.locator('#micBtn').click()
    expect(page.locator('#micResult')).to_contain_text('收音正常', timeout=60000)
    expect(page.locator('#start')).to_have_text('先勾第一格')
    page.locator('#agree').check()
    expect(page.locator('#start')).to_have_text('先選年齡層')
    page.select_option('#age', '75-84')
    expect(page.locator('#start')).to_have_text('開始念 6 句')
    if SAVE:
        before = set(SAVE.glob('*')) if SAVE.exists() else set()
        expect(page.locator('#recConsent')).to_be_visible()
        page.locator('#agreeRec').check()
    page.locator('#start').click()
    for i in range(6):
        expect(page.locator('#progress')).to_contain_text(f'第 {i + 1} 句')
        expect(page.locator('#rec')).to_be_enabled(timeout=60000)
        page.locator('#rec').click()
        page.wait_for_timeout(400)
        secs = page.evaluate('window.__clipSeconds || 2')
        page.wait_for_timeout(int(secs * 1000) + 600)
        page.locator('#rec').click()
        if i < 5:
            expect(page.locator('#progress')).to_contain_text(f'第 {i + 2} 句', timeout=90000)
    expect(page.locator('#done')).to_be_visible(timeout=90000)
    assert '已經念完 1 位' in page.locator('#summary').inner_text(), page.locator('#summary').inner_text()
    assert page.locator('#phrase').inner_text() not in page.locator('#rows').inner_text()
    if SAVE:
        page.locator('#finish').click()
        expect(page.locator('#doneSaved')).to_contain_text('存好了', timeout=20000)
        new = sorted(set(SAVE.glob('*')) - before)
        csv_text = [f for f in new if f.suffix == '.csv'][0].read_text(encoding='utf-8-sig')
        recordings = [f for f in new if f.name.startswith('voice_')]
    else:
        with page.expect_download() as dl:
            page.locator('#export').click()
        csv_text = Path(dl.value.path()).read_text(encoding='utf-8-sig')
        recordings = []
    page.screenshot(path=str(W / 'voice_check_done.png'), full_page=True)
    summary = page.locator('#summary').inner_text()
    c.close()
    b.close()

rows = list(csv.DictReader(io.StringIO(csv_text)))
header = list(rows[0].keys()) if rows else []
test_rows = [r for r in rows if r['code'] == 'TEST']
rows = [r for r in rows if r['code'] != 'TEST']
assert len(test_rows) == 1 and test_rows[0]['phrase'] == 'mic', test_rows
assert len(rows) == 6, rows
assert all(r['text_base'] for r in rows), 'every row keeps what the Base ear heard'
if SAVE:
    assert len(recordings) == 6 and all(f.stat().st_size > 1000 for f in recordings), recordings
    assert all(r['recorded'] == '1' for r in rows), [r['recorded'] for r in rows]
assert not errors and not outside, (errors, outside)
report = {'date': time.strftime('%Y-%m-%d %H:%M'), 'kind': 'automated check with synthetic voices; not older adults',
          'summary': summary, 'csv_columns': header, 'saved_to_kit_folder': bool(SAVE), 'recordings': len(recordings), 'passed': True}
(ROOT / 'evaluation' / 'results' / 'voice_check_acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=2))
