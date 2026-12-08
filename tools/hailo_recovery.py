"""Run 8.3: the chip in a throw-away child process (backends/chip_process.py) on the real UGen300.

    python tools/hailo_recovery.py --helper-dir <dir>   # kill x5, then pnputil unplug x3 through an elevated helper
    python tools/hailo_recovery.py --kill-only

The station as server.py builds it with ROBINSAVE_CHIP_PROCESS=1: load_backend('auto', chip_camera=True) (the chip child,
the warm CPU spare, hedging), ChipWatch every 10 s, and the room camera as FallbackDetector(ChipDetector, CPU detector).
Two settings differ from the station, both for the measurement:
  ROBINSAVE_CHIP_FAKE=hailo_harness:chip_qwen   the child keeps Qwen on the chip although its start-up gate fails (the
                                                station would move the classifier to the host CPU inside the child), so
                                                "killed while the classifier generates" kills a chip generation
  ROBINSAVE_CHIP_MAX_RESTARTS=50                eight failures in ten minutes are the test, not a broken stick
1 kill x5: a classifier turn starts; 1.2 s in, the child is killed from outside (TerminateProcess on its pid).
2 unplug x3: a Mandarin clip starts on the chip; 0.5 s in, the stick is disabled with pnputil /disable-device (an
  elevated helper does it), kept off 15 s, then enabled again.
Per run: who answered that turn and in how many seconds (and the text), a count while the chip is down, when the station
was back on the chip (FallbackBackend.last_recovery_s and the time measured here), whether the camera came back to the
chip, the stick's Windows state, and the Kernel-PnP events for VID_0B05&PID_1D6F.
Writes evaluation/results/hailo_recovery.json. Ends with a normal release.
"""
import argparse
import os
import threading
import time
import traceback
from pathlib import Path

from hailo_harness import CLIPS, RES, ROOT, device_state, kernel_pnp_events, write, zh_clips  # noqa: E402
from hailo_meta import meta  # noqa: E402

OUT = RES / 'hailo_recovery.json'
FRAME = ROOT / 'docs' / 'group_tv_room_count.jpg'
KILL_AFTER_S = 1.2
TEXT = '好，我等一下就去匯款給你'


class Station:
    def __init__(self):
        from backends import load_backend, room
        from backends.chip_process import ChipDetector, ChipWatch
        t = time.perf_counter()
        self.fb = load_backend('auto', threads=2, chip_camera=True)
        self.start_s = round(time.perf_counter() - t, 1)
        self.watch = ChipWatch(self.fb)
        self.chip_cam = ChipDetector(self.fb, self.watch)
        self.cam = room.FallbackDetector(self.chip_cam, room.CpuPersonDetector())
        self.frame = room.imread(FRAME)

    def on_chip(self):
        p = self.fb.primary
        return not self.fb.primary_failed and not getattr(p, 'dead', True) and getattr(p, 'camera', False)

    def wait(self, cond, timeout):
        t = time.perf_counter()
        while time.perf_counter() - t < timeout:
            if cond():
                return round(time.perf_counter() - t, 1)
            time.sleep(0.25)
        return None

    def count(self):
        t = time.perf_counter()
        try:
            self.cam(self.frame)
            return {'served_by': self.cam.served, 's': round(time.perf_counter() - t, 2)}
        except Exception as exc:
            return {'error': repr(exc)[:200], 's': round(time.perf_counter() - t, 2)}

    def fallback(self):
        h = self.fb.health().get('fallback', {})
        return {k: h.get(k) for k in ('primary_failed', 'recoveries', 'last_recovery_s', 'last_failure', 'hedged', 'gave_up', 'restarting')}


def turn(box, fn, t0):
    try:
        r = fn()
        box.update(answered_by=r.get('backend'), stt_engine=r.get('stt_engine'), text=r.get('text'), intent=r.get('intent'))
    except Exception as exc:
        box['error'] = repr(exc)[:200]
    box['turn_s'] = round(time.perf_counter() - t0, 2)


