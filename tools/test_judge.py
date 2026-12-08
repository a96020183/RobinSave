"""Checks for the judge screen (?judge=1): the page the onsite final runs on one TV.

Starts the real station (server.py, rules mode, its own port), so the page runs under the station's
Content-Security-Policy. The chip is played back from prototype/judge_mock.json, which the station serves
(?mock=1). Requires Playwright on the build machine. One headless browser, one page at a time.

  python tools/test_judge.py                checks only
  python tools/test_judge.py <folder>       also saves a screenshot of every state of layout C (the stage layout),
                                            the same walk at 1280x720, and A and B at the unplug moment
  python tools/test_judge.py <folder> c     layout C only (quick, while working on it)
  python tools/test_judge.py <folder> def   layouts D, E and F only; the screenshots of E and F go straight into <folder>
                                            (in a full run they go into <folder>/lite_D_E_F)
  python tools/test_judge.py <folder> d     layout D only (the stage layout, the default); its screenshots go straight
                                            into <folder> (in a full run they go into <folder>/D_full)

Layout C is walked through every state a judge can see in the three-minute call: standby, ringing, each step of the
call, the money ask, the "did you mean yes?" check, the rewind, hang up, who to call, the end; and every state of the
stick: normal, busy, unplugged, restarting, back, hot. At each stop the page is measured: nothing off the screen,
nothing cut off, no text under 28 px at 1920x1080 (18.6 px at 1280x720), and in the two boxes, the band and the
sentence above them no text under 7:1 against its ground (the room reads those from 4 m).

The pull is replayed on the clock it was measured on (rehearsal_unplug_ux310uq_v6.json pull 6, 12-04 23:56, commit
5f0ed9c with the staged chip start): the stick is out for 18.8 s, the chip says up 10.4 s after the replug and its
camera models are in 3.1 s later, so each walk waits those 32 s.

Layout D is the stage layout and the default (?judge=1 with no judgeui). It is walked at 1920x1080 and again at 1280x720,
every step, the pull on its measured clock. A judge reads English only: no Chinese outside the operator's line. The stick
is a status at the top right (the drawn stick, "UGen300", a tick, a cross or three dots, and the CPU %), and no seconds
are on the screen except at the pull and at the return, where the proof line reads the measured values
(tw_second_ear_arms_cardv2_ux310uq.json: 1.3 s and 17% with the stick, 2.7 s and 50% without). "Back on the UGen300"
appears only once a count has run on the chip again; while the chip is up but its camera models load (the staged chip
start, 3.1 s on the measured clock) the three dots stay. A short "unplugged" in the middle of the restart (measured once
in ten pulls, 2.1 s) does not put "pulled out" back on the screen. A station that does not report host_cpu_pct shows a dash.

Layouts E and F (12-04 night: the same call in fewer words) are each walked the same way, on the same measured
clock: standby, ringing, the caller's line, typing in place of the microphone, the vote, the money ask, chip busy,
stick out, restarting, back, the check, the rewind, hang up, who to call, the end. At each stop: nothing off the screen,
cut off or overlapping; everything a judge reads is 28 px or more and 4.5:1 or more; the operator's line stays in the
bottom strip (18 px or more); no Chinese outside the caller's own words and the operator's line; and what a judge has
to read besides the caller's line stays under WORD_BUDGET words.
"""
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
PORT = 8879
URL = f'http://127.0.0.1:{PORT}/'
MOCK = json.loads((ROOT / 'prototype' / 'judge_mock.json').read_text(encoding='utf-8'))
RESULTS = ROOT / 'evaluation' / 'results'   # the measured pull the replay plays: run 33 (5f0ed9c), staged chip start, the sixth of ten
PULL = json.loads((RESULTS / 'rehearsal_unplug_ux310uq_v6.json').read_text(encoding='utf-8'))['pulls'][5]
LOAD = json.loads((RESULTS / 'rehearsal_load_ux310uq_v6.json').read_text(encoding='utf-8'))['cycles'][5]
MIN_PX, MIN_PX_720 = 28, 18.6
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
ONLY_C = len(sys.argv) > 2 and sys.argv[2] == 'c'
ONLY_LITE = len(sys.argv) > 2 and sys.argv[2] in ('def', 'd')
ONLY_D = len(sys.argv) > 2 and sys.argv[2] == 'd'
LITE_SHOTS = None if not SHOTS else SHOTS if ONLY_LITE else SHOTS / 'lite_D_E_F'
D_SHOTS = None if not SHOTS else SHOTS if ONLY_D else SHOTS / 'D_full'
ARMS = json.loads((ROOT / 'evaluation' / 'results' / 'tw_second_ear_arms_cardv2_ux310uq.json').read_text(encoding='utf-8'))   # the measured count and CPU % with and without the stick
WITH, WITHOUT = ARMS['chip-tw'], ARMS['cpu-tw']
SEC = lambda arm: f"{arm['camera']['count_s']['median']:.1f} s"
PCT = lambda arm: f"{round(arm['host_cpu']['mean_pct'])}%"
PULL_FIG, PULL_CPU = f'{SEC(WITH)} → {SEC(WITHOUT)}', f'CPU {PCT(WITH)} → {PCT(WITHOUT)}'
BACK_FIG, BACK_CPU = f'{SEC(WITHOUT)} → {SEC(WITH)}', f'CPU {PCT(WITHOUT)} → {PCT(WITH)}'
PLAIN = lambda t: t.replace('→', 'to')   # for the console, which may not print the arrow
OP_PX, OP_PX_720 = 18, 12          # the operator's line: read from the notebook, not from 4 m
WORD_BUDGET = 45                   # words a judge has to read at one stop, the caller's own line not counted
words_seen = {}
STATES = ['normal', 'busy', 'unplugged', 'restarting', 'loading', 'back', 'hot']
passed = []

# Measures the screen as it stands. Returns a list of problems (empty = fine).
PROBE = r"""
(minPx) => {
  const bad = [], W = innerWidth, H = innerHeight, vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const shown = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const s = getComputedStyle(x); if (s.display === 'none' || s.visibility === 'hidden') return false; } return true; };
  const name = e => (e.id ? '#' + e.id : e.className ? '.' + String(e.className).split(' ')[0] : e.tagName) + ' "' + (e.textContent || '').trim().slice(0, 18) + '"';
  if (document.documentElement.scrollWidth > W || document.documentElement.scrollHeight > H) bad.push('the page scrolls');
  // every piece of text: on the screen, not smaller than the floor, not cut off by its box
  const walker = document.createTreeWalker(document.getElementById('practice'), NodeFilter.SHOW_TEXT), seen = new Set();
  const boxes = ['j-rail', 'jr-box', 'j-band', 'vote', 'j-top', 'j-host', 'callback-option', 'rewind-panel'];
  while (walker.nextNode()) {
    const t = walker.currentNode, el = t.parentElement; if (!t.textContent.trim() || seen.has(el) || !shown(el)) continue; seen.add(el);
    const range = document.createRange(); range.selectNodeContents(t); const r = range.getBoundingClientRect(); if (!r.width || !r.height) continue;
    if (r.left < -1 || r.top < -1 || r.right > W + 1 || r.bottom > H + 1) bad.push('off the screen: ' + name(el));
    const fs = parseFloat(getComputedStyle(el).fontSize); if (fs < minPx - 0.2) bad.push('text ' + fs.toFixed(1) + ' px: ' + name(el));
    for (let x = el.parentElement; x && x.id !== 'practice'; x = x.parentElement) {
      if (getComputedStyle(x).overflow === 'visible' && !boxes.some(b => x.classList.contains(b))) continue;
      const b = x.getBoundingClientRect(); if (r.right > b.right + 1.5 || r.bottom > b.bottom + 1.5 || r.left < b.left - 1.5) { bad.push('cut off by ' + name(x).split(' ')[0] + ': ' + name(el)); break; }
    }
  }
  // what the room reads from 4 m (the two boxes, the band, the sentence): 7:1 or more against the ground it stands on
  const lum = c => { const v = c.match(/[\d.]+/g).map(Number).slice(0, 3).map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const ground = e => { for (let x = e; x; x = x.parentElement) { const b = getComputedStyle(x).backgroundColor, a = b.match(/[\d.]+/g).map(Number); if (a.length < 4 || a[3] > 0.99) return b; } return 'rgb(255,255,255)'; };
  document.querySelectorAll('.j-rail, .j-band, .j-status').forEach(area => { if (!shown(area)) return; const w = document.createTreeWalker(area, NodeFilter.SHOW_TEXT), done = new Set();
    while (w.nextNode()) { const el = w.currentNode.parentElement; if (!w.currentNode.textContent.trim() || done.has(el) || !shown(el) || !vis(el)) continue; done.add(el);
      const a = lum(getComputedStyle(el).color), b = lum(ground(el)), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); if (ratio < 7) bad.push('contrast ' + ratio.toFixed(2) + ': ' + name(el)); } });
  // the things that sit side by side in one line must not run into each other
  for (const sel of ['.j-top', '#phone', '.jb-figs', '.j-band', '.j-host', '.js-zh', '.jr-bh']) {
    document.querySelectorAll(sel).forEach(box => { if (!shown(box)) return;
      const kids = [...box.children].filter(k => shown(k) && vis(k)).map(k => [k, k.getBoundingClientRect()]).sort((a, b) => a[1].left - b[1].left);
      for (let i = 1; i < kids.length; i++) if (kids[i][1].left < kids[i - 1][1].right - 1 && kids[i][1].top < kids[i - 1][1].bottom - 1 && kids[i - 1][1].top < kids[i][1].bottom - 1) bad.push('overlap in ' + sel + ': ' + name(kids[i - 1][0]) + ' / ' + name(kids[i][0])); });
  }
  // in one job row the name must not run into its time
  document.querySelectorAll('.jr-row').forEach(row => { if (!shown(row)) return; const a = row.querySelector('.jr-name span'), b = row.querySelector('.jr-val b'), c = row.querySelector('.jr-state span'), d = row.querySelector('.jr-val span');
    [[a, b], [c, d]].forEach(([x, y]) => { if (!x || !y || !vis(x) || !vis(y)) return; const p = x.getBoundingClientRect(), q = y.getBoundingClientRect(); if (p.top < q.bottom - 1 && q.top < p.bottom - 1 && p.right > q.left + 1 && q.right > p.left + 1) bad.push('overlap in a job row: ' + name(x) + ' / ' + name(y)); }); });
  // the cards, the line under them and the text box above them stay apart
  const stack = [...document.querySelectorAll('#composer .input-row, #composer .vote-cards, #composer #input-note')].filter(k => shown(k) && vis(k)).map(k => { let low = k.getBoundingClientRect().bottom; k.querySelectorAll('*').forEach(x => { if (shown(x) && vis(x)) low = Math.max(low, x.getBoundingClientRect().bottom); }); return [k, k.getBoundingClientRect().top, low]; }).sort((a, b) => a[1] - b[1]);
  for (let i = 1; i < stack.length; i++) if (stack[i][1] < stack[i - 1][2] - 1) bad.push(name(stack[i - 1][0]).split(' ')[0] + ' covers ' + name(stack[i][0]).split(' ')[0] + ' by ' + Math.round(stack[i - 1][2] - stack[i][1]) + ' px');
  // nothing above the host line reaches into it
  const host = document.querySelector('.j-host').getBoundingClientRect();
  ['.j-rail', '#conversation', '#composer', '#phone', '.callback-only', '#rewind-panel', '#checkpoint-panel'].map(s => document.querySelector(s)).filter(e => e && shown(e) && vis(e)).forEach(a => {
    let low = a.getBoundingClientRect().bottom; a.querySelectorAll('*').forEach(k => { if (shown(k) && vis(k)) low = Math.max(low, k.getBoundingClientRect().bottom); });
    if (low > host.top + 1) bad.push(name(a).split(' ')[0] + ' runs into the host line by ' + Math.round(low - host.top) + ' px'); });
  return bad;
}
"""

