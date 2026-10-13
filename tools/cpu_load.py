"""Controlled background CPU load for latency tests (Stage II A/B under 0 / 50 / 90 % host load).

  python tools/cpu_load.py 50 600     # ~50 % of every logical CPU for 600 s
Busy-waits in short duty cycles on every core; stop with Ctrl+C.
"""
import multiprocessing as mp
import sys
import time


def burn(percent, seconds):
    end = time.time() + seconds
    period = 0.1
    while time.time() < end:
        t = time.perf_counter()
        while time.perf_counter() - t < period * percent / 100:
            pass
        time.sleep(period * (100 - percent) / 100)


if __name__ == '__main__':
    pct, secs = int(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 600
    procs = [mp.Process(target=burn, args=(pct, secs)) for _ in range(mp.cpu_count())]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
