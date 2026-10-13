"""High-resolution (2x) product screenshots for the deck and video.
Needs the station server on :8873 (CPU backend for real HUD numbers)."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work' / 'deck_shots'
OUT.mkdir(parents=True, exist_ok=True)
URL = 'http://127.0.0.1:8873/?lang=en&hud=1'


def start(page, case):
    page.locator(f'[data-case={case}]').click()
    if page.locator('#consent').is_visible():
        page.locator('#consent-check').check()
        page.locator('#consent-go').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')


def say(page, text):
    n = page.locator('.message.caller').count()
    page.locator('#reply').fill(text)
    page.locator('#send').click()
    expect(page.locator('.message.caller')).to_have_count(n + 1, timeout=60000)


with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    c = b.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=2, bypass_csp=True)
    page = c.new_page()
    page.add_init_script("document.addEventListener('DOMContentLoaded',()=>{const st=document.createElement('style');st.textContent='.topbar{position:static!important}';document.head.appendChild(st);});")
    page.goto(URL, wait_until='networkidle')
    page.screenshot(path=str(OUT / 'home_en.png'))
    start(page, 'investment')
    page.locator('#phone').screenshot(path=str(OUT / 'phone_incoming_en.png'))
    page.locator('#answer').click()
    say(page, 'Who are you? How did you get my number?')
    say(page, 'I am not sure about this.')
    page.wait_for_timeout(400)
    page.locator('.practice').screenshot(path=str(OUT / 'incall_en.png'))
    page.locator('#phone').screenshot(path=str(OUT / 'phone_incall_en.png'))
    page.locator('#hud').screenshot(path=str(OUT / 'hud_en.png'))
    page.locator('#reply').fill('OK, I will transfer the money now.')
    page.locator('#send').click()
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=60000)
    page.locator('.session').screenshot(path=str(OUT / 'rewind_en.png'))
    page.locator('#rewind').click()
    page.locator('#hangup').click()
    page.locator('[data-option=caller]').click()
    expect(page.locator('.message.caller .coach-chip.bad')).to_have_count(1, timeout=5000)
    page.locator('[data-option=hotline]').click()
    expect(page.locator('.message.verifier')).to_have_count(1, timeout=5000)
    page.wait_for_timeout(300)
    page.locator('.practice').screenshot(path=str(OUT / 'callback_en.png'))
    page.locator('#phone').screenshot(path=str(OUT / 'phone_callback_en.png'))
    page.locator('#to-debrief').click()
    page.locator('[data-verdict=suspicious]').click()
    page.wait_for_timeout(300)
    page.locator('#debrief').screenshot(path=str(OUT / 'debrief_full_en.png'))
    from PIL import Image
    full = Image.open(OUT / 'debrief_full_en.png')
    full.crop((0, 0, full.width, min(full.height, int(full.width / 1.27)))).save(OUT / 'debrief_top_en.png')
    page.locator('#console-open').click()
    page.locator('#attendance').fill('24')
    page.locator('#attendance-log').click()
    page.wait_for_timeout(500)
    page.locator('#console').screenshot(path=str(OUT / 'console_en.png'))
    page.emulate_media(media='print')
    page.locator('.callcard').screenshot(path=str(OUT / 'callcard_en.png'))
    page.emulate_media(media='screen')
    # Chinese in-call for bilingual proof
    page.goto('http://127.0.0.1:8873/?hud=1', wait_until='networkidle')
    start(page, 'police')
    page.locator('#answer').click()
    say(page, '你是哪個單位的？我要怎麼確定你是真的警察？')
    page.wait_for_timeout(400)
    page.locator('.practice').screenshot(path=str(OUT / 'incall_zh.png'))
    page.screenshot(path=str(OUT / 'incall_zh_full.png'))
    c.close()
    # Group session as it appears on a 1080p venue TV
    g = b.new_context(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1, bypass_csp=True)
    gp = g.new_page()
    for lang, q in (('en', '?lang=en&group=1'), ('zh', '?group=1')):
        gp.goto('http://127.0.0.1:8873/' + q, wait_until='networkidle')
        start(gp, 'investment')
        gp.screenshot(path=str(OUT / f'group_incoming_{lang}.png'))
        gp.locator('#answer').click()
        for vote in ('comply', 'ask'):
            n = gp.locator('.message.caller').count()
            gp.locator(f'[data-vote={vote}]').click()
            expect(gp.locator('.message.caller')).to_have_count(n + 1, timeout=60000)
        gp.wait_for_timeout(400)
        gp.evaluate('scrollTo(0,0)')
        gp.screenshot(path=str(OUT / f'group_tv_{lang}.png'))
        if lang == 'en':  # the debrief the room sees
            gp.locator('[data-vote=hangup]').click()
            gp.locator('[data-option=hotline]').click()
            expect(gp.locator('.message.verifier')).to_have_count(1, timeout=5000)
            gp.locator('#to-debrief').click()
            gp.locator('[data-verdict=suspicious]').click()
            gp.wait_for_timeout(300)
            gp.locator('#debrief').screenshot(path=str(OUT / 'group_debrief_full_en.png'))
            from PIL import Image
            im = Image.open(OUT / 'group_debrief_full_en.png')
            im.crop((0, 0, im.width, min(im.height, int(im.width / 1.27)))).save(OUT / 'group_debrief_en.png')
    g.close()
    b.close()
print('shots in', OUT)
