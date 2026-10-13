"""English demo video (< 3 min, 1920x1080) built from real recordings of the running
prototype (CPU backend on :8873), a cold-open card and three deck slides.

Live footage is captured frame-by-frame with Chrome's screencast (crisp text) and
time-stamped; caller audio, the synthetic participant voice, a ring tone and Piper
narration are mixed on the same clock. Each live segment is one continuous take.
Nothing is uploaded. Requires: Playwright, PyMuPDF, Pillow, imageio-ffmpeg, pywin32,
work/piper_venv.
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import textwrap
import time
import wave
from pathlib import Path

import fitz
import imageio_ffmpeg
import win32com.client
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright, expect

import fake_mic

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'submission'
W = ROOT / 'work' / 'video2'
W.mkdir(parents=True, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
PIPER_PY = ROOT / 'work' / 'piper_venv' / 'Scripts' / 'python.exe'
ASCII_TMP = Path(tempfile.gettempdir()) / 'robinsave_video'
ASCII_TMP.mkdir(exist_ok=True)
BENCH = json.loads((ROOT / 'evaluation' / 'results' / 'benchmark_v2.json').read_text(encoding='utf-8'))
ACC = round(BENCH['intent']['holdout3']['selfcheck']['final_accuracy'] * 100)  # current version, fresh held-out set #3
ENGINE = json.loads(subprocess.run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').cases))"],
                                   cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)
LINES = {x['key']: x['line'] for x in json.loads(subprocess.run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').allLines()))"],
                                                                cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)}


def num_words(n):
    ones = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
    tens = 'x x twenty thirty forty fifty sixty seventy eighty ninety'.split()
    return ones[n] if n < 20 else tens[n // 10] + ('' if n % 10 == 0 else '-' + ones[n % 10])


NARR = {
    'n0': 'This call is fake. The next one might not be.',
    'n2': "RobinSave is a flight simulator for scam calls, played on a care point's TV. One person takes the call on a handset; the whole room votes.",
    'n4': 'She answers in her own words. Speech is transcribed on the device, and a small language model picks the next reviewed line. It never writes scam scripts.',
    'n7': 'The room votes to agree, and the call freezes before any money moves. Rewind, and try again.',
    'n8': 'This time, the red card: hang up, and call back.',
    'n9a': "The caller's own number leads straight back to the scammer.",
    'n9b': 'A number they already trust gets the truth.',
    'n10': 'The debrief scores three moves from what the room actually did, and shows every tactic the caller used.',
    'nz': 'The same station runs in Mandarin, with Taiwan-accented voices.',
    'n11': 'In Stage Two, an ASUS U Gen three hundred lets a small kit run a bigger speech model for older voices. We plug it into the venue TV: no venue PC, no cloud.',
    'n13': 'Police volunteers, banks and charities already run anti-fraud talks at care points. We give them the simulator.',
    'n14': 'Every older adult deserves one practice call before the real one. This is RobinSave.',
}
CAPTION = dict(NARR)
CAPTION['n11'] = 'In Stage II, an ASUS UGen300 lets a small kit run a bigger speech model for older voices. We plug it into the venue TV: no venue PC, no cloud.'
PARTICIPANT = 'Who are you? How did you get my number?'


def ff(args, cwd=None):
    subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y'] + args, check=True, cwd=cwd)


def wav_seconds(p):
    with wave.open(str(p), 'rb') as f:
        return f.getnframes() / f.getframerate()


def media_seconds(p):
    e = subprocess.run([FF, '-i', str(p)], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', e)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


# ---------- audio assets ----------
# Narration: files the team made themselves (e.g. ElevenLabs, or a teammate's own recording) in
# work/narration_custom/<key>.mp3|wav replace Piper line by line; otherwise Piper (Kristin) is used.
CUSTOM = ROOT / 'work' / 'narration_custom'
NARR_TEMPO = float(os.environ.get('NARR_TEMPO', '1.0'))
custom = {k: next((f for f in (CUSTOM / f'{k}.mp3', CUSTOM / f'{k}.wav') if f.exists()), None) for k in NARR}
NARRATOR = 'custom narration supplied by the team (see work/narration_custom/SOURCE.txt)' if all(custom.values()) else \
    ('Piper TTS, en_US-kristin-medium (public-domain training data)' if not any(custom.values()) else 'mixed: team-supplied lines + Piper TTS')
jobs = [{'text': t, 'out': str((W / f'{k}.wav').resolve()), 'voice': 'en_US-kristin-medium', 'length_scale': 0.88} for k, t in NARR.items() if not custom[k]]
if jobs:
    (W / 'narr_jobs.json').write_text(json.dumps(jobs), encoding='utf-8')
    subprocess.run([str(PIPER_PY), str(ROOT / 'tools' / 'tts_piper.py'), str(W / 'narr_jobs.json')], check=True)
for k in NARR:
    src = custom[k] or (W / f'{k}.wav')
    # trim leading/trailing silence of supplied files so timing stays tight
    pre = 'silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,' if custom[k] else ''
    if custom[k] and NARR_TEMPO != 1.0:
        pre += f'atempo={NARR_TEMPO},'  # a slower supplied voice is sped up to keep the demo under three minutes
    ff(['-i', str(src), '-af', pre + 'loudnorm=I=-16:TP=-1.5:LRA=7', '-ar', '44100', '-ac', '2', str(W / f'{k}_n.wav')])
DUR = {k: wav_seconds(W / f'{k}_n.wav') for k in NARR}
sapi = win32com.client.Dispatch('SAPI.SpVoice')
vs = sapi.GetVoices()
sapi.Voice = next(vs.Item(i) for i in range(vs.Count) if 'Zira' in vs.Item(i).GetDescription())
sapi.Rate = -1
st = win32com.client.Dispatch('SAPI.SpFileStream')
st.Format.Type = 22
st.Open(str(W / 'participant_raw.wav'), 3, False)
sapi.AudioOutputStream = st
sapi.Speak(PARTICIPANT, 0)
st.Close()
mic = ASCII_TMP / 'participant_mic.wav'
ff(['-i', str(W / 'participant_raw.wav'), '-af', 'adelay=300,apad=pad_dur=0.6', '-ar', '48000', '-ac', '1', '-c:a', 'pcm_s16le', str(mic)])
ff(['-i', str(W / 'participant_raw.wav'), '-af', 'adelay=300,highpass=f=120,loudnorm=I=-18:TP=-2', '-ar', '44100', '-ac', '2', str(W / 'participant_mix.wav')])
ff(['-f', 'lavfi', '-i', "aevalsrc='0.12*(sin(2*PI*440*t)+sin(2*PI*480*t))*(lt(mod(t\\,2.6)\\,0.4)+between(mod(t\\,2.6)\\,0.45\\,0.85))':s=44100:d=12",
    '-ac', '2', str(W / 'ring.wav')])

INIT = """
window.__audioBusy=false;
const __play=HTMLMediaElement.prototype.play;
HTMLMediaElement.prototype.play=function(){const el=this;window.__current=el;window.__audioBusy=true;
 const done=()=>{if(window.__current===el)window.__audioBusy=false;};el.addEventListener('ended',done,{once:true});el.addEventListener('error',done,{once:true});el.addEventListener('pause',done,{once:true});
 try{window.__logPlay(el.src);}catch(e){} return __play.apply(this,arguments);};