class Helper:
    """The elevated pnputil helper: one command at a time through files (disable / enable / quit)."""

    def __init__(self, folder):
        self.dir = Path(folder)
        self.out = self.dir / 'out.txt'

    def ready(self):
        return self.out.exists() and 'READY' in self.out.read_text(encoding='utf-8-sig', errors='replace')

    def do(self, cmd, timeout=90):
        seen = len(self.out.read_text(encoding='utf-8-sig', errors='replace').splitlines())
        (self.dir / 'cmd.txt').write_text(cmd, encoding='utf-8')
        t = time.perf_counter()
        while time.perf_counter() - t < timeout:
            lines = self.out.read_text(encoding='utf-8-sig', errors='replace').splitlines()[seen:]
            for ln in lines:
                if ln.startswith(f'RESULT {cmd}'):
                    return {'result': ln[len('RESULT '):][:400], 's': round(time.perf_counter() - t, 1), 'ok': ' exit=0 ' in ln}
            time.sleep(0.2)
        return {'result': 'no answer from the helper', 'ok': False}


def kill_runs(st, report, n=5):
    import psutil
    runs = report.setdefault('kill', [])
    for i in range(n):
        rec = {'run': i + 1, 'time': time.strftime('%H:%M:%S')}
        rec['waited_for_chip_s'] = st.wait(st.on_chip, 300)
        if rec['waited_for_chip_s'] is None:
            rec['error'] = 'the station was not back on the chip within 300 s'
            runs.append(rec)
            break
        st.wait(lambda: time.monotonic() - st.fb.primary.last_call > 0.5, 5)
        pid, rec0 = st.fb.primary.info['pid'], st.fb.recoveries
        box, t0 = {}, time.perf_counter()
        th = threading.Thread(target=turn, args=(box, lambda: st.fb.intent(TEXT), t0), daemon=True)
        th.start()
        time.sleep(KILL_AFTER_S)
        rec['call_running_when_killed'] = th.is_alive()
        psutil.Process(pid).kill()  # from outside, as an operator or a watchdog would
        t_kill = time.perf_counter()
        rec['killed_pid'], rec['kill_at_s'] = pid, round(t_kill - t0, 2)
        th.join(60)
        rec['turn'] = box
        rec['count_while_down'] = st.count()
        back = st.wait(lambda: st.fb.recoveries > rec0 and st.on_chip(), 300)
        rec['back_on_chip_after_kill_s'] = round(time.perf_counter() - t_kill, 1) if back is not None else None
        rec['fallback'] = st.fallback()
        rec['count_after'] = st.count()
        rec['camera_back_on_chip'] = 'UGen300' in str(rec['count_after'].get('served_by'))
        rec['device'] = device_state()
        runs.append(rec)
        write(OUT, report)
        print('kill', i + 1, 'turn by', box.get('answered_by'), box.get('turn_s'), 's; back after', rec['back_on_chip_after_kill_s'],
              's; camera on chip', rec['camera_back_on_chip'], flush=True)


def unplug_runs(st, report, helper, n=3):
    runs = report.setdefault('unplug', [])
    clip = zh_clips()[0]
    from backends.common import decode_audio
    samples = decode_audio((CLIPS / (clip['id'] + '.wav')).read_bytes())
    for i in range(n):
        rec = {'run': i + 1, 'time': time.strftime('%H:%M:%S'), 'clip': clip['id'], 'reference': clip['text']}
        rec['waited_for_chip_s'] = st.wait(st.on_chip, 300)
        if rec['waited_for_chip_s'] is None:
            rec['error'] = 'the station was not back on the chip within 300 s'
            runs.append(rec)
            break
        rec0 = st.fb.recoveries
        box, t0 = {}, time.perf_counter()
        th = threading.Thread(target=turn, args=(box, lambda: st.fb.transcribe_samples(samples, 'zh'), t0), daemon=True)
        th.start()
        time.sleep(0.5)
        rec['disable'] = helper.do('disable')
        t_off = time.perf_counter()
        rec['disable_at_s'] = round(t_off - t0, 2)
        th.join(60)
        rec['turn'] = box
        rec['station_noticed_after_s'] = st.wait(lambda: st.fb.primary_failed, 30)
        if rec['station_noticed_after_s'] is None:  # not noticed by itself (heartbeat): the next participants' turns
            nudges = []
            for _ in range(3):
                b, t1 = {}, time.perf_counter()
                turn(b, lambda: st.fb.transcribe_samples(samples, 'zh'), t1)
                nudges.append(b)
                if st.fb.primary_failed:
                    break
            rec['next_turns_while_off'] = nudges
            rec['station_noticed_after_next_turns'] = st.fb.primary_failed
        rec['count_while_unplugged'] = st.count()
        rec['device_while_off'] = device_state()
        time.sleep(15)
        rec['enable'] = helper.do('enable')
        t_on = time.perf_counter()
        back = st.wait(lambda: st.fb.recoveries > rec0 and st.on_chip(), 300)
        rec['back_on_chip_after_enable_s'] = round(time.perf_counter() - t_on, 1) if back is not None else None
        rec['off_to_back_s'] = round(time.perf_counter() - t_off, 1) if back is not None else None
        rec['fallback'] = st.fallback()
        rec['count_after'] = st.count()
        rec['camera_back_on_chip'] = 'UGen300' in str(rec['count_after'].get('served_by'))
        rec['device'] = device_state()
        runs.append(rec)
        write(OUT, report)
        print('unplug', i + 1, 'disable ok', rec['disable'].get('ok'), '| turn by', box.get('answered_by'), box.get('turn_s'), 's',
              '| back after enable', rec['back_on_chip_after_enable_s'], 's | camera on chip', rec['camera_back_on_chip'], flush=True)
        if not rec['disable'].get('ok'):
            report['unplug_stopped'] = 'pnputil could not disable the stick: unplug by hand instead'
            break


