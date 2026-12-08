"""Slide 4 three times (tools/run_speed_x3_1208.ps1): the median of the three runs for each arm.

Reads evaluation/results/tw_second_ear_arms_cardv2_x3r<1..3>_<tag>.json. For each arm and each number Slide 4 shows
(one card count, median s; card counts a second; machine CPU, mean %; end of speech to label, median s; replies over 4 s;
errors) it keeps the three per-run values and their median.

    python tools/summarize_speed_x3.py [--tag ux310uq]  -> evaluation/results/speed_x3_1208_<tag>.json
"""
import argparse
import json
import statistics
from pathlib import Path

R = Path(__file__).resolve().parents[1] / 'evaluation' / 'results'
FIELDS = {'count_s_median': ('camera', 'count_s', 'median'), 'counts_per_s': ('camera', 'counts_per_s'),
          'host_cpu_mean_pct': ('host_cpu', 'mean_pct'), 'label_after_speech_median_s': ('label_after_speech_s', 'median'),
          'rounds_over_4_s': ('rounds_over_4_s',), 'errors': ('errors',)}


def dig(d, path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', default='ux310uq')
    a = ap.parse_args()
    runs = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(R.glob(f'tw_second_ear_arms_cardv2_x3r[123]_{a.tag}.json'))]
    out = {'runs': len(runs), 'what': 'Slide 4, three 10-minute runs per arm in alternating order; median of the three',
           'source': [f'tw_second_ear_arms_cardv2_x3r{i}_{a.tag}.json' for i in (1, 2, 3)], 'arms': {}}
    for run in runs:
        for key, entry in run.items():
            arm = out['arms'].setdefault(key, {f: [] for f in FIELDS})
            for f, path in FIELDS.items():
                arm[f].append(dig(entry, path))
    for key, arm in out['arms'].items():
        for f in FIELDS:
            vals = [v for v in arm[f] if isinstance(v, (int, float))]
            arm[f] = {'runs': arm[f], 'median': statistics.median(vals) if vals else None}
    (R / f'speed_x3_1208_{a.tag}.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    for key, arm in out['arms'].items():
        print(key, {f: arm[f]['median'] for f in FIELDS})


if __name__ == '__main__':
    main()