document.addEventListener('DOMContentLoaded',()=>{const c=document.createElement('div');c.id='__cursor';
 c.style.cssText='position:fixed;left:0;top:0;width:26px;height:26px;margin:-13px 0 0 -13px;border-radius:50%;background:rgba(224,120,63,.35);border:3px solid #e0783f;z-index:99999;pointer-events:none;transition:transform .12s';
 document.body.appendChild(c);document.addEventListener('mousemove',e=>{c.style.left=e.clientX+'px';c.style.top=e.clientY+'px';},true);
 document.addEventListener('mousedown',()=>{c.style.transform='scale(.7)';},true);document.addEventListener('mouseup',()=>{c.style.transform='scale(1)';},true);});
"""


class Take:
    """One continuous screencast take with an event log on the same wall clock."""

    def __init__(self, browser, url):
        self.events, self.frames = [], []
        self.ctx = browser.new_context(viewport={'width': 1600, 'height': 900}, device_scale_factor=1.2, permissions=['microphone'], bypass_csp=True)
        self.page = self.ctx.new_page()
        self.page.expose_function('__logPlay', lambda src: self.events.append((time.time(), 'play', src.split('/')[-1])))
        self.page.add_init_script(INIT)
        self.page.add_init_script(fake_mic.init_script(mic))
        self.cdp = self.ctx.new_cdp_session(self.page)
        self.cdp.on('Page.screencastFrame', self._frame)
        self.page.goto(url, wait_until='networkidle')
        self.page.mouse.move(800, 450)
        self.cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 90, 'maxWidth': 1920, 'maxHeight': 1080, 'everyNthFrame': 1})
        self.page.wait_for_timeout(500)
        self.t_start = time.time()

    def _frame(self, params):
        self.frames.append((params['metadata']['timestamp'], params['data']))
        try:
            self.cdp.send('Page.screencastFrameAck', {'sessionId': params['sessionId']})
        except Exception:
            pass

    def mark(self, kind, payload=''):
        self.events.append((time.time(), kind, payload))

    def narrate(self, k, extra=0.25):
        self.mark('narr', k)
        self.page.wait_for_timeout(int((DUR[k] + extra) * 1000))

    def click(self, sel, pause=250):
        box = self.page.locator(sel).first.bounding_box()
        self.page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2, steps=18)
        self.page.wait_for_timeout(pause)
        self.page.mouse.down()
        self.page.wait_for_timeout(90)
        self.page.mouse.up()

    def wait_audio(self):
        self.page.wait_for_timeout(300)
        self.page.wait_for_function('!window.__audioBusy', timeout=60000)
        self.page.wait_for_timeout(350)

    def finish(self):
        self.t_stop = time.time()
        self.cdp.send('Page.stopScreencast')
        self.page.wait_for_timeout(300)
        self.ctx.close()


def english_take(t):
    p = t.page
    p.wait_for_timeout(500)
    t.narrate('n2')
    t.click('[data-case=investment]')
    p.wait_for_timeout(600)
    t.click('#consent-check')
    p.wait_for_timeout(300)
    t.click('#consent-go')
    t.mark('ring_start')
    p.wait_for_timeout(1800)
    t.mark('vote', 'green')
    t.click('[data-vote=comply]')
    t.mark('ring_stop')
    t.wait_audio()
    t.narrate('n4')
    t.click('#record')
    t.mark('participant')
    p.wait_for_timeout(4300)
    t.click('#record', 120)
    expect(p.locator('#reply')).not_to_have_value('', timeout=60000)
    p.wait_for_timeout(1100)
    n = p.locator('.message.caller').count()
    t.click('#send')
    expect(p.locator('.message.caller')).to_have_count(n + 1, timeout=60000)
    t.wait_audio()
    n = p.locator('.message.caller').count()
    t.mark('vote', 'yellow')
    t.click('[data-vote=ask]')
    expect(p.locator('.message.caller')).to_have_count(n + 1, timeout=60000)
    t.wait_audio()
    t.mark('vote', 'green')
    t.click('[data-vote=comply]')
    expect(p.locator('#rewind-panel')).to_be_visible(timeout=60000)
    p.wait_for_timeout(400)
    box = p.locator('#rewind-panel').bounding_box()
    t.mark('zoom', json.dumps({**box, 'dur': DUR['n7'] + 0.4}))  # hold a close-up on the money moment
    t.narrate('n7')
    t.click('#rewind')
    p.wait_for_timeout(400)
    t.narrate('n8', 0.1)
    t.mark('vote', 'red')
    t.click('[data-vote=hangup]')
    p.wait_for_timeout(600)
    t.narrate('n9a', 0.1)
    t.click('[data-option=caller]')
    p.wait_for_timeout(1200)
    t.wait_audio()
    t.narrate('n9b', 0.1)
    t.click('[data-option=hotline]')
    p.wait_for_timeout(1200)
    t.wait_audio()
    t.click('#to-debrief')
    p.wait_for_timeout(500)
    t.click('[data-verdict=suspicious]')
    t.mark('narr', 'n10')
    end = time.time() + DUR['n10'] + 0.4
    p.wait_for_timeout(900)
    for _ in range(12):
        p.mouse.wheel(0, 55)
        p.wait_for_timeout(110)
    while time.time() < end:
        p.wait_for_timeout(100)
    p.wait_for_timeout(300)


def mandarin_take(t):
    p = t.page
    p.wait_for_timeout(300)
    t.click('[data-case=family]')
    p.wait_for_timeout(500)
    t.click('#consent-check')
    p.wait_for_timeout(250)
    t.click('#consent-go')
    t.mark('ring_start')
    t.narrate('nz', 0.2)
    t.click('#answer')
    t.mark('ring_stop')
    t.mark('sub', ENGINE['family']['lines']['opening']['en'])
    t.wait_audio()
    p.wait_for_timeout(300)


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required'])
    takes = {}
    takes['live_en'] = Take(browser, 'http://127.0.0.1:8873/?lang=en&hud=1&group=1')
    english_take(takes['live_en'])
    takes['live_en'].finish()
    takes['live_zh'] = Take(browser, 'http://127.0.0.1:8873/?group=1')
    mandarin_take(takes['live_zh'])
    takes['live_zh'].finish()
    browser.close()

# ---------- disclosure badge ----------
badge = Image.new('RGBA', (1920, 1080), (0, 0, 0, 0))
d = ImageDraw.Draw(badge)
font = ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf', 18)
label = 'Real prototype recording · CPU backend · synthetic voices'
tw = d.textlength(label, font=font)
x0 = int(1920 - tw - 60)
d.rounded_rectangle((x0, 1032, x0 + tw + 36, 1068), 16, fill=(16, 33, 29, 215))
d.text((x0 + 18, 1039), label, font=font, fill=(246, 195, 157, 255))
badge.save(W / 'badge.png')
# The room's vote, made visible: three cards with the chosen one raised.
CARD_COL = {'red': '#C4413A', 'yellow': '#E5A823', 'green': '#2E8B57'}
for chosen in CARD_COL:
    im = Image.new('RGBA', (430, 210), (0, 0, 0, 0))
    g = ImageDraw.Draw(im)
    g.rounded_rectangle((0, 0, 430, 210), 22, fill=(16, 33, 29, 225))
    g.text((24, 14), 'The room votes', font=ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf', 26), fill='#F6C39D')
    for i, (k, col) in enumerate(CARD_COL.items()):
        lift = 22 if k == chosen else 0
        g.rounded_rectangle((28 + i * 130, 70 - lift, 128 + i * 130, 190 - lift), 12, fill=col, outline='#FFFFFF' if k == chosen else None, width=5)
    im.save(W / f'vote_{chosen}.png')


def live_segment(name, t):
    fr = W / ('frames_' + name)
    fr.mkdir(exist_ok=True)
    for old in fr.glob('*.jpg'):
        old.unlink()
    frames = sorted([f for f in t.frames if f[0] >= t.t_start - 0.2], key=lambda f: f[0])
    lines = []
    for i, (ts, data) in enumerate(frames):
        (fr / f'f{i:05d}.jpg').write_bytes(base64.b64decode(data))
        nxt = frames[i + 1][0] if i + 1 < len(frames) else t.t_stop
        lines.append(f"file 'f{i:05d}.jpg'\nduration {max(0.001, nxt - max(ts, t.t_start)):.4f}")
    lines.append(f"file 'f{len(frames) - 1:05d}.jpg'")
    (fr / 'list.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    length = t.t_stop - t.t_start
    ff(['-f', 'concat', '-safe', '0', '-i', 'list.txt', '-vf', 'scale=1920:1080:flags=lanczos,fps=30,format=yuv420p',
        '-t', f'{length:.3f}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', str(W / f'{name}_raw.mp4')], cwd=str(fr))
    inputs, filters, idx = [], [], 0
    ring_stop = next((ts for ts, k, _ in t.events if k == 'ring_stop'), None)
    for ts, kind, payload in t.events:
        off = max(0.0, ts - t.t_start)
        if kind == 'narr':
            src, vol, trim = W / f'{payload}_n.wav', 1.0, None
        elif kind == 'play':
            src, vol, trim = ROOT / 'prototype' / 'assets' / 'audio' / payload, 1.15, None
        elif kind == 'participant':
            src, vol, trim = W / 'participant_mix.wav', 1.0, None
        elif kind == 'ring_start':
            src, vol, trim = W / 'ring.wav', 0.55, max(0.5, (ring_stop or ts + 6) - ts)
        else:
            continue
        inputs += ['-i', str(src)]
        chain = f'[{idx}:a]' + (f'atrim=0:{trim:.3f},' if trim else '') + f'aformat=sample_rates=44100:channel_layouts=stereo,volume={vol},adelay={int(off * 1000)}|{int(off * 1000)}[a{idx}]'
        filters.append(chain)
        idx += 1
    mix = ';'.join(filters) + ';' + ''.join(f'[a{i}]' for i in range(idx)) + f'amix=inputs={idx}:normalize=0:dropout_transition=0,apad,atrim=0:{length:.3f}[aout]'
    ff(inputs + ['-filter_complex', mix, '-map', '[aout]', '-ar', '44100', '-ac', '2', str(W / f'{name}_audio.wav')])
    vf, extra, k = [], [], 3
    zooms = [(max(0.0, ts - t.t_start), json.loads(pl)) for ts, kind, pl in t.events if kind == 'zoom']
    votes = [(max(0.0, ts - t.t_start), pl) for ts, kind, pl in t.events if kind == 'vote']
    last = '[0:v]'
    for i, (t0z, b) in enumerate(zooms):
        sc = 1920 / 1600  # CSS px -> screencast px
        cw = min(1920, max(1080, b['width'] * sc * 1.35))
        ch = cw * 9 / 16
        cx = min(max(b['x'] * sc + b['width'] * sc / 2 - cw / 2, 0), 1920 - cw)
        cy = min(max(b['y'] * sc + b['height'] * sc / 2 - ch / 2, 0), 1080 - ch)
        vf.append(f'{last}split[zb{i}][zs{i}];[zs{i}]crop={int(cw)}:{int(ch)}:{int(cx)}:{int(cy)},scale=1920:1080[zc{i}];'
                  f"[zb{i}][zc{i}]overlay=0:0:enable='between(t,{t0z:.2f},{t0z + b['dur']:.2f})'[zo{i}]")
        last = f'[zo{i}]'
    for i, (t0v, col) in enumerate(votes):
        extra += ['-i', str(W / f'vote_{col}.png')]
        vf.append(f"{last}[{k}:v]overlay=40:840:enable='between(t,{t0v:.2f},{t0v + 2.2:.2f})'[vo{i}]")
        last, k = f'[vo{i}]', k + 1
    vf.append(f'{last}[1:v]overlay=0:0[v]')
    ff(['-i', str(W / f'{name}_raw.mp4'), '-i', str(W / 'badge.png'), '-i', str(W / f'{name}_audio.wav')] + extra + [
        '-filter_complex', ';'.join(vf), '-map', '[v]', '-map', '2:a', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
        '-pix_fmt', 'yuv420p', '-r', '30', '-c:a', 'aac', '-b:a', '160k', '-ar', '44100', '-ac', '2', '-shortest', str(W / f'seg_{name}.mp4')])
    return length


# ---------- cold open card ----------
card = Image.new('RGB', (1920, 1080), '#10211D')
d = ImageDraw.Draw(card)
big = ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf', 96)
mid = ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf', 64)
small = ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf', 34)
d.text((150, 330), 'This call is fake.', font=big, fill='#FFFFFF')
d.text((150, 470), 'The next one might not be.', font=mid, fill='#F6C39D')
d.text((150, 640), 'RobinSave · a flight simulator for scam calls', font=small, fill='#9FB8AE')
phone = Image.open(ROOT / 'work' / 'deck_shots' / 'phone_incoming_en_round.png').convert('RGBA')
ph = 820
phone = phone.resize((int(phone.width * ph / phone.height), ph), Image.LANCZOS)
card.paste(phone, (1920 - phone.width - 170, (1080 - ph) // 2), phone)
card.save(W / 'cold_open.png')
cold_len = DUR['n0'] + 1.6
ff(['-loop', '1', '-i', str(W / 'cold_open.png'), '-i', str(W / 'ring.wav'), '-i', str(W / 'n0_n.wav'),
    '-filter_complex', f"[0:v]scale=1920:1080,format=yuv420p[v];[1:a]atrim=0:{cold_len:.3f},volume=0.5[r];[2:a]adelay=900|900[n];[r][n]amix=inputs=2:normalize=0,apad,atrim=0:{cold_len:.3f}[a]",
    '-map', '[v]', '-map', '[a]', '-t', f'{cold_len:.3f}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-r', '30',
    '-c:a', 'aac', '-b:a', '160k', '-ar', '44100', '-ac', '2', str(W / 'seg_cold.mp4')])

# ---------- slide segments ----------
pdf = fitz.open(OUT / 'RobinSave_StageI_EN.pdf')


def slide_segment(name, page_no, narr, lead=0.3, tail=0.45):
    img = W / f'slide_{page_no:02d}.png'
    pg = pdf[page_no - 1]
    pg.get_pixmap(matrix=fitz.Matrix(1920 / pg.rect.width, 1920 / pg.rect.width)).save(img)
    dur = lead + DUR[narr] + tail
    ff(['-loop', '1', '-i', str(img), '-i', str(W / f'{narr}_n.wav'),
        '-filter_complex', f"[0:v]scale=1920:1080,zoompan=z='min(1+0.0004*on,1.04)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1920x1080:fps=30,format=yuv420p[v];"
                           f"[1:a]adelay={int(lead * 1000)}|{int(lead * 1000)},apad,atrim=0:{dur:.3f}[a]",
        '-map', '[v]', '-map', '[a]', '-t', f'{dur:.3f}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-r', '30',
        '-c:a', 'aac', '-b:a', '160k', '-ar', '44100', '-ac', '2', str(W / f'seg_{name}.mp4')])
    return dur


# ---------- assemble + captions ----------
order = [('cold', None), ('live_en', None), ('live_zh', None), ('kit', (8, 'n11')), ('biz', (14, 'n13')), ('close', (20, 'n14'))]
timeline, t0 = [], 0.0
cc_only = []
for name, slide in order:
    if name == 'cold':
        timeline.append((t0 + 0.9, DUR['n0'], CAPTION['n0'], 'Slide'))
        t0 += cold_len
    elif name.startswith('live'):
        tk = takes[name]
        length = live_segment(name, tk)
        for ts, kind, payload in tk.events:
            off = t0 + ts - tk.t_start
            if kind == 'narr':
                timeline.append((off, DUR[payload], CAPTION[payload], 'Live'))
            elif kind == 'participant':
                timeline.append((off + 0.3, wav_seconds(W / 'participant_raw.wav'), 'Participant (synthetic voice): ' + PARTICIPANT, 'Live'))
            elif kind == 'sub':
                timeline.append((off + 0.2, 7.5, 'Caller (Mandarin): “' + payload + '”', 'Live'))
            elif kind == 'play' and name == 'live_en':
                key = payload[3:-4] if payload.startswith('en_') else None
                if key in LINES and not key.endswith('_filler'):
                    who = 'Call-back' if key.endswith('cb_independent') else 'Caller'
                    cc_only.append((off + 0.15, media_seconds(ROOT / 'prototype' / 'assets' / 'audio' / payload), who + ': ' + LINES[key]['en']))
        t0 += length
    else:
        page_no, narr = slide
        d0 = slide_segment(name, page_no, narr)
        timeline.append((t0 + 0.3, DUR[narr], CAPTION[narr], 'Slide'))
        t0 += d0
(W / 'concat.txt').write_text(''.join(f"file 'seg_{n}.mp4'\n" for n, _ in order), encoding='utf-8')
ff(['-f', 'concat', '-safe', '0', '-i', 'concat.txt', '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-r', '30',
    '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', 'assembled.mp4'], cwd=str(W))


def ts_fmt(s):
    ms = int(round(s * 1000))
    return f'{ms // 3600000}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000 // 10:02}'


subs = []
for start, dur, text, style in sorted(timeline):
    parts = [text] if text.startswith('Caller (') else re.split(r'(?<=[.!?”])\s+', text)
    words = sum(len(x.split()) for x in parts)
    local = 0.0
    for part in parts:
        span = dur * len(part.split()) / words
        subs.append((start + local, start + local + span, part, style))
        local += span
ass = ['[Script Info]', 'ScriptType: v4.00+', 'PlayResX: 1920', 'PlayResY: 1080', '', '[V4+ Styles]',
       'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
       'Style: Slide,Segoe UI Semibold,40,&H00FFFFFF,&H00FFFFFF,&H28101D1A,&H28101D1A,0,0,0,0,100,100,0,0,3,14,0,2,160,160,46,1',
       'Style: Live,Segoe UI Semibold,36,&H00FFFFFF,&H00FFFFFF,&H28101D1A,&H28101D1A,0,0,0,0,100,100,0,0,3,12,0,8,200,200,10,1', '',
       '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
srt = []
cc_subs = []
for start, dur, text in cc_only:
    parts = re.split(r'(?<=[.!?])\s+', text)
    words = sum(len(x.split()) for x in parts)
    local = 0.0
    for part in parts:
        span = dur * len(part.split()) / words
        cc_subs.append((start + local, start + local + span, part, 'CC'))
        local += span
for i, (a, b, text, style) in enumerate(subs):
    ass.append(f'Dialogue: 0,{ts_fmt(a)},{ts_fmt(b)},{style},,0,0,0,,' + '\\N'.join(textwrap.wrap(text, 72)))
for i, (a, b, text, style) in enumerate(sorted(subs + cc_subs)):
    ta, tb = (f'{int(x * 1000) // 3600000:02}:{int(x * 1000) // 60000 % 60:02}:{int(x * 1000) // 1000 % 60:02},{int(x * 1000) % 1000:03}' for x in (a, b))
    srt.append(f'{i + 1}\n{ta} --> {tb}\n' + '\n'.join(textwrap.wrap(text, 72)) + '\n')
(W / 'captions.ass').write_text('\n'.join(ass) + '\n', encoding='utf-8')
(OUT / 'RobinSave_StageI_Demo_EN.srt').write_text('\n'.join(srt), encoding='utf-8')
ff(['-i', 'assembled.mp4', '-vf', 'ass=captions.ass', '-c:v', 'libx264', '-preset', 'slow', '-crf', '20', '-c:a', 'copy',
    '-movflags', '+faststart', '-metadata', 'title=RobinSave — take the fake call first (Stage I demo)',
    '-metadata', 'comment=Real prototype recordings on CPU; synthetic voices (Piper, Windows); fictional scenarios. UGen300 integration is Stage II.',
    str(OUT / 'RobinSave_StageI_Demo_EN.mp4')], cwd=str(W))
(OUT / 'Demo_Narration_EN.txt').write_text('\n\n'.join(f'{k.upper()}\n{v}' for k, v in CAPTION.items()) + '\n', encoding='utf-8')
final = media_seconds(OUT / 'RobinSave_StageI_Demo_EN.mp4')
manifest = {'duration_seconds': round(final, 2), 'under_180_seconds': final < 180, 'resolution': '1920x1080', 'fps': 30,
            'segments': [n for n, _ in order],
            'live_segment_seconds': {n: round(takes[n].t_stop - takes[n].t_start, 2) for n in takes},
            'capture': 'Chrome DevTools screencast of the running prototype (CPU backend); each live segment is one continuous take',
            'narration': NARRATOR + (f', played at {NARR_TEMPO}x speed' if NARR_TEMPO != 1.0 else ''),
            'participant_voice': 'Windows SAPI Zira (synthetic), fed to the page microphone by tools/fake_mic.py',
            'caller_audio': 'the prototype’s own pre-rendered clips, mixed at their logged play times',
            'UGen300_operation_claimed': False, 'participant_outcome_claimed': False,
            'events': {n: [(round(ts - takes[n].t_start, 2), k, pl[:40]) for ts, k, pl in takes[n].events] for n in takes}}
(ROOT / 'evaluation' / 'results' / 'video_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in manifest.items() if k != 'events'}, ensure_ascii=False, indent=2))
assert final < 180, 'Demo must stay under three minutes'
