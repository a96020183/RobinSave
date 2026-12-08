"""Run 17: the deciding comparison. The SAME Taiwanese Whisper-Base v5 (decoder on the host
CPU with a KV cache), its encoder on each engine this laptop has:
  chip      the UGen300 (our DFC-compiled encoder HEF)
  cpu       onnxruntime on the i7-7500U
  ov-gpu    OpenVINO on the laptop's Intel HD 620 (static input shape)
  ov-cpu    OpenVINO on the CPU
Each engine hears the 71 Mandarin clips, the 60 public Taiwanese clips (planb_hef/taigi_check) and, if present, the 42
real elder clips (private audio repo next to this one). Per engine: seconds per reply (median / p95, encoder and decoder
apart), whole-machine CPU %, and whether its text equals the chip's. Then the station's money moment with 'the chip's
ear agrees -> rewind at once' on BOTH the elder clips and the 71 Mandarin clips (a classifier mis-label on clean
Mandarin is not caught by a second ear that hears the same words, so the Mandarin row is the safety check).
Results carry labels and scores only: no audio, no elder transcripts. Saved after every engine.

    python tools/tw_ear_compare.py --pack planb_hef/tw_v5_hybrid [--elders <folder with the wav files>] [--out tw_ear_compare.json]
Stop the station first.
"""
import argparse
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hailo_harness import CLIPS, RES, ROOT, write, zh_clips  # noqa: E402
from hailo_whisper_hef import stats  # noqa: E402

LABEL = ['QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT', 'REFUSE', 'VERIFY_INDEPENDENT', 'COMPLY']