# D, E, F. Measures the screen as it stands; arg = [min px for a judge, min px for the operator's line, word budget, English only].
LITE_PROBE = r"""
(arg) => {
  const [minPx, opPx, budget, englishOnly] = arg, bad = [], W = innerWidth, H = innerHeight;
  const shown = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const s = getComputedStyle(x); if (s.display === 'none' || s.visibility === 'hidden') return false; } return true; };
  const name = e => (e.id ? '#' + e.id : e.className ? '.' + String(e.className).split(' ')[0] : e.tagName) + ' "' + (e.textContent || '').trim().slice(0, 18) + '"';
  const lum = c => { const v = c.match(/[\d.]+/g).map(Number).slice(0, 3).map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const ground = e => { for (let x = e; x; x = x.parentElement) { const b = getComputedStyle(x).backgroundColor, a = b.match(/[\d.]+/g).map(Number); if (a.length < 4 || a[3] > 0.99) return b; } return 'rgb(255,255,255)'; };
  if (document.documentElement.scrollWidth > W || document.documentElement.scrollHeight > H) bad.push('the page scrolls');
  const root = document.getElementById('practice'), walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), seen = new Set();
  let words = 0;
  while (walker.nextNode()) {
    const t = walker.currentNode, el = t.parentElement, text = t.textContent.trim(); if (!text || !shown(el)) continue;
    const op = !!el.closest('.j-op, .input-row'), cs = getComputedStyle(el), clamped = cs.webkitLineClamp && cs.webkitLineClamp !== 'none';
    const range = document.createRange(); range.selectNodeContents(t); const r = clamped ? el.getBoundingClientRect() : range.getBoundingClientRect(); if (!r.width || !r.height) continue;
    if (!op && !el.closest('.message, .s-mock')) words += (text.match(/[A-Za-z0-9][A-Za-z0-9.'%°-]*/g) || []).length + Math.ceil((text.match(/[\u3400-\u9fff]/g) || []).length / 2);
    if (!op && /[\u3400-\u9fff]/.test(text) && (englishOnly || !el.closest('.bubble'))) bad.push((englishOnly ? 'Chinese where a judge reads: ' : 'Chinese outside the caller line: ') + name(el));
    if (seen.has(el)) continue; seen.add(el);
    if (r.left < -1 || r.top < -1 || r.right > W + 1 || r.bottom > H + 1) bad.push('off the screen: ' + name(el));
    const fs = parseFloat(cs.fontSize); if (fs < (op ? opPx : minPx) - 0.2) bad.push('text ' + fs.toFixed(1) + ' px: ' + name(el));
    if (op && r.top < H * 0.94) bad.push("the operator's line is not at the bottom edge: " + name(el));
    const a = lum(cs.color), b = lum(ground(el)), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); if (ratio < 4.5) bad.push('contrast ' + ratio.toFixed(2) + ': ' + name(el));
    if (el.id === 's-hint') continue;   // the operator's hint may end in an ellipsis
    for (let x = el.parentElement; x && x.id !== 'practice'; x = x.parentElement) {
      if (getComputedStyle(x).overflow === 'visible') continue;
      const q = x.getBoundingClientRect(); if (r.right > q.right + 1.5 || r.bottom > q.bottom + 1.5 || r.left < q.left - 1.5) { bad.push('cut off by ' + name(x).split(' ')[0] + ': ' + name(el)); break; }
    }
  }
  if (words > budget) bad.push(words + ' words for a judge to read (budget ' + budget + ')');
  // the blocks of the screen keep clear of each other
  const blocks = ['.s-top', '#phone', '.s-right', '.s-lead', '#conversation', '#composer .vote-cards', '#rewind-panel', '#checkpoint-panel', '.s-ask', '.callback-only', '.s-chip', '.s-dia', '.j-op', '#composer .input-row']
    .map(q => document.querySelector(q)).filter(e => e && shown(e) && e.getBoundingClientRect().width > 0)
    .map(e => { let r = e.getBoundingClientRect(), box = { l: r.left, t: r.top, r: r.right, b: r.bottom }; e.querySelectorAll('*').forEach(k => { if (!shown(k) || k.closest('svg')) return; const q = k.getBoundingClientRect(); if (!q.width || !q.height) return; box.l = Math.min(box.l, q.left); box.t = Math.min(box.t, q.top); box.r = Math.max(box.r, q.right); box.b = Math.max(box.b, q.bottom); }); return [e, box]; });
  for (let i = 0; i < blocks.length; i++) for (let j = i + 1; j < blocks.length; j++) {
    const [x, a] = blocks[i], [y, b] = blocks[j]; if (x.contains(y) || y.contains(x)) continue;
    if (x.classList.contains('j-op') && y.classList.contains('input-row')) { if (a.t < H * 0.94 || b.t < H * 0.94) bad.push('the heard sentence left the bottom strip'); continue; }
    if (Math.min(a.r, b.r) - Math.max(a.l, b.l) > 1.5 && Math.min(a.b, b.b) - Math.max(a.t, b.t) > 1.5) bad.push('overlap: ' + name(x).split(' ')[0] + ' / ' + name(y).split(' ')[0]);
  }
  // inside the operator's strip the hint, the heard sentence and the clock stay apart
  const strip = ['#s-hint', '#composer .input-row', '#s-step'].map(q => document.querySelector(q)).filter(e => e && shown(e) && e.getBoundingClientRect().width > 0).map(e => e.getBoundingClientRect()).sort((a, b) => a.left - b.left);
  for (let i = 1; i < strip.length; i++) if (strip[i].left < strip[i - 1].right - 1) bad.push("overlap inside the operator's line");
  return { bad, words };
}
"""

# Layout C, the same count for comparison: everything on the screen but the caller's line, the host line and the replay label.
C_WORDS = r"""
() => { const shown = e => { for (let x = e; x && x !== document.body; x = x.parentElement) { const s = getComputedStyle(x); if (s.display === 'none' || s.visibility === 'hidden') return false; } return true; };
  const w = document.createTreeWalker(document.getElementById('practice'), NodeFilter.SHOW_TEXT); let n = 0;
  while (w.nextNode()) { const el = w.currentNode.parentElement, text = w.currentNode.textContent.trim(); if (!text || !shown(el) || el.closest('.message, .j-host, #j-mock')) continue;
    const range = document.createRange(); range.selectNodeContents(w.currentNode); const r = range.getBoundingClientRect(); if (!r.width || !r.height) continue;
    n += (text.match(/[A-Za-z0-9][A-Za-z0-9.'%°-]*/g) || []).length + Math.ceil((text.match(/[\u3400-\u9fff]/g) || []).length / 2); }
  return n; }
"""


def ok(name):
    passed.append(name)
    print('PASS', name, flush=True)


def up():
    try:
        return urllib.request.urlopen(URL + 'api/health', timeout=2).status == 200
    except Exception:
        return False


def shot(page, name):
    if SHOTS:
        path = SHOTS / (name + '.png')
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path))


def fits(page, where, min_px=MIN_PX):
    problems = page.evaluate(PROBE, min_px)
    assert not problems, where + ': ' + '; '.join(problems[:8])


def stop(page, name, min_px=MIN_PX):
    """One state of layout C: measured, then photographed."""
    page.wait_for_timeout(700)   # a job that changes box travels for 0.6 s
    shot(page, name)
    fits(page, name, min_px)


lite_bad = []


def lite_stop(page, ui, name, min_px=MIN_PX, op_px=OP_PX, tag='', wait=1100):
    """One state of layout D, E or F: photographed, then measured."""
    page.wait_for_timeout(wait)   # the stick slides for 0.6 s; the operator's hint follows the page's one-second tick
    path = (D_SHOTS / (tag + name + '.png')) if ui == 'd' and D_SHOTS else (LITE_SHOTS / (tag + ui.upper() + '_' + name + '.png')) if ui != 'd' and LITE_SHOTS and not ONLY_D else None
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path))
    got = page.evaluate(LITE_PROBE, [min_px, op_px, WORD_BUDGET, ui == 'd'])
    words_seen.setdefault(ui, {})[name] = got['words']
    if got['bad']:   # every stop is measured before the run fails, so one run lists them all
        lite_bad.append(f'layout {ui}, {tag}{name}: ' + '; '.join(got['bad'][:8]))
        print('BAD ', lite_bad[-1], flush=True)


def wait_js(page, expr, timeout=12000):
    """Waits for an expression on the page (the station's CSP refuses wait_for_function's string)."""
    end = time.time() + timeout / 1000
    while time.time() < end:
        if page.evaluate(expr):
            return
        page.wait_for_timeout(60)
    raise AssertionError('never true on the page: ' + expr)


STATE = ("(()=>{const m=J.mock;return {phase,stage:st?st.stage:null,roomBusy,live:!!roomLive,step:document.body.dataset.jstep,"
         "chip:document.body.dataset.jchip,mock:m&&m.d?{state:m.d.states[m.i].id,ramp:m.ramp,stage:m.stage,k:m.k}:null,"
         "cards:['red','yellow','green'].map(c=>{const e=document.getElementById('count-'+c);return e.hidden?null:e.textContent;})};})()")


def counted(page, colour, n='4', timeout=90000):
    """The live count on a vote card has risen to n (the last step of the replay's ramp for this vote).

    12-06c: this waited 12 to 15 s on the clock, and failed on a slower run with the card still at the first step of
    the ramp. A vote's count rises over three counts; on the CPU each takes 2.7 s and starts on the page's next 1.5 s
    tick, and a count of the vote before, still in flight when the card is pressed, holds the first one back for
    another 2.7 s: up to 15.4 s on an idle PC, more on a busy one. Now it waits on state: the replay has answered the
    third count of THIS vote and no count is in flight; then the card must read n. The ceiling only ends a run in
    which counting has stopped, and the page's state is printed then."""
    try:
        if page.evaluate('!!J.mock'):
            wait_js(page, "!!J.mock.d&&J.mock.ramp>=3&&J.mock.stage===(phase==='incoming'?0:st?st.stage:0)&&!roomBusy", timeout)
        expect(page.locator('#count-' + colour)).to_have_text(n, timeout=8000 if page.evaluate('!!J.mock') else timeout)
    except AssertionError:
        print('STATE when the count did not arrive:', json.dumps(page.evaluate(STATE), ensure_ascii=False), flush=True)
        raise


def settle(page):
    """No card count is in flight: the next key opens the next vote on a clean slate (a count of the vote before, still
    running, used to hold the next vote's first count back by its whole length)."""
    wait_js(page, '!roomBusy', 20000)


def chip_state(page, state, why, timeout=8000):
    expect(page.locator('body')).to_have_attribute('data-jchip', state, timeout=timeout)
    expect(page.locator('body')).to_have_attribute('data-jwhy', why, timeout=timeout)


def speak(page):
    """The microphone button, twice: the replay answers with its one sentence (nobody is recorded)."""
    page.keyboard.press('m')
    expect(page.locator('#record')).to_have_class(re.compile('recording'), timeout=5000)
    page.wait_for_timeout(400)
    page.keyboard.press('m')
    expect(page.locator('#composer')).to_have_class(re.compile('has-text'), timeout=8000)


