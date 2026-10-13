"""RobinSave Stage I deck (16:9, English, 20 body slides + appendix), drawn natively in
PowerPoint shapes so every element stays editable. Numbers come from
evaluation/results/*.json; links from submission/config.json; sources from sources.json.
"""
import json
import os
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'submission'
SHOTS = ROOT / 'work' / 'deck_shots'
RES = ROOT / 'evaluation' / 'results'
CFG = json.loads(((OUT / 'config.json') if (OUT / 'config.json').exists() else (OUT / 'config.example.json')).read_text(encoding='utf-8'))
SOURCES = {s['id']: s for s in json.loads((OUT / 'sources.json').read_text(encoding='utf-8'))}
BENCH = json.loads((RES / 'benchmark_v2.json').read_text(encoding='utf-8'))
ASRS = json.loads((RES / 'asr_model_size.json').read_text(encoding='utf-8'))
ENGINE_LINES = json.loads(__import__('subprocess').run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').allLines()))"],
                          cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)
N_CALLS = len({x['key'].split('_')[0] for x in ENGINE_LINES})
SIM_TEXT = {k: json.loads((RES / f'elder_style_sim_{k}.json').read_text(encoding='utf-8')) for k in ('before', 'after')}
SIM_SPEECH = {(r['condition'], r['model'], r['setting']): r for r in json.loads((RES / 'elder_speech_stress.json').read_text(encoding='utf-8'))['results']}
TRIAL_FILE = Path(os.environ.get('SENIOR_TRIAL_OUT', RES / 'senior_trial.json'))
TRIAL = json.loads(TRIAL_FILE.read_text(encoding='utf-8')) if TRIAL_FILE.exists() else None  # team's informal trial, if run
ACCEPT = json.loads((RES / 'prototype_acceptance.json').read_text(encoding='utf-8'))

INK, GREEN, GREEN2, MINT, PAPER = '14302A', '1F5A4A', '2F7D66', 'E3EEE6', 'F6F4EC'
ACCENT, ACCENT_SOFT, RED, MUTED, LINE, DARK, WHITE, GOLD = 'E0783F', 'FBE9DC', 'C4413A', '5D6F67', 'D8DDD2', '10211D', 'FFFFFF', 'F6C39D'
FONT, FONT_B = 'Segoe UI', 'Segoe UI Semibold'

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
PAGE = [0]


def rgb(h):
    return RGBColor.from_string(h)


def rect(sl, x, y, w, h, fill=WHITE, line=None, radius=None, shape=None):
    s = sl.shapes.add_shape(shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE), Inches(x), Inches(y), Inches(w), Inches(h))
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    if radius:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    return s


def txt(sl, paras, x, y, w, h, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, font=None, spacing=1.08, after=4):
    """paras: str (newline = new paragraph) or list of str / (text, opts) / list of runs."""
    s = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = s.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    if isinstance(paras, str):
        paras = paras.split('\n')
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        p.space_after = Pt(after)
        runs = para if isinstance(para, list) else [para]
        for run in runs:
            text, opt = (run, {}) if isinstance(run, str) else run
            r = p.add_run()
            r.text = text
            f = r.font
            f.size = Pt(opt.get('size', size))
            f.bold = opt.get('bold', bold)
            f.color.rgb = rgb(opt.get('color', color))
            f.name = opt.get('font', font or (FONT_B if opt.get('bold', bold) else FONT))
            if opt.get('link'):
                r.hyperlink.address = opt['link']
    return s


def pill(sl, text, x, y, w, h=0.34, fill=ACCENT_SOFT, color='9B4A1D', size=11, line='F1C7AA'):
    s = rect(sl, x, y, w, h, fill, line, radius=0.5)
    tf = s.text_frame
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(size), True, FONT_B
    r.font.color.rgb = rgb(color)
    return s


def arrow(sl, x1, y1, x2, y2, color=MUTED, width=1.75):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn('a:tailEnd'), {'type': 'triangle', 'w': 'med', 'len': 'med'}))
    return c


def pic(sl, path, x, y, w=None, h=None, border=None):
    iw, ih = Image.open(path).size
    if w and h:
        scale = min(w / iw, h / ih)
        pw, ph = iw * scale, ih * scale
        x, y = x + (w - pw) / 2, y + (h - ph) / 2
    elif w:
        pw, ph = w, ih * w / iw
    else:
        ph, pw = h, iw * h / ih
    if border:
        rect(sl, x - 0.04, y - 0.04, pw + 0.08, ph + 0.08, WHITE, border, radius=0.03)
    sl.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(pw), Inches(ph))
    return x, y, pw, ph


def rounded(path, radius):
    """Copy of a screenshot with transparent rounded corners (phone mock-ups)."""
    from PIL import ImageDraw
    im = Image.open(path).convert('RGBA')
    mask = Image.new('L', im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius, fill=255)
    im.putalpha(mask)
    out = Path(str(path).replace('.png', '_round.png'))
    im.save(out)
    return out


def new(bg=PAPER):
    sl = prs.slides.add_slide(BLANK)
    sl.background.fill.solid()
    sl.background.fill.fore_color.rgb = rgb(bg)
    PAGE[0] += 1
    return sl


def header(sl, eyebrow, title, dark=False):
    txt(sl, eyebrow.upper(), 0.62, 0.38, 11.5, 0.3, 11, GOLD if dark else ACCENT, True)
    txt(sl, title, 0.62, 0.70, 12.1, 1.2, 30 if '\n' in title else 32, WHITE if dark else INK, True, spacing=1.0)


def footer(sl, source=None, dark=False, appendix=False):
    c = '9FB8AE' if dark else MUTED
    if source:
        txt(sl, source, 0.62, 6.84, 11.6, 0.3, 8.5, c)
    txt(sl, 'RobinSave · ASUS UGen AI League 2026 · Stage I', 0.62, 7.14, 6, 0.22, 8.5, c)
    txt(sl, 'Appendix' if appendix else str(PAGE[0]), 11.9, 7.14, 0.8, 0.22, 8.5, c, align=PP_ALIGN.RIGHT)


def notes(sl, text):
    sl.notes_slide.notes_text_frame.text = text


def card(sl, x, y, w, h, title, body, fill=WHITE, body_size=13.5, title_size=17, line=LINE):
    rect(sl, x, y, w, h, fill, line, radius=0.06)
    txt(sl, title, x + 0.22, y + 0.2, w - 0.44, 0.5, title_size, GREEN, True)
    txt(sl, body, x + 0.22, y + 0.68, w - 0.44, h - 0.8, body_size, MUTED, spacing=1.1)


# ---------- numbers ----------
H = BENCH['intent']['holdout3']['selfcheck']           # fresh held-out set #3, current system (v2.2)
HZ = BENCH['intent']['holdout3']['zeroshot']
HU = BENCH['intent']['holdout3']['unconstrained']        # same set, v2.2 without the self-check
H1 = BENCH['holdout1_frozen_v2_0']                       # set #1, scored once with v2.0
H2 = BENCH['holdout2_frozen_v2_1']                       # set #2, scored once with v2.1
ASR = BENCH['asr']
SC = {s['threads']: s for s in BENCH.get('scaling', [])}
acc_h = f"{H['final_accuracy'] * 100:.0f}%"
checks = len(ACCEPT['checks'])
ram_gb = (SC[6]['host_ram_for_models_mb'] if 6 in SC else BENCH.get('host_ram_for_models_mb', 0)) / 1024


def turn_s(t):
    return SC[t]['machine_turn']['median_ms'] / 1000


RO = BENCH['rules_only_baseline']['holdout3']
HAILO_TESTS = (ROOT / 'tests' / 'test_hailo_adapter.py').read_text(encoding='utf-8').count('    def test_')
CI = H.get('accuracy_wilson95') or BENCH['rules_only_baseline']['holdout3']['pipeline_accuracy_wilson95']
STATUS = {'MEASURED': (GREEN, WHITE, None), 'BUILT': (ACCENT_SOFT, '9B4A1D', 'F1C7AA'),
          'PLANNED': (WHITE, MUTED, LINE), 'SOURCED': (MINT, GREEN, 'C9DCCD')}


def status(sl, kind, label=None):
    fill, color, line = STATUS[kind]
    label = label or kind
    w = max(1.35, 0.11 * len(label) + 0.35)
    pill(sl, label, 12.7 - w, 0.33, w, 0.32, fill, color, 9.5, line)


# ===== 1. Cover =====
sl = new(GREEN)
txt(sl, 'ASUS UGEN AI LEAGUE 2026 · EVERYDAY AI · BATTLEFIELD LIGHTNING', 0.7, 0.62, 11.5, 0.3, 11, GOLD, True)
txt(sl, 'RobinSave  知更守護', 0.7, 1.12, 6.3, 0.7, 30, 'C9DAD3', True, font='Microsoft JhengHei')
txt(sl, 'Take the fake\ncall first.', 0.7, 1.8, 6.3, 1.7, 44, WHITE, True, spacing=0.95)
txt(sl, '先接一通假的，真的來了不慌。', 0.72, 3.55, 6.2, 0.5, 20, GOLD, True, font='Microsoft JhengHei')
txt(sl, 'A scam-call simulator for the TV at a community care point. One older adult takes the call on a handset; the whole room votes on when to hang up. The voice AI runs in a kit we carry in, so nothing leaves the room.',
    0.72, 4.15, 6.1, 1.4, 14.5, 'D8E6E0')
for t, x, w in (('One handset, the whole room', 0.72, 2.55), ('Private, on-device', 3.37, 1.8), ('Designed for ASUS UGen300', 5.27, 2.25)):
    pill(sl, t, x, 5.75, w, 0.4, '2A6B59', WHITE, 11, None)
rect(sl, 7.35, 1.25, 5.55, 3.32, DARK, None, radius=0.03)
pic(sl, SHOTS / 'group_tv_zh.png', 7.47, 1.37, w=5.31, h=2.99)
rect(sl, 9.75, 4.57, 0.75, 0.32, DARK)
rect(sl, 9.15, 4.89, 1.95, 0.1, DARK, None, radius=0.5)
txt(sl, 'Working prototype in group mode, as shown on a venue TV', 7.35, 5.1, 5.55, 0.3, 10.5, 'C9DAD3', align=PP_ALIGN.CENTER)
txt(sl, 'Team RobinSave · Onsite Track', 0.72, 6.92, 7, 0.3, 10.5, '9FB8AE')
notes(sl, 'RobinSave: take the fake call first. It is a scam-call simulator for the TV that care points already have. One older adult takes the call on a handset, and the room decides together when to hang up. The voice AI runs in a small kit we carry in, designed around the ASUS UGen300, so nothing leaves the room. Everything you will see is a working prototype.')