def make(kind, pack):
    from backends.tw_ear import TwEar
    if kind == 'chip':
        import hailo_platform as hp
        params = hp.VDevice.create_params()
        if hasattr(hp, 'HailoSchedulingAlgorithm'):
            params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
        vd = hp.VDevice(params)
        try:
            ear = TwEar(pack, encoder='hef', vdevice=vd)
        except Exception:
            vd.release()
            raise
        ear._vd = vd
        return ear
    if kind == 'cpu':
        return TwEar(pack, encoder='cpu', threads=2)
    if kind in ('dml0', 'dml1'):  # any GPU through DirectML (onnxruntime-directml)
        return TwEar(pack, encoder='dml', device=kind[-1], threads=2)
    return TwEar(pack, encoder='openvino', device={'ov-gpu': 'GPU', 'ov-gpu1': 'GPU.1'}.get(kind, 'CPU'), threads=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack', default='planb_hef/tw_v5_hybrid')
    ap.add_argument('--elders', default=os.environ.get('ROBINSAVE_ELDER_AUDIO', '../elder-audio/wav'),
                    help='folder with the older adults\' wav files (not published); without it that part is skipped')
    ap.add_argument('--engines', default='chip,cpu,ov-gpu,ov-cpu')
    ap.add_argument('--out', default='tw_ear_compare.json')
    args = ap.parse_args()
    import psutil
    import opencc
    from backends.common import decode_audio, normalize_transcript
    from benchmark import edit_distance, norm_zh
    cc = opencc.OpenCC('t2s')
    out_path = RES / args.out
    pack = ROOT / args.pack
    zhc = zh_clips(None)
    zh = [(c['id'], decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()), c['text']) for c in zhc]
    tdir = ROOT / 'planb_hef' / 'taigi_check'
    refs = json.loads((tdir / 'refs.json').read_text(encoding='utf-8'))
    tw = [(f.stem, decode_audio(f.read_bytes()), refs.get(f.stem, {}).get('teacher')) for f in sorted(tdir.glob('*.wav'))]
    edir = (ROOT / args.elders).resolve()
    el = [(f.stem, decode_audio(f.read_bytes())) for f in sorted(edir.glob('*.wav'))] if edir.exists() else []
    report = {'pack': args.pack, 'sets': {'mandarin': len(zh), 'taigi_public': len(tw), 'elders': len(el)}, 'engines': {}}
    if not el:
        report['elders_note'] = f'no elder clips found at {edir}'
    texts = {}
    for kind in args.engines.split(','):
        r = {}
        report['engines'][kind] = r
        try:
            ear = make(kind, pack)
            r['where'] = ear.where
            ear.transcribe(zh[0][1])  # warm-up
            for name, items in (('mandarin', zh), ('taigi_public', tw), ('elders', [(k, a, None) for k, a in el])):
                if not items:
                    continue
                psutil.cpu_percent(None)
                outs = []
                for k, a, ref in items:
                    o = ear.transcribe(a)
                    o['id'] = k
                    if ref:
                        o['errors'] = edit_distance(norm_zh(ref, cc), norm_zh(o['text'], cc)); o['ref_len'] = len(norm_zh(ref, cc))
                    outs.append(o)
                s = {'secs': stats([o['secs'] for o in outs]), 'enc_s': stats([o['enc_s'] for o in outs]), 'dec_s': stats([o['dec_s'] for o in outs]),
                     'machine_cpu_pct': psutil.cpu_percent(None)}
                if name != 'elders':
                    s['cer'] = round(sum(o['errors'] for o in outs) / max(1, sum(o['ref_len'] for o in outs)), 4)
                r[name] = s
                texts[(kind, name)] = {o['id']: o['text'] for o in outs}
                print(kind, name, json.dumps(s), flush=True)
            if kind != 'chip':
                r['same_text_as_chip'] = {n: f"{sum(texts[(kind, n)][i] == texts[('chip', n)].get(i) for i in texts[(kind, n)])}/{len(texts[(kind, n)])}"
                                          for n in ('mandarin', 'taigi_public', 'elders') if (kind, n) in texts and ('chip', n) in texts}
            try:
                ear.release()
                if hasattr(ear, '_vd'):
                    ear._vd.release()
            except Exception:
                pass
        except Exception as exc:
            r['run_error'] = repr(exc)[:300]
            r['trace'] = traceback.format_exc()[-1200:]
            print(kind, 'FAILED', repr(exc)[:200], flush=True)
        write(out_path, report)
    # the station's money moment with 'chip agrees -> rewind at once', labels only
    judge = 'chip' if any(k == 'chip' for k, _ in texts) else next((k for k, _ in texts), None)
    if judge:
        try:
            from backends import cpu_kit
            kit = cpu_kit(threads=4)
            be = getattr(kit, 'backend', kit)
            fe = getattr(kit, 'ear', None)

            def lab(t):
                t = normalize_transcript(t or '', 'zh')
                return be.intent(t) if t.strip() else {'intent': 'OTHER', 'guard_applied': False}

            def station(a):
                return (fe.transcribe_samples(a, 'zh') if fe is not None else be.transcribe_samples(a, 'zh'))['text']

            def outcome(r, use_chip):
                if r['station'] != 'COMPLY':
                    return 'none'
                if r['rule'] or (use_chip and r['chip'] == 'COMPLY'):
                    return 'rewind'
                return 'person'

            mm = {'second_ear': judge}
            for setname, items in (('elders', [(k, a, LABEL[int(k.rsplit('_p', 1)[1]) - 1]) for k, a in el]),
                                   ('mandarin', [(c['id'], a, c['expected']) for c, (_, a, _) in zip(zhc, zh)])):
                if not items or (judge, setname) not in texts:
                    continue
                rows = []
                for k, a, want in items:
                    s = lab(station(a))
                    rows.append({'id': k, 'want': want, 'station': s['intent'], 'rule': bool(s.get('guard_applied')),
                                 'chip': lab(texts[(judge, setname)][k])['intent']})
                pol = {}
                for name, use in (('now', False), ('chip agrees -> rewind', True)):
                    o = [(outcome(r, use), r['want'] == 'COMPLY') for r in rows]
                    pol[name] = {'right_rewinds': sum(a == 'rewind' and y for a, y in o), 'wrong_rewinds': sum(a == 'rewind' and not y for a, y in o),
                                 'person_checks': sum(a == 'person' for a, y in o), 'missed_agreements': sum(a == 'none' and y for a, y in o)}
                mm[setname] = {'station_right': f"{sum(r['station'] == r['want'] for r in rows)}/{len(rows)}",
                               'chip_ear_right': f"{sum(r['chip'] == r['want'] for r in rows)}/{len(rows)}", 'policies': pol,
                               'rows': [{k: r[k] for k in ('id', 'want', 'station', 'rule', 'chip')} for r in rows]}
                print(setname, json.dumps(pol), flush=True)
            mm['desktop_stand_in_12_02_elders'] = {'now': 'person 17, wrong 0', 'chip agrees -> rewind': 'person 9, right rewinds 6, wrong 2, missed 0'}
            report['money_moment'] = mm
        except Exception as exc:
            report['money_moment_error'] = repr(exc)[:300]
            print('money moment FAILED', repr(exc)[:200], flush=True)
    write(out_path, report)


if __name__ == '__main__':
    main()
