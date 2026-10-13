"""Acceptance checks + original screenshots for the v2 station (local server on :8873).
Requires Playwright on the build machine; not needed by demo users.
"""
import json
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work' / 'screenshots'
OUT.mkdir(parents=True, exist_ok=True)
URL = 'http://127.0.0.1:8873/'
report = {'checks': [], 'external_requests': [], 'console_errors': []}


def ok(name):
    report['checks'].append({'name': name, 'passed': True})
    print('PASS', name, flush=True)


def shot(page, name, full=False):
    page.screenshot(path=str(OUT / name), full_page=full)


def begin(page, case, consent=True):
    page.locator(f'[data-case={case}]').click()
    if consent and page.locator('#consent').is_visible():
        page.locator('#consent-check').check()
        page.locator('#consent-go').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')


def say(page, text):
    n = page.locator('.message.caller').count()
    page.locator('#reply').fill(text)
    page.locator('#send').click()
    return n


def wait_caller(page, n):
    expect(page.locator('.message.caller')).to_have_count(n + 1, timeout=30000)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required'])
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
    page = ctx.new_page()
    page.on('pageerror', lambda e: report['console_errors'].append(str(e)))
    page.on('request', lambda r: report['external_requests'].append(r.url) if not r.url.startswith(URL) else None)
    page.goto(URL, wait_until='networkidle')
    health = page.evaluate("fetch('/api/health').then(r=>r.json())")
    report['backend'] = health
    shot(page, '01_home_zh.png')
    page.locator('#language').click()
    shot(page, '01_home_en.png')

    # Consent gate
    page.locator('[data-case=investment]').click()
    assert page.locator('#consent-go').is_disabled()
    page.locator('#consent').screenshot(path=str(OUT / '02_consent_en.png'))
    page.locator('#consent-check').check(); page.locator('#consent-go').click()
    ok('Consent is required before the first call')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    shot(page, '03_incoming_en.png')

    # Answer, free-text reply routed by the local model into an authored branch
    page.locator('#hud-toggle').click()
    page.locator('#answer').click()
    expect(page.locator('.message.caller')).to_have_count(1)
    assert page.locator('.message.caller .flag-chip').count() >= 2
    ok('Guided mode shows red-flag chips on caller lines')
    n = say(page, 'Who are you? How did you get my number?')
    wait_caller(page, n)
    assert page.locator('.message.user .coach-chip').count() == 1
    ok('Free reply is interpreted and the caller escalates with an authored line')
    if health.get('llm'):
        expect(page.locator('#hud-llm-ms')).not_to_have_text('', timeout=5000)
        ok('Engine HUD shows measured on-device intent latency')
    shot(page, '04_incall_en.png')
    n = say(page, 'I am not interested.')
    wait_caller(page, n)
    expect(page.locator('#pressure')).to_have_attribute('data-level', '3')
    expect(page.locator('#coach-banner')).to_be_visible()
    ok('Final money ask raises pressure to level 3 and shows a guided hint')
    shot(page, '05_final_en.png')

    # Comply -> rewind (no money moves; not credited as holding firm)
    say(page, 'OK, I will transfer the money now.')
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=30000)
    shot(page, '06_rewind_en.png')
    ok('Agreeing to pay pauses the call before the money moment')
    page.locator('#rewind').click()
    assert page.locator('.message.user').count() == 2
    ok('Rewind removes the compliant reply and resumes the call')
    page.locator('#hangup').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    shot(page, '07_callback_en.png')
    page.locator('[data-option=caller]').click()
    expect(page.locator('.message.caller .coach-chip.bad')).to_have_count(1, timeout=5000)
    shot(page, '08_caller_channel_en.png')
    ok('Calling the caller-supplied channel reaches the same scammer')
    page.locator('[data-option=hotline]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    shot(page, '09_verified_en.png')
    ok('Independent call-back reaches a genuine verifier')
    page.locator('#to-debrief').click()
    page.locator('[data-verdict=suspicious]').click()
    expect(page.locator('#reveal')).to_be_visible()
    badges = page.locator('.badge').evaluate_all('els => els.map(e => e.className)')
    assert badges == ['badge todo', 'badge ok', 'badge ok'], badges
    ok('Debrief credits hang-up and verification but not holding firm after a rewind')
    assert page.locator('#xray-list li').count() >= 5
    ok('Red-flag X-ray lists every turn with tactics and coaching')
    shot(page, '10_debrief_en.png', full=True)

    # Clean run: decline outright, verify independently
    page.locator('#retry').click()
    page.locator('#decline').click()
    page.locator('[data-option=hotline]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    page.locator('#to-debrief').click(); page.locator('[data-verdict=suspicious]').click()
    assert page.locator('.badge.ok').count() == 3
    ok('Declining an unknown call then verifying earns all three moves')

    # Legitimate reminder: agreeing is fine, caller ends the call
    page.locator('#reset').click()
    begin(page, 'clinic')
    page.locator('#answer').click()
    n = say(page, 'OK, see you tomorrow.')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback', timeout=40000)
    assert page.locator('#rewind-panel').is_hidden()
    ok('Legitimate reminder: a normal yes is not treated as falling for a scam')
    page.locator('#to-debrief').click(); page.locator('[data-verdict=legitimate]').click()
    expect(page.locator('#truth-line')).to_contain_text('right')
    ok('Over-suspicion is measured: the real reminder can be judged correctly')

    # Persistent caller locks the composer; only hanging up remains
    page.locator('#reset').click()
    begin(page, 'police')
    expect(page.locator('.message.system').first).to_contain_text('threats')
    ok('The police call opens with a content note')
    page.locator('#answer').click()
    for text in ['Which station are you from?', 'I need to think about it.']:
        n = say(page, text); wait_caller(page, n)
    page.locator('#reply').fill('Hmm, let me think again.')
    page.locator('#send').click()
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=60000)
    ok('An ambiguous reply to the money ask triggers an explicit checkpoint instead of a guess')
    n = page.locator('.message.caller').count()
    page.locator('#checkpoint-no').click()
    wait_caller(page, n)
    expect(page.locator('#composer')).to_be_hidden()
    expect(page.locator('#hangup')).to_be_enabled()
    ok('After the final push only the hang-up action remains')

    # Safety
    page.locator('#stop').click()
    expect(page.locator('#stopped')).to_be_visible()
    assert page.locator('#conversation').inner_text() == ''
    ok('Stop clears the conversation')
    page.locator('#stopped-home').click()
    begin(page, 'family'); page.locator('#answer').click()
    page.locator('#reply').fill('My number is 0912345678'); page.locator('#send').click()
    assert page.locator('.message.user').count() == 0
    ok('Possible personal identifiers are blocked before submission')
    page.route('**/api/intent', lambda route: route.fulfill(status=200, content_type='application/json', body='{"intent":"OTHER"}'))
    n = say(page, '<img src=x onerror=alert(1)>'); wait_caller(page, n)
    assert page.locator('#conversation img').count() == 0
    ok('Free input is rendered as text, never HTML')
    page.unroute('**/api/intent')
    assert page.evaluate('Object.keys(localStorage).length + Object.keys(sessionStorage).length') == 0
    ok('No persistent participant storage in the browser')

    # Chinese screens
    page.locator('#stop').click(); page.locator('#stopped-home').click()
    page.locator('#language').click()
    assert '你' not in page.locator('#welcome').inner_text()
    ok('Chinese interface addresses older adults politely (您)')
    begin(page, 'investment')
    expect(page.locator('#phone-label')).to_contain_text('LINE')
    ok('Investment scam arrives as a LINE voice call, its most common channel')
    page.locator('#answer').click()
    n = say(page, '你是誰？我怎麼沒聽過'); wait_caller(page, n)
    n = page.locator('.message.caller').count()
    page.locator('#reply').fill('蛤？你講啥？'); page.locator('#send').click()
    expect(page.locator('.message.system').last).to_contain_text('再說一次')
    assert page.locator('.message.caller').count() == n
    ok('"Huh? What did you say?" replays the caller instead of moving the call on')
    shot(page, '12_incall_zh.png')
    page.locator('#hangup').click(); page.locator('[data-option=hotline]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    page.locator('#to-debrief').click(); page.locator('[data-verdict=suspicious]').click()
    shot(page, '13_debrief_zh.png', full=True)

    # Facilitator console aggregates anonymous counts only
    tally = page.evaluate("fetch('/api/tally').then(r=>r.json())")
    assert tally['sessions'] >= 4, tally
    ok('Facilitator tally receives anonymous per-session counts')
    page.locator('#console-open').click()
    expect(page.locator('#console')).to_be_visible()
    shot(page, '11_console_zh.png', full=True)
    page.locator('#language').click()
    shot(page, '11_console_en.png', full=True)

    # Rule fallback when the local server is unreachable
    page.locator('#console-back').click()
    begin(page, 'shopping'); page.locator('#answer').click()
    ctx.set_offline(True)
    n = say(page, 'I refuse.'); wait_caller(page, n)
    ctx.set_offline(False)
    ok('Rule fallback keeps practice usable if the local model is unreachable')

    # Group session on the venue TV: host prompts, room vote cards, head count
    page.locator('#stop').click(); page.locator('#stopped-home').click()
    page.set_viewport_size({'width': 1920, 'height': 1080})
    page.locator('#group-toggle').click()
    begin(page, 'investment')
    expect(page.locator('#facilitator')).to_be_visible()
    expect(page.locator('#vote-red')).to_have_text('Decline')
    page.locator('[data-vote=comply]').click()  # the room votes green: answer
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incall')
    expect(page.locator('#vote-red')).to_have_text('Hang up')
    expect(page.locator('.vote-cards')).to_be_visible()
    expect(page.locator('.quick-replies')).to_be_hidden()
    n = page.locator('.message.caller').count()
    page.locator('[data-vote=comply]').click(); wait_caller(page, n)
    assert page.locator('#rewind-panel').is_hidden()
    ok('A bare yes before any money ask is coached, not treated as paying')
    n = page.locator('.message.caller').count()
    page.locator('[data-vote=ask]').click(); wait_caller(page, n)
    expect(page.locator('#facilitator')).to_contain_text('Room vote')
    page.wait_for_timeout(300)
    shot(page, '16_group_tv_en.png')
    page.locator('[data-vote=hangup]').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    expect(page.locator('#facilitator')).to_contain_text('who should we call')
    ok('Group session: the room answers by card, gets host prompts, and the red card hangs up')
    page.locator('[data-option=hotline]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    page.locator('#to-debrief').click()
    expect(page.locator('#verdict-prompt')).to_contain_text('show of hands')
    page.locator('[data-verdict=suspicious]').click()
    expect(page.locator('#normalise')).to_contain_text('money step')
    shot(page, '17_group_debrief_en.png')
    page.locator('#console-open').click()
    before = page.evaluate("fetch('/api/tally').then(r=>r.json())").get('attendance', 0)
    page.locator('#attendance').fill('23'); page.locator('#attendance-log').click()
    expect(page.locator('#console-tiles')).to_contain_text(str(before + 23))
    expect(page.locator('#console-tiles')).to_contain_text('scam calls')
    shot(page, '18_console_group_en.png', full=True)
    ok('Volunteer logs a head count; console reports attendance and scam-call rates only')

    # New calls: a fake bank alert that asks for a one-time code
    page.locator('#console-back').click()
    page.locator('#group-toggle').click()
    assert page.locator('.case-card').count() == 7
    begin(page, 'otp'); page.locator('#answer').click()
    n = say(page, "I won't give any code. I'll call the number on my card myself."); wait_caller(page, n)
    page.locator('#hangup').click(); page.locator('[data-option=official]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    ok('Seven calls; the code-request call runs end to end: refuse, hang up, call the card number')
    ctx.close()

    m = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
    mp = m.new_page(); mp.goto(URL, wait_until='networkidle')
    assert mp.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    mp.screenshot(path=str(OUT / '15_mobile_zh.png'))
    ok('Mobile layout has no horizontal overflow')
    m.close(); browser.close()

assert not report['external_requests'], report['external_requests']
assert not report['console_errors'], report['console_errors']
ok('All requests stay on this device; no JavaScript errors')
report['date'] = time.strftime('%Y-%m-%d')
report['kind'] = 'automated functional acceptance (Playwright); not a participant study'
(ROOT / 'evaluation' / 'results' / 'prototype_acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(len(report['checks']), 'checks passed')