# ===== 2. Stakes =====
sl = new()
header(sl, 'The stakes', 'Fraud took NT$245 million a day in Taiwan in 2025.')
status(sl, 'SOURCED')
rect(sl, 0.62, 1.55, 12.08, 1.15, MINT, None, radius=0.15)
txt(sl, [[('Mrs. Huang, 71, can recite 一聽・二掛・三查證. ', {'bold': True, 'color': GREEN}),
          ('Three weeks after an online ad put her in a LINE “stock club”, she hands NT$500,000 in cash to a courier at her door.', {})]],
    0.9, 1.65, 9.45, 0.95, 17, INK, anchor=MSO_ANCHOR.MIDDLE)
txt(sl, 'Illustrative composite of common 165 patterns', 10.6, 1.8, 1.95, 0.7, 9.5, MUTED)
stats = [('NT$89.3B', 'lost to fraud in 2025', '≈ NT$550,000 per reported case'),
         ('#1', 'scam for victims aged 60+', 'investment fraud, Jan–Jun 2026'),
         ('4.67M', 'Taiwanese aged 65+', '20.06% of the population')]
for i, (big, label, small) in enumerate(stats):
    x = 0.62 + i * 4.1
    rect(sl, x, 3.0, 3.88, 2.75, WHITE, LINE, radius=0.05)
    txt(sl, big, x + 0.3, 3.2, 3.4, 0.9, 46, ACCENT if i == 0 else GREEN, True)
    txt(sl, label, x + 0.3, 4.25, 3.45, 0.5, 17, INK, True)
    txt(sl, small, x + 0.3, 4.8, 3.35, 0.7, 13, MUTED)
txt(sl, 'Reported cases fell 19.3% in H1 2026, yet 81,407 were still reported in six months. What nobody rehearses is the moment of the call.', 0.62, 6.05, 12.0, 0.5, 14.5, GREEN, True)
footer(sl, 'Sources: 165 anti-fraud dashboard via Business Today, 2026-01-06 (loss per case is our arithmetic) [S14]; MOI statistical bulletin 2026 wk 36 [S02]; MOI population figures via UDN [S15].')
notes(sl, 'Meet Mrs. Huang, an illustrative composite. She can recite Taiwan’s anti-fraud rule, listen, hang up, verify, and three weeks after an online ad put her in a LINE stock club, she hands half a million in cash to a courier at her door. That is the call you will see in our demo. Taiwan lost NT$89 billion to fraud in 2025. Investment fraud is the top scam for every age group over 60. Cases are falling, but tens of thousands are still reported every half year; what nobody rehearses is the moment of the call.')

# ===== 3. The gap =====
sl = new()
header(sl, 'The gap', 'Everyone knows the rule. Scams win in the moment.')
status(sl, 'SOURCED')
rect(sl, 0.62, 1.75, 5.3, 4.8, GREEN, None, radius=0.05)
txt(sl, 'TAIWAN’S ANTI-FRAUD RULE', 0.95, 2.0, 4.6, 0.3, 11, GOLD, True)
txt(sl, '一聽 · 二掛 · 三查證', 0.95, 2.4, 4.8, 0.8, 30, WHITE, True, font='Microsoft JhengHei')
txt(sl, 'Listen for red flags.\nHang up.\nVerify through a channel you already trust.', 0.95, 3.3, 4.75, 1.55, 18, 'D8E6E0', spacing=1.12)
txt(sl, 'Posters and talks teach people to recognise the rule. Almost nobody practises executing it while a convincing voice is pushing.', 0.95, 4.95, 4.65, 1.3, 13.5, 'C9DAD3')
txt(sl, 'WHAT THE CALLER DOES INSTEAD', 6.3, 1.8, 6.3, 0.3, 11, ACCENT, True)
tactics = [('Urgency', '“Only five spots left today.”'), ('Impersonation', '“This is the police investigation unit.”'),
           ('Threats', '“We will freeze all your accounts.”'), ('Secrecy', '“Don’t tell your kids.”'),
           ('Money or codes', '“Our courier will collect the cash.”'), ('Their own channel', '“Call our specialist on this line.”'),
           ('Too good to be true', '“Thirty percent a month, guaranteed.”')]
for i, (t, q) in enumerate(tactics):
    y = 2.22 + i * 0.6
    pill(sl, '⚑ ' + t, 6.3, y, 2.35, 0.4, size=11.5)
    txt(sl, q, 8.85, y + 0.02, 3.9, 0.4, 13.5, INK, anchor=MSO_ANCHOR.MIDDLE)
footer(sl, 'Seven tactics form RobinSave’s teaching taxonomy; every caller line is tagged with the ones it uses. Quotes are from our fictional scripts.')
notes(sl, 'Taiwan already has the right rule: listen, hang up, verify. The problem is execution under pressure. Scammers use the same seven tactics again and again, and each of our caller lines is tagged with the tactics it uses.')

# ===== 4. Insight =====
sl = new()
header(sl, 'The insight', 'Pilots rehearse emergencies in simulators.\nOlder adults deserve one for scam calls.')
status(sl, 'BUILT')
steps = [('Ring', 'A realistic call comes in on the venue TV. Answer or decline?'),
         ('Talk back', 'The person on the handset speaks; the room votes with cards.'),
         ('Pressure rises', 'The caller escalates to match what was said.'),
         ('Hang up', 'Practise ending it; you don’t have to win.'),
         ('Call back & debrief', 'Verify on your own channel, then see the X-ray together.')]
for i, (t, b) in enumerate(steps):
    x = 0.62 + i * 2.47
    rect(sl, x, 2.35, 2.22, 2.75, WHITE if i != 2 else ACCENT_SOFT, LINE if i != 2 else 'F1C7AA', radius=0.08)
    txt(sl, f'0{i + 1}', x + 0.22, 2.55, 1.8, 0.5, 26, ACCENT, True)
    txt(sl, t, x + 0.22, 3.15, 1.85, 0.75, 18, GREEN, True)
    txt(sl, b, x + 0.22, 3.95, 1.85, 1.1, 13.5, MUTED)
    if i < 4:
        arrow(sl, x + 2.24, 3.7, x + 2.45, 3.7, ACCENT, 2)
rect(sl, 0.62, 5.45, 12.08, 0.95, MINT, None, radius=0.2)
txt(sl, [[('A 40-minute group session: 4–5 calls (scams + 1 real reminder), each taken on the handset by one older adult while the room votes. ', {'bold': True, 'color': GREEN}),
          ('Run by an outreach volunteer after a 1-hour briefing. One-to-one mode for events.', {})]], 0.9, 5.55, 11.6, 0.75, 14.5, INK, anchor=MSO_ANCHOR.MIDDLE)
footer(sl, 'In ROLESafe (older adults, n=144) the experiencer and helper roles both improved fraud identification [S07]: the handset holder experiences the call, the voting room helps, and regulars rotate onto the handset. Role-play beat videos and tips in Be Scam Ready testing [S06]. Tags: Appendix A.')
notes(sl, 'Our insight comes from aviation: you do not learn emergencies from a pamphlet, you rehearse them. In a session, the phone rings on the venue TV, one person answers on a handset, the room votes on each move, the caller escalates, and together they practise hanging up and calling back on a channel they already trust. A 40-minute group session fits four or five calls. Every slide carries a tag so you always know what is measured, built, planned or sourced.')

# ===== 5. Product 1 =====
sl = new()
header(sl, 'Working prototype · 1/3', 'The call fights back. The whole room answers.')
status(sl, 'BUILT')
pic(sl, SHOTS / 'group_tv_en.png', 0.62, 1.5, w=8.15, h=5.05, border=LINE)
txt(sl, 'Group mode on a 1920×1080 venue TV, engine panel off', 0.62, 6.6, 8.1, 0.25, 10, MUTED)
side = [('Built for the room', 'One person holds the handset; the room votes with red, yellow and green cards. The dark HOST box tells the volunteer what to ask at each step.'),
        ('Adaptive pressure', 'Speech or a vote is understood on the device; the caller escalates through three pressure levels based on what was said.'),
        ('Red-flag X-ray', 'Each line is tagged with its tactics: live in Guided mode, revealed after the call in Challenge mode.')]
for i, (t, b) in enumerate(side):
    y = 1.6 + i * 1.7
    txt(sl, t, 9.1, y, 3.6, 0.4, 18, GREEN, True)
    txt(sl, b, 9.1, y + 0.45, 3.6, 1.2, 13.5, MUTED)
footer(sl, 'Original screenshot of the running prototype (CPU backend). The investment scam arrives as a LINE voice call after an online ad, its most common route; a bare “OK” before any money ask is coached, not treated as paying.')
notes(sl, 'This is the running prototype in group mode, as it appears on a venue TV. One older adult holds the handset and can simply talk; the rest of the room votes with red, yellow and green cards, and the volunteer reads the prompt in the dark host box, so no trainer skills are needed. Local speech recognition and a small language model understand the reply, and the caller escalates accordingly. This investment scam arrives as a LINE voice call, the way most of them do.')

# ===== 6. Product 2 =====
sl = new()
header(sl, 'Working prototype · 2/3', 'Two moments a lecture cannot teach.')
status(sl, 'BUILT')
pic(sl, SHOTS / 'rewind_en.png', 0.62, 1.5, w=5.95, h=4.45, border=LINE)
pic(sl, SHOTS / 'callback_en.png', 6.8, 1.5, w=5.9, h=4.45, border=LINE)
txt(sl, [[('Rewind at the money moment. ', {'bold': True, 'color': GREEN}), ('Agree to pay and the call freezes before anything happens. If a reply to the money ask is unclear, the station asks instead of guessing.', {})]], 0.62, 6.08, 5.95, 0.75, 13, MUTED)
txt(sl, [[('Their number leads back to them. ', {'bold': True, 'color': GREEN}), ('Call the number the caller supplied and the same scammer answers. Call 165 or your card’s number and get the truth.', {})]], 6.8, 6.08, 5.9, 0.75, 13, MUTED)
footer(sl, 'Original screenshots. All characters, numbers and call-backs are fictional; no real call is placed and no payment step exists.')
notes(sl, 'Two moments make RobinSave different from a quiz. First, the rewind: if you agree to pay, the call freezes before the money leaves and you can try again; and when a reply to the money ask is unclear, the station asks you directly instead of guessing. Second, the call-back: if you verify using the number the scammer gave you, the same scammer answers. That is the lesson people remember.')