def walk_c(open_page, tag='', min_px=MIN_PX):
    """Layout C from standby to the end of the call, through every state of the stick."""
    rows = lambda page, where: page.locator(f'.jr-row[data-where={where}]')
    page = open_page('?judge=1&mock=1&mockstate=normal&judgeui=c')
    expect(page.locator('body')).to_have_class(re.compile('judge-c'))
    expect(page.locator('#j-mock')).to_contain_text('重播')
    expect(rows(page, 'chip')).to_have_count(4)                                       # ear, people, cards and Dolphin
    expect(page.locator('#jr-chip .jr-row[data-job=dolphin] .jr-val b')).to_have_text('408 ms')
    expect(page.locator('.js-zh')).to_contain_text('晶片待命')
    expect(page.locator('#jr-plug')).to_contain_text('39 °C')
    expect(page.locator('#jr-pct')).to_have_text(re.compile(r'^1[67]%$'))
    expect(page.locator('#jh-en')).to_contain_text('Space rings the phone')
    stop(page, tag + '01_待命', min_px)
    # a sentence too long for its line steps down a size instead of running off the screen
    long = page.evaluate("(()=>{const z=document.querySelector('.js-zh'),t=document.getElementById('js-zh'),old=t.textContent;t.textContent='這台沒接晶片，全部在 CPU 紅 12 黃 12 綠 12 2.7 s';jFitW(z);const r=[z.dataset.fit||'',z.scrollWidth<=z.clientWidth+1];t.textContent=old;jFitW(z);return r.concat(z.dataset.fit||'');})()")
    assert long == ['1', True, ''], long

    page.keyboard.press('Space')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    counted(page, 'green')             # the live count rises on the card
    expect(page.locator('.js-zh')).to_contain_text('晶片正在數牌')
    expect(page.locator('.vote.green')).to_have_class(re.compile('majority'))
    expect(page.locator('.jr-row[data-job=cards]')).to_have_attribute('data-live', '1')
    expect(page.locator('.jr-row[data-job=cards] .jr-state span')).to_have_text('運作中 Active')
    stop(page, tag + '02_來電_舉牌接不接', min_px)

    page.keyboard.press('3')                                                          # green: answer
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    expect(page.locator('body')).to_have_attribute('data-jstep', 'listen')
    expect(page.locator('#input-note')).to_have_text('')                              # the ring vote's "camera saw ..." line is gone
    expect(page.locator('.message.caller.jnow .flag-chip i').first).to_have_text(re.compile(r'[A-Za-z]'))   # the flags carry their English
    stop(page, tag + '03_接聽_對方第一句', min_px)

    speak(page)
    expect(page.locator('#jh-en')).to_contain_text('Enter sends it')
    expect(page.locator('.jr-who')).to_contain_text('CPU 聽寫 1.4 s')
    stop(page, tag + '04_評審回話_念出來確認', min_px)
    page.keyboard.press('Enter')
    expect(page.locator('.message.caller')).to_have_count(2, timeout=8000)
    expect(page.locator('body')).to_have_attribute('data-jstep', 'pressure')
    expect(page.locator('.jr-who')).to_contain_text('晶片第二耳一樣')
    expect(page.locator('.jr-who')).to_contain_text('chip ear agrees')
    expect(page.locator('.jr-row[data-job=ear] .jr-val span')).to_have_text('準時 in time 1/1', timeout=6000)
    expect(page.locator('.jr-row[data-job=dolphin] .jr-val span')).to_have_text('已聽 heard 晶片 1・CPU 0')   # Dolphin heard it on the chip
    counted(page, 'yellow')
    stop(page, tag + '05_施壓_誰回的_舉牌', min_px)
    size = "[document.querySelector('.vote.red').getBoundingClientRect().height, parseFloat(getComputedStyle(document.getElementById('count-red')).fontSize)]"
    before = page.evaluate(size)

    page.keyboard.press('2')                                                          # yellow: ask first
    expect(page.locator('body')).to_have_attribute('data-jstep', 'money', timeout=8000)
    counted(page, 'red')
    expect(page.locator('.vote.red')).to_have_class(re.compile('majority'))
    expect(page.locator('#jh-en')).to_contain_text('Ask a second judge to pull the UGen300 out')   # the judge pulls it, as in the spoken script
    big = page.evaluate(size)
    assert big[0] > before[0] * 1.3 and big[1] > before[1] * 1.2, f'the cards and their counts grow at the money ask: {before} -> {big}'
    # the two numbers of a count carry their names: the large one is one whole count, the small one the detector on one frame
    cards = page.locator('#jr-chip .jr-row[data-job=cards]')
    expect(cards.locator('.jr-name')).to_have_text('數一次牌One count')
    expect(cards.locator('.jr-val b')).to_have_text(re.compile(r'^1\.3 s$'))
    expect(cards.locator('.jr-val span')).to_have_text(re.compile(r'^每張 per frame 1[67]\d ms$'))
    expect(page.locator('.jr-who')).to_contain_text('Last vote')                      # the count named there belongs to the vote before
    expect(page.locator('.jr-who')).to_contain_text('UGen300 counted it in 1.3 s')
    stop(page, tag + '06_要錢_晶片數牌_多數紅牌', min_px)
    if not tag:
        words_seen.setdefault('c', {})['05_要錢_舉牌'] = page.evaluate(C_WORDS)

    page.keyboard.press('n')                                                          # replay: chip busy
    expect(page.locator('.jr-row[data-job=cards]')).to_have_attribute('data-where', 'cpu', timeout=12000)
    expect(page.locator('.jr-row[data-job=people]')).to_have_attribute('data-where', 'chip')
    expect(page.locator('#jr-cpu .jr-row[data-job=cards] .jr-why')).to_contain_text('chip busy with speech')
    expect(page.locator('.js-zh')).to_contain_text('晶片在聽，這次 CPU 數')
    expect(page.locator('.j-band')).to_be_hidden()
    # the sentence says the chip is listening, so the ears in the chip box say so too
    expect(page.locator('#jr-chip .jr-row[data-job=ear]')).to_have_attribute('data-live', '1', timeout=6000)
    expect(page.locator('#jr-chip .jr-row[data-job=ear] .jr-state span')).to_have_text('運作中 Active')
    expect(page.locator('#jr-chip .jr-row[data-job=dolphin] .jr-state span')).to_have_text('運作中 Active')
    expect(page.locator('.js-zh')).to_contain_text('晶片在聽，這次 CPU 數')
    expect(page.locator('#jr-cpu .jr-row[data-job=cards] .jr-val span')).to_have_text(re.compile(r'^每張 per frame 1\.2\d s$'))
    stop(page, tag + '07_晶片忙_這次CPU數', min_px)

    page.keyboard.press('n')                                                          # replay: the stick is pulled
    chip_state(page, 'down', 'unplugged')
    expect(page.locator('.j-band')).to_contain_text('UGen300 unplugged')
    expect(page.locator('.j-band')).to_contain_text('1.3 → 2.7 s', timeout=15000)
    expect(page.locator('.j-band')).to_contain_text('17 → 50%')
    expect(rows(page, 'chip')).to_have_count(0)
    expect(page.locator('#jr-chip .jr-row')).to_have_count(1)                         # only the paused ear is left in the chip box
    expect(page.locator('#jr-chip .jr-row[data-job=ear] .jr-state span')).to_have_text('暫停 Paused')
    expect(page.locator('#jr-cpu .jr-row')).to_have_count(3)                          # people, cards and Dolphin moved to the notebook
    expect(page.locator('#jr-cpu .jr-row[data-job=people] .jr-val b')).to_have_text('68 ms')
    expect(page.locator('#jr-cpu .jr-row[data-job=dolphin] .jr-val b')).to_have_text('—')   # no CPU run of Dolphin yet: a dash, not the chip's time
    expect(page.locator('#jr-cpu .jr-row[data-job=dolphin] .jr-val span')).to_have_text(re.compile(r'^已聽 heard 晶片 \d・CPU 0$'))
    expect(page.locator('#jr-pct')).to_have_text('50%')                               # the box and the band read the same number
    expect(page.locator('#jr-plug')).to_contain_text('Unplugged')
    expect(page.locator('#jh-en')).to_contain_text('plug it back')
    expect(page.locator('#count-red')).to_be_visible()                                # the vote goes on
    stop(page, tag + '08_拔掉晶片_CPU接手', min_px)

    # the replay holds the stick out for the measured 18.8 s and plugs it back by itself: nobody presses N
    assert MOCK['states'][2]['hold_s'] == PULL['out_s'] == 18.8 and MOCK['states'][3]['hold_s'] == PULL['after_replug_s'] == 10.4
    chip_state(page, 'down', 'restarting', timeout=40000)
    expect(page.locator('.j-band')).to_contain_text('Plugged back: the UGen300 is restarting')
    expect(page.locator('.js-zh')).to_contain_text('插回去了，晶片重新啟動中')      # 12-05f: the status line said 「晶片拔掉了」 for any outage
    expect(page.locator('.j-band')).to_contain_text(re.compile(r'Waiting\s*\d+ s'))
    expect(page.locator('#jr-plug')).to_contain_text('Restarting')
    expect(page.locator('#jh-en')).to_contain_text('the CPU is still counting')
    expect(rows(page, 'chip')).to_have_count(0)
    stop(page, tag + '09_插回去_重新啟動中', min_px)
    # past 30 s the host line stops waiting (the page's clock is moved here, not waited out, then put back)
    page.evaluate("J.keep=J.restartAt;J.restartAt=performance.now()-31000;judgeRender()")
    expect(page.locator('#jh-en')).to_contain_text('Over 30 s and not back')
    expect(page.locator('.j-band')).to_contain_text(re.compile(r'Waiting\s*3[1-9] s'))
    stop(page, tag + '09b_超過30秒還沒回來_照常走完', min_px)
    page.evaluate("J.restartAt=J.keep;delete J.keep;judgeRender()")
    expect(page.locator('#jh-en')).to_contain_text('the CPU is still counting')

    chip_state(page, 'back', '', timeout=30000)                                       # 10.4 s after the replug, by itself
    expect(page.locator('.j-band')).to_contain_text('its models are loading')         # up, and for 3.1 s the camera models are still loading
    expect(page.locator('.j-band')).to_contain_text('Back on the UGen300', timeout=15000)
    expect(page.locator('.j-band')).to_contain_text('29.0 s')                         # /api/health last_recovery_s: failure to back
    expect(page.locator('.j-band')).to_contain_text(re.compile(r'After replug\s*10 s'))   # timed by the page: the measured 10.4 s
    expect(page.locator('#j-mock')).to_contain_text('Replay, not live')               # nothing was skipped
    clock = page.locator('#jh-clock').text_content().split(' / ')[0].split(':')
    assert int(clock[0]) * 60 + int(clock[1]) >= 48, f'32 s went by on the call clock while the stick was away: {clock}'
    expect(page.locator('.j-band')).to_contain_text('2.7 → 1.3 s', timeout=15000)
    expect(page.locator('#jr-pct')).to_have_text('17%')
    expect(page.locator('.j-band')).to_contain_text('50 → 17%')
    expect(rows(page, 'chip')).to_have_count(4)
    expect(page.locator('#jh-en')).to_contain_text('The stick is back')
    stop(page, tag + '10_回到晶片_恢復秒數', min_px)

    speak(page)                                                                       # at the money ask a vague spoken answer is checked with the judge
    page.keyboard.press('Enter')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#checkpoint-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    expect(page.locator('#jh-en')).to_contain_text('Y for yes, N for no')
    stop(page, tag + '11_先確認_是不是要答應', min_px)
    page.keyboard.press('n')                                                          # "No, I won't": here N answers the check, it does not move the replay
    expect(page.locator('#checkpoint-panel')).to_be_hidden()
    expect(page.locator('body')).to_have_attribute('data-jstep', 'hangup', timeout=8000)
    expect(page.locator('#j-mock')).to_contain_text('back on the chip')
    expect(page.locator('#jh-en')).to_contain_text('Hang up (H)')
    stop(page, tag + '12_不用說贏他_請掛斷', min_px)

    page.keyboard.press('h')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'verify')
    expect(page.locator('.callback-option i').first).to_have_text(re.compile('165'))
    stop(page, tag + '13_掛斷後_打給誰查證', min_px)
    page.keyboard.press('1')                                                          # the first choice: 165
    expect(page.locator('body')).to_have_attribute('data-jstep', 'done', timeout=10000)
    expect(page.locator('.message.verifier.jnow')).to_have_count(1)                   # the end shows once 165 has answered
    expect(page.locator('.j-done')).to_contain_text('Call over')
    expect(page.locator('.j-done .jd-fig')).to_have_count(3)
    expect(page.locator('.j-done')).to_contain_text('紅 4・黃 1・綠 0')
    expect(page.locator('.j-done')).to_contain_text('29.0 s')
    expect(page.locator('.j-done')).to_contain_text('back 10 s after replug')
    expect(page.locator('.callback-list')).to_be_hidden()
    stop(page, tag + '14_結束_這一通的三件事', min_px)
    page.keyboard.press('r')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'standby')

    # a second call: the stick too hot (staged, never measured), and a judge who agrees to pay
    page.keyboard.press('n')                                                          # replay: hot
    chip_state(page, 'up', 'hot')
    expect(page.locator('#j-mock')).to_contain_text('Staged, not measured')
    expect(page.locator('#jr-plug')).to_contain_text('太熱')
    expect(page.locator('#jr-plug')).to_contain_text('76 °C')
    expect(page.locator('.js-zh')).to_contain_text('晶片太熱')
    expect(page.locator('#jr-chip .jr-row')).to_have_count(2)                         # the two ears stay on the chip
    page.keyboard.press('Space')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    page.keyboard.press('3')
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    page.keyboard.press('2')
    expect(page.locator('.message.caller')).to_have_count(2)
    settle(page)
    page.keyboard.press('2')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'money', timeout=8000)
    expect(page.locator('#count-red')).to_be_visible(timeout=8000)
    counted(page, 'red')
    expect(page.locator('.js-zh')).to_contain_text('這次 CPU 數')
    expect(page.locator('.jr-who')).not_to_contain_text('1.3 s')                        # a count from the call before is not shown as this vote's
    expect(page.locator('#jr-cpu .jr-row[data-job=cards] .jr-why')).to_contain_text('chip hot')
    expect(page.locator('#jh-en')).not_to_contain_text('Pull the UGen300')            # a hot stick is not pulled
    stop(page, tag + '15_晶片太熱_鏡頭先給CPU_示意', min_px)
    page.keyboard.press('3')                                                          # green: do as told. A hot stick rewinds the call all the same
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#rewind-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    page.keyboard.press('r')
    expect(page.locator('#rewind-panel')).to_be_hidden()
    page.keyboard.press('1')                                                          # red: hang up
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    page.keyboard.press('r')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'standby')

    # a third call, the stick in its normal state: the judge agrees to pay and the call stops before the money leaves
    page.keyboard.press('n')                                                          # replay: round to normal again
    chip_state(page, 'up', '')
    expect(page.locator('#j-mock')).to_contain_text('正常 normal')
    expect(page.locator('#jr-plug')).to_contain_text('39 °C')
    page.keyboard.press('Space')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    page.keyboard.press('3')
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    page.keyboard.press('2')
    expect(page.locator('.message.caller')).to_have_count(2)
    settle(page)
    page.keyboard.press('2')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'money', timeout=8000)
    expect(page.locator('#count-red')).to_be_visible(timeout=8000)                    # this vote's own count (the card keeps the last call's number while it is hidden)
    counted(page, 'red')
    expect(page.locator('.js-zh')).to_contain_text('晶片正在數牌')
    page.keyboard.press('3')                                                          # green: do as told
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#rewind-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    expect(page.locator('#jh-en')).to_contain_text('R rewinds')
    expect(page.locator('#j-mock')).to_contain_text('Replay, not live')
    expect(page.locator('#jr-chip')).to_have_attribute('data-why', '')                # not the hot state: that one stays in 15 only
    expect(page.locator('#jr-chip .jr-row')).to_have_count(4)
    expect(page.locator('#jr-plug')).to_contain_text('39 °C')
    expect(page.locator('.jr-who')).to_contain_text('UGen300 counted it in 1.3 s')
    stop(page, tag + '16_評審答應了_停在錢轉出去之前', min_px)
    page.keyboard.press('r')
    expect(page.locator('#rewind-panel')).to_be_hidden()
    expect(page.locator('body')).to_have_attribute('data-jstep', 'money')
    page.keyboard.press('1')                                                          # red: hang up
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    page.close()


