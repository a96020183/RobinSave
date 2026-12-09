"""Run 14: Dolphin (DataoceanAI, Minnan-trained CTC ASR) compiled by us for the Hailo-10H, run on the UGen300.

    python tools/hailo_dolphin_hef.py [--pack planb_hef/dolphin_small] [--limit 0] [--audio-dir planb_hef/taigi_check]

Why: Hailo ships only Whisper for speech. Dolphin-small already understands Minnan (19/36 Taiwanese replies on the
host CPU, against 10 for Paraformer). Its attention uses a relative-position shift the Hailo compiler rejects, so the
desktop rewrote it into dense layers + a constant matmul (sin/cos identities; output identical on 42 elder clips) and
compiled it with DFC 5.3.0. That first rewrite parsed 14.5% off the original; the v3 rewrite (12-03, block-diagonal
position term) parses exactly (docs/MODELS.md). One pass, no autoregressive decoder: fbank on the host, one HEF call, greedy CTC on the host.

A pack folder holds: dolphin.hef (or dolphin.hef.part00, part01, ... joined on first run), tokens.txt, pack.json
(frames, mean/invstd, silence feature row, output order). Runs the 71 Mandarin clips, then the wav folder (refs.json
scored against the teacher and against the desktop model). Writes evaluation/results/hailo_dolphin_hef_<pack>.json.
Nothing else should use the chip meanwhile (stop the station).
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'evaluation'))
from hailo_harness import CLIPS, RES, ROOT, write, zh_clips  # noqa: E402
from hailo_whisper_hef import stats  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# 12-04: the model code lives in backends/dolphin_hef.py (the station's chip child loads it too, ROBINSAVE_DOLPHIN_ON_CHIP=1)
from backends.dolphin_hef import Fbank, HefDolphin, allowed_token, join_parts, trim_silence  # noqa: E402,F401


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack', default='planb_hef/dolphin_small')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--audio-dir', default='planb_hef/taigi_check')
    ap.add_argument('--elders', default='', help='folder of the 42 elder wavs (not in any repository): intent labels only, no text kept')
    ap.add_argument('--tag', default='', help='suffix for the result file name')
    args = ap.parse_args()
    import opencc
    from backends.common import decode_audio
    from benchmark import edit_distance, norm_zh
    from hailo_meta import meta
    cc = opencc.OpenCC('t2s')
    pack = ROOT / args.pack
    out_path = RES / f'hailo_dolphin_hef_{pack.name}{args.tag}.json'
    report = {'meta': meta(device=True), 'pack': json.loads((pack / 'pack.json').read_text(encoding='utf-8')), 'clips': []}
    report['pack'].pop('mean', None); report['pack'].pop('invstd', None); report['pack'].pop('silence_row', None)
    t = time.perf_counter()
    try:
        w = HefDolphin(pack)
    except Exception as exc:
        report['load_error'] = repr(exc)[:800]
        write(out_path, report)
        print('LOAD FAILED', exc)
        raise
    report['load_s'] = round(time.perf_counter() - t, 2)
    report['shapes'] = w.shapes
    print('loaded in', report['load_s'], 's', w.shapes, flush=True)
    clips = zh_clips(args.limit or None)
    errs = ref_len = 0
    # 12-04: the desktop emulator's Mandarin answers for the same pack (plain, script-masked, and with the input moved by
    # at most one 8-bit step = the emulator's own noise floor), so the chip is also compared with the emulator on Mandarin
    emu_file = ROOT / 'evaluation' / f'{pack.name}_emu_zh.json'
    emu = json.loads(emu_file.read_text(encoding='utf-8')) if emu_file.exists() else {}
    emu_keys = sorted({k for v in emu.values() for k in v})
    emu_sc = {k: [0, 0] for k in emu_keys}
    try:
        w.transcribe(decode_audio((CLIPS / (clips[0]['id'] + '.wav')).read_bytes()))  # warm-up, not counted
        for c in clips:
            r = w.transcribe(decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()))
            ref, hyp = norm_zh(c['text'], cc), norm_zh(r['text'], cc)
            e = edit_distance(ref, hyp)
            errs, ref_len = errs + e, ref_len + len(ref)
            for k in emu_keys:
                if emu.get(c['id'], {}).get(k) is not None:
                    er = norm_zh(emu[c['id']][k], cc)
                    r[f'errors_vs_{k}'] = edit_distance(er, hyp)
                    emu_sc[k][0] += r[f'errors_vs_{k}']; emu_sc[k][1] += len(er)
            report['clips'].append({'id': c['id'], 'ref': c['text'], **r, 'errors': e})
            print(c['id'], r['secs'], r['text'], flush=True)
        report['summary'] = {'reply_s': stats([c['secs'] for c in report['clips']]), 'chip_s': stats([c['chip_s'] for c in report['clips']]),
                             'feat_s': stats([c['feat_s'] for c in report['clips']]),
                             'mandarin_cer': round(errs / max(1, ref_len), 4), 'clips': len(report['clips']),
                             **{f'mandarin_cer_vs_{k}': round(e / max(1, n), 4) for k, (e, n) in emu_sc.items()}}
        print(json.dumps(report['summary'], ensure_ascii=False), flush=True)
        ad = ROOT / args.audio_dir
        if ad.exists():
            refs = json.loads((ad / 'refs.json').read_text(encoding='utf-8')) if (ad / 'refs.json').exists() else {}
            keys = sorted({k for v in refs.values() for k in v if k not in ('secs',)})
            sc = {k: [0, 0] for k in keys}
            report['extra'] = {}
            for f in sorted(ad.glob('*.wav')):
                r = w.transcribe(decode_audio(f.read_bytes()))
                for k in keys:
                    if refs.get(f.stem, {}).get(k):
                        ref = norm_zh(refs[f.stem][k], cc)
                        r[f'errors_vs_{k}'] = edit_distance(ref, norm_zh(r['text'], cc))
                        sc[k][0] += r[f'errors_vs_{k}']; sc[k][1] += len(ref)
                report['extra'][f.stem] = r
                print(f.stem, r['secs'], r['text'], flush=True)
            report['extra_summary'] = {'clips': len(report['extra']), 'reply_s': stats([v['secs'] for v in report['extra'].values()]),
                                       **{f'cer_vs_{k}': round(e / max(1, n), 4) for k, (e, n) in sc.items()}}
            print(json.dumps(report['extra_summary'], ensure_ascii=False), flush=True)
        ed = (ROOT / args.elders).resolve() if args.elders else None
        if ed and ed.exists():
            report['elders'] = elder_intents(w, ed, decode_audio)
            print(json.dumps(report['elders']['summary'], ensure_ascii=False), flush=True)
        elif args.elders:
            report['elders'] = {'error': f'no elder folder at {ed}'}
    finally:
        w.release()
        write(out_path, report)


LABEL = ['QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT', 'REFUSE', 'VERIFY_INDEPENDENT', 'COMPLY']
MANDARIN_ELDER = '1129_1158'  # the one elder who answered in Mandarin; the other six answered in Taiwanese (36 replies)


def elder_intents(w, folder, decode_audio):
    """The 42 real elder replies: Dolphin on the chip hears, the station's own classifier labels (backends.cpu_kit), as
    the desktop's fusion_sim.py scored the CPU ears (taiwanese_36: 17/36 for Dolphin on the CPU). Labels only."""
    from backends import cpu_kit
    from backends.common import RULES_DATE, normalize_transcript
    kit = cpu_kit(threads=4)
    be = getattr(kit, 'backend', kit)
    rows = []
    for f in sorted(folder.glob('*.wav')):
        who, p = f.stem.rsplit('_p', 1)
        r = w.transcribe(decode_audio(f.read_bytes()))
        t = normalize_transcript(r['text'] or '', 'zh')
        res = be.intent(t) if t.strip() else {'intent': 'OTHER', 'guard_applied': False}
        got = res['intent']
        # 12-04: rule = a written rule set the label (a COMPLY from a rule rewinds at once; from the model alone, a volunteer checks)
        rows.append({'id': f.stem, 'taiwanese': who != MANDARIN_ELDER, 'want': LABEL[int(p) - 1], 'got': got,
                     'rule': bool(res.get('guard_applied')),
                     # 12-05: the rule's label when a rule read REFUSE / VERIFY_INDEPENDENT and the model read COMPLY (then got is
                     # COMPLY from the model alone, and a person is asked)
                     'rule_label': res.get('rule_label'),
                     # 12-05b: the label is a refusal / own check and the reply names a money action: a person confirms it
                     'ask': bool(res.get('ask')), 'raw': res.get('raw_model_intent'),
                     'masked': r['masked'], 'secs': r['secs'], 'chip_s': r['chip_s']})
    tw = [r for r in rows if r['taiwanese']]
    s = {'elder_42': f"{sum(r['got'] == r['want'] for r in rows)}/{len(rows)}",
         'taiwanese_36': f"{sum(r['got'] == r['want'] for r in tw)}/{len(tw)}",
         'empty_or_other': sum(r['got'] == 'OTHER' for r in rows),
         'false_agree_by_rule': sum(r['got'] == 'COMPLY' and r['rule'] and r['want'] != 'COMPLY' for r in rows), 'masked_replies': sum(r['masked'] for r in rows),
         'chip_s': stats([r['chip_s'] for r in rows]), 'desktop_cpu_reference': 'Dolphin-base on the CPU: taiwanese_36 17/36'}
    return {'summary': s, 'rules_date': RULES_DATE, 'rows': rows}


if __name__ == '__main__':
    main()
