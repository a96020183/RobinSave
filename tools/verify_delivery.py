"""Run the extracted source archive (no weights, no AI packages) end to end in rules mode."""
import json
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work'
source = ROOT / 'RobinSave_Repository_Upload.zip'
review = WORK / ('archive_review_' + uuid.uuid4().hex[:10])
review.mkdir(parents=True)
with zipfile.ZipFile(source) as z:
    assert z.testzip() is None
    names = z.namelist()
    assert not any(n.startswith(('private/', 'models/', '.venv/', 'work/')) for n in names)
    assert 'submission/config.json' not in names and 'submission/config.example.json' in names
    z.extractall(review)
config = json.loads((review / 'submission/config.example.json').read_text(encoding='utf-8'))
assert not any(k.startswith('contact_') for k in config)
proc = subprocess.Popen([sys.executable, str(review / 'server.py'), '--port', '8891'], cwd=str(review),
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
base = 'http://127.0.0.1:8891'
requests, checks = [], []
try:
    for _ in range(100):
        try:
            with urllib.request.urlopen(base + '/api/health', timeout=.5) as r:
                health = json.load(r)
            break
        except Exception:
            if proc.poll() is not None:
                raise RuntimeError(proc.stderr.read().decode('utf-8', 'replace'))
            time.sleep(.1)
    assert health['engine'] == 'rules' and not health['llm']
    checks.append('Extracted source starts without AI packages or model weights')
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page(viewport={'width': 1440, 'height': 900})
        page.on('request', lambda r: requests.append(r.url))
        page.goto(base + '/?lang=en', wait_until='networkidle')
        page.locator('[data-case=shopping]').click()
        page.locator('#consent-check').check()
        page.locator('#consent-go').click()
        page.locator('#answer').click()
        page.locator('#reply').fill('Who is this?')
        page.locator('#send').click()
        expect(page.locator('.message.caller')).to_have_count(2)
        page.locator('#hangup').click()
        page.locator('[data-option=official]').click()
        expect(page.locator('.message.verifier')).to_have_count(1)
        page.locator('#to-debrief').click()
        page.locator('[data-verdict=suspicious]').click()
        assert page.locator('.badge.ok').count() == 3
        checks.append('Extracted rules-mode station completes answer → reply → hang up → verify → debrief')
        audio = page.request.get(base + '/assets/audio/en_shopping_opening.mp3')
        assert audio.status == 200 and len(audio.body()) > 10000
        checks.append('Packaged caller audio is served locally')
        b.close()
    assert all(u.startswith(base + '/') for u in requests), requests
    checks.append('Extracted browser made no requests outside its loopback server')
finally:
    proc.terminate()
report = {'archive': source.name, 'entries': len(names), 'checks': checks, 'date': time.strftime('%Y-%m-%d')}
(ROOT / 'work' / 'delivery_verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