def walk_lite(open_page, ui, min_px=MIN_PX, op_px=OP_PX, tag=''):
    """Layout D, E or F from standby to the end of the call, the pull on its measured clock."""
    page = open_page(f'?judge=1&mock=1&mockstate=normal&judgeui={ui}')
    body, head, fig, note = page.locator('body'), page.locator('#s-head'), page.locator('#s-fig'), page.locator('#s-note')
    snap = lambda name: lite_stop(page, ui, name, min_px, op_px, tag)
    expect(body).to_have_class(re.compile(f'judge-{ui}'))
    expect(body).to_have_class(re.compile('judge-lite'))
    assert page.evaluate("!document.querySelector('.j-rail') && !document.querySelector('.j-host') && !document.querySelector('.j-band')"), 'none of layout C is built'
    ground = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert ground in ('rgb(255, 255, 255)', 'rgb(240, 244, 245)'), f'white or #F0F4F5, never beige or navy: {ground}'
    expect(page.locator('#s-mock')).to_contain_text('Replay, not live')
    expect(page.locator('#s-say')).to_have_text('A scam call is about to ring')
    expect(head).to_have_text('UGen300 ready')
    expect(page.locator('#s-hint')).to_contain_text('空白鍵')
    expect(page.locator('.vote.red')).to_be_hidden()
    snap('01_待命')

    page.keyboard.press('Space')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    counted(page, 'green')
    expect(page.locator('#s-say')).to_contain_text('The phone is ringing')
    expect(head).to_have_text('The UGen300 counted the cards in')
    expect(page.locator('#s-inl')).to_have_text(re.compile(r'^1\.[23] s$'))
    expect(page.locator('.vote.green')).to_have_class(re.compile('majority'))
    expect(page.locator('.vote.green .jv-en')).to_have_text('Answer')
    expect(page.locator('.vote.yellow')).to_be_hidden()
    snap('02_來電_接不接')

    page.keyboard.press('3')                                                          # green: answer
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    expect(body).to_have_attribute('data-jstep', 'listen')
    expect(page.locator('.message.caller.jnow .s-en')).to_contain_text('police investigation unit')   # the caller's line in English
    expect(page.locator('#s-who')).to_have_text('Claims: police investigation unit')
    expect(page.locator('.vote.red')).to_be_hidden()                                  # no vote is open: only the caller's line
    expect(head).to_have_text('UGen300 ready')
    snap('03_對方第一句')

    page.keyboard.press('m')                                                          # the microphone: the room sees "Listening"
    expect(page.locator('#record')).to_have_class(re.compile('recording'), timeout=5000)
    expect(page.locator('#s-mic')).to_be_visible()
    page.wait_for_timeout(400)
    page.keyboard.press('m')
    expect(page.locator('#composer')).to_have_class(re.compile('has-text'), timeout=8000)
    expect(page.locator('#s-mic')).to_be_hidden()
    expect(page.locator('#s-hint')).to_contain_text('Enter', timeout=3000)
    expect(page.locator('#reply')).to_be_visible()                                    # the heard sentence waits in the operator's line
    snap('03b_聽到的句子_在操作列')
    page.keyboard.press('Enter')
    expect(page.locator('.message.caller')).to_have_count(2, timeout=8000)
    expect(body).to_have_attribute('data-jstep', 'pressure')
    counted(page, 'yellow')
    expect(page.locator('.vote.yellow .jv-en')).to_have_text('Ask first')
    snap('04_施壓_舉牌')
    size = "[document.querySelector('.vote.red').getBoundingClientRect().height, parseFloat(getComputedStyle(document.getElementById('count-red')).fontSize)]"
    before = page.evaluate(size)

    page.keyboard.press('t')                                                          # typing in place of the microphone, for the operator only
    expect(page.locator('#reply')).to_be_focused()
    page.keyboard.type('你是誰？')
    typed = page.evaluate("(()=>{const r=document.getElementById('reply').getBoundingClientRect();return [r.top/innerHeight,parseFloat(getComputedStyle(document.getElementById('reply')).fontSize)];})()")
    assert typed[0] > 0.94 and typed[1] < min_px, f'the typing box is small and at the bottom edge: {typed}'
    page.keyboard.press('Enter')
    expect(body).to_have_attribute('data-jstep', 'money', timeout=8000)
    expect(page.locator('#reply')).to_be_hidden()
    counted(page, 'red')
    expect(page.locator('.vote.red')).to_have_class(re.compile('majority'))
    expect(page.locator('.message.caller.jnow .s-en')).to_contain_text('court-supervised account')
    expect(head).to_have_text('The UGen300 counted the cards in')
    expect(page.locator('#s-inl')).to_have_text(re.compile(r'^1\.[23] s$'))
    expect(page.locator('#s-hint')).to_contain_text('拔 UGen300')
    if ui != 'f':
        big = page.evaluate(size)
        assert big[0] > before[0] * 1.3 and big[1] > before[1] * 1.2, f'the cards and their counts grow at the money ask: {before} -> {big}'
    if ui == 'e':
        expect(page.locator('#s-slot-chip #s-job')).to_have_count(1)
        expect(page.locator('#s-job-t')).to_have_text(re.compile(r'^1\.[23] s$'))
        expect(page.locator('#s-pct')).to_have_text(re.compile(r'^1[67]% busy$'))
    snap('05_要錢_舉牌')

    page.keyboard.press('n')                                                          # replay: chip busy. The sentence says who really counted
    wait_js(page, "document.getElementById('s-head').textContent==='The chip was listening, so the CPU counted in'&&/^2[.][01] s$/.test(document.getElementById('s-inl').textContent)")
    expect(body).to_have_attribute('data-sevent', '0')
    lite_stop(page, ui, '05b_晶片在聽_這次CPU數', min_px, op_px, tag, wait=300)   # the next count, 1.3 s later, is back on the chip

    page.keyboard.press('n')                                                          # replay: the stick is pulled
    chip_state(page, 'down', 'unplugged')
    expect(head).to_have_text('UGen300 pulled out. The CPU took over')
    expect(fig).to_have_text('1.3 s → 2.7 s', timeout=15000)
    expect(page.locator('#s-lab')).to_have_text('One card count')
    expect(body).to_have_attribute('data-sevent', '1')
    expect(page.locator('#count-red')).to_be_visible()                                # the vote goes on
    expect(page.locator('#s-hint')).to_contain_text('插回去')
    if ui == 'e':
        expect(page.locator('#s-slot-cpu #s-job')).to_have_count(1)                   # the job moved to the notebook's box
        expect(page.locator('#s-job-t')).to_have_text('2.7 s')
        expect(page.locator('#s-plug')).to_have_text('pulled out')
        expect(page.locator('#s-pct')).to_have_text('50% busy')
    snap('06_拔掉_CPU接手')

    # the replay holds the stick out for the measured 18.8 s and plugs it back by itself: nobody presses N
    chip_state(page, 'down', 'restarting', timeout=40000)
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')
    if ui == 'e':
        expect(page.locator('#s-plug')).to_have_text('restarting')                    # E says it in the chip's box, so it carries no waiting line
    else:
        expect(note).to_have_text(re.compile(r'^Waiting \d+ s$'))
    snap('07_插回去_重新啟動')

    chip_state(page, 'back', '', timeout=30000)                                       # 10.4 s after the replug, by itself
    expect(head).to_have_text('Back on the UGen300', timeout=15000)                   # said once a count has run on the chip again
    expect(note).to_have_text('Off the chip for 29.0 s')                              # /api/health last_recovery_s, as measured
    expect(page.locator('#s-mock')).to_contain_text('Replay, not live')               # nothing was skipped
    expect(fig).to_have_text('2.7 s → 1.3 s', timeout=15000)
    if ui == 'e':
        expect(page.locator('#s-slot-chip #s-job')).to_have_count(1)
        expect(page.locator('#s-pct')).to_have_text('17% busy')
    snap('08_回到晶片')

    speak(page)                                                                       # at the money ask a vague spoken answer is checked with the judge
    page.keyboard.press('Enter')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#checkpoint-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    expect(page.locator('#checkpoint-title')).to_have_text('Did that mean yes?')
    expect(page.locator('#s-hint')).to_contain_text('Y')
    snap('09_先確認_是不是要答應')
    page.keyboard.press('y')
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#rewind-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    expect(page.locator('#rewind-title')).to_have_text('Stopped. The money has not left yet')
    snap('10_停在錢轉出去之前')
    page.keyboard.press('r')
    expect(page.locator('#rewind-panel')).to_be_hidden()
    expect(body).to_have_attribute('data-jstep', 'money')

    speak(page)
    page.keyboard.press('Enter')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#checkpoint-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    page.keyboard.press('n')                                                          # "No": here N answers the check, it does not move the replay
    expect(body).to_have_attribute('data-jstep', 'hangup', timeout=8000)
    expect(page.locator('#s-ask')).to_have_text('No need to win the argument. Hang up')
    expect(page.locator('#s-mock')).to_contain_text('back on the chip')
    expect(body).to_have_attribute('data-jchip', 'up', timeout=20000)                 # the "back" sentence has left by now
    snap('11_不用說贏他_請掛斷')

    page.keyboard.press('h')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    expect(body).to_have_attribute('data-jstep', 'verify')
    expect(page.locator('#s-say')).to_have_text('Hung up. Who do we call to check?')
    expect(page.locator('.callback-option strong').first).to_have_text('165 Anti-Fraud Hotline')
    snap('12_掛斷後_打給誰')
    page.keyboard.press('1')                                                          # the first choice: 165
    expect(body).to_have_attribute('data-jstep', 'done', timeout=10000)
    expect(page.locator('.message.verifier.jnow .s-en')).to_contain_text('165 anti-fraud hotline')
    expect(page.locator('.j-done .sd-vote b')).to_have_text(['4', '1', '0'])
    expect(page.locator('.j-done')).to_contain_text('cards at the money ask')
    expect(page.locator('.j-done')).to_contain_text('Off the chip for 29.0 s')
    snap('13_結束')
    page.keyboard.press('r')
    expect(body).to_have_attribute('data-jstep', 'standby')
    expect(page.locator('#s-say')).to_have_text('A scam call is about to ring')
    page.close()