# ===== 7. Product 3 =====
sl = new()
header(sl, 'Working prototype · 3/3', 'A debrief for the room. Proof for the sponsor.')
status(sl, 'BUILT')
pic(sl, SHOTS / 'group_debrief_en.png', 0.62, 1.5, w=6.6, h=5.2, border=LINE)
pic(sl, SHOTS / 'console_en.png', 7.5, 1.5, w=5.2, h=2.8, border=LINE)
pill(sl, 'TEST DATA · automated runs', 10.45, 3.9, 2.1, 0.3, RED, WHITE, 9, None)
pic(sl, SHOTS / 'callcard_en.png', 7.5, 4.55, w=2.55, h=2.15, border=LINE)
txt(sl, [[('Three moves, scored by action. ', {'bold': True, 'color': GREEN}), ('Credited from what was done, never from an AI opinion.', {})],
         [('Call-back card. ', {'bold': True, 'color': GREEN}), ('165, 110, own bank and family numbers, filled in on the day.', {})],
         [('Sponsor report. ', {'bold': True, 'color': GREEN}), ('Head count, calls practised, hang-up and verify rates on scam calls.', {})]],
    10.3, 4.5, 2.45, 2.3, 11.5, MUTED, after=6)
footer(sl, 'Original screenshots. Console counts and the head count come from our automated test runs, not from participants; the console keeps numbers in memory only: no text, audio, names or identity.')
notes(sl, 'After the call, the debrief scores three moves from actual actions, shows the red-flag X-ray of the whole call, and tells the room that many people are caught at exactly the money step, so nobody feels singled out. Everyone can take home a call-back card. The volunteer types in a head count, and the console gives a sponsor what it reports: sessions, attendance, calls practised and hang-up and verify rates, never individual profiles.')

# ===== 8. Deployment =====
sl = new()
header(sl, 'How it reaches a care point', 'We bring the kit. The venue brings a TV and 40 minutes.')
status(sl, 'PLANNED')
rect(sl, 0.62, 1.6, 3.7, 4.3, WHITE, LINE, radius=0.05)
txt(sl, 'THE VENUE PROVIDES', 0.85, 1.78, 3.3, 0.3, 11, GREEN, True)
txt(sl, ['A TV with HDMI', 'A power socket', 'A 40-minute slot in an activity it already runs'], 0.85, 2.15, 3.3, 1.5, 15, INK, True, after=8)
txt(sl, 'IT DOES NOT NEED', 0.85, 3.75, 3.3, 0.3, 11, ACCENT, True)
txt(sl, ['Its own PC or admin rights', 'IT staff or software installs', 'Wi-Fi or a cloud account', 'A professional trainer'], 0.85, 4.1, 3.3, 1.7, 14, MUTED, after=5)
rect(sl, 4.55, 1.6, 4.45, 4.3, DARK, None, radius=0.05)
txt(sl, 'THE KIT (ESTIMATES)', 4.8, 1.78, 4.0, 0.3, 11, GOLD, True)
kit = [('ASUS NUC 14 Essential + RAM/SSD', '≈ NT$10,000'), ('ASUS UGen300 · Hailo-10H · 8 GB', '≈ NT$9,600'),
       ('USB handset + speaker', '≈ NT$2,000'), ('Vote cards, call-back cards, case', '≈ NT$3,000')]
for i, (a, b) in enumerate(kit):
    y = 2.2 + i * 0.62
    txt(sl, a, 4.8, y, 2.85, 0.5, 13, WHITE, True)
    txt(sl, b, 7.55, y, 1.3, 0.5, 13, 'C9DAD3', align=PP_ALIGN.RIGHT)
rect(sl, 4.8, 4.75, 3.95, 0.02, '3A6B5E')
txt(sl, [[('≈ NT$25,000 per kit · ≈ 78% ASUS', {'bold': True, 'color': GOLD, 'size': 16})], [('One kit serves 25–35 venues, each 3–4 times a year; boots straight into group mode.', {})]],
    4.8, 4.88, 4.0, 0.95, 12, 'C9DAD3')
why = [('Private', 'Older adults talking about their savings: voices are processed in the box and never uploaded.'),
       ('Venue-proof', 'No venue PC, network or IT approval in the loop; it works the same in a temple or a district hall.'),
       ('Flat cost', 'No per-minute speech or LLM fees as sessions grow.')]
for i, (t, b) in enumerate(why):
    y = 1.6 + i * 1.47
    rect(sl, 9.25, y, 3.45, 1.33, MINT if i == 0 else WHITE, None if i == 0 else LINE, radius=0.08)
    txt(sl, t, 9.45, y + 0.13, 3.1, 0.35, 15, GREEN, True)
    txt(sl, b, 9.45, y + 0.5, 3.1, 0.8, 11.5, MUTED)
rect(sl, 0.62, 6.1, 12.08, 0.62, MINT, None, radius=0.2)
txt(sl, [[('Volunteer set-up target: 5 minutes. ', {'bold': True, 'color': GREEN}), ('HDMI, power, handset; a one-page recovery card covers no picture, no sound and no speech (vote cards still work).', {})]],
    0.9, 6.15, 11.6, 0.52, 13.5, INK, anchor=MSO_ANCHOR.MIDDLE)
footer(sl, 'Kit files (service, kiosk launcher, browser policy, recovery card) are in kit/, not yet run on kit hardware; prices are estimates. NUC 14 Essential: N250, 10 Gbps USB-C [S29]; UGen300: US$299.99 list, 10 Gbps USB-C [S21]. Many care points have Wi-Fi [S26]: privacy, not connectivity, is why it runs on-device.')
notes(sl, 'Feasibility starts with the venue. Care-point PCs are locked-down admin laptops and nobody there maintains software, so we do not use them. We bring a kit: an ASUS NUC mini PC, the UGen300, a handset and a speaker, about twenty-four thousand NT dollars, that plugs into the venue TV and boots straight into group mode. One kit serves twenty-five to thirty-five venues, each a few times a year. The venue only gives us a TV, a socket and forty minutes of an activity it already runs. On-device matters for privacy, and because nothing depends on the venue network or IT.')

# ===== 9. Architecture =====
sl = new()
header(sl, 'Software + hardware architecture', 'Generative understanding. Authored speech.')
status(sl, 'BUILT', 'BUILT · CPU PATH')
rect(sl, 0.62, 1.6, 7.35, 5.05, WHITE, LINE, radius=0.04)
txt(sl, 'HOST · the kit’s mini PC (station + browser on the venue TV)', 0.85, 1.74, 6.9, 0.3, 11, GREEN, True)
rect(sl, 8.25, 1.6, 4.45, 5.05, DARK, None, radius=0.04)
txt(sl, 'ASUS UGen300 · Hailo-10H · USB-C', 8.5, 1.74, 4.0, 0.3, 11, GOLD, True)
txt(sl, 'one shared VDevice · 8 GB on-device memory', 8.5, 2.04, 4.0, 0.3, 10.5, '9FB8AE')
boxes = [('1 Handset microphone', 'push-to-talk · 15 s max', 4.4, 2.3), ('3 Participant confirms text', 'auto-sends unless edited', 4.4, 3.4),
         ('5 Guards + self-check', 'a YES is needed to rewind', 4.4, 4.5), ('6 Scenario graph', f'{len(ENGINE_LINES)} reviewed lines · {N_CALLS} calls', 0.85, 4.5),
         ('7 Playback + debrief', 'X-ray · rewind · call-back', 0.85, 3.4), ('Consent · Stop · Votes · Tally', 'host-only controls', 0.85, 2.3)]
for t, b, x, y in boxes:
    rect(sl, x, y, 3.1, 0.88, MINT if t.startswith(('5', '6')) else PAPER, LINE, radius=0.12)
    txt(sl, t, x + 0.15, y + 0.1, 2.85, 0.35, 14, INK, True)
    txt(sl, b, x + 0.15, y + 0.48, 2.85, 0.3, 11, MUTED)
for t, b, y in [('2 Whisper-Small', 'Speech2Text · zh / en (Base on CPU today)', 2.6), ('4 Qwen2.5-1.5B-Instruct', 'LLM · intent label + YES/NO', 4.15)]:
    rect(sl, 8.55, y, 3.85, 1.15, '24463E', '3A6B5E', radius=0.1)
    txt(sl, t, 8.75, y + 0.15, 3.5, 0.4, 16, WHITE, True)
    txt(sl, b, 8.75, y + 0.6, 3.5, 0.35, 12, 'C9DAD3')
arrow(sl, 7.5, 2.74, 8.55, 3.05, ACCENT)
arrow(sl, 8.55, 3.4, 7.5, 3.84, ACCENT)
arrow(sl, 7.5, 3.95, 8.55, 4.6, ACCENT)
arrow(sl, 8.55, 4.95, 7.5, 4.94, ACCENT)
arrow(sl, 4.4, 4.94, 3.95, 4.94, MUTED)
arrow(sl, 2.4, 4.5, 2.4, 4.28, MUTED)
txt(sl, [[('The model never writes a word the caller says. ', {'bold': True, 'color': GREEN}),
          ('It only picks one of seven intent labels; reviewed lines and host-side guards decide what happens next.', {})]],
    0.85, 5.6, 7.0, 0.9, 12.5, MUTED)
txt(sl, 'Stage I runs the same models, prompt, parser and guards on CPU (faster-whisper INT8 + llama.cpp Q4_K_M).', 8.5, 5.6, 4.0, 0.9, 11.5, 'C9DAD3')
footer(sl, 'Stage II assignment follows the Hailo GenAI API: one VDevice shared by Speech2Text and LLM [S04][S05]. The host keeps every safety control, independent of model or USB availability.')
notes(sl, 'Here is the split. The kit’s mini PC runs the browser station on the venue TV, the authored scenario graph and every safety control. The UGen300 runs the two neural models: Whisper-Base for speech and Qwen 2.5 1.5B for intent and the yes-or-no check. Our design rule is generative understanding, authored speech: the model only chooses one of seven labels; it never writes scam scripts.')

