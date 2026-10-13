"""Acceptance check for the older-adult voice check page (prototype/voice-check.html).

Synthetic zh-TW voices read the six phrases into the page's microphone (WebAudio stand-in);
the real path runs after that: MediaRecorder -> /api/stt (Base, and Small with --compare-small)
-> /api/intent. Checks that the page keeps numbers only and that the CSV export has no text.
Needs the server on :8873 with the CPU backend. Not a measurement of older adults.
"""
import base64
import json
import subprocess
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / 'work' / 'voice_check'
W.mkdir(parents=True, exist_ok=True)
PHRASES = ['你是誰？', '我不需要，謝謝。', '我要自己打一六五問清楚。', '我先掛電話了。', '我自己打給我兒子問。', '好，我現在去轉帳。']
jobs = [{'ssml': "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-TW'>"
                 f"<voice name='Microsoft Yating'><prosody rate='0.9'>{t}</prosody></voice></speak>", 'out': str((W / f'p{i + 1}.wav').resolve())}
        for i, t in enumerate(PHRASES)]
(W / 'jobs.json').write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'tools' / 'tts_winrt.ps1'), '-Jobs', str(W / 'jobs.json')],
               check=True, capture_output=True)
clips = [base64.b64encode((W / f'p{i + 1}.wav').read_bytes()).decode('ascii') for i in range(6)]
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
    expect(page.locator('#engine')).to_contain_text('Whisper', timeout=180000)
    page.locator('#agree').check()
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
    assert '共 1 位、6 句' in page.locator('#summary').inner_text(), page.locator('#summary').inner_text()
    assert page.locator('#phrase').inner_text() not in page.locator('#rows').inner_text()
    with page.expect_download() as dl:
        page.locator('#export').click()
    csv = Path(dl.value.path()).read_text(encoding='utf-8-sig')
    page.screenshot(path=str(W / 'voice_check_done.png'), full_page=True)
    summary = page.locator('#summary').inner_text()
    c.close()
    b.close()

rows = [r.split(',') for r in csv.strip().splitlines()]
header = rows[0]
assert len(rows) == 7, rows
assert not any(any(ch >= '一' for ch in cell) for row in rows[1:] for cell in row if cell not in ('都可', '國語', '台語', '沒有', '有')), 'CSV must not contain transcripts'
assert not errors and not outside, (errors, outside)
report = {'date': time.strftime('%Y-%m-%d %H:%M'), 'kind': 'automated check with synthetic voices; not older adults',
          'summary': summary, 'csv_columns': header, 'passed': True}
(ROOT / 'evaluation' / 'results' / 'voice_check_acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=2))
