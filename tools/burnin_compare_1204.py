"""Run 25 (12-04): does Dolphin on the UGen300 help or hurt? Puts the numbers side by side.

    python tools/burnin_compare_1204.py      (tools/run_burnin_1204.ps1 runs it once the burn-in has ended)

Reads evaluation/results/burnin_1203.json (8 h, Dolphin on the CPU), burnin_1204_dolphin_chip.json (3 h, Dolphin on the
chip, same station, same card scenes, same pace), their USB event files, and the A/B arms
tw_second_ear_arms_dolphin_ab_ux310uq.json (chip-tw, 10 min each, Dolphin on the CPU then on the chip). Writes the block
'compare_with_burnin_1203' into burnin_1204_dolphin_chip.json. Both burn-ins end with 30 minutes at full speed, which is a
bigger share of 3 h than of 8 h: compare the 'paced' rows (a turn every 20 s), not 'all'.
"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / 'evaluation' / 'results'
B1203, B1204 = RES / 'burnin_1203.json', RES / 'burnin_1204_dolphin_chip.json'
U1203, U1204 = RES / 'burnin_1203_usb_events.json', RES / 'burnin_1204_usb_events.json'
ARMS = RES / 'tw_second_ear_arms_dolphin_ab_ux310uq.json'


def load(p):
    try:
        return json.loads(p.read_text(encoding='utf-8-sig'))
    except Exception:
        return None


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def turns(rep, full_speed):
    cols = rep.get('rounds_compact_columns') or []
    rows = rep.get('rounds_compact') or []
    if not cols or not rows:
        return None
    i_t, i_a, i_f = cols.index('turn_s'), cols.index('answered'), cols.index('full_speed')
    sel = [r for r in rows if full_speed is None or bool(r[i_f]) == full_speed]
    ts = [r[i_t] for r in sel if r[i_t] is not None]
    return {'rounds': len(sel), 'answered': sum(1 for r in sel if r[i_a]), 'over_4_s': sum(1 for t in ts if t > 4),
            'median_s': round(statistics.median(ts), 3) if ts else None, 'p95_s': pct(ts, 0.95), 'max_s': max(ts) if ts else None}


def side(rep, usb):
    if rep is None:
        return None
    s = rep.get('summary') or {}
    live = rep.get('live_count_every_1_5_s') or {}
    cards_all = (s.get('room_cards_now') or {}).get('counts_by') or {}
    chip_cards = sum(v for k, v in cards_all.items() if k == 'chip')
    out = {
        'planned_end': rep.get('planned_end'), 'ended': rep.get('ended'), 'errors': len(rep.get('errors') or []),
        'dolphin_switch': rep.get('dolphin_on_chip_switch', '0 (before the switch existed)'),
        'turns': {'all': turns(rep, None), 'paced': turns(rep, False), 'full_speed': turns(rep, True)},
        'second_ear_in_time': f"{(s.get('second_ear') or {}).get('in_time')}/{(s.get('second_ear') or {}).get('of_rounds')}",
        'cards_served_by': {'station_counter_all_counts': cards_all,
                            'chip_share': round(chip_cards / sum(cards_all.values()), 4) if cards_all else None,
                            'live_count': live.get('cards_by'), 'round_counts': s.get('cards_by')},
        'people_served_by_live_count': live.get('served_by'),
        'count_s_live': {k: live.get(k) for k in ('count_s_median', 'count_s_p95', 'count_s_max', 'counts_over_1_5_s', 'counts')},
        'host_cpu_pct': s.get('host_cpu_pct') or 'not recorded (added 12-04)',
        'chip_temperature_c': s.get('temperature_c'),
        'child_restarts': {'disconnects': s.get('disconnects'), 'recoveries': s.get('recoveries'), 'gave_up': s.get('gave_up'),
                           'heartbeat_found_dead': s.get('heartbeat_found_dead'), 'chip_child_pids': len(s.get('chip_child_pids') or [])},
        'usb_events': None if usb is None else {k: usb.get(k) for k in ('events', 'ugen300_events', 'id_1010')},
        'dolphin': s.get('dolphin'), 'fallback_ear': s.get('fallback_ear'),
    }
    return out


def arms():
    a = load(ARMS)
    if not a:
        return None
    out = {}
    for key in ('chip-tw_dolphin-cpu', 'chip-tw_dolphin-chip'):
        e = a.get(key)
        if not e:
            out[key] = None
            continue
        cam = e.get('camera') or {}
        out[key] = {'rounds': e.get('rounds'), 'errors': e.get('errors'), 'run_errors': len(e.get('run_errors') or []),
                    'label_after_speech_s': e.get('label_after_speech_s'), 'rounds_over_4_s': e.get('rounds_over_4_s'),
                    'host_cpu': e.get('host_cpu'), 'second_ear_in_time': e.get('second_ear_in_time'),
                    'cards_by': cam.get('cards_by'), 'people_served_by': cam.get('people_served_by'), 'count_s': cam.get('count_s'),
                    'dolphin': e.get('dolphin'), 'fallback_ear': e.get('fallback_ear'), 'chip_recoveries': e.get('chip_recoveries')}
    return out


def main():
    b3, b4 = load(B1203), load(B1204)
    if b4 is None:
        print('no', B1204.name, 'yet', flush=True)
        return 1
    block = {
        'how_to_read': ('Same notebook, same station (split C, card v2 on the chip, Taiwanese second ear every turn, same card '
                        'scenes and pace). 1203 = Dolphin on the CPU for 8 h; 1204 = Dolphin on the chip for 3 h. Compare the '
                        'paced turns (the last 30 min at full speed are a bigger share of 3 h). Dolphin on the chip helps if: '
                        'paced p95 and turns over 4 s do not get worse, card counts on the chip stay about the same share, host '
                        'CPU % drops in the arms A/B, no new restarts or USB events, and Dolphin served mostly on the chip.'),
        'burnin_1203_dolphin_cpu': side(b3, load(U1203)),
        'burnin_1204_dolphin_chip': side(b4, load(U1204)),
        'arms_ab_10_min_each': arms(),
    }
    b4['compare_with_burnin_1203'] = block
    B1204.write_text(json.dumps(b4, ensure_ascii=False, indent=1), encoding='utf-8')
    p3 = ((block['burnin_1203_dolphin_cpu'] or {}).get('turns') or {}).get('paced')
    p4 = ((block['burnin_1204_dolphin_chip'] or {}).get('turns') or {}).get('paced')
    print('paced turns 1203 (Dolphin CPU):', p3, flush=True)
    print('paced turns 1204 (Dolphin chip):', p4, flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
