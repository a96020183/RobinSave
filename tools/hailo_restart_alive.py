"""A restart of the chip process while the old one is still alive, on the real UGen300 (12-05b).

When the station declares the chip failed without a pull (two errors in a row, a wrong known answer, a hung call), the
old chip process still holds the stick until its release() has run. Until 12-05b the restart loop started the new
process at the same moment (backends/__init__.py primary_down / _remake); now it waits for the release first, at most
ROBINSAVE_CHIP_RELEASE_WAIT_S (40 s). That was only tested with a stand-in chip (tests/test_backend_robustness.py
RestartWaitsForRelease). This measures it on the stick:

    python tools/hailo_restart_alive.py            # waits for the release (the product), 3 restarts
    python tools/hailo_restart_alive.py --no-wait  # the old order: new process at once, 3 restarts

Per restart: seconds until the station is back on the chip, how many times starting the new process failed, and the
station's own last_recovery_s. Nothing is pulled and nobody has to be there. Stop the station first (one process may
hold the stick). Writes evaluation/results/hailo_restart_alive.json (both arms are kept in the one file).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'evaluation' / 'results' / 'hailo_restart_alive.json'


def wait(cond, timeout):
    t = time.perf_counter()
    while time.perf_counter() - t < timeout:
        if cond():
            return round(time.perf_counter() - t, 1)
        time.sleep(0.2)
    return None


def still_loading(fb):
    try:
        fb.health()   # the chip process is asked what it has loaded by now
    except Exception:
        pass
    now = getattr(fb.primary, 'loading_now', None)
    return bool(callable(now) and now())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-wait', action='store_true', help='start the new chip process at once, as before 12-05b')
    ap.add_argument('--runs', type=int, default=3)
    args = ap.parse_args()
    os.environ.setdefault('ROBINSAVE_CHIP_MAX_RESTARTS', '50')  # these failures are the test, not a broken stick
    from backends import load_backend
    t = time.perf_counter()
    station = load_backend('auto', threads=2, chip_camera=True)
    fb = getattr(station, 'chip', station)   # split C: the chip's FallbackBackend is station.chip
    if args.no_wait:
        fb.release_wait_s = 0.0
    arm = 'no_wait' if args.no_wait else 'wait_for_release'
    report = {'arm': arm, 'release_wait_s': fb.release_wait_s, 'start_s': round(time.perf_counter() - t, 1), 'runs': []}
    try:
        if fb.primary_failed:
            raise SystemExit('the chip is not up: is the stick in, and is the station stopped?')
        for i in range(args.runs):
            rec_load = wait(lambda: not still_loading(fb), 120)   # staged start: let the child finish loading its models
            old, fails, n = fb.primary, getattr(fb, 'restart_failures', 0), fb.recoveries
            rec = {'run': i + 1, 'time': time.strftime('%H:%M:%S'), 'old_child_alive': not getattr(old, 'dead', True),
                   'waited_for_models_s': rec_load}
            fb.primary_down(RuntimeError('test: declared failed while alive (tools/hailo_restart_alive.py)'))
            rec['back_on_chip_s'] = wait(lambda: fb.recoveries > n and not fb.primary_failed, 180)
            rec['new_process_start_failures'] = getattr(fb, 'restart_failures', 0) - fails
            rec['station_last_recovery_s'] = fb.last_recovery_s
            rec['old_child_dead_now'] = bool(getattr(old, 'dead', False))
            report['runs'].append(rec)
            print(json.dumps(rec), flush=True)
            if rec['back_on_chip_s'] is None:
                break
            time.sleep(5)
    finally:
        station.release()
    data = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    data[arm] = report
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + '\n')
    print('wrote', OUT)


if __name__ == '__main__':
    main()