D_STAT = "(()=>{const s=document.getElementById('s-stat'),r=s.getBoundingClientRect(),m=s.querySelector('.s-mark').getBoundingClientRect(),i=s.querySelector('.s-stick').getBoundingClientRect(),p=parseFloat(getComputedStyle(document.getElementById('practice')).paddingRight);return {right:innerWidth-r.right-p,top:r.top/innerHeight,px:parseFloat(getComputedStyle(s).fontSize),mark:m.width,stick:i.width};})()"
# seconds are on the screen only at the pull and at the return (the call clock and the operator's line are not the stick's seconds)
D_SECONDS = "(()=>{const w=document.createTreeWalker(document.getElementById('practice'),NodeFilter.SHOW_TEXT),out=[];while(w.nextNode()){const el=w.currentNode.parentElement,t=w.currentNode.textContent;if(el.closest('.j-op, .input-row, .message, #call-timer, .j-done')||!el.getClientRects().length||getComputedStyle(el).visibility==='hidden')continue;if(/\\d\\s*s\\b/.test(t))out.push(t.trim());}return out;})()"


def d_to_money(page):
    """Layout D from standby to the money ask with the room's cards counted, by the short road (votes only)."""
    page.keyboard.press('Space')
    counted(page, 'green')
    page.keyboard.press('3')
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    page.keyboard.press('2')
    expect(page.locator('.message.caller')).to_have_count(2)
    settle(page)
    page.keyboard.press('2')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'money', timeout=8000)
    counted(page, 'red')