def present():
    """Is the stick there and started, as Windows sees it now (about 1 s per look)?"""
    s = device_state()
    items = s if isinstance(s, list) else [s]
    return any(isinstance(d, dict) and 'HRT-USB' in str(d.get('id')) and d.get('status') == 'OK' for d in items)


def manual_unplug_runs(st, report, n=3, off_s=15):
    """Unplugged by hand: Mandarin turns run back to back (an elder keeps talking) until the stick is gone; the turn in
    flight at that moment is the one that must not be lost. '>>> UNPLUG k' and '>>> PLUG k' tell the person when."""
    from backends.common import decode_audio
    runs = report.setdefault('manual_unplug', [])
    clips = zh_clips()[:10]
    audio = {c['id']: decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()) for c in clips}
    for i in range(n):
        rec = {'run': i + 1, 'time': time.strftime('%H:%M:%S')}
        rec['waited_for_chip_s'] = st.wait(st.on_chip, 300)
        if rec['waited_for_chip_s'] is None:
            rec['error'] = 'the station was not back on the chip within 300 s'
            runs.append(rec)
            break
        rec0 = st.fb.recoveries
        seen = {}

        def poll():
            while 'stop' not in seen:
                here = present()
                now = time.perf_counter()
                if not here and 'gone' not in seen:
                    seen['gone'] = now
                if here and 'gone' in seen and 'back' not in seen:
                    seen['back'] = now
                if st.fb.primary_failed and 'gone' in seen and 'noticed' not in seen:
                    seen['noticed'] = now
                time.sleep(0.3)
        threading.Thread(target=poll, daemon=True).start()
        print(f'>>> UNPLUG {i + 1}', flush=True)
        t_ask = time.perf_counter()
        turns, k = [], 0
        while time.perf_counter() - t_ask < 300:
            c = clips[k % len(clips)]
            k += 1
            box, t0 = {}, time.perf_counter()
            turn(box, lambda: st.fb.transcribe_samples(audio[c['id']], 'zh'), t0)
            box.update(clip=c['id'], started=t0)
            turns.append(box)
            if 'gone' in seen and sum(1 for b in turns if b['started'] > seen['gone']) >= 2:
                break
        if 'gone' not in seen:
            seen['stop'] = 1
            rec['error'] = 'the stick was not unplugged within 300 s'
            runs.append(rec)
            break
        g = seen['gone']
        for b in turns:  # times relative to the moment Windows lost the stick
            b['start_vs_unplug_s'] = round(b.pop('started') - g, 2)
        rec['unplug_seen_after_ask_s'] = round(g - t_ask, 1)
        rec['turn_in_flight_at_unplug'] = next((b for b in reversed(turns) if b['start_vs_unplug_s'] <= 0), None)
        rec['turns_around_unplug'] = [b for b in turns if b['start_vs_unplug_s'] > -6]
        rec['count_while_unplugged'] = st.count()
        time.sleep(max(0.0, off_s - (time.perf_counter() - g)))
        print(f'>>> PLUG {i + 1}', flush=True)
        t_plug_ask = time.perf_counter()
        while 'back' not in seen and time.perf_counter() - t_plug_ask < 300:
            time.sleep(0.3)
        if 'back' not in seen:
            seen['stop'] = 1
            rec['error'] = 'the stick did not come back within 300 s of asking'
            runs.append(rec)
            break
        b = seen['back']
        rec['off_s'] = round(b - g, 1)
        rec['station_noticed_after_unplug_s'] = round(seen['noticed'] - g, 1) if 'noticed' in seen else None
        back = st.wait(lambda: st.fb.recoveries > rec0 and st.on_chip(), 300)
        seen['stop'] = 1
        rec['back_on_chip_after_plug_s'] = round(time.perf_counter() - b, 1) if back is not None else None
        rec['fallback'] = st.fallback()
        rec['count_after'] = st.count()
        rec['camera_back_on_chip'] = 'UGen300' in str(rec['count_after'].get('served_by'))
        rec['device'] = device_state()
        runs.append(rec)
        write(OUT, report)
        t = rec['turn_in_flight_at_unplug'] or {}
        print('manual', i + 1, '| turn in flight by', t.get('answered_by'), t.get('turn_s'), 's', repr(t.get('text'))[:30],
              '| noticed after', rec['station_noticed_after_unplug_s'], 's | back after plug', rec['back_on_chip_after_plug_s'],
              's | camera on chip', rec['camera_back_on_chip'], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--helper-dir')
    ap.add_argument('--kill-only', action='store_true')
    ap.add_argument('--manual-unplug', type=int, default=0, help='unplug by hand this many times (the station as shipped)')
    args = ap.parse_args()
    os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
    os.environ.setdefault('ROBINSAVE_CHIP_MAX_RESTARTS', '50')
    if not args.manual_unplug:  # the kill test needs a chip generation to kill: keep Qwen on the chip in the child
        os.environ.setdefault('ROBINSAVE_CHIP_FAKE', 'hailo_harness:chip_qwen')
    global OUT
    if args.manual_unplug:
        OUT = RES / 'hailo_recovery_unplug.json'
    report = {'meta': meta(), 'settings': {k: os.environ.get(k) for k in ('ROBINSAVE_CHIP_PROCESS', 'ROBINSAVE_CHIP_FAKE', 'ROBINSAVE_CHIP_MAX_RESTARTS')},
              'kill_after_s': KILL_AFTER_S, 'errors': []}
    write(OUT, report)
    t_start = time.time()
    st = None
    try:
        st = Station()
        report['start'] = {'load_backend_s': st.start_s, 'child': {k: st.fb.primary.info.get(k) for k in ('pid', 'start_s', 'llm_model', 'stt_model', 'camera', 'camera_error')}}
        report['start']['spare_ready_after_s'] = st.wait(lambda: st.fb.spare is not None, 240)
        report['start']['first_count'] = st.count()
        write(OUT, report)
        if args.manual_unplug:
            manual_unplug_runs(st, report, args.manual_unplug)
        else:
            kill_runs(st, report)
        if not args.kill_only and not args.manual_unplug:
            helper = Helper(args.helper_dir)
            if not helper.ready():
                report['unplug_stopped'] = 'the elevated pnputil helper is not running'
            else:
                unplug_runs(st, report, helper)
        report['watch'] = st.watch.summary()
        report['watch_log_tail'] = st.watch.log[-10:]
        report['fallback_end'] = st.fallback()
    except Exception as exc:
        report['errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1500:]})
    finally:
        if st is not None:
            st.watch.stop()
            t = time.perf_counter()
            st.fb.release()
            report['release_s'] = round(time.perf_counter() - t, 1)
        time.sleep(3)
        report['device_end'] = device_state()
        report['kernel_pnp_1010'] = kernel_pnp_events(t_start, ids=(1010,))
        report['kernel_pnp_all_for_stick'] = kernel_pnp_events(t_start, ids=None)
        write(OUT, report)
        print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    main()
