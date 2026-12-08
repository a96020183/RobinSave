"""Run 4.5: how a process that holds the UGen300 should end, measured, not assumed.

    python tools/hailo_exit_modes.py --mode release --runs 10   # 1: release the LLM and the VDevice, then exit
    python tools/hailo_exit_modes.py --mode os_exit --runs 10   # 2: no release, os._exit(0)
    python tools/hailo_exit_modes.py --mode kill --runs 2       # 3: the parent kills the child mid-generation
    python tools/hailo_exit_modes.py --mode kill --runs 8 --append
    python tools/hailo_exit_modes.py --mode kill --probe-only --note "after replug"

This process never opens the device. Each run is a child process that opens a VDevice, loads Qwen2.5-1.5B and answers
one short prompt (its start = the check that the previous ending left the chip usable), then ends in the mode under
test. After the last run one more child (a probe that releases normally) checks the last ending. A start that fails is
retried after 10 s and 30 s; if it still fails the series stops: the stick probably needs unplugging, which a person must
do. Only mode 3 ends a process from outside, and only the child: a child that hangs in any other mode is reported and
left alone. Results merge into evaluation/results/hailo_exit_modes.json under the mode's name.
"""
import argparse
import json
import os
import statistics
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QWEN = ROOT / 'models' / 'hailo' / 'Qwen2.5-1.5B-Instruct.hef'
LONG = '請用三百字說明為什麼不能把帳號密碼告訴陌生人。'


def emit(tag, data):
    print(f'@@{tag} ' + json.dumps(data, ensure_ascii=False), flush=True)


def child(mode):
    import hailo_platform as hp
    from hailo_platform import genai
    out, vd, llm = {}, None, None
    t = time.perf_counter()
    try:
        params = hp.VDevice.create_params()
        params.group_id = 'SHARED'
        if hasattr(hp, 'HailoSchedulingAlgorithm'):
            params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
        vd = hp.VDevice(params)
        out['vdevice_s'] = round(time.perf_counter() - t, 2)
        t = time.perf_counter()
        llm = genai.LLM(vd, str(QWEN))
        out['llm_load_s'] = round(time.perf_counter() - t, 1)
        t = time.perf_counter()
        out['reply'] = str(llm.generate_all(prompt=[{'role': 'user', 'content': '你好'}], max_generated_tokens=4))[:40]
        out['generate_s'] = round(time.perf_counter() - t, 2)
        out['ok'] = True
    except Exception as exc:
        out.update(ok=False, error=repr(exc)[:300])
        emit('START', out)
        for h in (llm, vd):  # a failed start still ends normally
            try:
                if h is not None:
                    h.release()
            except Exception:
                pass
        sys.exit(3)
    emit('START', out)
    if mode in ('release', 'probe'):
        t = time.perf_counter()
        llm.release()
        vd.release()
        emit('RELEASED', {'release_s': round(time.perf_counter() - t, 2)})
        sys.exit(0)
    if mode == 'os_exit':
        emit('EXITING', {})
        os._exit(0)
    if mode == 'kill':
        first = True
        with llm.generate(prompt=[{'role': 'user', 'content': LONG}], max_generated_tokens=400) as gen:
            for _ in gen:
                if first:
                    emit('GENERATING', {})
                    first = False
        emit('FINISHED', {'note': 'the generation ended before the parent killed this child'})
        llm.release()
        vd.release()
        sys.exit(0)


class Child:
    """A child run: its stdout lines are read on a thread so the parent never blocks on a pipe."""

    def __init__(self, mode, log):
        env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1')
        self.p = subprocess.Popen([sys.executable, __file__, '--child', mode], stdout=subprocess.PIPE, stderr=log,
                                  text=True, encoding='utf-8', errors='replace', env=env, cwd=str(ROOT))
        self.q = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            if line.startswith('@@'):
                tag, _, data = line[2:].partition(' ')
                self.q.put((tag, json.loads(data or '{}')))
        self.q.put(('EOF', {}))

    def wait_for(self, tags, timeout):
        end = time.time() + timeout
        while time.time() < end:
            try:
                tag, data = self.q.get(timeout=max(0.1, end - time.time()))
            except queue.Empty:
                break
            if tag in tags or tag == 'EOF':
                return tag, data
        return 'TIMEOUT', {}

    def exited(self, timeout):
        try:
            return self.p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None


def run_one(mode, log, kill_after_s=1.0):
    """One child in `mode`: returns (start result, how it ended, the child if it is still alive)."""
    c = Child(mode, log)
    tag, start = c.wait_for({'START'}, 240)
    if tag != 'START':
        return {'ok': False, 'error': f'no start within 240 s ({tag})'}, {'how': 'start hung'}, (c if c.exited(1) is None else None)
    if not start.get('ok'):
        code = c.exited(60)
        return start, {'how': 'failed start, ended normally', 'exit_code': code}, (c if code is None else None)
    end = {}
    t = time.perf_counter()
    if mode in ('release', 'probe'):
        tag, data = c.wait_for({'RELEASED'}, 120)
        end.update(released=tag == 'RELEASED', **data)
    elif mode == 'os_exit':
        c.wait_for({'EXITING'}, 30)
    elif mode == 'kill':
        tag, _ = c.wait_for({'GENERATING', 'FINISHED'}, 120)
        if tag == 'GENERATING':
            time.sleep(kill_after_s)
            c.p.kill()  # mode 3 only: TerminateProcess on the child while the chip is generating
            end['killed_mid_generation'] = True
        else:
            end['killed_mid_generation'] = False
            end['why'] = tag
    code = c.exited(120)
    end.update(how=mode, exit_code=code, ended_s=round(time.perf_counter() - t, 1))
    if code is None:
        end['how'] = f'{mode}: child still running after 120 s (left alone)'
        return start, end, c
    return start, end, None


