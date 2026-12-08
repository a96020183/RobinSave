"""NOT VALID AS RUN: headless Chromium paces requestAnimationFrame with a fixed 60 Hz timer, so this reads 60 fps under any load
(the 2026-10-21 result is kept in work/invalid_runs with that note). Run it headed on the kit in Stage II.

Does the TV stay smooth? The station page, its server and the AI work pinned to the same two desktop cores.

The kit's NUC draws the station on the venue TV while it listens. This script runs the real station page in
Chromium and records every animation frame (requestAnimationFrame) in three conditions, all on the same two
pinned physical cores:
  idle    nothing else running
  models  back-to-back Whisper-Small + Qwen turns on the CPU (evaluation/kit_budget.py --load-kind models)
  host    only the host's own share when the models run on the UGen300: audio decoding, windows, guards,
          tile letterboxing and card colours, back to back (evaluation/kit_budget.py --load-kind host).
          HailoRT's own host work is not in it; that is measured on the kit in Stage II.
Reported: frames per second, the slowest 5% of frame times, and the share of frames that take longer than 50 ms
(a visible stutter). A desktop i5 with two cores, not the kit. Run with a Python that has Playwright and psutil:
    python evaluation/host_ui.py        (writes evaluation/results/host_ui.json)
"""
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import psutil
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evaluation' / 'results' / 'host_ui.json'
VENV = ROOT / '.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
PORT = 8875
SECONDS = 30
logical, physical = psutil.cpu_count(), psutil.cpu_count(logical=False)
CORES = [0, logical // physical if physical else 1]  # two different physical cores, as in kit_budget.py --cores 2


def pin(proc):
    for p in [proc] + proc.children(recursive=True):
        try:
            p.cpu_affinity(CORES)
        except psutil.Error:
            pass


def frames(page, seconds):
    page.evaluate("""() => { window.__ft = []; let last = performance.now();
        const tick = t => { window.__ft.push(t - last); last = t; if (window.__run) requestAnimationFrame(tick); };
        window.__run = true; requestAnimationFrame(tick); }""")
    time.sleep(seconds)
    ft = page.evaluate('() => { window.__run = false; return window.__ft.slice(1); }')
    ft = sorted(ft)
    return {'frames': len(ft), 'fps': round(len(ft) / seconds, 1), 'median_ms': round(statistics.median(ft), 1),
            'p95_ms': round(ft[int(0.95 * (len(ft) - 1))], 1), 'max_ms': round(ft[-1], 1),
            'stutter_pct': round(100 * sum(x > 50 for x in ft) / len(ft), 2)}


def main():
    me = psutil.Process()
    server = subprocess.Popen([str(VENV), 'server.py', '--backend', 'rules', '--port', str(PORT)], cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    psutil.cpu_percent(None)
    time.sleep(3)
    background = psutil.cpu_percent(None)
    out = {'cores': CORES, 'seconds_per_condition': SECONDS, 'background_cpu_percent_before': background,
           'date': time.strftime('%Y-%m-%d %H:%M'), 'cpu': __import__('platform').processor()}
    try:
        pin(psutil.Process(server.pid))
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True, args=['--disable-background-timer-throttling', '--disable-renderer-backgrounding'])
            pin(me)  # the browser processes are children of this one
            page = b.new_page(viewport={'width': 1920, 'height': 1080})
            for _ in range(40):
                try:
                    page.goto(f'http://127.0.0.1:{PORT}/?group=1&lang=en', wait_until='networkidle')
                    break
                except Exception:
                    time.sleep(0.5)
            page.locator('[data-case=investment]').click()  # the ringing call: the TV is animating
            if page.locator('#consent').is_visible():
                page.locator('#consent-check').check()
                page.locator('#consent-go').click()
            pin(me)
            out['idle'] = frames(page, SECONDS)
            for kind in ('host', 'models'):
                load = subprocess.Popen([str(VENV), 'evaluation/kit_budget.py', '--cores', '2', '--load-kind', kind,
                                         '--load-seconds', str(SECONDS + 60)], cwd=ROOT, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True)
                if kind == 'models':
                    for line in load.stdout:  # wait until the models are loaded and the turns start
                        if 'LOAD_READY' in line:
                            break
                time.sleep(3)
                out[kind] = frames(page, SECONDS)
                load.kill()
                load.wait()
            b.close()
    finally:
        server.kill()
    OUT.write_text(json.dumps(out, indent=2), encoding='utf-8')
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
