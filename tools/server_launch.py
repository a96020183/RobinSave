"""Run server.py exactly as given, plus one thing a measuring tool needs: a normal stop from outside.

    python tools/server_launch.py --stop-file <path> [server.py arguments...]

When the stop file appears, the main thread gets KeyboardInterrupt (the same as Ctrl+C in the station's console), so
server.py leaves serve_forever and its finally releases the accelerator. No signal is sent to the process group, so
the UGen300 child is never killed by the stop: the station closes it the normal way.
"""
import _thread
import os
import runpy
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    args = sys.argv[1:]
    stop = None
    if args[:1] == ['--stop-file']:
        stop, args = Path(args[1]), args[2:]

    def watch():
        while not stop.exists():
            time.sleep(0.5)
        print('stop file seen: closing the station normally (as Ctrl+C)', flush=True)
        _thread.interrupt_main()
    if stop is not None:
        threading.Thread(target=watch, name='stop-file', daemon=True).start()
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    sys.argv = [str(ROOT / 'server.py')] + args
    runpy.run_path(str(ROOT / 'server.py'), run_name='__main__')


if __name__ == '__main__':
    main()