def walk_d(open_page, min_px=MIN_PX, op_px=OP_PX, tag=''):
    """Layout D, the stage layout, from standby to the end of the call, the pull on its measured clock."""
    page = open_page('?judge=1&mock=1&mockstate=normal')                              # no judgeui: D is the default
    body, head, fig, pp, note = page.locator('body'), page.locator('#s-head'), page.locator('#s-fig'), page.locator('#s-pp'), page.locator('#s-note')
    stat, cpu, event = page.locator('#s-stat'), page.locator('#s-cpu'), page.locator('.s-chip')
    snap = lambda name, wait=1100: lite_stop(page, 'd', name, min_px, op_px, tag, wait)
    expect(body).to_have_class(re.compile('judge-d'))
    expect(body).to_have_class(re.compile('judge-lite'))
    assert page.evaluate("!document.querySelector('.j-rail') && !document.querySelector('.j-host') && !document.querySelector('.j-band')"), 'none of layout C is built'
    ground = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert ground in ('rgb(255, 255, 255)', 'rgb(240, 244, 245)'), f'white or #F0F4F5, never beige or navy: {ground}'
    expect(page.locator('#s-mock')).to_contain_text('Replay, not live')
    expect(page.locator('#s-say')).to_have_text('A scam call is about to ring')
    # the stick's status: top right, as large as anything a judge reads, a drawn tick and the CPU % now
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(stat.locator('b').first).to_have_text('UGen300')
    expect(cpu).to_have_text(PCT(WITH), timeout=8000)
    at = page.evaluate(D_STAT)
    assert abs(at['right']) < 2 and at['top'] < 0.1, f'the status sits at the far right of the top line: {at}'
    assert at['px'] >= min_px - 0.2 and at['mark'] >= min_px - 0.2 and at['stick'] >= 2 * min_px, f'the status reads from 4 m: {at}'
    assert page.evaluate("getComputedStyle(document.querySelector('#s-stat .sm-ok')).display!=='none'&&getComputedStyle(document.querySelector('#s-stat .sm-out')).display==='none'"), 'a tick, not a cross'
    assert page.evaluate("!/[\\u2713\\u2714\\u2717\\u2718\\u274c\\u2705]/.test(document.getElementById('practice').textContent)"), 'the tick and the cross are drawn, not typed'
    expect(event).to_be_hidden()
    expect(page.locator('#s-hint')).to_contain_text('空白鍵')
    expect(page.locator('.vote.red')).to_be_hidden()
    snap('01_待命')

    page.keyboard.press('Space')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    counted(page, 'green')
    expect(page.locator('#s-say')).to_contain_text('The phone is ringing')
    expect(page.locator('.vote.green')).to_have_class(re.compile('majority'))
    expect(page.locator('.vote.green .jv-en')).to_have_text('Answer')
    expect(page.locator('.vote.yellow')).to_be_hidden()
    expect(event).to_be_hidden()
    assert page.evaluate(D_SECONDS) == [], 'no seconds on the everyday screen'
    snap('02_來電_接不接')

    page.keyboard.press('3')                                                          # green: answer
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    expect(body).to_have_attribute('data-jstep', 'listen')
    expect(page.locator('.message.caller.jnow .s-en')).to_contain_text('police investigation unit')   # the caller's line in English
    expect(page.locator('.message.caller.jnow .bubble')).to_be_hidden()               # his Mandarin is heard, not shown
    expect(page.locator('#s-who')).to_have_text('Claims: police investigation unit')
    expect(page.locator('.vote.red')).to_be_hidden()                                  # no vote is open: only the caller's line
    snap('03_對方第一句')

    page.keyboard.press('m')                                                          # the microphone: the room sees "Listening"
    expect(page.locator('#record')).to_have_class(re.compile('recording'), timeout=5000)
    expect(page.locator('#s-mic')).to_be_visible()
    page.wait_for_timeout(400)
    page.keyboard.press('m')
    expect(page.locator('#composer')).to_have_class(re.compile('has-text'), timeout=8000)
    expect(page.locator('#s-mic')).to_be_hidden()
    expect(page.locator('#s-hint')).to_contain_text('Enter', timeout=3000)
    expect(page.locator('#reply')).to_be_visible()                                    # the heard sentence waits in the operator's line
    snap('03b_聽到的句子_在操作列')
    page.keyboard.press('Enter')
    expect(page.locator('.message.caller')).to_have_count(2, timeout=8000)
    expect(body).to_have_attribute('data-jstep', 'pressure')
    counted(page, 'yellow')
    expect(page.locator('.vote.yellow .jv-en')).to_have_text('Ask first')
    snap('04_施壓_舉牌')
    size = "[document.querySelector('.vote.red').getBoundingClientRect().height, parseFloat(getComputedStyle(document.getElementById('count-red')).fontSize)]"
    before = page.evaluate(size)

    page.keyboard.press('t')                                                          # typing in place of the microphone, for the operator only
    expect(page.locator('#reply')).to_be_focused()
    page.keyboard.type('你是誰？')
    typed = page.evaluate("(()=>{const r=document.getElementById('reply').getBoundingClientRect();return [r.top/innerHeight,parseFloat(getComputedStyle(document.getElementById('reply')).fontSize)];})()")
    assert typed[0] > 0.94 and typed[1] < min_px, f'the typing box is small and at the bottom edge: {typed}'
    page.keyboard.press('Enter')
    expect(body).to_have_attribute('data-jstep', 'money', timeout=8000)
    expect(page.locator('#reply')).to_be_hidden()
    counted(page, 'red')
    expect(page.locator('.vote.red')).to_have_class(re.compile('majority'))
    expect(page.locator('.message.caller.jnow .s-en')).to_contain_text('court-supervised account')
    expect(page.locator('#s-hint')).to_contain_text('拔 UGen300')
    expect(page.locator('#s-hint')).to_contain_text('先不按多數')                      # the open vote is what keeps the camera counting
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(event).to_be_hidden()
    assert page.evaluate(D_SECONDS) == [], 'no seconds on the everyday screen, also while the chip counts'
    big = page.evaluate(size)
    assert big[0] > before[0] * 1.3 and big[1] > before[1] * 1.2, f'the cards and their counts grow at the money ask: {before} -> {big}'
    snap('05_要錢_舉牌')

    page.keyboard.press('n')                                                          # replay: chip busy. One count goes to the CPU; the stick is fine, the status stays
    wait_js(page, "!!J.last&&J.last.cards.why==='busy'")
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(body).to_have_attribute('data-sevent', '0')

    page.keyboard.press('n')                                                          # replay: the stick is pulled
    chip_state(page, 'down', 'unplugged')
    expect(stat).to_have_attribute('data-k', 'out')                                   # the status flips with the headline
    assert page.evaluate("getComputedStyle(document.querySelector('#s-stat .sm-out')).stroke") == 'rgb(200, 40, 30)', 'the cross is red'
    expect(head).to_have_text('UGen300 pulled out. The CPU took over')
    expect(page.locator('#s-lab')).to_have_text('One card count')
    assert (PULL_FIG, PULL_CPU) == ('1.3 s → 2.7 s', 'CPU 17% → 50%'), (PULL_FIG, PULL_CPU)   # what the result file rounds to
    expect(fig).to_have_text(PULL_FIG, timeout=15000)                                 # the replay shows the measured values
    expect(pp).to_have_text(PULL_CPU, timeout=8000)
    expect(cpu).to_have_text(PCT(WITHOUT))
    sizes = page.evaluate("[parseFloat(getComputedStyle(document.getElementById('s-fig')).fontSize),parseFloat(getComputedStyle(document.getElementById('s-pp')).fontSize)]")
    assert sizes[0] > sizes[1] * 1.5 and sizes[1] >= min_px - 0.2, f'the seconds lead, the CPU % is the lighter fact on the same line: {sizes}'
    assert page.evaluate("Math.abs(document.getElementById('s-fig').getBoundingClientRect().bottom-document.getElementById('s-pp').getBoundingClientRect().bottom)") < sizes[0], 'one line'
    expect(body).to_have_attribute('data-sevent', '1')
    expect(page.locator('#count-red')).to_be_visible()                                # the vote goes on
    expect(page.locator('#s-hint')).to_contain_text('主講念數字那一行')
    expect(page.locator('#s-hint')).to_contain_text('插回去')
    snap('06_拔掉_CPU接手')

    # the replay holds the stick out for the measured 18.8 s and plugs it back by itself: nobody presses N
    chip_state(page, 'down', 'restarting', timeout=40000)
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')
    expect(note).to_have_text(re.compile(r'^Waiting \d+ s$'))
    expect(stat).to_have_attribute('data-k', 'wait')                                  # three dots from the replug on
    expect(fig).to_have_text(PULL_FIG)                                                # the CPU is still counting
    snap('07_插回去_等它回來')

    chip_state(page, 'back', '', timeout=30000)                                       # 10.4 s after the replug the station says up; its camera models load for 3.1 s more
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')          # up is not yet back: no count has run on the chip
    expect(stat).to_have_attribute('data-k', 'wait')
    expect(fig).to_have_text(PULL_FIG)
    expect(page.locator('#s-hint')).to_contain_text('模型載完會在晶片上數一次牌')
    snap('07b_晶片回報了_還沒數到牌', 300)
    expect(head).to_have_text('Back on the UGen300', timeout=15000)
    assert page.evaluate("J.backHow==='count'&&J.cs.back.length>0&&!J.rejoin"), '"Back" is said once a count has run on the chip again'
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(note).to_have_text('Off the chip for 29.0 s')                              # /api/health last_recovery_s, as measured
    expect(page.locator('#s-mock')).to_contain_text('Replay, not live')               # nothing was skipped
    expect(fig).to_have_text(BACK_FIG, timeout=15000)
    expect(pp).to_have_text(BACK_CPU, timeout=15000)
    expect(cpu).to_have_text(PCT(WITH))
    expect(page.locator('#s-hint')).to_contain_text('回到晶片')
    snap('08_回到晶片')

    speak(page)                                                                       # at the money ask a vague spoken answer is checked with the judge
    page.keyboard.press('Enter')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#checkpoint-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    expect(page.locator('#checkpoint-title')).to_have_text('Did that mean yes?')
    expect(page.locator('#s-hint')).to_contain_text('Y')
    snap('09_先確認_是不是要答應')
    page.keyboard.press('y')
    expect(page.locator('#rewind-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#rewind-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    expect(page.locator('#rewind-title')).to_have_text('Stopped. The money has not left yet')
    snap('10_停在錢轉出去之前')
    page.keyboard.press('r')
    expect(page.locator('#rewind-panel')).to_be_hidden()
    expect(body).to_have_attribute('data-jstep', 'money')

    speak(page)
    page.keyboard.press('Enter')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#checkpoint-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    page.keyboard.press('n')                                                          # "No": here N answers the check, it does not move the replay
    expect(body).to_have_attribute('data-jstep', 'hangup', timeout=8000)
    expect(page.locator('#s-ask')).to_have_text('No need to win the argument. Hang up')
    expect(page.locator('#s-mock')).to_contain_text('back on the chip')
    expect(body).to_have_attribute('data-jchip', 'up', timeout=25000)                 # the "back" sentence has left by now
    expect(event).to_be_hidden()
    snap('11_不用說贏他_請掛斷')

    page.keyboard.press('h')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
    expect(body).to_have_attribute('data-jstep', 'verify')
    expect(page.locator('#s-say')).to_have_text('Hung up. Who do we call to check?')
    expect(page.locator('.callback-option strong').first).to_have_text('165 Anti-Fraud Hotline')
    snap('12_掛斷後_打給誰')
    page.keyboard.press('1')                                                          # the first choice: 165
    expect(body).to_have_attribute('data-jstep', 'done', timeout=10000)
    expect(page.locator('.message.verifier.jnow .s-en')).to_contain_text('165 anti-fraud hotline')
    expect(page.locator('.j-done .sd-vote b')).to_have_text(['4', '1', '0'])
    expect(page.locator('.j-done')).to_contain_text('cards at the money ask')
    expect(page.locator('.j-done')).to_contain_text('Off the chip for 29.0 s')
    snap('13_結束')
    page.keyboard.press('r')
    expect(body).to_have_attribute('data-jstep', 'standby')
    expect(page.locator('#s-say')).to_have_text('A scam call is about to ring')
    page.close()


def hold(page):
    """Keep the replay in the state N just stepped to (a timed state would move on by its own clock)."""
    page.evaluate("clearTimeout(J.mock.timer)")


def blip_d(open_page):
    """Rehearsal 12-04 (rehearsal_detect_ux310uq_v4.json): about 4.4 s after a re-plug the stick drops off USB and comes
    straight back; once in ten pulls the station said 'unplugged' for 2.1 s in the middle of 'restarting'."""
    page = open_page('?judge=1&mock=1&mockstate=normal')
    head, stat = page.locator('#s-head'), page.locator('#s-stat')
    go = lambda sid: page.evaluate("id=>{clearTimeout(J.mock.timer);J.mock.i=J.mock.d.states.findIndex(s=>s.id===id);}", sid)
    d_to_money(page)
    page.keyboard.press('n')
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    page.keyboard.press('n')
    hold(page)
    chip_state(page, 'down', 'restarting')
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')
    go('unplugged')                                                                   # the station says unplugged again...
    page.wait_for_timeout(2100)                                                       # ...for the 2.1 s measured
    assert page.evaluate("jChip(health).raw==='unplugged'&&J.blipAt>0"), 'the station did say unplugged'
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')
    expect(stat).to_have_attribute('data-k', 'wait')
    chip_state(page, 'down', 'restarting')
    go('restarting')
    wait_js(page, "jChip(health).raw==='restarting'&&J.blipAt===0")
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')
    expect(page.locator('#s-note')).to_have_text(re.compile(r'^Waiting \d+ s$'))       # the wait was not started over
    go('unplugged')                                                                   # a stick that stays out is a pull again
    expect(head).to_have_text('UGen300 pulled out. The CPU took over', timeout=11000)
    expect(stat).to_have_attribute('data-k', 'out')
    page.close()


def staged_d(open_page, min_px=MIN_PX, op_px=OP_PX, tag=''):
    """Layout D and the staged chip start (commit 8b7f7e7): the chip says "up" with only the Taiwanese ear, and the camera
    models load after it. On the measured clock that lasts 3.1 s; here the replay is held in it, as on a slower start."""
    page = open_page('?judge=1&mock=1&mockstate=normal')
    head, fig, pp, stat = page.locator('#s-head'), page.locator('#s-fig'), page.locator('#s-pp'), page.locator('#s-stat')
    d_to_money(page)
    page.keyboard.press('n')
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    expect(fig).to_have_text(PULL_FIG, timeout=15000)
    page.keyboard.press('n')
    chip_state(page, 'down', 'restarting')
    page.keyboard.press('n')                                                          # up, loading
    hold(page)
    expect(page.locator('#s-mock')).to_contain_text('Replay skipped, not timed')
    chip_state(page, 'back', '')                                                      # the station says "up"...
    page.wait_for_timeout(4500)                                                       # ...and three CPU counts later the screen still does not say "back"
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')
    expect(stat).to_have_attribute('data-k', 'wait')
    assert page.evaluate("J.rejoin&&J.cs.back.length===0&&J.last&&!J.last.onChip"), 'no count has run on the chip yet'
    expect(fig).to_have_text(PULL_FIG)                                                # the CPU is still counting: the figures stay those of the pull
    expect(pp).to_have_text(PULL_CPU)
    expect(page.locator('#s-note')).to_have_text(re.compile(r'^Waiting \d+ s$'))
    expect(page.locator('#s-hint')).to_contain_text('模型載完會在晶片上數一次牌')
    assert page.evaluate("getComputedStyle(document.querySelector('#s-stat .ss-case')).fill==='none'&&getComputedStyle(document.querySelector('#s-stat .ss-plug')).fill!=='none'"), 'the plug is in, the case still hollow'
    lite_stop(page, 'd', '07c_模型載入拖久了_還是三個點', min_px, op_px, tag)
    page.keyboard.press('n')                                                          # the models are in: the next count runs on the chip
    expect(head).to_have_text('Back on the UGen300', timeout=15000)
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(fig).to_have_text(BACK_FIG, timeout=15000)
    expect(page.locator('#s-mock')).to_contain_text('Replay skipped, not timed')      # skipped with N, and the label says so
    expect(page.locator('#s-note')).not_to_have_text('Off the chip for 29.0 s')
    page.close()
    if tag:
        return
    # pulled while no vote is open: once the models are in, the page asks for one count itself, and that count shows the return
    page = open_page('?judge=1&mock=1&mockstate=normal')
    head, stat = page.locator('#s-head'), page.locator('#s-stat')
    page.keyboard.press('Space')
    counted(page, 'green')
    page.keyboard.press('3')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'listen')
    wait_js(page, "!J.counting&&!roomBusy")                                           # the ring vote's last count is in (it ran on the chip)
    page.keyboard.press('n')
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    expect(stat).to_have_attribute('data-k', 'out')
    page.keyboard.press('n')
    chip_state(page, 'down', 'restarting')
    page.keyboard.press('n')
    hold(page)
    chip_state(page, 'back', '')
    expect(stat).to_have_attribute('data-k', 'wait')                                  # loading: not up for the camera yet
    page.wait_for_timeout(2500)
    assert page.evaluate("J.rejoin&&J.probe===0"), 'no count is asked for while the models load'
    n0 = page.evaluate("J.n.chip+J.n.cpu")
    page.keyboard.press('n')
    expect(head).to_have_text('Back on the UGen300', timeout=8000)
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(page.locator('#s-fig')).to_have_text(re.compile('→ ' + re.escape(SEC(WITH)) + '$'), timeout=8000)   # no vote ran while it was out: no CPU seconds to compare
    assert page.evaluate("J.backHow==='count'&&!J.owed&&J.probe===1&&!roomLive"), 'one count of its own, no vote opened'
    assert page.evaluate("J.n.chip+J.n.cpu") == n0, 'the page\'s own count is not one of the call\'s counts'
    expect(page.locator('#count-red')).to_be_hidden()                                 # nothing is drawn on the cards
    page.close()


def same_call_d(open_page, min_px=MIN_PX, op_px=OP_PX, tag=''):
    """Run 34 (12-05, UX310UQ): after the replug the judge answered "no", the call went to the hang-up with no vote open,
    and "Back on the UGen300" came only at the next ring. Now, on the measured clock (up 10.4 s after the replug, models
    3.1 s later), the page asks for one count itself and "Back" comes in the same call, before H, with the measured values."""
    page = open_page('?judge=1&mock=1&mockstate=normal')
    head, fig, pp, note, stat = page.locator('#s-head'), page.locator('#s-fig'), page.locator('#s-pp'), page.locator('#s-note'), page.locator('#s-stat')
    body = page.locator('body')
    d_to_money(page)
    page.keyboard.press('n')                                                          # busy, then the pull on its measured clock
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    expect(fig).to_have_text(PULL_FIG, timeout=15000)
    chip_state(page, 'down', 'restarting', timeout=40000)
    replug = page.evaluate("performance.now()")
    speak(page)                                                                       # step 7: the judge answers without waiting for the stick
    page.keyboard.press('Enter')
    expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=8000)
    expect(page.locator('#checkpoint-panel button').first).to_be_enabled(timeout=3000)   # 12-06b: a panel takes no key for 0.4 s after it opens
    page.keyboard.press('n')                                                          # "no": straight to the hang-up, the vote is closed
    expect(body).to_have_attribute('data-jstep', 'hangup', timeout=8000)
    expect(page.locator('#s-hint')).to_contain_text('掛斷前出現 Back on the UGen300 就先念')
    assert page.evaluate("!roomLive"), 'no vote is open at the hang-up'
    expect(head).to_have_text('Back on the UGen300', timeout=30000)
    took = page.evaluate("performance.now()") - replug
    assert page.evaluate("J.backHow==='count'&&J.probe>=1&&!J.owed"), 'shown by the page\'s own count on the chip'
    assert 12500 <= took <= 19000, f'"Back" {took / 1000:.1f} s after the replug (measured: up 10.4 s, models 3.1 s later)'
    expect(body).to_have_attribute('data-jstep', 'hangup')                            # in the same call, before H
    expect(stat).to_have_attribute('data-k', 'ok')
    expect(note).to_have_text('Off the chip for 29.0 s')
    expect(page.locator('#s-mock')).to_contain_text('Replay, not live')               # nothing was skipped
    expect(fig).to_have_text(BACK_FIG, timeout=8000)
    expect(pp).to_have_text(BACK_CPU, timeout=8000)
    expect(page.locator('#s-hint')).to_contain_text('念完按 H')
    lite_stop(page, 'd', '08b_評審說不_掛斷前回到晶片', min_px, op_px, tag)
    page.keyboard.press('h')
    expect(body).to_have_attribute('data-jstep', 'verify')
    page.keyboard.press('1')
    expect(body).to_have_attribute('data-jstep', 'done', timeout=10000)
    page.keyboard.press('r')
    expect(body).to_have_attribute('data-jstep', 'standby')
    page.keyboard.press('Space')                                                      # the next call: nothing of the last return is said
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    expect(body).to_have_attribute('data-sevent', '0')
    assert page.evaluate("!J.backAt&&!J.owed&&!J.backHow"), 'the next call starts clean'
    page.close()
    if tag:
        return
    page = open_page('?judge=1&mock=1&mockstate=normal')                              # hung up before the stick was up: no "Back" later
    body = page.locator('body')
    d_to_money(page)
    page.keyboard.press('n')
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    page.keyboard.press('n')
    chip_state(page, 'down', 'restarting')
    hold(page)
    page.keyboard.press('h')                                                          # hung up while the stick restarts
    expect(body).to_have_attribute('data-jstep', 'verify')
    page.keyboard.press('n')                                                          # up, loading
    page.keyboard.press('n')                                                          # models in
    chip_state(page, 'back', '')
    wait_js(page, "!J.rejoin")
    assert page.evaluate("J.backHow==='health'&&!J.owed&&J.probe===0"), 'the call was over: no count asked for, no "Back" owed'
    expect(body).to_have_attribute('data-sevent', '0')
    page.keyboard.press('1')
    expect(body).to_have_attribute('data-jstep', 'done', timeout=10000)
    page.keyboard.press('r')
    page.keyboard.press('Space')
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    expect(body).to_have_attribute('data-sevent', '0')
    assert page.evaluate("!J.backAt&&!J.backHow"), 'the next ring says nothing of it'
    page.close()
    # the page's count went to the CPU twice (the chip busy both times): "up again", the off-chip seconds only, no seconds compared
    page = open_page('?judge=1&mock=1&mockstate=normal')
    head, fig, note = page.locator('#s-head'), page.locator('#s-fig'), page.locator('#s-note')
    wait_js(page, "!!J.mock.d")
    page.evaluate("(()=>{const by=id=>J.mock.d.states.find(s=>s.id===id);by('back').counts=[by('busy').counts[0]];})()")
    page.keyboard.press('Space')
    counted(page, 'green')
    page.keyboard.press('3')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'listen')
    wait_js(page, "!J.counting&&!roomBusy")
    page.keyboard.press('n')
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    page.keyboard.press('n')
    chip_state(page, 'down', 'restarting')
    page.keyboard.press('n')
    page.keyboard.press('n')
    hold(page)
    chip_state(page, 'back', '')
    wait_js(page, "J.probe===1&&!J.probing&&J.rejoin")
    expect(head).to_have_text('Plugged back in. The UGen300 is coming back')          # one CPU count: asked once more a few seconds later
    expect(head).to_have_text('The UGen300 is up again', timeout=10000)
    assert page.evaluate("J.probe===2&&J.backHow==='health'&&!J.owed"), 'asked twice, then "up again"'
    expect(fig).to_be_hidden()
    expect(note).to_have_text(re.compile(r'^Off the chip for \d+\.\d s$'))
    page.close()


