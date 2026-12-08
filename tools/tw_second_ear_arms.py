"""Run 18 (12-02 night): 'take the chip away, what is lost?' on the station as it ships, same notebook, same clips.
The judges' first question. Three arms, each a paced group session (a reply every 20 s, the kiosk's camera count every
1.5 s on 8 held-out public photos used in turn, `card_scenes` in the result file; the first runs used
docs/group_tv_room_count.jpg), run one after another in their own process:
  cpu0     no chip, no second ear: the CPU ear (Paraformer, Dolphin when Paraformer makes no sense) + classifier + CPU camera
  cpu-tw   no chip, the Taiwanese second ear ALSO on the CPU (encoder and decoder): what the station would need without the stick
  chip-tw  the station as shipped (split C): CPU ear + classifier; the UGen300 child holds the camera and the Taiwanese
           ear's encoder (decoder on the host)
Both second-ear arms go through the product's own SplitBackend, so the money-moment rule ('chip agrees -> rewind') is
exactly the shipped code. Per arm: speech-end-to-label seconds (median / p95 / max, rounds over 4 s), how often the
second ear made it in time for the label, host CPU % (mean, peak, while working), camera counts/s and who served them.
--cores 0,2 pins the process (and the chip child) to two physical cores: a smaller kit PC.
Clips: the 71 Mandarin clips and, if --elders is given and exists, the 42 elder clips (labels only, no text kept).

    python tools/tw_second_ear_arms.py --arm cpu0|cpu-tw|chip-tw [--minutes 10] [--cores 0,2] [--elders <folder with the wav files>]
Stop the station first.

--cards v2 (12-03, default v1 = unchanged): the camera counts as the station does with ROBINSAVE_CARD_MODEL=v2, through
room.RoomCounter.count() every 1.5 s (skipped while one runs), 5 frames captured a count at the webcam's pace from frames
with raised cards (held-out public photos at 1920 px, hailo_overnight_c.make_scenes). cpu0 / cpu-tw: people and cards on
the CPU (CpuCardDetector; the product reads one frame a count on the CPU, RoomCounter.card_frames). chip-tw: the chip
child holds the person detector and the card HEF (chip_process.ChipDetector / ChipCardDetector, the station's path),
the CPU detectors as spares. Per arm the camera part adds: count seconds, counts a second, who found the people and who
read the cards of each count, frames a count read.

--dolphin cpu|chip (12-04, tools/run_burnin_1204.ps1): the FallbackEar's Dolphin on the host CPU (ROBINSAVE_DOLPHIN_ON_CHIP=0)
or on the UGen300 child (=1, backends/cpu.ChipDolphinEar). Without --dolphin the variable is left as it is, and the station
decides: on the chip when the Dolphin pack is there (its default since 12-04; the arms of 12-03 had Dolphin on the CPU); the arm's key gets _dolphin-cpu / _dolphin-chip and
the entry adds which Dolphin served and how often (/api/health's 'dolphin' and 'fallback_ear' blocks).
"""
import argparse
import os
import sys
import threading
import time
import traceback
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hailo_harness import CLIPS, RES, ROOT, write, zh_clips  # noqa: E402
from hailo_meta import meta  # noqa: E402
from hailo_three_arms import Tagged, keep_awake, session, stats  # noqa: E402

OUT = RES / 'tw_second_ear_arms.json'
PACK = ROOT / 'planb_hef' / 'tw_v5_hybrid'


class CpuTwEar:
    """The Taiwanese ear with its encoder on the CPU, shaped like the chip's second ear for SplitBackend."""

    def __init__(self, threads):
        from backends.tw_ear import TwEar
        self.ear = TwEar(str(PACK), encoder='cpu', threads=threads)

    def transcribe_samples(self, samples, language='zh', *a, **k):
        o = self.ear.transcribe(samples)
        return {'text': o['text'], 'stt_engine': 'taiwanese-whisper'}

    def release(self):
        try:
            self.ear.release()
        except Exception:
            pass