# ===== 10. Hardware integration =====
sl = new()
header(sl, 'UGen300 adapter', 'Hailo ships our models; the adapter is written.')
status(sl, 'PLANNED', 'WRITTEN · NOT YET RUN')
rows = [('RobinSave model', 'Hailo-10H GenAI model zoo', 'HailoRT API'),
        ('Whisper-Small (244M)', 'Whisper-Small.hef (Base also) · 10 s', 'genai.Speech2Text'),
        ('Qwen2.5-1.5B-Instruct', 'Qwen2.5-1.5B-Instruct.hef', 'genai.LLM')]
for i, r in enumerate(rows):
    y = 1.6 + i * 0.58
    rect(sl, 0.62, y, 7.3, 0.52, GREEN if i == 0 else WHITE, None if i == 0 else LINE, radius=0.1)
    for j, (cell, cx, cw) in enumerate(zip(r, (0.8, 3.1, 6.05), (2.25, 2.95, 1.8))):
        txt(sl, cell, cx, y + 0.07, cw, 0.4, 12 if i else 11, WHITE if i == 0 else (INK if j == 0 else MUTED), i == 0 or j == 0, anchor=MSO_ANCHOR.MIDDLE)
txt(sl, 'Adapter written to the published API', 0.62, 3.45, 7.3, 0.4, 17, GREEN, True)
code = ['vdevice = VDevice(params)              # group_id = "SHARED"', 'stt = genai.Speech2Text(vdevice, "Whisper-Small.hef")',
        'llm = genai.LLM(vdevice, "Qwen2.5-1.5B-Instruct.hef")', 'llm.load_context(intent_snapshot)      # prefilled once',
        'with llm.generate([reply], max_generated_tokens=6) as g: ...']
rect(sl, 0.62, 3.92, 7.3, 1.8, DARK, None, radius=0.05)
txt(sl, '\n'.join(code), 0.85, 4.05, 6.95, 1.6, 11.5, 'D8E6E0', font='Consolas', spacing=1.12, after=2)
txt(sl, f'backends/hailo.py uses only calls found in Hailo’s public examples; {HAILO_TESTS} contract tests pass against a strict API stub. It has not run on a UGen300 yet: first hardware run is Stage II, week 1.', 0.62, 5.85, 7.3, 0.7, 12, MUTED)
fit = [('Two classifier personas, prefilled once', 'Both prompts are saved once with save_context(), as in Hailo’s agent example; a turn reloads one and sends only the reply. A failed self-test stops start-up.'),
       ('A host-side speech front end', 'Silence trimmed, speech cut at pauses into ≤10 s windows; Mandarin normalised to Traditional on both paths (17/71 clips needed it without our prompt).'),
       ('Fails safe, and fast', 'Streamed decoding stops at a deadline; calls never overlap; two device errors in a row (per model) hand over to the CPU spare. Safety never leaves the host.')]
for i, (t, b) in enumerate(fit):
    card(sl, 8.2, 1.6 + i * 1.7, 4.5, 1.58, t, b, body_size=11.5, title_size=14)
footer(sl, f'Model files: Hailo model zoo GenAI, HailoRT 5.4.0 [S23]; UGen300 USB spec [S03]; save_context/load_context as used in hailo-apps [S32]. Accuracy ({acc_h} held-out) is measured on CPU; NPU parity and latency are Stage II tests.')
notes(sl, 'Hailo publishes compiled Hailo-10H versions of exactly our two models, and we wrote the adapter using only calls that appear in Hailo’s own examples. Our two classifier prompts are prefilled once and saved with save_context, so each turn sends only the participant’s reply, and start-up refuses to run if the exact expected label does not come back. The host trims silence and cuts speech for the HEF’s ten-second window. If the stick is pulled, that turn falls back to rules instantly while the CPU spare loads. To be clear: this has passed stub tests, not hardware; the first hardware run is Stage II week one.')

# ===== 11. Why UGen300: a bigger ear =====
sl = new()
header(sl, 'Why the kit needs UGen300', 'Older voices need a bigger speech model.\nA small kit CPU struggles to carry it.')
status(sl, 'MEASURED')
L1 = {(r['model'], r['threads'], r['setting']): r for r in ASRS['runs'][0]['results']}
L2 = {(r['model'], r['threads'], r['setting']): r for r in ASRS['runs'][1]['results']}
DP, HL = 'domain prompt, beam 3', 'no prompt, beam 1 (like the HEF path)'
rect(sl, 0.62, 1.95, 3.85, 4.6, WHITE, LINE, radius=0.05)
txt(sl, 'OLDER ADULTS (PUBLISHED)', 0.85, 2.1, 3.5, 0.3, 11, GREEN, True)
txt(sl, 'SeniorTalk, Mandarin speakers aged 75–85: character errors', 0.85, 2.42, 3.45, 0.6, 12, MUTED)
st_rows = [('', 'zero-shot', 'adapted'), ('Whisper-Base', '64%', '38%'), ('Whisper-Small', '56%', '29%'), ('Paraformer-L', '15%', '14%')]
for i, (a, b, c) in enumerate(st_rows):
    y = 3.0 + i * 0.45
    txt(sl, a, 0.85, y, 1.6, 0.4, 12.5, INK, i > 0)
    txt(sl, b, 2.45, y, 0.9, 0.4, 12 if i == 0 else 16, MUTED if i == 0 else ACCENT, i > 0, align=PP_ALIGN.RIGHT)
    txt(sl, c, 3.4, y, 0.9, 0.4, 12 if i == 0 else 16, MUTED if i == 0 else GREEN, i > 0, align=PP_ALIGN.RIGHT)
txt(sl, 'Synthetic voices flatter every model. Real older speech needs a bigger, adapted model (Paraformer is not on Hailo; Stage II compares it on CPU). Speech stays a bonus: the vote cards always work.', 0.85, 4.9, 3.45, 1.6, 11, MUTED)
rect(sl, 4.7, 1.95, 4.1, 4.6, WHITE, LINE, radius=0.05)
txt(sl, 'MEASURED ON OUR CPU', 4.93, 2.1, 3.7, 0.3, 11, GREEN, True)
txt(sl, f'Same {L1[("whisper-base", 4, DP)]["clips"]} Mandarin clips, INT8, desktop i5, 4 threads', 4.93, 2.42, 3.7, 0.4, 12, MUTED)
mrows = [('', 'Base', 'Small'),
         ('Errors, HEF-like', f'{L2[("whisper-base", 4, HL)]["cer"] * 100:.1f}%', f'{L2[("whisper-small", 4, HL)]["cer"] * 100:.1f}%'),
         ('Errors, our prompt', f'{L1[("whisper-base", 4, DP)]["cer"] * 100:.1f}%', f'{L1[("whisper-small", 4, DP)]["cer"] * 100:.1f}%'),
         ('Time / reply, lighter load', f'{L1[("whisper-base", 4, DP)]["median_ms"] / 1000:.2f} s', f'{L1[("whisper-small", 4, DP)]["median_ms"] / 1000:.2f} s'),
         ('Slowest 5%, busy PC', f'{L2[("whisper-base", 4, DP)]["p95_ms"] / 1000:.1f} s', f'{L2[("whisper-small", 4, DP)]["p95_ms"] / 1000:.1f} s')]
for i, (a, b, c) in enumerate(mrows):
    y = 2.9 + i * 0.5
    txt(sl, a, 4.93, y, 2.0, 0.45, 12, INK, i > 0)
    txt(sl, b, 6.75, y, 0.9, 0.45, 12 if i == 0 else 15, MUTED, i > 0, align=PP_ALIGN.RIGHT)
    txt(sl, c, 7.7, y, 0.95, 0.45, 12 if i == 0 else 15, MUTED if i == 0 else ACCENT, True, align=PP_ALIGN.RIGHT)
txt(sl, 'Without a prompt and with greedy decoding, as on the HEF, Small makes half the errors of Base, but it needs about three times the CPU time, on cores faster than a kit’s N-series CPU.', 4.93, 5.4, 3.7, 1.1, 11, MUTED)
rect(sl, 9.05, 1.95, 3.65, 4.6, DARK, None, radius=0.05)
txt(sl, 'ON THE UGEN300 (STAGE II)', 9.28, 2.1, 3.3, 0.3, 11, GOLD, True)
txt(sl, ['Hailo ships Whisper-Small and Qwen2.5-1.5B for Hailo-10H (10.6 and 7.35 tokens/s; 0.37 s to first token). From those figures we expect ≈ 2–4 s per turn: not faster than a desktop.',
         'Go if p95 ≤ 4 s with ≤ 0.5 host core, beating CPU-only on the same kit and on a same-price CPU-only ASUS NUC.',
         'If not, we ship the CPU kit: still an ASUS NUC.'], 9.28, 2.45, 3.25, 4.0, 11.5, 'D8E6E0', after=9)
footer(sl, f'SeniorTalk, arXiv 2503.16578, Table 6 [S31]; Hailo model zoo GenAI [S23]. Our runs {ASRS["runs"][0]["date"]} and {ASRS["runs"][1]["date"]} (86–97% background CPU), synthetic zh-TW voices, not older adults: evaluation/results/asr_model_size.json. Busy-PC turn times: Appendix B; simulated older-voice stress test: Appendix C.')
notes(sl, 'Why does the kit need a UGen300? Because older voices are hard. A published corpus of Mandarin speakers aged seventy-five to eighty-five shows Whisper-Base getting sixty-four percent of characters wrong out of the box; adapted, Whisper-Small gets to twenty-nine. On our clips, without a prompt and with greedy decoding as on the Hailo model, Small makes half the errors of Base, but takes about three times the CPU time, and on a busy CPU its slowest replies took over eight seconds. Hailo ships Whisper-Small for Hailo-10H. We do not claim the NPU is faster than a desktop; Stage II tests whether it lets a small, cheap kit run the bigger model, against a same-price CPU-only NUC, and we will ship whichever wins.')