def glance_lite(open_page, ui, min_px, op_px, tag):
    """A shorter walk (another screen size): standby, the money ask and the stick out, skipped ahead with N."""
    page = open_page(f'?judge=1&mock=1&mockstate=normal&judgeui={ui}')
    lite_stop(page, ui, '01_待命', min_px, op_px, tag)
    page.keyboard.press('Space')
    counted(page, 'green')
    page.keyboard.press('3')
    expect(page.locator('.message.caller.jnow')).to_have_count(1)
    lite_stop(page, ui, '03_對方第一句', min_px, op_px, tag)
    page.keyboard.press('2')
    expect(page.locator('.message.caller')).to_have_count(2)
    settle(page)
    page.keyboard.press('2')
    expect(page.locator('body')).to_have_attribute('data-jstep', 'money', timeout=8000)
    counted(page, 'red')
    lite_stop(page, ui, '05_要錢_舉牌', min_px, op_px, tag)
    page.keyboard.press('n')
    page.keyboard.press('n')
    chip_state(page, 'down', 'unplugged')
    expect(page.locator('#s-fig')).to_have_text(re.compile(r'→ 2\.7 s$'), timeout=15000)
    lite_stop(page, ui, '06_拔掉_CPU接手', min_px, op_px, tag)
    page.keyboard.press('n')
    page.keyboard.press('n')                                                          # the staged 'loading' state
    page.keyboard.press('n')
    expect(page.locator('#s-mock')).to_contain_text('back on the chip')
    chip_state(page, 'back', '')
    expect(page.locator('#s-mock')).to_contain_text('Replay skipped, not timed')      # skipped with N, and the label says so
    expect(page.locator('#s-note')).not_to_have_text('Off the chip for 29.0 s')
    lite_stop(page, ui, '08_回到晶片', min_px, op_px, tag)
    page.close()


# 12-06c: THE TOOL ALWAYS ENDS, AND SAYS SO AT ONCE. A failed run used to stay alive after its assertion (a clean clone,
# 560 s and no exit): the error left through Playwright's own "with", which waits for the browser. Now Playwright is
# started and stopped by hand, a failure is printed the moment it happens, closing the browser and the station gets
# 20 s and then the process is ended, and a run that gives no result in LIMIT_S is ended with exit code 2. Exit code 0
# is 'every check passed', 1 a failed check.
LIMIT_S = float(os.environ.get('ROBINSAVE_TEST_JUDGE_LIMIT_S', '1800'))   # a full run takes about 15 minutes on the dev PC
code, browser, playwright = 0, None, None


def end_station():
    if server is not None and server.poll() is None:
        server.terminate()
        try:
            server.wait(5)
        except Exception:
            server.kill()


def give_up():
    print(f'FAIL test_judge: no result after {LIMIT_S:.0f} s (last check passed: {passed[-1][:80] if passed else "none"})', flush=True)
    try:
        end_station()
    finally:
        os._exit(2)