class CardCamera(threading.Thread):
    """The kiosk's live count with v2 cards: RoomCounter.count() every 1.5 s, skipped while one runs."""

    def __init__(self, counter, phase, every_s=1.5):
        super().__init__(daemon=True)
        self.counter, self.phase, self.every_s = counter, phase, every_s
        self.rows, self.errors, self.stop = [], [], threading.Event()

    def run(self):
        from backends import room
        while not self.stop.is_set():
            t0 = time.perf_counter()
            try:
                out = self.counter.count()
                w = str(out.get('served_by'))
                people = 'chip' if 'Hailo-10H' in w else 'cpu (chip busy)' if 'busy' in w else 'cpu (chip failed)' if 'failed' in w else 'cpu'
                self.rows.append((self.phase.now, time.perf_counter() - t0, people, out.get('cards_by'), out.get('frames'),
                                  sum(out.get(c, 0) for c in room.COLOURS), out.get('split_ms')))
            except Exception as exc:
                self.errors.append(repr(exc)[:160])
                time.sleep(0.2)
            self.stop.wait(max(0.0, t0 + self.every_s - time.perf_counter()))

    def summary(self, phase_spans, wall):
        def tally(i):
            d = {}
            for r in self.rows:
                d[str(r[i])] = d.get(str(r[i]), 0) + 1
            return d
        out = {'cards': 'v2', 'counts': len(self.rows), 'counts_per_s': round(len(self.rows) / wall, 3) if wall else None,
               'fps_overall': round(len(self.rows) / wall, 3) if wall else None, 'errors': len(self.errors), 'first_errors': self.errors[:5],
               'count_s': stats([r[1] for r in self.rows]), 'count_s_while_working': stats([r[1] for r in self.rows if r[0] == 'working']),
               'counts_over_1_5_s': sum(1 for r in self.rows if r[1] > 1.5),
               'people_served_by': tally(2), 'cards_by': tally(3), 'frames_per_count': tally(4), 'cards_counted_median': stats([r[5] for r in self.rows])}
        splits = [r[6] for r in self.rows if len(r) > 6 and r[6]]
        if splits:  # 12-04: one count split into waiting for the camera lock, grabbing frames, models, the rest (ms)
            out['count_split_ms'] = {k: stats([d[k] for d in splits]) for k in splits[0]}
        out['served_by'] = out['cards_by']
        return out