# ===== 12. Measured: quality =====
sl = new()
header(sl, 'Measured on replies it had never seen', 'The language model is what makes it work.')
status(sl, 'MEASURED')
tiles = [(acc_h, f'intent accuracy on {H["n"]} unseen replies (95% CI {CI[0] * 100:.0f}–{CI[1] * 100:.0f}%); authored rules alone: {RO["rules_only_correct"] / RO["n"] * 100:.0f}%'),
         (H['money_moment_recall'], f'money moments rewound; authored rules alone catch {RO["rules_only_money_moments"]}'),
         (str(H['false_rewinds']), f'false rewinds on safe replies, down from {HU["false_rewinds"]} without our YES/NO self-check, which costs money moments ({HU["money_moment_recall"]} → {H["money_moment_recall"]}); the checkpoint covers the rest'),
         (f'{ASR["zh_cer_domain_prompt"] * 100:.1f}%', f'Mandarin character error rate, 3 synthetic zh-TW voices ({ASR["zh_cer_no_prompt"] * 100:.1f}% without our domain prompt)')]
for i, (big, label) in enumerate(tiles):
    x = 0.62 + i * 3.06
    rect(sl, x, 1.6, 2.88, 2.4, WHITE, LINE, radius=0.06)
    txt(sl, big, x + 0.22, 1.76, 2.5, 0.8, 34, GREEN if i != 2 else ACCENT, True)
    txt(sl, label, x + 0.22, 2.62, 2.5, 1.35, 12, MUTED)
rows = [('Held-out set #1 · v2.0 few-shot prompt + guards', f'{H1["final_correct"]}/{H1["n"]} · {H1["accuracy"] * 100:.0f}%'),
        ('Held-out set #2 · v2.1 negation-aware guards', f'{H2["final_correct"]}/{H2["n"]} · {H2["accuracy"] * 100:.0f}%'),
        ('Held-out set #3 · v2.2 + YES/NO self-check before any rewind (current)', f'{H["final_correct"]}/{H["n"]} · {H["final_accuracy"] * 100:.0f}%'),
        ('Spoken replies → intent, 110 synthetic-voice clips (typed: ' + str(ASR['text_intent_correct_same_items']) + '/110)', ASR['spoken_intent_correct']),
        ('Automated product acceptance checks', f'{checks}/{checks} pass')]
