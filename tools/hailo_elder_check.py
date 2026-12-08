"""Run 16.5: the 42 real elder clips on the UGen300 (the recordings are kept privately, outside this repository; a copy
is put next to it for the run and deleted after). Writes labels and scores only: no audio, no transcripts.

    python tools/hailo_elder_check.py --audio <folder with the wav files> --pack planb_hef/tw_base_10s_w10_v5

Per clip, with the station's own CPU classifier and guards:
  station  the default ear: Paraformer, Dolphin-small when Paraformer's text is OTHER or empty (backends.cpu.FallbackEar)
  P, D     Paraformer alone, Dolphin alone (the free CPU 'second opinion')
  chip     our Taiwanese Whisper-Base HEF (InferModel, host gets the logits): its label and mean token probability
Then the desktop's question (12-02, with a desktop stand-in for the chip): which disagreement best flags a wrong label,
above all at the money moment (station says COMPLY)? Writes evaluation/results/hailo_elder_check.json.
Nothing else may use the chip meanwhile.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hailo_harness import RES, ROOT, write  # noqa: E402
from hailo_whisper_hef import HefWhisper, stats  # noqa: E402

LABEL = ['QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT', 'REFUSE', 'VERIFY_INDEPENDENT', 'COMPLY']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--audio', default=os.environ.get('ROBINSAVE_ELDER_AUDIO', '../elder-audio/wav'),
                    help='folder with the older adults\' wav files (not published); default: ROBINSAVE_ELDER_AUDIO')
    ap.add_argument('--pack', default='planb_hef/tw_base_10s_w10_v5')
    args = ap.parse_args()
    from backends import cpu_kit
    from backends.common import decode_audio, normalize_transcript
    audio = (ROOT / args.audio).resolve()
    wavs = sorted(audio.glob('*.wav'))
    if not wavs:
        sys.exit(f'no wav files in {audio}')
    kit = cpu_kit(threads=4)
    be, ear = kit.backend, kit.ear
    if not hasattr(ear, 'second'):
        sys.exit('the station ear is not the Paraformer -> Dolphin fallback (is models/asr_tw/*dolphin-small* there?)')

    def lab(text):
        t = normalize_transcript(text or '', 'zh')
        return be.intent(t)['intent'] if t.strip() else 'OTHER'
    chip = HefWhisper(ROOT / args.pack)
    rows, t0 = [], time.time()
    try:
        for f in wavs:
            who, p = f.stem.rsplit('_p', 1)
            a = decode_audio(f.read_bytes())
            ptxt = ear.first.transcribe_samples(a, 'zh')['text']
            dtxt = ear.second.transcribe_samples(a, 'zh')['text']
            c = chip.transcribe(a)
            r = {'id': f.stem, 'tw': who != '1129_1158', 'want': LABEL[int(p) - 1], 'ip': lab(ptxt), 'id_': lab(dtxt),
                 'ichip': lab(c['text']), 'chip_p_mean': c['p_mean'], 'chip_secs': c['secs'], 'chip_steps': c['steps']}
            r['station'] = r['ip'] if r['ip'] != 'OTHER' else r['id_']
            r['ok'] = r['station'] == r['want']
            rows.append(r)
            print(f.stem, r['want'], r['station'], r['ichip'], c['secs'], flush=True)
    finally:
        chip.release()
    wrong = [r for r in rows if not r['ok']]
    right = [r for r in rows if r['ok']]
    comply = [r for r in rows if r['want'] == 'COMPLY']
    false_comply = [r for r in rows if r['station'] == 'COMPLY' and r['want'] != 'COMPLY']
    sig = {'chip label differs': lambda r: r['ichip'] != r['station'],
           'chip mean prob < 0.5': lambda r: r['chip_p_mean'] < 0.5,
           'cpu: Paraformer vs Dolphin label differs': lambda r: r['ip'] != r['id_']}
    report = {'what': 'Run 16.5: 42 real elder clips; labels and scores only (no audio, no transcripts)',
              'pack': args.pack, 'clips': len(rows), 'seconds': round(time.time() - t0),
              'right': {'station': sum(r['ok'] for r in rows), 'station_taiwanese_36': sum(r['ok'] for r in rows if r['tw']),
                        'paraformer_alone': sum(r['ip'] == r['want'] for r in rows), 'dolphin_alone': sum(r['id_'] == r['want'] for r in rows),
                        'chip_whisper_alone': sum(r['ichip'] == r['want'] for r in rows),
                        'chip_whisper_taiwanese_36': sum(r['ichip'] == r['want'] for r in rows if r['tw'])},
              'chip_secs': stats([r['chip_secs'] for r in rows]),
              'signals': {n: {'wrong_flagged': f'{sum(map(f, wrong))}/{len(wrong)}', 'right_flagged': f'{sum(map(f, right))}/{len(right)}',
                              'real_comply_disturbed': f'{sum(map(f, comply))}/{len(comply)}',
                              'false_comply_caught': f'{sum(map(f, false_comply))}/{len(false_comply)}'} for n, f in sig.items()},
              'desktop_stand_in_12_02': {'station': '23/42 (taiwanese 17/36)', 'chip_whisper_alone': '24/42',
                                         'chip label differs': 'wrong 15/19, right 8/23, real comply disturbed 1/7, false comply caught 7/10',
                                         'cpu label differs': 'wrong 12/19, right 10/23, real comply disturbed 3/7, false comply caught 7/10'},
              'rows': rows}
    write(RES / 'hailo_elder_check.json', report)
    print(json.dumps({k: report[k] for k in ('right', 'chip_secs', 'signals')}, ensure_ascii=False, indent=1), flush=True)


if __name__ == '__main__':
    main()