class Arm:
    camera_mode = 'kiosk'

    def __init__(self, kind, llm_threads, yolo_threads, tw_threads, cards='v1', scenes=None):
        from backends import SplitBackend, cpu_kit, room
        self.kind, self.cfg, self.extra = kind, {'yolo': yolo_threads}, {}
        self.cards, self.scenes, self.counter = cards, scenes, None
        if cards == 'v2':
            os.environ['ROBINSAVE_CARD_MODEL'] = 'v2'  # the chip child loads the card HEF next to the person detector
        if kind == 'chip-tw':
            os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
            os.environ.pop('ROBINSAVE_CHIP_FAKE', None)
            os.environ.setdefault('ROBINSAVE_TW_PACK', str(PACK))
            from backends import load_backend
            from backends.chip_process import ChipDetector, ChipWatch
            self.be = load_backend('auto', threads=llm_threads, chip_camera=True)
            if not isinstance(self.be, SplitBackend):
                raise RuntimeError(f'the chip did not come up (got {type(self.be).__name__})')
            self.watch = ChipWatch(self.be.chip)
            fd = room.FallbackDetector(ChipDetector(self.be.chip, self.watch), room.CpuPersonDetector(threads=yolo_threads))
            self.det = Tagged(fd, served_of=lambda: 'chip' if 'UGen300' in str(fd.served) and 'busy' not in str(fd.served)
                              and 'failed' not in str(fd.served) else 'cpu')
            if cards == 'v2':
                from backends import card_v2
                from backends.chip_process import ChipCardDetector
                finder = card_v2.CardFinder(card_v2.CpuCardDetector(threads=2))
                if getattr(self.be.chip.primary, 'cards_on_chip', False):
                    finder.use_chip(ChipCardDetector(self.be.chip, self.watch))
                else:
                    self.extra['cards_not_on_chip'] = (getattr(self.be.chip.primary, 'info', None) or {}).get('cards_error')
                self.counter = room.RoomCounter(detector=fd, image=scenes, image_frames=5, cards=finder)
            try:
                self.extra['chip_health'] = {k: v for k, v in (self.be.health() or {}).items() if k in ('chip', 'split', 'ears')}
            except Exception as exc:
                self.extra['chip_health_error'] = repr(exc)[:160]
        else:
            self.watch = None
            kit = cpu_kit(threads=llm_threads)
            self.be = SplitBackend(kit, CpuTwEar(tw_threads)) if kind == 'cpu-tw' else kit
            self.det = Tagged(room.CpuPersonDetector(threads=yolo_threads))
            if cards == 'v2':
                from backends import card_v2
                self.counter = room.RoomCounter(detector=room.CpuPersonDetector(threads=yolo_threads), image=scenes, image_frames=5,
                                                cards=card_v2.CardFinder(card_v2.CpuCardDetector(threads=2)))
        self.split = kind != 'cpu0'
        self.own_camera = None  # v1: hailo_three_arms' kiosk camera, unchanged
        if self.counter is not None:
            self.extra['card_finder'] = self.counter.cards.name
            self.own_camera = lambda phase: CardCamera(self.counter, phase)

    def second_engine(self, samples):
        """Which second ear is really answering (the chip child may have fallen back to Hailo's own Whisper)."""
        if not self.split:
            return None
        return (self.be.chip.transcribe_samples(samples, 'zh') or {}).get('stt_engine')

    def turn(self, samples):
        t0 = time.perf_counter()
        heard = self.be.transcribe_samples(samples, 'zh')
        ear_s = time.perf_counter() - t0
        lab = self.be.intent(heard.get('text') or '')
        return {'intent': lab.get('intent'), 'ear_s': round(ear_s, 3), 'stt_by': heard.get('ear_used') or 'cpu', 'intent_by': 'cpu',
                'second_in_time': (lab.get('second_ear') is not None) if self.split else None,
                'second_label': lab.get('second_label'), 'rule': bool(lab.get('guard_applied'))}

    def release(self):
        if self.watch is not None:
            self.watch.stop()
        for part in (getattr(self.be, 'chip', None), getattr(self.be, 'cpu', None), self.be):
            try:
                if part is not None and hasattr(part, 'release'):
                    part.release()
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', choices=('cpu0', 'cpu-tw', 'chip-tw'), required=True)
    ap.add_argument('--minutes', type=float, default=10)
    ap.add_argument('--cores', help='pin to these logical cores, e.g. 0,2 (one thread on each physical core)')
    ap.add_argument('--elders', default=os.environ.get('ROBINSAVE_ELDER_AUDIO', '../elder-audio/wav'),
                    help='folder with the older adults\' wav files (not published); without it only the Mandarin clips are used')
    ap.add_argument('--out', default=OUT.name, help='file name under evaluation/results (another host: add its tag)')
    ap.add_argument('--cards', choices=('v1', 'v2'), default='v1', help='v2: the camera counts with the v2 card detector (see above)')
    ap.add_argument('--scenes', type=int, default=8, help='--cards v2: frames with raised cards to count')
    ap.add_argument('--dolphin', choices=('cpu', 'chip'), default=None, help='the FallbackEar\'s Dolphin on the CPU or on the chip (12-04 A/B)')
    args = ap.parse_args()
    if args.dolphin:
        os.environ['ROBINSAVE_DOLPHIN_ON_CHIP'] = '1' if args.dolphin == 'chip' else '0'
    out_path = RES / args.out
    from backends.common import decode_audio
    cores = [int(c) for c in args.cores.split(',')] if args.cores else None
    if cores:
        psutil.Process().cpu_affinity(cores)  # the chip child started later inherits it
    llm, yolo, tw = (2, 1, 2) if cores else (4, 2, 2)
    clips = zh_clips()
    audio = {c['id']: decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()) for c in clips}
    edir = (ROOT / args.elders).resolve()
    elders = sorted(edir.glob('*.wav')) if edir.exists() else []
    for f in elders:
        audio[f.stem] = decode_audio(f.read_bytes())
    # interleave: two Mandarin replies, one elder reply, so a 10-minute arm hears both kinds
    order, ei = [], 0
    for i, c in enumerate(clips):
        order.append(c)
        if elders and i % 2 == 1 and ei < len(elders):
            order.append({'id': elders[ei].stem, 'elder': True})
            ei += 1
    report = __import__('json').loads(out_path.read_text(encoding='utf-8')) if out_path.exists() else {}
    key = args.arm + ('_cores' + ''.join(map(str, cores)) if cores else '') + (f'_dolphin-{args.dolphin}' if args.dolphin else '')
    entry = report[key] = {'meta': meta(device=args.arm == 'chip-tw'), 'pinned_logical_cores': cores,
                           'threads': {'classifier': llm, 'camera': yolo, 'taiwanese_ear_cpu': tw if args.arm == 'cpu-tw' else None},
                           'clips': {'mandarin': len(clips), 'elders': len(elders)}, 'run_errors': []}
    write(out_path, report)
    arm = None
    keep_awake(True)
    try:
        scenes = None
        if args.cards == 'v2':
            from hailo_overnight_c import make_scenes
            scenes, entry['card_scenes'] = make_scenes(args.scenes, 5)
            scenes = ','.join(str(ROOT / x) for x in scenes.split(','))
            entry['card_scenes'].pop('truth', None)
        t = time.perf_counter()
        arm = Arm(args.arm, llm, yolo, tw, cards=args.cards, scenes=scenes)
        entry['start_s'] = round(time.perf_counter() - t, 1)
        entry.update(arm.extra)
        warm = audio[clips[0]['id']]
        arm.turn(warm)
        entry['second_engine'] = arm.second_engine(warm)
        s, rows = session(arm, args.minutes, order, audio)
        entry.update(s)
        entry['ear_s'] = stats([r['ear_s'] for r in rows if r.get('ear_s')])
        if arm.split:
            done = [r for r in rows if 'error' not in r]
            entry['second_ear_in_time'] = f"{sum(1 for r in done if r.get('second_in_time'))}/{len(done)}"
            entry['money_moment'] = {'model_only_comply': sum(1 for r in done if r.get('intent') == 'COMPLY' and not r.get('rule')),
                                     'chip_label_given': sum(1 for r in done if r.get('second_label')),
                                     'chip_agrees': sum(1 for r in done if r.get('second_label') == 'COMPLY')}
        try:  # 12-04: which Dolphin heard (CPU / chip, and why the CPU when the chip was asked)
            h = arm.be.health() or {}
            entry['dolphin'], entry['fallback_ear'] = h.get('dolphin'), h.get('fallback_ear')
            entry['chip_process_end'] = {k: v for k, v in ((h.get('chip') or {}).get('process') or {}).items()
                                         if k in ('alive', 'calls', 'dolphin_on_chip', 'dolphin_error', 'cards_on_chip', 'camera_yielded_to_speech')}
            entry['chip_recoveries'] = ((h.get('chip') or {}).get('fallback') or {}).get('recoveries')
        except Exception as exc:
            entry['dolphin_health_error'] = repr(exc)[:160]
        entry['rounds_detail'] = [{k: r.get(k) for k in ('clip', 'audio_s', 'label_s', 'ear_s', 'intent', 'rule', 'second_in_time', 'second_label', 'error')}
                                  for r in rows]
        print(key, 'label', entry.get('label_after_speech_s'), 'cpu', entry['host_cpu'], 'cam', entry['camera']['fps_overall'],
              'second in time', entry.get('second_ear_in_time'), flush=True)
    except Exception as exc:
        entry['run_errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1500:]})
        print(key, 'FAILED', repr(exc)[:200], flush=True)
    finally:
        keep_awake(False)
        if arm is not None:
            arm.release()
        write(out_path, report)
        print('Wrote', out_path, key, flush=True)


if __name__ == '__main__':
    main()
