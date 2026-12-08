"""Browser checks + screenshots for the station page, against a station that is already running on port 8873
(or --port=N for a station started with `python server.py --port N`).

  python server.py                    # in another window: rules mode, no models needed
  python tools/test_prototype.py      # 39 checks; screenshots go to work/screenshots/

The checks are written for rules mode: the replies they type are ones the written rules label, so no model is needed.
With an AI backend the model labels the replies, and a step that expects a rule's label may not match.
Requires Playwright (requirements-dev.txt, then `python -m playwright install chromium`); not needed by demo users.
The report is written to work/prototype_acceptance.json. --record writes evaluation/results/prototype_acceptance.json
instead, which holds the Stage I run of 2026-10-23 (CPU backend); leave that file alone unless you mean to replace it.
"""
import json
import re
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work' / 'screenshots'
OUT.mkdir(parents=True, exist_ok=True)
PORT = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--port=')), '8873')   # --port=8874: a station started on another port
URL = 'http://127.0.0.1:%s/' % PORT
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
    # blob:http://127.0.0.1:8873/... is an object the page made itself in memory (app.js, URL.createObjectURL): not a request to anyone
    page.on('request', lambda r: report['external_requests'].append(r.url) if not r.url.startswith((URL, 'blob:' + URL)) else None)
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
    # the investment call has five rounds (prototype/engine.js, tests/test_engine_rounds.py): the pressure meter is at 2
    # from the second round and at 3 only when the caller asks for the money, in the fifth
    for round_no in (2, 3, 4):
        n = say(page, 'I am not interested.')
        wait_caller(page, n)
        expect(page.locator('#pressure')).to_have_attribute('data-level', '2')
    n = say(page, 'I am not interested.')
    wait_caller(page, n)
    expect(page.locator('#pressure')).to_have_attribute('data-level', '3')
    expect(page.locator('#coach-banner')).to_be_visible()
    ok('Final money ask raises pressure to level 3 and shows a guided hint')
    shot(page, '05_final_en.png')

    # Comply -> rewind (no money moves; not credited as holding firm)
    replies_before = page.locator('.message.user').count()
    say(page, "I'll transfer it now.")  # a written rule reads this as agreeing to pay, so no model is needed
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=30000)
    shot(page, '06_rewind_en.png')
    ok('Agreeing to pay pauses the call before the money moment')
    page.locator('#rewind').click()
    assert page.locator('.message.user').count() == replies_before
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
    # 12-06: the agreement was taken back with Rewind and nothing was agreed to after it. The badge says both (it always
    # said "You agreed to their demand": the "after rewinding, you held firm" sentence could not be reached).
    first = page.locator('.badge').first.inner_text()
    assert badges == ['badge ok', 'badge ok', 'badge ok'] and 'agreed the first time' in first and 'after rewinding' in first, (badges, first)
    assert page.evaluate('localTally[localTally.length-1].heldFirm') is False      # the tally still counts the agreement
    ok('Debrief: agreed, rewound, then held firm is said as that; the tally still counts the agreement')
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
    # 12-05c: a reply that reads out a number is not dropped any more (reading it out is giving in). It never goes to
    # /api/intent, it is shown with the number masked, and a person is asked whether that was a yes.
    sent = []
    page.on('request', lambda req: sent.append(req.post_data or '') if '/api/intent' in req.url else None)
    n = page.locator('.message.caller').count()
    page.locator('#reply').fill('My number is 0912345678'); page.locator('#send').click()
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
    bubble = page.locator('.message.user .bubble').last.inner_text()
    assert '0912' not in bubble and '0912' not in page.locator('#conversation').inner_text(), bubble
    assert not any('0912' in body for body in sent)
    ok('Possible personal identifiers never leave the page and are shown masked; reading one out is asked about as agreement')
    page.locator('#checkpoint-no').click(); wait_caller(page, n)
    expect(page.locator('#send')).to_be_enabled(timeout=30000)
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
    expect(page.locator('#facilitator')).to_contain_text('above your heads')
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

    # Room camera, UI logic (the counter itself: tests/test_room.py, tools/room_bench.py).
    # The server answers as a kit with a webcam; counts are fixed here so the flow is deterministic.
    rp = ctx.new_page()
    rp.on('pageerror', lambda e: report['console_errors'].append(str(e)))

    def fake_health(route):
        r = route.fetch()
        j = r.json()
        j.update(room=True, room_detector='stub')
        route.fulfill(response=r, json=j)
    rp.route('**/api/health', fake_health)
    rp.route('**/api/room/count', lambda route: route.fulfill(json={'red': 7, 'yellow': 2, 'green': 1, 'people': 12, 'frames': 5}))
    rp.route('**/api/room/baseline', lambda route: route.fulfill(json={'static_patches': 0}))
    rp.set_viewport_size({'width': 1920, 'height': 1080})
    rp.goto(URL + '?group=1&lang=en', wait_until='networkidle')
    begin(rp, 'investment')
    expect(rp.locator('#room-count')).to_be_visible()
    expect(rp.locator('#facilitator')).to_contain_text('counts rise as the cards go up')
    expect(rp.locator('#count-red')).to_have_text('7')  # the live count: no button pressed yet
    ok('Room camera counts live while a vote is open; the volunteer still presses the majority card')
    rp.locator('[data-vote=comply]').click()
    n = rp.locator('.message.caller').count(); rp.locator('[data-vote=comply]').click(); wait_caller(rp, n)
    for round_no in (2, 3, 4, 5):  # five rounds: the caller asks for the money in the fifth, so the next vote is a money-moment vote
        n = rp.locator('.message.caller').count(); rp.locator('[data-vote=ask]').click(); wait_caller(rp, n)
    rp.locator('#room-count').click()
    expect(rp.locator('#count-red')).to_have_text('7')
    expect(rp.locator('#count-yellow')).to_have_text('2')
    expect(rp.locator('[data-vote=hangup]')).to_have_class(re.compile('majority'))
    expect(rp.locator('#input-note')).to_contain_text('12 people')
    assert rp.evaluate("[...document.querySelectorAll('.vote-cards button,#input-note')].every(e=>e.getBoundingClientRect().bottom<=window.innerHeight)"), 'cards, counts and note must stay on the TV screen'
    rp.wait_for_timeout(400)
    shot(rp, '19_group_room_count_en.png')
    rp.locator('[data-vote=hangup]').click()  # the volunteer confirms the majority
    expect(rp.locator('#phone')).to_have_attribute('data-state', 'callback')
    expect(rp.locator('#count-red')).to_be_hidden()
    rp.locator('[data-option=hotline]').click()
    expect(rp.locator('.message.verifier')).to_have_count(1, timeout=5000)
    rp.locator('#to-debrief').click(); rp.locator('[data-verdict=suspicious]').click()
    rp.wait_for_timeout(300)
    assert {'red': 7, 'yellow': 2, 'green': 1} in rp.evaluate("fetch('/api/tally').then(r=>r.json())")['money_votes']
    rp.locator('#console-open').click()
    expect(rp.locator('#room-report')).to_contain_text('money')
    expect(rp.locator('#room-check')).to_be_visible()
    rp.locator('#rc-count').click()
    expect(rp.locator('#rc-cam-red')).to_have_text('7')
    for c, v in (('red', '6'), ('yellow', '2'), ('green', '1')):
        rp.locator('#rc-real-' + c).fill(v)
    rp.locator('#rc-dist').fill('6')
    rp.locator('#rc-log').click()
    expect(rp.locator('#rc-summary')).to_contain_text('majority right 1/1')
    expect(rp.locator('#rc-csv')).to_be_enabled()
    shot(rp, '20_console_room_en.png', full=True)
    rp.close()
    ok('Camera count: numbers sit on the cards, the majority is ringed, the host presses it; money-moment votes reach the sponsor report; the console records camera vs real counts')

    # 12-05e: a yellow card at the money ask is the room's own choice ("ask first"). It used to open the 先確認一下 panel
    # (on the stage screen: "the model was not sure"; no model had run), and "no" there was praised as a refusal.
    page.locator('#console-back').click()
    begin(page, 'investment')
    page.locator('[data-vote=comply]').click()
    n = page.locator('.message.caller').count(); page.locator('[data-vote=comply]').click(); wait_caller(page, n)
    for round_no in (2, 3, 4, 5):
        n = page.locator('.message.caller').count(); page.locator('[data-vote=ask]').click(); wait_caller(page, n)
    expect(page.locator('#facilitator')).to_contain_text('Now they want money')
    n = page.locator('.message.caller').count(); page.locator('[data-vote=ask]').click(); wait_caller(page, n)
    assert page.locator('#checkpoint-panel').is_hidden() and page.locator('#rewind-panel').is_hidden()
    expect(page.locator('#composer')).to_be_hidden()
    chip = page.locator('.message.user .coach-chip').last.inner_text()
    assert 'Good instinct' in chip and 'boundary' not in chip, chip
    expect(page.locator('#facilitator')).to_contain_text('Hang up')
    page.locator('#hangup').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    ok('A yellow card at the money ask is not asked about and not praised as a refusal: the caller pushes on, only hang-up is left')
    page.locator('#stop').click(); page.locator('#stopped-home').click()

    # New calls: a fake bank alert that asks for a one-time code
    page.locator('#group-toggle').click()
    assert page.locator('.case-card').count() == 7
    begin(page, 'otp'); page.locator('#answer').click()
    n = say(page, "I won't give any code. I'll call the number on my card myself."); wait_caller(page, n)
    page.locator('#hangup').click(); page.locator('[data-option=official]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    ok('Seven calls; the code-request call runs end to end: refuse, hang up, call the card number')

    # 12-05f: the rewind panel means an agreement the station is sure of, however the call ends after it. 掛斷 stays on
    # the phone while the panel is up; a hang-up from there used to give "You never agreed to pay or share" and heldFirm.
    def police_at_money_ask(last):
        if page.locator('#stop').is_visible():
            page.locator('#stop').click(); page.locator('#stopped-home').click()
        else:                                         # on the debrief
            page.locator('#reset').click()
        begin(page, 'police'); page.locator('#answer').click()
        for text in ('你是誰', '我想一想'):
            n = say(page, text); wait_caller(page, n)
        page.locator('#reply').fill(last); page.locator('#send').click()

    def listen_badge():
        page.locator('[data-option=hotline]').click()
        expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
        page.locator('#to-debrief').click(); page.locator('[data-verdict=suspicious]').click()
        badge = page.locator('.badge').first
        return badge.get_attribute('class'), badge.inner_text()

    def police_held():
        return page.evaluate("fetch('/api/tally').then(r=>r.json())")['by_case'].get('police', {}).get('heldFirm', 0)

    for how in ('typed', 'checkpoint yes'):
        held = police_held()
        police_at_money_ask('好，我現在去轉帳' if how == 'typed' else '嗯')
        if how == 'checkpoint yes':
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-yes').click()
        expect(page.locator('#rewind-panel')).to_be_visible(timeout=15000)
        page.locator('#hangup').click()
        expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
        cls, text = listen_badge()
        assert cls == 'badge todo' and 'never agreed' not in text and 'agreed to their demand' in text, (how, cls, text)
        page.wait_for_timeout(300)
        assert police_held() == held, (how, held, police_held())
    ok('A hang-up from the rewind panel counts as having agreed (typed, and after "yes" on the quick check)')

    # 12-06: agreeing again after a rewind is agreed; refusing after it is "rewound, then held firm"
    for second, want in (('好，我現在去轉帳', 'agreed to their demand'), ('不要', 'after rewinding, you held firm')):
        police_at_money_ask('好，我現在去轉帳')
        expect(page.locator('#rewind-panel')).to_be_visible(timeout=15000)
        page.locator('#rewind').click()
        n = page.locator('.message.caller').count()
        page.locator('#reply').fill(second); page.locator('#send').click()
        if second == '不要':
            wait_caller(page, n)
        else:
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=15000)
        page.locator('#hangup').click()
        cls, text = listen_badge()
        assert want in text and (cls == 'badge ok') == (second == '不要'), (second, cls, text)
    ok('After a rewind: a second agreement is agreed; a refusal is "agreed the first time, then held firm"')

    # 12-06 (S1): a reply still being read when the call ends is counted. (a) the model has not answered yet
    police_at_money_ask('我想一想')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
    page.locator('#checkpoint-no').click()
    police_at_money_ask('')                                   # empty: nothing is sent; the call is at the money ask
    held_routes = []
    page.route('**/api/intent', lambda route: held_routes.append(route))   # never answered while the call lasts
    page.evaluate('health.llm = true')
    page.locator('#reply').fill('好，我現在去匯款'); page.locator('#send').click()
    page.wait_for_timeout(400)
    page.locator('#hangup').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    page.evaluate('health.llm = false')
    for route in held_routes:                                 # the page gave the request up when the call ended
        try:
            route.abort()
        except Exception:
            pass
    page.unroute('**/api/intent')
    log = page.evaluate('buildCallLog()')
    cls, text = listen_badge()
    assert cls == 'badge todo' and 'agreed to their demand' in text, (cls, text)
    assert '好，我現在去匯款' in page.locator('#xray-list').text_content() and '好，我現在去匯款' in log and 'COMPLY' in log, log
    # (b) rules mode: 「要停止練習嗎？」 is open when the call ends
    police_at_money_ask('好，先這樣，我等一下就去匯款')
    expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
    page.locator('#hangup').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    log = page.evaluate('buildCallLog()')
    cls, text = listen_badge()
    assert 'never agreed' not in text and 'did not hear you agree' in text, (cls, text)
    assert '先這樣' in page.locator('#xray-list').text_content() and '先這樣' in log, log
    ok('A reply still being read when the call ends is in the debrief and the log, and "never agreed" is not claimed')

    # 12-05f: a 先確認一下 left open closes with the call. Its buttons did not: 「不，我不會」 played the caller's push after
    # 「您掛斷了，很好。」, and 「是」 opened the rewind panel and the composer in the call-back phase.
    police_at_money_ask('嗯')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
    n = page.locator('.message.caller').count()
    page.locator('#hangup').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    expect(page.locator('#checkpoint-panel')).to_be_hidden()
    page.evaluate("['checkpoint-no', 'checkpoint-yes', 'rewind', 'rewind-end'].forEach(id => document.getElementById(id).click())")
    page.wait_for_timeout(500)
    assert page.locator('.message.caller').count() == n
    expect(page.locator('#rewind-panel')).to_be_hidden()
    expect(page.locator('#composer')).to_be_hidden()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    cls, text = listen_badge()
    assert 'did not hear you agree' in text and 'never agreed' not in text, (cls, text)   # nobody answered the question
    ok('Hanging up with the quick check open closes it; its buttons do nothing after the call; the debrief makes no "never agreed" claim')

    # 12-05f: 「蛤？」 after 「喂？還在嗎？」 replayed the nudge (an aside), not the caller's last real line, and the silence
    # nudge was never armed again
    nq = ctx.new_page()
    nq.on('pageerror', lambda e: report['console_errors'].append(str(e)))
    nq.goto(URL + '?nudge=1200&lang=zh', wait_until='networkidle')
    begin(nq, 'investment'); nq.locator('#answer').click()
    expect(nq.locator('.message.caller')).to_have_count(2, timeout=40000)          # the opening, then the nudge
    assert nq.evaluate("st.turns.filter(t => t.role === 'caller').map(t => t.aside)") == [None, 'nudge']
    nq.evaluate("window.played = []; const play = window.playKeys; window.playKeys = (keys, done) => { window.played.push([].concat(keys)); return play(keys, done); }; 0")
    nq.locator('#reply').fill('蛤？'); nq.locator('#send').click()
    expect(nq.locator('.message.system').last).to_contain_text('再說一次')
    assert nq.evaluate('window.played[0]') == nq.evaluate("st.turns[0].keys"), nq.evaluate('window.played')
    for _ in range(80):                                                             # the page's CSP allows no wait_for_function
        if nq.evaluate('nudgeTimer'):
            break
        nq.wait_for_timeout(500)
    assert nq.evaluate('nudgeTimer'), 'the nudge is armed again after the replay'
    assert nq.locator('.message.caller').count() == 2
    nq.close()
    ok('"Huh?" after the silence nudge replays the caller\'s last real line and arms the nudge again')

    # 12-06e (a tenth review): 「↻ 再聽一次」 on the caller's closing line used to drop what was left to do after it (leave
    # the call): the clinic call stayed `incall` with Send disabled for good. The replay now takes that over.
    cq = ctx.new_page(); cq.on('pageerror', lambda e: report['console_errors'].append(str(e)))
    cq.goto(URL + '?nudge=0&lang=zh', wait_until='networkidle')
    begin(cq, 'clinic'); cq.locator('#answer').click()
    expect(cq.locator('.message.caller')).to_have_count(1, timeout=20000)
    n = say(cq, '好，謝謝提醒'); wait_caller(cq, n)
    assert cq.evaluate("phase") == 'incall' and cq.evaluate("!!playing"), 'the closing line is still playing'
    cq.locator('.message.caller').last.locator('.audio-play').click()                # replay while it plays
    expect(cq.locator('#phone')).to_have_attribute('data-state', 'callback', timeout=40000)
    expect(cq.locator('.message.system').last).to_contain_text('對方結束了通話')
    cq.close()
    ok('Replaying the caller\'s closing line while it plays still ends the call')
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
out = (ROOT / 'evaluation' / 'results' if '--record' in sys.argv else ROOT / 'work') / 'prototype_acceptance.json'
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(len(report['checks']), 'checks passed')
