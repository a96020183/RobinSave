"""Render the slide 8 kit drawing (tools/kit_illustration.html) to work/deck_shots/kit_drawing.png.
The TV shows the real station screenshot; the background stays transparent so it sits on the slide paper."""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'work' / 'deck_shots'
html = (ROOT / 'tools' / 'kit_illustration.html').read_text(encoding='utf-8')
html = html.replace('SCREEN_SRC', (SHOTS / 'group_incoming_zh.png').as_uri())
page_file = SHOTS / '_kit_drawing.html'
page_file.write_text(html, encoding='utf-8')
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={'width': 1400, 'height': 500}, device_scale_factor=2)
    pg.goto(page_file.as_uri())
    pg.wait_for_timeout(300)
    pg.locator('svg').screenshot(path=str(SHOTS / 'kit_drawing.png'), omit_background=True)
    b.close()
page_file.unlink()
print(SHOTS / 'kit_drawing.png')