def probe_with_retries(log):
    """A start that fails is tried again after 10 s and 30 s: does the chip come back on its own?"""
    tries = []
    for wait in (0, 10, 30):
        time.sleep(wait)
        start, end, alive = run_one('probe', log)
        tries.append({'waited_s': wait, 'start': start, 'end': end})
        if alive is not None:
            return tries, alive
        if start.get('ok'):
            break
    return tries, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--child')
    ap.add_argument('--mode', choices=('release', 'os_exit', 'kill'))
    ap.add_argument('--runs', type=int, default=10)
    ap.add_argument('--append', action='store_true')
    ap.add_argument('--probe-only', action='store_true')
    ap.add_argument('--note', default='')
    args = ap.parse_args()
    if args.child:
        return child(args.child)
    sys.path.insert(0, str(ROOT / 'tools'))
    from hailo_harness import RES, device_state, kernel_pnp_events, write
    from hailo_meta import meta
    out_path = RES / 'hailo_exit_modes.json'
    report = json.loads(out_path.read_text(encoding='utf-8')) if out_path.exists() else {}
    m = report.get(args.mode) if (args.append or args.probe_only) else None
    if m is None:
        m = report[args.mode] = {'meta': meta(), 'runs': [], 'description': {
            'release': 'LLM.release() and VDevice.release(), then a normal exit',
            'os_exit': 'no release; os._exit(0) right after the first reply',
            'kill': 'the parent kills the child (TerminateProcess) 1 s into a 400-token generation; the parent itself ends normally'}[args.mode]}
    report[args.mode] = m
    (ROOT / 'work').mkdir(exist_ok=True)
    log = open(ROOT / 'work' / f'hailo_exit_{args.mode}.log', 'a', encoding='utf-8')
    t_start = time.time()
    if args.probe_only:
        tries, alive = probe_with_retries(log)
        m.setdefault('probes', []).append({'note': args.note, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'tries': tries,
                                            'ok': tries[-1]['start'].get('ok', False), 'device': device_state(),
                                            'probe_left_running': alive is not None})
        write(out_path, report)
        print('probe', 'ok' if tries[-1]['start'].get('ok') else 'FAILED', flush=True)
        return
    stopped = None
    for i in range(args.runs):
        n = len(m['runs']) + 1
        start, end, alive = run_one(args.mode, log)
        run = {'run': n, 'time': time.strftime('%H:%M:%S'), 'start_after_previous_ending': start, 'ending': end,
               'device_after': device_state()}
        m['runs'].append(run)
        if n > 1:  # this start is the check on the previous run's ending
            m['runs'][-2]['next_start_ok_without_unplug'] = bool(start.get('ok'))
            m['runs'][-2]['llm_loaded_again'] = bool(start.get('llm_load_s')) and bool(start.get('ok'))
        write(out_path, report)
        print(args.mode, 'run', n, 'start', 'ok' if start.get('ok') else 'FAILED', end.get('how'), flush=True)
        if alive is not None:
            stopped = f'run {n}: a child is still running ({end.get("how")}); not ended from outside'
            break
        if not start.get('ok'):
            tries, alive = probe_with_retries(log)
            run['retries'] = tries
            if n > 1:
                m['runs'][-2]['next_start_ok_without_unplug'] = tries[-1]['start'].get('ok', False)
                m['runs'][-2]['recovered_after_wait_s'] = tries[-1]['waited_s'] if tries[-1]['start'].get('ok') else None
            if not tries[-1]['start'].get('ok') or alive is not None:
                stopped = f'run {n}: the chip did not start again after waiting 10 s and 30 s: probably needs unplugging'
                break
    if stopped is None:  # the last ending gets its check too
        tries, alive = probe_with_retries(log)
        last = m['runs'][-1]
        last['next_start_ok_without_unplug'] = tries[0]['start'].get('ok', False)
        last['llm_loaded_again'] = tries[-1]['start'].get('ok', False)
        last['final_probe'] = tries
        if not tries[-1]['start'].get('ok'):
            stopped = 'final probe: the chip did not start again after waiting 10 s and 30 s: probably needs unplugging'
    m['stopped_because'] = stopped
    runs = m['runs']
    checked = [r for r in runs if 'next_start_ok_without_unplug' in r]
    m['summary'] = {'runs_done': len(runs), 'next_start_ok': f"{sum(r['next_start_ok_without_unplug'] for r in checked)}/{len(checked)}",
                    'llm_loaded_again': f"{sum(r.get('llm_loaded_again', False) for r in checked)}/{len(checked)}",
                    'median_llm_load_s': statistics.median(r['start_after_previous_ending'].get('llm_load_s', 0) for r in runs) if runs else None}
    m.setdefault('kernel_pnp_1010', []).extend(kernel_pnp_events(t_start, ids=(1010,)))
    write(out_path, report)
    print('Wrote', out_path, m['summary'], 'stopped:', stopped, flush=True)
    sys.exit(2 if stopped else 0)


if __name__ == '__main__':
    main()