for i, (k, v) in enumerate(rows):
    y = 4.25 + i * 0.47
    rect(sl, 0.62, y, 12.08, 0.41, WHITE if i % 2 == 0 else PAPER, LINE if i % 2 == 0 else None, radius=0.1)
    txt(sl, k, 0.85, y + 0.04, 8.9, 0.33, 13, INK, anchor=MSO_ANCHOR.MIDDLE)
    txt(sl, v, 9.6, y + 0.04, 2.9, 0.33, 13, GREEN, True, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
footer(sl, 'Each held-out set was written before the version it tests and scored once. Team-written replies and synthetic speech; real older-adult speech is far harder (slide 11) and is a Stage II measurement. Raw data: evaluation/results.')
notes(sl, f'On sixty replies it had never seen, the current version chose correctly {acc_h} of the time; the authored rules alone manage about half that and catch only one of ten money moments, so the language model is doing real work. Our yes-or-no self-check cut unnecessary rewinds from six to one. Each held-out set was written before the version it tests and scored once. The caveat: these are team-written replies and synthetic voices; real older-adult speech is measured in Stage II.')

# ===== 13. Safety =====
sl = new()
header(sl, 'Safety & trust by design', 'Realistic pressure. No real money, no real call.')
status(sl, 'BUILT')
safe = [('AI never writes scam lines', 'Every caller line is authored and reviewed. The model only classifies the reply.'),
        ('Disclosed and voluntary', 'Consent screen, “SIMULATION” on the phone, stop-and-clear at any moment.'),
        ('No money can move', 'Agreeing to pay triggers a rewind; an unclear reply to the money ask triggers a question, not a guess.'),
        ('Private by design', 'Audio decoded in memory; no recordings, no content logs; phone, ID and email patterns refused.'),
        ('Emotionally safe', 'Content note before the police call. In a group the room votes, so a wrong move belongs to everyone; a mistake becomes a rewind, never a failure; no individual score is kept.'),
        ('Over-suspicion measured', 'A real clinic reminder checks that people don’t learn to hang up on everyone.')]
for i, (t, b) in enumerate(safe):
    card(sl, 0.62 + (i % 3) * 4.1, 1.75 + (i // 3) * 2.4, 3.88, 2.18, t, b, body_size=12.5)
footer(sl, 'Formal studies follow the school ethics unit’s determination; each deploying organisation completes its own privacy notice under Taiwan’s PDPA [S09][S10].')
notes(sl, 'Realistic pressure, but no real money and no real call. The AI never writes scam lines; sessions are disclosed and voluntary; no money can move; nothing is stored. Group mode also helps emotional safety: the room votes, so a wrong move belongs to everyone and nobody is embarrassed in front of their friends. A real reminder lets us measure over-suspicion.')

# ===== 14. Market =====
sl = new()
header(sl, 'Who pays', 'Anti-fraud outreach already reaches care points.\nWe give it a simulator.')
status(sl, 'SOURCED')
cols = [('Police volunteers', 'Kaohsiung police and partner groups trained 80 anti-fraud volunteers for senior activity centres (Jun 2026). Talks already tour care points with MOHW, Taipei and Chunghwa Telecom.', 'outreach (宣導) budgets'),
        ('Financial CSR, via NGOs', 'Mega Securities and an NGO brought AI face- and voice-swap scam simulations to six communities. KGI Bank ran ~500 outreach sessions in Jan–Nov 2024. Art. 7 obliges banks to publicise.', 'CSR & foundation budgets'),
        ('Venues', 'Care points and C stations host a 40-minute activity they do not have to staff. Licensed sessions cost them nothing.', 'host, free')]
for i, (t, b, n) in enumerate(cols):
    x = 0.62 + i * 4.1
    rect(sl, x, 1.95, 3.88, 2.65, WHITE, LINE, radius=0.06)
    txt(sl, t, x + 0.25, 2.1, 3.4, 0.45, 19, GREEN, True)
    txt(sl, b, x + 0.25, 2.6, 3.4, 1.45, 12, MUTED)
    txt(sl, n, x + 0.25, 4.1, 3.45, 0.45, 13.5, ACCENT, True)
rect(sl, 0.62, 4.8, 12.08, 1.8, GREEN, None, radius=0.08)
txt(sl, 'WHERE IT RUNS', 0.95, 4.97, 4, 0.3, 11, GOLD, True)
txt(sl, 'Up to 10,308 venues where older adults already gather', 0.95, 5.27, 8.2, 0.5, 21, WHITE, True)
txt(sl, '5,210 community care points + 5,098 neighbourhood long-term-care stations (C), with some overlap. Start with one county: one outreach team, one umbrella NGO for the venues.', 0.95, 5.82, 7.9, 0.7, 12.5, 'D8E6E0')
txt(sl, 'Sponsor pays.\nVolunteers run it.\nThe room practises.', 9.3, 5.0, 3.2, 1.5, 17, WHITE, True, spacing=1.05)
footer(sl, 'Kaohsiung volunteers [S28]; care-point tour [S26]; Mega Securities programme [S27]; KGI outreach [S25]; 詐欺犯罪危害防制條例 Art. 7 [S16]; MOHW venue counts [S19][S20].')
notes(sl, 'Who pays? Not the venues. Anti-fraud outreach already reaches care points: police train volunteers for senior centres, government and telecoms run touring talks, and financial firms fund NGO programmes, one of them already showing older adults AI-simulated scam calls. What these teams lack is a way for older adults to practise. RobinSave gives them that simulator. The venue hosts for free; the outreach team runs it; a CSR or outreach budget pays.')

# ===== 15. Business model =====
sl = new()
header(sl, 'Business model', 'A licence for outreach teams, paid from CSR budgets.')
status(sl, 'PLANNED')
offer = [('Kit licence', 'For police, bank, telecom and NGO outreach teams: a new script every month, 1-hour volunteer briefing, support, sponsor reports. Below the NT$150,000 small-purchase threshold.', 'NT$36,000 / yr + kit at cost'),
         ('Pilot package', 'Whole-package sponsorship: 3 kits, 90 sessions, volunteer briefings, new scripts and a 3-month check against talk-only venues.', '≈ NT$500,000'),
         ('Direct bookings', 'A care point books a 50-minute session from our team, inside the public speaker-fee rule.', 'NT$2,000 + travel')]
for i, (t, b, price) in enumerate(offer):
    y = 1.6 + i * 1.38
    rect(sl, 0.62, y, 7.4, 1.25, WHITE, LINE, radius=0.08)
    txt(sl, t, 0.88, y + 0.13, 3.0, 0.4, 17, GREEN, True)
    txt(sl, b, 0.88, y + 0.53, 4.75, 0.7, 11.5, MUTED)
    txt(sl, price, 5.0, y + 0.13, 2.85, 0.5, 13, ACCENT, True, align=PP_ALIGN.RIGHT)
rect(sl, 8.3, 1.6, 4.4, 4.0, DARK, None, radius=0.05)
txt(sl, 'ONE KIT, ONE YEAR (ASSUMPTIONS)', 8.55, 1.77, 4, 0.3, 11, GOLD, True)
econ = [('100', 'sessions, two a week, run by the team’s own volunteers'), ('25–35', 'venues, each visited 3–4 times a year'),
        ('≈ 2,200', 'attendances (≈ 22 each); ≈ 500 calls taken on the handset'), ('NT$20–60', 'per attendance (licence + kit over 3 yrs): 2 sessions × 22 people a week, or 1 × 15')]
for i, (a, b) in enumerate(econ):
    y = 2.15 + i * 0.84
    txt(sl, a, 8.55, y, 1.75, 0.5, 19, GOLD if i == 3 else WHITE, True)
    txt(sl, b, 10.35, y + 0.02, 2.25, 0.8, 11, 'C9DAD3')
rect(sl, 0.62, 5.85, 12.08, 0.8, MINT, None, radius=0.2)
txt(sl, [[('Break-even ≈ 46 kits, ≈ 70 with a full-time hire: ', {'bold': True, 'color': GREEN}), ('NT$33,000 per kit after support and spares; fixed NT$1.5M (12 scripts at ≈ NT$15,000, support, part-time producer), +NT$0.8M per full-time hire. Founders unpaid until then.', {})]],
    0.9, 5.9, 11.6, 0.7, 13, INK, anchor=MSO_ANCHOR.MIDDLE)
footer(sl, 'Assumptions to test with buyers: licence price, volunteer sessions per week, attendance, 5 calls per 40-minute session; the outreach team’s own staff time is not counted. Speaker fee NT$2,000 per 50 minutes, halved under 50 [S30]. No customer or letter of intent yet.')
notes(sl, 'We sell to the teams that already do outreach. A kit licence, thirty-six thousand NT dollars a year, gives a police, bank or NGO team the kit at cost, a new script every month, a one-hour volunteer briefing and sponsor reports. Run by their own volunteers twice a week, one kit reaches about twenty-two hundred attendances a year, around twenty NT dollars per attendance for the sponsor. A care point that books our host directly pays within the public speaker-fee cap. About forty-five licensed kits cover content and support. These are assumptions we still have to test with buyers.')

# ===== 16. Go-to-market =====
sl = new()
header(sl, 'Go-to-market', 'One county, one outreach team, one sponsor, three kits.')
status(sl, 'PLANNED')
phases = [('Stage II · Nov–Dec 2026', 'Prove the kit', 'UGen300 on an ASUS NUC; Whisper-Small vs Base; one observed group session, 6–8 person usability, 30–50 consented older-adult replies; ask for letters of intent.'),
          ('Feb–Jul 2027', 'Pilot: 30 care points', 'With one police or bank volunteer team; each venue visited 3 times (baseline, +1, +3 months): 90 sessions, ≈ 2,000 attendances, ≈ 450 calls. Our host runs the first 30.'),
          ('Aug 2027', 'Report to sponsors', 'Hang-up and verify rates on unseen scripts vs 10 talk-only venues; share of sessions run by volunteers; cost per attendance. In time for 2028 budgets.'),
          ('2028', 'Licence ≈ 45–50 kits', 'Police bureaus, bank and securities CSR programmes, telecom tours; an ASUS NUC + UGen300 kit bundle. Bank lobbies only after venues work.')]
for i, (when, t, b) in enumerate(phases):
    x = 0.62 + i * 3.08
    rect(sl, x, 1.6, 2.88, 3.75, ACCENT_SOFT if i == 0 else WHITE, 'F1C7AA' if i == 0 else LINE, radius=0.06)
    txt(sl, when, x + 0.22, 1.77, 2.5, 0.3, 11.5, ACCENT, True)
    txt(sl, t, x + 0.22, 2.15, 2.5, 0.8, 17, GREEN, True)
    txt(sl, b, x + 0.22, 2.95, 2.48, 2.35, 11.5, MUTED)
    if i < 3:
        arrow(sl, x + 2.9, 3.4, x + 3.06, 3.4, ACCENT, 2)
rect(sl, 0.62, 5.55, 12.08, 1.05, MINT, None, radius=0.15)
txt(sl, [[('ASUS units (scenario, not a forecast): ', {'bold': True, 'color': GREEN}),
          ('a community voice-AI reference kit, ≈ 78% ASUS by cost (NUC + UGen300): 3 pilot kits → ≈ 50 licensed → one per township (368) if a national programme adopts it → bank branches (3,353) only after venues work.', {})]],
    0.9, 5.6, 11.6, 0.95, 13, INK, anchor=MSO_ANCHOR.MIDDLE)
footer(sl, 'Pilot package ≈ NT$500k: kits 75k · host and volunteer briefings 95k · travel 60k · 6 new scripts 90k · +3-month evaluation 80k · ethics, insurance, coordination 60k · contingency 40k. Planning scenario; no partner has committed. Bank branches [S18].')
notes(sl, 'Go-to-market is deliberately small: one county, one volunteer outreach team, one sponsor and three kits. Stage II proves the kit and collects the first consented recordings of older adults. A six-month pilot visits thirty care points three times each, about two thousand attendances, with a three-month check against talk-only venues; the whole package, evaluation included, costs about five hundred thousand NT dollars. Then we license kits to police and CSR programmes. For ASUS, every kit is one mini PC and one UGen300.')

def landscape_slide(appendix=False):
    sl = new()
    header(sl, 'Appendix · Landscape' if appendix else 'Landscape', 'Others warn, detect or gamify. RobinSave rehearses.')
    if not appendix:
        status(sl, 'SOURCED')
    crit = ['Rehearses the response', 'Two-way spoken call', 'On-device, no cloud', 'Built for senior venues', 'Scores hang-up + call-back']
    rowsL = [('Talks & posters', ['–', '–', '✓', '✓', '–']), ('Be Scam Ready (web game)', ['✓', '–', '–', '–', '◐']),
             ('Police VR booth (events)', ['✓', '◐', '◐', '–', '–']), ('Whoscall (caller-ID app)', ['–', '–', '◐', '–', '–']),
             ('Pixel Scam Detection', ['–', '–', '✓', '–', '–']), ('AI deepfake scam demo (CSR + NGO)', ['◐', '–', '–', '✓', '–']), ('RobinSave', ['✓', '✓', '✓', '✓', '✓'])]
    x0, wlab, wcol = 0.62, 3.3, 1.75
    for j, c in enumerate(crit):
        txt(sl, c, x0 + wlab + j * wcol, 1.55, wcol - 0.1, 0.7, 11.5, GREEN, True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM)
    for i, (name, marks) in enumerate(rowsL):
        y = 2.3 + i * 0.53
        last = i == len(rowsL) - 1
        rect(sl, x0, y, wlab + wcol * 5, 0.47, GREEN if last else (WHITE if i % 2 == 0 else PAPER), None if last else LINE, radius=0.12)
        txt(sl, name, x0 + 0.2, y + 0.05, wlab - 0.3, 0.37, 12.5, WHITE if last else INK, True, anchor=MSO_ANCHOR.MIDDLE)
        for j, m in enumerate(marks):
            txt(sl, m, x0 + wlab + j * wcol, y + 0.03, wcol - 0.1, 0.4, 17, GOLD if last else (GREEN if m == '✓' else MUTED), True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    txt(sl, 'Detection apps flag known numbers; demos show what a deepfake sounds like. RobinSave trains the reflex for the call that gets through, and sends people to 165, the government’s own verification line. These efforts are complementary; the CSR demo is also a likely buyer.', 0.62, 6.1, 12.0, 0.65, 12, MUTED)
    footer(sl, appendix=appendix, source='Public descriptions as of October 2026 [S06][S22][S27]; ◐ = partial or not stated publicly. LLM-simulated scam education is also a research direction (ScamPilot [S08]).')
    notes(sl, 'There are good efforts around us: talks, Google’s Be Scam Ready web game, a police VR booth, caller-ID apps like Whoscall, and on-device scam detection on Pixel phones abroad. None combines a two-way spoken call, on-device processing, senior community venues and scoring of the actual hang-up and call-back behaviour. Detection and rehearsal are complementary.')



ZH_EN = {'講話': 'speaking', '舉牌': 'vote cards', '按鈕': 'buttons', '國語': 'Mandarin', '台語': 'Hokkien', '都可': 'both',
         '社區關懷據點': 'community care point', 'C 據點': 'C station', '活動中心': 'activity centre', '團體練習': 'group session', '一對一': 'one-to-one',
         '好玩': 'enjoyed it', '普通': 'neutral', '不好意思': 'embarrassed', '害怕': 'scared'}


def trial_slide():
    sl = new()
    v, u, quotes = TRIAL.get('voice_check'), TRIAL.get('usability'), TRIAL.get('quotes', [])
    n = max((v or {}).get('people', 0), (u or {}).get('people', 0))
    header(sl, 'First contact with older adults', f'An informal trial with {n} older adults.')
    status(sl, 'MEASURED', 'MEASURED · INFORMAL')
    tiles = []
    if u:
        k = u['people']
        tiles += [(f"{u['heard'].get('清楚', 0)}/{k}", 'heard the caller clearly'), (f"{u['completed'].get('是', 0)}/{k}", 'finished a call'),
                  (f"{u['come_back'].get('想', 0)}/{k}", 'want to come again')]
    if v:
        tiles.append((f"{v['cer_base'] * 100:.0f}% → {v['cer_small'] * 100:.0f}%" if v.get('cer_small') is not None else f"{v['cer_base'] * 100:.0f}%",
                      f"speech errors on {v['phrases']} read phrases" + (' (Base → Small)' if v.get('cer_small') is not None else ' (Whisper-Base)')))
        tiles.append((f"{v['intent_correct']}/{v['phrases']}", 'phrases understood correctly'))
    tiles = tiles[:4]
    w = 12.08 / max(1, len(tiles))
    for i, (big, label) in enumerate(tiles):
        x = 0.62 + i * w
        rect(sl, x, 1.75, w - 0.2, 2.1, WHITE, LINE, radius=0.06)
        txt(sl, big, x + 0.22, 1.9, w - 0.6, 0.8, 30, ACCENT if i == len(tiles) - 1 and v else GREEN, True)
        txt(sl, label, x + 0.22, 2.85, w - 0.6, 0.9, 13, MUTED)
    lines = []
    if u:
        lines.append('Preferred way to answer: ' + ', '.join(f'{ZH_EN.get(a, a)} {b}' for a, b in u['input'].items()))
        lines.append('Everyday language: ' + ', '.join(f'{ZH_EN.get(a, a)} {b}' for a, b in u['language'].items()))
        lines.append('Felt: ' + ', '.join(f'{ZH_EN.get(a, a)} {b}' for a, b in u['feeling'].items()))
    if v:
        lines.append('Voice check ages: ' + ', '.join(f'{a} {b}' for a, b in v['by_age'].items()))
    rect(sl, 0.62, 4.1, 6.0, 2.5, WHITE, LINE, radius=0.06)
    txt(sl, 'What we saw', 0.85, 4.25, 5.6, 0.4, 16, GREEN, True)
    txt(sl, lines, 0.85, 4.7, 5.6, 1.85, 12.5, MUTED, after=5)
    rect(sl, 6.85, 4.1, 5.85, 2.5, MINT, None, radius=0.06)
    txt(sl, 'In their words', 7.08, 4.25, 5.4, 0.4, 16, GREEN, True)
    txt(sl, [[(q['role'] + '：', {'bold': True, 'color': GREEN}), ('「' + q['quote'] + '」', {})] for q in quotes[:2]] or ['(no quotes cleared for publication)'],
        7.08, 4.7, 5.4, 1.85, 13, INK, font='Microsoft JhengHei', after=8)
    sess = (u or {}).get('session', {})
    where = ', '.join(x for x in (sess.get('日期'), ZH_EN.get(sess.get('地點類型', ''), sess.get('地點類型')), ZH_EN.get(sess.get('形式', ''), sess.get('形式'))) if x)
    footer(sl, f'Informal usability and speech check, not a study: consent read aloud, no names, audio or transcripts kept; n is small. {where}. Raw counts: evaluation/results/senior_trial.json.')
    notes(sl, f'We took the prototype to {n} older adults. This is an informal check, not a study, and we report it exactly as counted.')


# ===== 17. Trial or landscape =====
if TRIAL:
    trial_slide()
else:
    landscape_slide()

# ===== 18. Validation & impact =====
sl = new()
header(sl, 'How we will prove impact', 'Success = the right moves on a call they have never heard.')
status(sl, 'PLANNED')
kp = [('Transfer', 'Unseen scam script at +3 months: hang up and verify. Pilot venues vs talk-only venues.'),
      ('Calibration', 'Real reminders are not rejected: false alarms tracked alongside detection.'),
      ('Retention', 'Return attendance per venue; new monthly scripts keep repeat calls fresh.'),
      ('Operability', 'A volunteer runs a session after a 1-hour briefing; ≥ 8 of 10 sessions finish in 40 minutes; help, stops and discomfort logged.')]
for i, (t, b) in enumerate(kp):
    card(sl, 0.62 + i * 3.06, 1.7, 2.88, 2.6, t, b, body_size=12.5)
rect(sl, 0.62, 4.55, 5.95, 2.05, WHITE, LINE, radius=0.06)
txt(sl, 'Pilot design', 0.88, 4.72, 5.4, 0.4, 17, GREEN, True)
txt(sl, 'A 6–8 person usability round and one observed group session, then the 30-venue pilot with a 3-month unseen-script check against talk-only venues, assessor blind where feasible. Starts after the school ethics unit’s determination.', 0.88, 5.15, 5.45, 1.4, 12, MUTED)
rect(sl, 6.75, 4.55, 5.95, 2.05, WHITE, LINE, radius=0.06)
txt(sl, 'Hardware A/B (Stage II)', 7.0, 4.72, 5.4, 0.4, 17, GREEN, True)
txt(sl, 'Whisper-Small + Qwen on the kit: UGen300 vs CPU-only, and vs a same-price CPU-only ASUS NUC; 248 held-out replies, ≥ 100 turns each. Go if p95 ≤ 4 s, ≤ 0.5 host core, no significant accuracy drop (McNemar). Otherwise we ship the CPU kit.', 7.0, 5.15, 5.45, 1.4, 12, MUTED)
footer(sl, 'Protocols: validation_protocol.txt and docs/NPU_PORT.md in the repository.')
notes(sl, 'Success is not liking the game. Success is doing the right moves on a call you have never heard, three months later, without hanging up on your doctor, compared with venues that only had the talk. We also test whether a volunteer can run it after an hour’s briefing. On hardware, we run a paired CPU-versus-UGen300 benchmark on the kit itself, with explicit go criteria.')

# ===== 19. Roadmap =====
sl = new()
header(sl, 'Stage II plan · 6 Nov – 4 Dec 2026', 'Four weeks from working prototype to working kit.')
status(sl, 'PLANNED')
weeks = [('W1', 'Bring-up', 'HailoRT on an ASUS NUC kit; Whisper-Base/Small and Qwen HEFs on a shared VDevice; self-test passes; boots into group mode.'),
         ('W2', 'Measure', 'Whisper-Small vs Base; UGen300 vs CPU-only on the same kit and vs a same-price CPU NUC; ≥ 100 turns each; energy; USB-pull test.'),
         ('W3', 'People', 'One observed group session and a 6–8 person usability round; 30–50 consented older-adult replies scored for CER and intent; volunteer briefing test.'),
         ('W4', 'Ship', 'Onsite demo kit, repository with results, 10-minute video, finalist deck.')]
for i, (w, t, b) in enumerate(weeks):
    x = 0.62 + i * 3.08
    rect(sl, x, 1.7, 2.88, 2.9, WHITE, LINE, radius=0.06)
    txt(sl, w, x + 0.22, 1.85, 1, 0.5, 26, ACCENT, True)
    txt(sl, t, x + 0.22, 2.45, 2.5, 0.4, 18, GREEN, True)
    txt(sl, b, x + 0.22, 2.92, 2.48, 1.6, 12, MUTED)
txt(sl, 'AFTER THE LEAGUE', 0.62, 4.9, 6, 0.3, 11, ACCENT, True)
nexts = [('Taiwanese Hokkien', 'Caller lines recorded by human voices in Hokkien and Mandarin; replies by vote card or tap, speech optional.'),
         ('Sponsor closing line', 'Each sponsor adds its own reminder: “We will never ask you to …; call the number on your card.”'),
         ('Helper mode', 'Coach a family member through the call; the “helper” role also worked in ROLESafe.'),
         ('Monthly packs', 'New scripts from the latest 165 patterns, reviewed before release; a stamp card for return visits.')]
for i, (t, b) in enumerate(nexts):
    x = 0.62 + i * 3.08
    txt(sl, t, x, 5.25, 2.9, 0.35, 15, GREEN, True)
    txt(sl, b, x, 5.63, 2.85, 1.1, 12, MUTED)
footer(sl, 'Official timeline [S01]. Work with participants proceeds only within the applicable ethics determination.')
notes(sl, 'Stage II is four weeks: bring the UGen300 up on the kit mini PC, measure it against the same box without it, run one observed group session and a small usability round at a care point, then ship the onsite kit. After the league: Hokkien caller voices recorded by people, not synthesised; a sponsor’s own closing line; a helper mode; and monthly scenario packs that give venues a reason to invite us back.')

# ===== 20. Team + close =====
sl = new(GREEN)
txt(sl, 'TEAM ROBINSAVE', 0.7, 0.55, 6, 0.3, 11, GOLD, True)
team = [('Xu Haohua', 'Product & hardware integration'), ('Hong Shengwei', 'Venue operations & buyers'), ('Fan Zhenen', 'Finance, costing & admin'),
        ('Lin Tingru', 'Scenario writing & recruitment'), ('Liu Xinyu', 'User experience & evaluation')]
for i, (n, r) in enumerate(team):
    x = 0.7 + i * 2.45
    rect(sl, x, 0.98, 2.3, 1.15, '2A6B59', None, radius=0.1)
    txt(sl, n, x + 0.18, 1.1, 2.0, 0.4, 15, WHITE, True)
    txt(sl, r, x + 0.18, 1.5, 2.0, 0.6, 11, 'C9DAD3')
txt(sl, 'Next time, Mrs. Huang hangs up and calls the number on her card.', 0.72, 2.55, 11.5, 0.5, 18, GOLD, True)
txt(sl, 'Every older adult deserves\none practice call before the real one.', 0.7, 3.1, 11.8, 1.8, 40, WHITE, True, spacing=1.0)
txt(sl, 'RobinSave turns Taiwan’s anti-fraud rule into a reflex: privately, in a kit that plugs into the TV where older adults already gather. Stage II puts it on the ASUS UGen300.', 0.72, 4.85, 10.8, 0.8, 16, 'D8E6E0')
if CFG.get('github_url'):
    txt(sl, [[('Source   ', {'bold': True, 'color': GOLD}), (CFG['github_url'], {'link': CFG['github_url']})]], 0.72, 5.85, 11, 0.35, 14, WHITE)
if CFG.get('youtube_url'):
    txt(sl, [[('Demo     ', {'bold': True, 'color': GOLD}), (CFG['youtube_url'], {'link': CFG['youtube_url']})]], 0.72, 6.25, 11, 0.35, 14, WHITE)
footer(sl, dark=True)
notes(sl, 'Next time, Mrs. Huang hangs up and calls the number on her card. We are five people from product, operations, finance, content and user research. Our belief is simple: every older adult deserves one practice call before the real one. Thank you.')

# ===== Appendix A: evidence ledger =====
sl = new()
header(sl, 'Appendix A · Evidence ledger', 'What is measured, what is built, what is planned.')
ledger = [('Measured (in this repository)', GREEN, [f'Held-out intent accuracy {H1["accuracy"] * 100:.0f}% (set #1, v2.0), {H2["accuracy"] * 100:.0f}% (set #2, v2.1), {acc_h} (set #3, v2.2; rules alone {RO["rules_only_correct"]}/{RO["n"]}); money moments {H["money_moment_recall"]}; false rewinds {H["false_rewinds"]}',
                                                   f'Synthetic-speech CER {ASR["zh_cer_domain_prompt"] * 100:.1f}% (zh), WER {ASR["en_wer_domain_prompt"] * 100:.1f}% (en); spoken → intent {ASR["spoken_intent_correct"]}',
                                                   'Whisper-Base vs Small on CPU: CER and time per reply at 4 and 2 threads; busy-PC turn latency at 6/4/2 threads', f'{checks} automated product checks (incl. group mode); voice-path check; clean-archive check']),
          ('Built, not yet run on hardware', ACCENT, [f'Hailo-10H backend: shared VDevice, save_context snapshots, exact-label self-test, host speech chunking, two-strike CPU fallback; {HAILO_TESTS} strict stub contract tests', 'Kit files: Linux service, kiosk launcher, volunteer recovery card', 'Model residency in 8 GB, NPU latency and accuracy parity, energy per turn; Mandarin accuracy of the Whisper-Base HEF']),
          ('Planned / hypotheses', MUTED, ['Learning transfer, retention and calibration in people (pilot, after ethics review)', 'Buyer demand: NT$36,000/kit/yr licence and ≈ NT$500k pilot package; sponsor and outreach-team willingness; volunteer-run sessions', 'Kit cost (estimates) and 5-minute set-up; group-session timing', 'Real older-adult and accented speech (SeniorTalk suggests it is far harder); Taiwanese Hokkien'])]
for i, (t, col, items) in enumerate(ledger):
    x = 0.62 + i * 4.1
    rect(sl, x, 1.7, 3.88, 4.9, WHITE, LINE, radius=0.05)
    rect(sl, x + 0.25, 1.7, 3.38, 0.1, col)
    txt(sl, t, x + 0.25, 1.95, 3.4, 0.5, 16, col if col != MUTED else INK, True)
    txt(sl, ['• ' + s for s in items], x + 0.25, 2.55, 3.4, 3.9, 12, MUTED, after=8)
footer(sl, 'AI-assisted development is disclosed in AI_Assistance_Disclosure_EN.txt. No customer, partner, participant or hardware result is claimed beyond this ledger.', appendix=True)
notes(sl, 'This ledger separates what we measured, what we built but have not yet run on hardware, and what remains a hypothesis.')

# ===== Appendix B: busy-PC thread scaling =====
sl = new()
header(sl, 'Appendix B · Measured on CPU', 'Turn time when the CPU is busy.')
cd = CategoryChartData()
order = [t for t in (6, 4, 2) if t in SC]
cd.categories = [f'{t} threads' for t in order]
cd.add_series('Median turn', [round(SC[t]['machine_turn']['median_ms'] / 1000, 2) for t in order])
cd.add_series('Slowest 5% (p95)', [round(SC[t]['machine_turn']['p95_ms'] / 1000, 2) for t in order])
ch = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.62), Inches(1.6), Inches(7.25), Inches(3.75), cd).chart
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.BOTTOM
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(11)
ch.value_axis.has_major_gridlines = False
ch.value_axis.visible = False
ch.category_axis.tick_labels.font.size = Pt(12)
for s_, col in zip(ch.series, (GREEN, ACCENT)):
    s_.format.fill.solid()
    s_.format.fill.fore_color.rgb = rgb(col)
pl = ch.plots[0]
pl.gap_width = 70
pl.overlap = -10
pl.has_data_labels = True
pl.data_labels.number_format = '0.0"s"'
pl.data_labels.number_format_is_linked = False
pl.data_labels.font.size = Pt(12)
pl.data_labels.font.bold = True
pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
txt(sl, 'Machine time per turn (speech → text → intent) on a desktop i5-12400 limited to 6, 4 or 2 threads while other applications held 90–96% of the CPU. A small fanless kit has a CPU budget nearer the 2-thread end; the kit itself is measured in Stage II.',
    0.62, 5.42, 7.25, 0.85, 11, MUTED)
worst_t = max(order, key=lambda t: SC[t]['machine_turn']['p95_ms'])
busy_t = max(order, key=lambda t: SC[t]['process_cores_busy'])
ram = [SC[t]['host_ram_for_models_mb'] / 1024 for t in order]
facts = [(f'{SC[worst_t]["machine_turn"]["p95_ms"] / 1000:.1f} s', f'slowest 5% of turns ({worst_t} threads, busy PC): the conversation stalls'),
         (f'{SC[busy_t]["process_cores_busy"]:.1f} cores', f'kept busy by the models during a turn ({busy_t}-thread run)'),
         (f'≥ {min(ram):.1f} GB', 'host RAM held by the two models')]
for i, (big, label) in enumerate(facts):
    y = 1.6 + i * 1.33
    rect(sl, 8.15, y, 4.55, 1.18, WHITE, LINE, radius=0.08)
    txt(sl, big, 8.4, y + 0.12, 4.1, 0.55, 26, ACCENT if i == 0 else GREEN, True)
    txt(sl, label, 8.4, y + 0.68, 4.1, 0.45, 12, MUTED)
rect(sl, 8.15, 5.65, 4.55, 1.0, MINT, None, radius=0.12)
txt(sl, 'A dedicated kit has no 90% background load; this is why the Stage II case rests on Whisper-Small (slide 11), measured on the kit itself.', 8.35, 5.72, 4.2, 0.9, 10.5, GREEN)
run = BENCH.get('scaling_run', {})
footer(sl, appendix=True, source=f'Measured {run.get("date", "")}, CPU only (GPU unused), 28 synthetic-speech turns per setting; background load from other applications, not controlled. UGen300 will not beat an idle desktop; its job is steady turns on a cheap, quiet kit. Criteria: docs/NPU_PORT.md. 4 threads beat 6 here because 6 oversubscribed a busy CPU: noise is large at 28 turns.')
notes(sl, 'These are real measurements from our CPU build. When the models get fewer cores on a busy machine, the median stays acceptable but the slowest turns stretch to several seconds, and the models hold over a gigabyte of RAM and several cores. A fanless kit box has a CPU budget nearer the two-thread end. We are not claiming the UGen300 is faster than an idle desktop; its job is to keep turns steady on a cheap, quiet kit and leave the host free for the browser and audio. Our Stage II go criteria are explicit and measured on the same mini PC with and without the UGen300.')

# ===== Appendix C: simulated older-adult QA =====
sl = new()
header(sl, 'Appendix C · Before real trials', 'Simulated older adults: what broke, and what we changed.')
rect(sl, 0.62, 1.6, 5.7, 4.95, WHITE, LINE, radius=0.05)
txt(sl, 'AI-WRITTEN ELDER-STYLE REPLIES (36)', 0.85, 1.75, 5.3, 0.3, 11, GREEN, True)
txt(sl, 'Five simulated personas: hearing loss and Hokkien words, suspicious and talkative, soft-hearted, very short answers, LINE user.', 0.85, 2.08, 5.25, 0.7, 12, MUTED)
b, a = SIM_TEXT['before'], SIM_TEXT['after']
sim_rows = [('', 'before', 'after'), ('Station did the right thing', f"{b['acceptable']}/{b['n']}", f"{a['acceptable']}/{a['n']}"),
            ('“Huh? I can’t hear you” replays the line', b['repeat_handled'], a['repeat_handled']),
            ('Clear agreements to pay caught', b['clear_agreements_caught'], a['clear_agreements_caught']),
            ('False money moments', str(b['false_money_moments']), str(a['false_money_moments']))]
for i, (k, v1, v2) in enumerate(sim_rows):
    y = 2.9 + i * 0.5
    txt(sl, k, 0.85, y, 3.4, 0.45, 12, INK, i > 0)
    txt(sl, v1, 4.2, y, 0.9, 0.45, 12 if i == 0 else 14, MUTED, i > 0, align=PP_ALIGN.RIGHT)
    txt(sl, v2, 5.15, y, 0.95, 0.45, 12 if i == 0 else 14, MUTED if i == 0 else GREEN, True, align=PP_ALIGN.RIGHT)
txt(sl, 'Fixes: a replay for “huh?”, and guards for Hokkien refusals (袂使、毋通、無愛) and “let my son take the phone”. A development set: we fixed what it found, so “after” is not an accuracy claim.', 0.85, 5.45, 5.3, 1.0, 11, MUTED)
rect(sl, 6.55, 1.6, 6.15, 4.95, WHITE, LINE, radius=0.05)
txt(sl, 'THE SAME 36, SPOKEN: SLOWED, LOWER VOICES + A TV TALKING', 6.78, 1.75, 5.8, 0.3, 11, GREEN, True)
hdr = [('', 'Base (now)', 'Small (HEF-like)')]
sp_rows = hdr + [(lab, f"{SIM_SPEECH[(c, 'base', 'station')]['cer'] * 100:.0f}% · {SIM_SPEECH[(c, 'base', 'station')]['station_action_acceptable']}/36",
                  f"{SIM_SPEECH[(c, 'small', 'hef_like')]['cer'] * 100:.0f}% · {SIM_SPEECH[(c, 'small', 'hef_like')]['station_action_acceptable']}/36")
                 for c, lab in (('room_mic', 'Room microphone (≈ 7 dB)'), ('handset', 'Handset at the mouth (≈ 17 dB)'))]
for i, (k, v1, v2) in enumerate(sp_rows):
    y = 2.15 + i * 0.6
    txt(sl, k, 6.78, y, 2.7, 0.5, 12, INK, i > 0)
    txt(sl, v1, 9.35, y, 1.55, 0.5, 12 if i == 0 else 15, MUTED if i == 0 else ACCENT, i > 0, align=PP_ALIGN.RIGHT)
    txt(sl, v2, 10.95, y, 1.6, 0.5, 12 if i == 0 else 15, MUTED if i == 0 else GREEN, True, align=PP_ALIGN.RIGHT)
txt(sl, 'Character error rate · right station action, out of 36', 6.78, 3.95, 5.8, 0.3, 10.5, MUTED)
txt(sl, ['A handset halves the errors of a room microphone: the kit ships with one.',
         'Whisper-Small halves them again: the Stage II case for the UGen300.',
         'Even then, speech is far below typed replies (36/36): vote cards stay the primary input and speech is a bonus.'],
    6.78, 4.35, 5.75, 2.1, 12, INK, after=7)
footer(sl, appendix=True, source='Synthetic, NOT older adults: AI-written phrasings; Windows voices slowed to 0.78× and pitched down, mixed with the app’s own caller audio as background talk; Hokkien words read with Mandarin pronunciation. Raw: evaluation/results/elder_style_sim_*.json, elder_speech_stress.json.')

if TRIAL:
    landscape_slide(appendix=True)

# ===== Appendix D/E: references =====
ids = list(SOURCES)
half = (len(ids) + 1) // 2
for k, chunk in enumerate((ids[:half], ids[half:])):
    sl = new()
    header(sl, f'Appendix {"DE"[k]} · References {k + 1}/2', 'Sources.')
    for i, sid in enumerate(chunk):
        s = SOURCES[sid]
        y = 1.55 + i * 0.335
        txt(sl, sid, 0.62, y, 0.6, 0.3, 10, ACCENT, True)
        txt(sl, [[(s['title'], {'color': GREEN, 'bold': True}), ('   ' + s['url'], {'size': 8, 'color': MUTED})]], 1.2, y, 11.5, 0.36, 11)
    footer(sl, appendix=True)

prs.core_properties.title = 'RobinSave — Take the fake call first'
prs.core_properties.subject = 'ASUS UGen AI League 2026 · Stage I · Everyday AI · Battlefield Lightning'
prs.core_properties.author = 'Team RobinSave'
path = Path(os.environ.get('DECK_OUT', OUT / 'RobinSave_StageI_EN.pptx'))
prs.save(path)
print(path, 'slides:', len(prs.slides), '(20 body + appendix)')