server = None if up() else subprocess.Popen([sys.executable, str(ROOT / 'server.py'), '--port', str(PORT)], cwd=str(ROOT),
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
watchdog = threading.Timer(LIMIT_S, give_up)
watchdog.daemon = True
watchdog.start()
try:
    for _ in range(40):
        if up():
            break
        time.sleep(0.25)
    assert up(), 'the station did not start'
    assert [s['id'] for s in MOCK['states']] == STATES, [s['id'] for s in MOCK['states']]
    served = json.loads(urllib.request.urlopen(URL + 'judge_mock.json', timeout=5).read())
    assert served == MOCK, 'the station serves prototype/judge_mock.json as it is on disk'
    h = json.loads(urllib.request.urlopen(URL + 'api/health', timeout=5).read())
    assert 'host_cpu_pct' in h and isinstance(h['job_ms'], dict) and isinstance(h['job_where'], dict), h
    base = MOCK['base_health']
    assert set(base['job_ms']) == set(base['job_where']) == {'ear', 'people', 'cards', 'dolphin'}
    assert base['chip']['fallback']['state'] == 'up' and base['dolphin']['serving'] == 'UGen300'
    by = {s['id']: s for s in MOCK['states']}
    assert by['unplugged']['health']['chip']['=']['fallback']['state'] == 'unplugged' and by['restarting']['health']['chip']['=']['fallback']['state'] == 'restarting'
    assert by['hot']['health']['chip_watch']['hot_now'] is True and by['hot'].get('staged') is True
    # the pull is the measured one: its lengths and what the station reported come from the result file
    back = by['back']['health']['chip']
    assert by['unplugged'].get('timed') is True and by['restarting'].get('timed') is True
    assert back['fallback']['last_recovery_s'] == PULL['station_last_recovery_s'] == 29.0 and back['process']['load_s'] == LOAD['load_s'] and back['process']['loading'] is False
    for sid, word in (('busy', 'busy'), ('unplugged', 'unplugged'), ('restarting', 'restarting'), ('loading', 'restarting'), ('hot', 'hot')):
        assert by[sid]['counts'][0]['cards_by'] == f'cpu (chip {word})', sid
    # the staged chip start: up, the camera models still loading, for the 3.1 s measured in the same pull. The station already reports last_recovery_s there
    load = by['loading']
    assert load.get('timed') is True and not load.get('staged') and load['hold_s'] == round(LOAD['up_to_all_loaded_s'], 1) == 3.1
    assert load['health']['chip']['process']['loading'] is True and load['health']['chip']['process']['load_s'] == {k: v for k, v in LOAD['load_s'].items() if k.startswith('base')}
    assert load['health']['chip']['fallback']['last_recovery_s'] == 29.0 and abs(LOAD['restarting_to_up_s'] - PULL['after_replug_s']) < 0.2
    assert load['health']['room_cards']['on_chip_now'] is False and 'fallback' in load['health']['chip'] and 'state' not in load['health']['chip']['fallback']   # fallback.state stays 'up'
    # the replay's counts and CPU % are the measured ones (same notebook, with and without the stick)
    med = statistics.median
    for sid, arm in (('normal', WITH), ('back', WITH), ('unplugged', WITHOUT), ('restarting', WITHOUT)):
        assert f"{med([c['s'] for c in by[sid]['counts']]):.1f} s" == SEC(arm), sid
        assert f"{round(med(by[sid]['host_cpu_pct']))}%" == PCT(arm), sid
    ok('The station serves judge_mock.json; /api/health has host_cpu_pct, job_ms and job_where; the replay has the same fields, Dolphin on the chip, and the hot and restarting states')
    p = playwright = sync_playwright().start()
    if True:   # was "with sync_playwright() as p": see LIMIT_S above
        browser = p.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required', '--mute-audio',
                                                         '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
        errors, outside = [], []

        def opener(ctx):
            def open_page(query):
                page = ctx.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.on('request', lambda r: outside.append(r.url) if not r.url.startswith((URL, 'blob:' + URL)) else None)
                page.goto(URL + query, wait_until='networkidle')
                return page
            return open_page

        ctx = browser.new_context(viewport={'width': 1920, 'height': 1080}, permissions=['microphone'])
        open_page = opener(ctx)

        if not ONLY_C and not ONLY_LITE:
            # without the parameter nothing changes
            page = open_page('?group=1')
            assert page.evaluate("!document.body.classList.contains('judge') && !document.querySelector('.j-rail') && !document.getElementById('welcome').classList.contains('hidden')")
            ground = page.evaluate("getComputedStyle(document.body).backgroundColor")
            assert ground == 'rgb(240, 244, 245)', f'the group screen stands on light grey #F0F4F5, not beige: {ground}'
            page.close()
            ok('Without ?judge=1 the page is the same group screen: no judge markup, the welcome view shows, on light grey')

            # the station as it is (rules mode, no chip, no camera): the panel says so, no row claims the chip
            page = open_page('?judge=1&judgeui=c')
            expect(page.locator('.js-zh')).to_contain_text('規則模式')
            assert page.locator('.jr-row[data-where=chip]').count() == 0
            expect(page.locator('#jr-pct')).to_have_text(re.compile(r'^\d+%$'), timeout=8000)   # the machine's own CPU %
            expect(page.locator('#j-mock')).to_be_hidden()
            expect(page.locator('#jr-plug')).to_contain_text('Not connected')
            stop(page, '17_真實API_這台沒接晶片_規則模式')
            page.close()
            ok('Live, with no chip on the station: the sentence says rules mode, no job is shown on the chip, CPU % is the real number')

            for ui in ('a', 'b'):
                page = open_page(f'?group=1&judge=1&mock=1&mockstate=normal&judgeui={ui}')
                expect(page.locator('#j-mock')).to_contain_text('重播')
                expect(page.locator('.jr-row[data-where=chip]')).to_have_count(4)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight'), 'the screen must not scroll'
                page.keyboard.press('Space')
                expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
                counted(page, 'green')
                expect(page.locator('.js-zh')).to_contain_text('晶片正在數牌')
                page.keyboard.press('3')
                expect(page.locator('.message.caller.jnow')).to_have_count(1)
                page.keyboard.press('2')
                expect(page.locator('.message.caller')).to_have_count(2)
                page.keyboard.press('2')
                expect(page.locator('body')).to_have_attribute('data-jstep', 'money', timeout=8000)
                counted(page, 'red')
                expect(page.locator('.jr-who')).to_contain_text('全場舉牌')
                inside = "[...document.querySelectorAll('.vote-cards button,.j-rail,.j-host,.jr-row')].every(e=>{const r=e.getBoundingClientRect();return r.bottom<=innerHeight+1&&r.right<=innerWidth+1;})"
                assert page.evaluate(inside), 'cards, panel and host line stay on the screen'
                page.keyboard.press('n')
                expect(page.locator('.jr-row[data-job=cards]')).to_have_attribute('data-where', 'cpu', timeout=12000)
                expect(page.locator('.jr-row[data-job=people]')).to_have_attribute('data-where', 'chip')
                expect(page.locator('.j-rail')).to_contain_text('晶片在聽人說話')
                expect(page.locator('.j-band')).to_be_hidden()
                page.keyboard.press('n')
                chip_state(page, 'down', 'unplugged')
                expect(page.locator('.j-band')).to_contain_text('1.3 → 2.7 s', timeout=15000)
                expect(page.locator('.j-band')).to_contain_text('17 → 50%')
                expect(page.locator('.jr-row[data-where=chip]')).to_have_count(0)
                expect(page.locator('.jr-row[data-job=ear]')).to_have_attribute('data-where', 'off')
                expect(page.locator('#count-red')).to_be_visible()
                assert page.evaluate(inside), 'cards, panel and host line stay on the screen with the stick out'
                shot(page, f'其他版本/{ui.upper()}_拔掉晶片')
                page.keyboard.press('n')
                chip_state(page, 'down', 'restarting')
                expect(page.locator('.j-band')).to_contain_text('restarting')
                page.keyboard.press('n')                                                # the staged chip start: up, its models still loading. Not "back" yet
                hold(page)
                expect(page.locator('#j-mock')).to_contain_text('Replay skipped, not timed')
                expect(page.locator('.j-band')).to_contain_text('its models are loading')
                expect(page.locator('.j-band')).not_to_contain_text('Back on the UGen300')
                page.keyboard.press('n')
                chip_state(page, 'back', '')
                expect(page.locator('.j-band')).to_contain_text('Back on the UGen300')
                expect(page.locator('.j-band')).not_to_contain_text('29.0 s')           # skipped with N: not the measured seconds, and the label says so
                expect(page.locator('#j-mock')).to_contain_text('Replay skipped, not timed')
                expect(page.locator('.j-band')).to_contain_text('2.7 → 1.3 s', timeout=15000)
                expect(page.locator('.jr-row[data-job=cards]')).to_have_attribute('data-where', 'chip')
                page.keyboard.press('1')
                expect(page.locator('#phone')).to_have_attribute('data-state', 'callback')
                page.locator('[data-option=hotline]').click()
                expect(page.locator('.j-done')).to_contain_text('要錢那一刻', timeout=6000)
                page.keyboard.press('r')
                expect(page.locator('body')).to_have_attribute('data-jstep', 'standby')
                page.close()
                ok(f'Layout {ui}: still runs from the keyboard and follows busy, unplugged, restarting and back')

        if not ONLY_C:
            # D is what ?judge=1 opens
            page = open_page('?judge=1&mock=1&mockstate=normal')
            expect(page.locator('body')).to_have_class(re.compile('judge-d'))
            page.close()
            for ui in 'cef':
                page = open_page(f'?judge=1&mock=1&mockstate=normal&judgeui={ui}')
                expect(page.locator('body')).to_have_class(re.compile(f'judge-{ui}'))
                page.close()
            ok('?judge=1 opens layout D; C, E and F are still reached with judgeui')

            walk_d(open_page)
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layout D at 1920x1080: the whole call and the pull on its measured clock (out 18.8 s, off the chip 29.0 s). A judge reads English only, '
               f'28 px or more, at most {max(words_seen["d"].values())} words at one stop beside the caller\'s line (budget {WORD_BUDGET}). The status at the top right '
               'shows a tick, then a red cross with the pull, three dots from the replug, and a tick again; no seconds on the everyday screen. '
               f'The proof lines read the measured values: {PLAIN(PULL_FIG)}, {PLAIN(PULL_CPU)}; then {PLAIN(BACK_FIG)}, {PLAIN(BACK_CPU)}. '
               '"Back on the UGen300" comes with the first count on the chip')
            staged_d(open_page)
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layout D, staged chip start held longer than measured: while the chip is up but its camera models load, the screen keeps the three dots and '
               'the figures of the pull, and says "Back" only after a count on the chip; pulled with no vote open, the page\'s own count shows it, and no vote opens')
            same_call_d(open_page)
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layout D, the judge says "no" after the replug (run 34): the vote is closed, so the page asks the station for one count itself once the '
               'models are in; "Back on the UGen300" comes in the same call, 12.5-19 s after the replug on the measured clock, with '
               f'{PLAIN(BACK_FIG)}, {PLAIN(BACK_CPU)} and off the chip 29.0 s. Hung up before that: nothing is owed and the next ring says nothing. '
               'Read on the CPU twice: "up again", no seconds compared')
            blip_d(open_page)
            ok('Layout D, the stick re-enumerating after the replug (measured 12-04: the station said unplugged for 2.1 s): the screen stays on "coming back"; '
               'a stick that stays out is "pulled out" again')

            # a station that does not report host_cpu_pct: a dash, at the top right and in the proof line
            page = open_page('?judge=1&mock=1&mockstate=normal&mockbare=1')
            expect(page.locator('#s-cpu')).to_have_text('—')
            d_to_money(page)
            page.keyboard.press('n')
            page.keyboard.press('n')
            chip_state(page, 'down', 'unplugged')
            expect(page.locator('#s-fig')).to_have_text(PULL_FIG, timeout=15000)
            expect(page.locator('#s-pp')).to_have_text('CPU —')
            expect(page.locator('#s-cpu')).to_have_text('—')
            assert page.evaluate("!/\\d%/.test(document.getElementById('practice').textContent)"), 'no percentage is made up'
            lite_stop(page, 'd', '14_機台沒回報CPU_顯示橫線')
            page.close()
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layout D with no host_cpu_pct from the station: CPU shows a dash, never a number')

            # the station as it is here (rules mode, no chip): a cross, the machine's own CPU %, and the operator's line says why
            page = open_page('?judge=1')
            expect(page.locator('#s-stat')).to_have_attribute('data-k', 'out', timeout=8000)
            expect(page.locator('#s-cpu')).to_have_text(re.compile(r'^\d+%$'), timeout=8000)
            expect(page.locator('#s-mock')).to_be_hidden()
            expect(page.locator('#s-hint')).to_contain_text('規則模式')
            lite_stop(page, 'd', '15_真實API_這台沒接晶片_規則模式')
            page.close()
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layout D live, with no chip on this station: a cross at the top right, the real CPU %, no replay label')

        if not ONLY_C and not ONLY_D:
            for ui in 'ef':
                walk_lite(open_page, ui)
            assert not lite_bad, '; '.join(lite_bad)
            for ui in 'ef':
                ok(f'Layout {ui.upper()} at 1920x1080: the whole call and the pull on its measured clock (out 18.8 s, off the chip 29.0 s); '
                   f'a judge reads English at 28 px or more, at most {max(words_seen[ui].values())} words at one stop beside the caller\'s line (budget {WORD_BUDGET}); '
                   'the operator\'s line and the typed or heard sentence stay in the bottom strip; nothing off the screen, cut off or overlapping')

        if not ONLY_LITE:
            walk_c(open_page)
        if not ONLY_LITE:
            ok('Layout C at 1920x1080: every step of the call and every state of the stick (normal, busy, unplugged, restarting, back, hot), '
           'the pull on its measured clock (out 18.8 s, up 10 s after the replug, off the chip 29.0 s), Dolphin on the chip, the check, '
           'the rewind with the stick in its normal state, and the end; nothing off the screen or cut off, no text under 28 px, '
           'the boxes, the band and the sentence at 7:1 or more')
        at = '05_要錢_舉牌'
        print('words for a judge to read at the money ask, the caller\'s line not counted:', ', '.join(f'{k.upper()} {v[at]}' for k, v in sorted(words_seen.items()) if at in v), flush=True)

        if not ONLY_C and not ONLY_LITE:
            # a field the station does not send shows as a dash, never a made-up value
            page = open_page('?judge=1&mock=1&mockstate=normal&mockbare=1&judgeui=c')
            expect(page.locator('.jr-row[data-where=chip]')).to_have_count(4)
            expect(page.locator('#jr-pct')).to_have_text('—')
            expect(page.locator('.jr-row[data-job=people] .jr-val b')).to_have_text('—')
            stop(page, '18_機台沒回報的欄位_顯示橫線')
            page.close()
            ok('Fields the station does not send show as a dash')
        ctx.close()

        if not ONLY_C:
            small = browser.new_context(viewport={'width': 1280, 'height': 720}, permissions=['microphone'])
            walk_d(opener(small), MIN_PX_720, OP_PX_720, '1280x720/')
            staged_d(opener(small), MIN_PX_720, OP_PX_720, '1280x720/')
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layout D at 1280x720: the same walk, every step, and the staged chip start; the same floors (2.8rem and 2rem)')
            for ui in ('' if ONLY_D else 'ef'):
                glance_lite(opener(small), ui, MIN_PX_720, OP_PX_720, '1280x720/')
            small.close()
            assert not lite_bad, '; '.join(lite_bad)
            if not ONLY_D:
                ok('Layouts E, F at 1280x720: standby, the caller\'s line, the money ask, stick out and back; the same floors (2.8rem and 2rem); a pull skipped with N says its seconds are not measured')

            still = browser.new_context(viewport={'width': 1920, 'height': 1080}, reduced_motion='reduce')
            for ui in ('d' if ONLY_D else 'def'):
                page = opener(still)(f'?judge=1&mock=1&mockstate=unplugged&judgeui={ui}')
                chip_state(page, 'down', 'unplugged')
                assert page.evaluate("[...document.querySelectorAll('body.judge *')].every(e=>{const s=getComputedStyle(e);return s.animationName==='none'&&s.transitionDuration.split(',').every(d=>parseFloat(d)===0);})"), f'layout {ui}: no transition and no animation is left running'
                assert page.evaluate("!document.getElementById('s-job')||(!document.getElementById('s-job').style.transform&&document.getElementById('s-job').parentNode.id==='s-slot-cpu')"), 'layout e: the job changes box without travelling'
                if ui == 'd':
                    expect(page.locator('#s-stat')).to_have_attribute('data-k', 'out')
                    lite_stop(page, 'd', '16_減少動態_拔掉_棒子直接換位置')
                page.close()
            still.close()
            assert not lite_bad, '; '.join(lite_bad)
            ok('Layouts D, E, F with reduced motion: the stick and the job change place without moving')

        if not ONLY_C and not ONLY_LITE:
            small = browser.new_context(viewport={'width': 1280, 'height': 720}, permissions=['microphone'])
            walk_c(opener(small), tag='1280x720/', min_px=MIN_PX_720)
            small.close()
            ok('Layout C at 1280x720: the same walk, no text under 18.6 px (the same 2.8rem)')

            still = browser.new_context(viewport={'width': 1920, 'height': 1080}, reduced_motion='reduce')
            page = opener(still)('?judge=1&mock=1&mockstate=normal&judgeui=c')
            expect(page.locator('.jr-row[data-where=chip]')).to_have_count(4)
            page.keyboard.press('n')
            page.keyboard.press('n')
            chip_state(page, 'down', 'unplugged')
            expect(page.locator('#jr-cpu .jr-row')).to_have_count(3)
            moved = page.evaluate("[...document.querySelectorAll('.jr-row')].map(e=>[getComputedStyle(e).transitionDuration,e.style.transform,getComputedStyle(e).animationName])")
            assert all(m[0] in ('0s', '') and not m[1] and m[2] == 'none' for m in moved), moved
            assert page.evaluate("[...document.querySelectorAll('body.judge *')].every(e=>{const s=getComputedStyle(e);return s.animationName==='none'&&s.transitionDuration.split(',').every(d=>parseFloat(d)===0);})"), 'no transition and no animation is left running'
            fits(page, 'reduced motion, unplugged')
            shot(page, '19_減少動態_拔掉晶片_工作直接換盒子')
            page.keyboard.press('n')
            page.keyboard.press('n')                                                  # the staged 'loading' state
            page.keyboard.press('n')
            expect(page.locator('#j-mock')).to_contain_text('back on the chip')
            chip_state(page, 'back', '')
            expect(page.locator('#jr-chip .jr-row')).to_have_count(4)
            assert page.evaluate("[...document.querySelectorAll('.jr-row')].every(e=>!e.style.transform&&!e.style.transition)")
            still.close()
            ok('Reduced motion: the jobs change box without travelling, and nothing on the screen animates')
    assert not outside, outside
    assert not errors, errors
    ok('All requests stay on this device; no JavaScript or CSP errors')
    print(len(passed), 'checks passed', flush=True)
except BaseException:
    code = 1
    traceback.print_exc()
    print(f'FAIL test_judge: stopped after {len(passed)} checks', flush=True)
finally:
    watchdog.cancel()
    hard = threading.Timer(20.0, lambda: os._exit(code or 3))   # closing must never hold the result back
    hard.daemon = True
    hard.start()
    for close in (getattr(browser, 'close', None), getattr(playwright, 'stop', None)):
        try:
            if close is not None:
                close()
        except Exception:
            pass
    end_station()
    hard.cancel()
sys.exit(code)
