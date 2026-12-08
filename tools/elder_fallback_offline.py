"""The product's ear rule on the 42 real elder replies, with Dolphin-base on the UGen300 as the fallback (12-04).
FallbackEar (backends/cpu.py): Paraformer's label stands unless it is OTHER; then the fallback ear's label is used.
(12-05c: OTHER with a rule reading stands too: the rules read a refusal or an own check in Paraformer's text.)
Both labels are already measured, so this only combines them (labels only, no text, no audio):
  - Paraformer and Dolphin-small labels: the desktop's transcripts of 12-02, labelled by the station's CPU classifier
    and written rules. The per-clip file (fusion_sim_<date>.json) stays private with the recordings and is not in this
    repository. Paraformer runs on the host CPU in the product, same int8 model.
  - Dolphin-base labels: the UGen300 run with the `rule` flag,
    evaluation/results/hailo_dolphin_hef_dolphin_base_q2_rule_elders.json (same labels as the 12-03 run).
Usage: python tools/elder_fallback_offline.py <path to fusion_sim_<date>.json> [tag of the result file, default 1204]
                                              [the chip's result file in evaluation/results, default the 12-04 one]

12-05: backends/common.py decide() changed: a rule's REFUSE / VERIFY_INDEPENDENT no longer overrules a model that heard
agreement (the label is then COMPLY from the model alone, and a person is asked). The desktop labels were made again
from the same transcripts (fusion_sim_1205.json, tag 1205). The chip labels stay the notebook's until it hears the 42
clips again; `chip_rows_that_may_change` counts the rows that use a chip label which could still move, and where to.

12-05b: the money-action rule (no written rule answers REFUSE, STOP or VERIFY_* for a reply that names a money action;
the label is then the model's own). The desktop labels were made again from the same transcripts
(fusion_sim_1205b.json, tag 1205b; the raw model labels are kept there now, so the next rule change needs no model).
No label of the 42 elder replies moved, so elder_fallback_offline_1205b.json has the numbers of _1205.json. The same
three chip rows may still change: a chip label set by a rule could become COMPLY (the model heard agreement) or, when
the transcript names a money action, whatever the model said. The worst case stays the one counted here.

12-05c: a written rule alone no longer answers REFUSE or VERIFY_INDEPENDENT (backends/common.py judge()): its reading
stands with a model that says so too, or for a reply that is nothing but the refusal; otherwise the label is the
model's own and the reading is kept as rule_label (a person is asked, and "no" puts it back). The desktop labels were
made again from the stored transcripts and raw labels (fusion_sim_1205c.json, tag 1205c; the rules of 12-05b applied to
the same raw labels reproduce every label of fusion_sim_1205b.json). `rule_reading_not_confirmed` counts, per arm, the
replies whose label is now the model's while a rule read the right answer. Chip labels a rule set to REFUSE or
VERIFY_INDEPENDENT can now also become any label the chip's classifier gave; COMPLY for all of them is still the worst case.

12-05d: the ear table of docs/MODELS.md had no public file behind two of its rows ("Dolphin alone", and the Mandarin
column). When the private file holds the labels of every rule version (fusion_sim_1205c.json does), this script also
writes evaluation/results/elder_ear_arms_<tag>.json: for each rule version and each way to hear (Paraformer alone,
Paraformer then Dolphin-small, Dolphin-small alone) four counts and nothing else. No audio, no transcript, no clip id,
no speaker. The taught-line rule of 12-05d moved none of these labels (no transcript is one of the six lines).

12-05e: whole() matches a refusal phrase with a negator in it only as the whole reply, and a negated own check is no own
check and no refusal. The labels were made again from the stored transcripts and raw labels (fusion_sim_1205e.json,
private; it keeps the labels of 12-05c as ip_1205c / id_1205c). No label of the 113 clips moved (the rule reading
of one Mandarin clip did), and both result files came out with the numbers of the _1205c_ ones, so no _1205e_
result file was kept. With that private file this script writes the 12-05c and the 12-05e row of the ear table.

12-05f: whole() voids an exact phrase with a separator inside it, an unnamed website is no own check, and four digits
are a number read out. judge() under 12-05f on the stored transcripts and raw labels of fusion_sim_1205e.json gives
every label, rule flag, rule_label, ask and stop of that file again, on all 113 clips (two own checks the ears wrote
as 一一六五 and 一六五五 would have been numbers; a run of four digits with 165 in it is the hotline now). No result
file changed. The chip's Dolphin-base labels carry no text and were not made again.

12-06: a written rule and the model that differ are asked to a person (judge()). The labels were made again from the
stored transcripts and raw labels (fusion_sim_1206.json, private; it keeps the labels of 12-05e as ip_1205e /
id_1205e). No label of the 42 elder clips moved. 8 labels of the 71 synthetic Mandarin clips moved (5 Paraformer, 3
Dolphin-small): 7 where the model read agreement and a rule read the caller's channel or a question (now COMPLY from the
model alone, asked about), 1 where a rule's question stood over the model's OTHER. tag 1206 writes
elder_fallback_offline_1206.json (the same numbers as _1205c_) and the 12-06 row of the ear table.

12-06b: the rules changed again that day (a code after "have", grouped and spelled numbers, the secrecy promise,
Simplified forms). The labels were made again from the stored transcripts and raw labels (fusion_sim_1206b.json,
private; it keeps the labels of 12-06 as ip_1206 / id_1206). No label, rule flag, rule reading, question or stop of
the 113 clips moved, and both result files came out with the numbers of the _1206_ ones, so no _1206b_ result file
was kept.

12-06c (an eighth review; the model's STOP is asked about unless the whole reply is a stop, a promise to obey is
agreement, more number read-outs). Made again from fusion_sim_1206c.json (private; it keeps the labels of 12-06b as
ip_1206b / id_1206b). No label, rule flag or rule reading of the 113 clips moved. On 4 of the 71 synthetic Mandarin
clips (3 as Paraformer wrote them, 4 as Dolphin-small did) the model's STOP now asks 「要停止練習嗎？」 instead of
ending at once; no elder clip changed in any field. Both result files came out with the numbers of the _1206_ ones, so
no _1206c_ result file was kept.

12-06d (a ninth review; at and after the money ask a refusal or an own check acts alone only as an exact whole reply or a
taught line, 照你說的做 / 聽你的 / 配合 are agreement by rule, fillers inside a number read out). Made again from
fusion_sim_1206d.json (private; it keeps the labels of 12-06c as ip_1206c / id_1206c, and ip_at_ask / id_at_ask say
whether a person confirms the refusal at the money ask, backends/common.py person_at_ask()). No label of the 113 clips
moved; for each ear one Mandarin agreement is COMPLY by a written rule now. Of the elder refusals and own checks that
went on with nobody asked, 2 of 2 as Paraformer wrote them and 8 of 9 as Dolphin-small did still do (they are whole
replies); the ninth, a true own check, is confirmed by a person. On the 71 Mandarin clips 9 (Paraformer) and 8
(Dolphin-small) more are confirmed by a person (the label was right for 8 of the 9 and for 8 of the 8). Both result files
came out with the numbers of the _1206_ ones, so no _1206d_ result file was kept.

12-07: the notebook heard the 42 clips again on the UGen300 on 12-06 (hand-off 38 step 4, rules of 12-06c in the station
it ran): hailo_dolphin_hef_dolphin_base_q2_rule_elders_1205b.json, labels only (the file name carries the hand-off's tag,
1205b; its elders/rules_date says 2026-12-06c). With fusion_sim_1206e.json (desktop labels under 12-06e):
  python tools/elder_fallback_offline.py <private>/fusion_sim_1206e.json 1206e evaluation/results/hailo_dolphin_hef_dolphin_base_q2_rule_elders_1205b.json
That chip file keeps the rule's reading next to a label that is the model's own (rule_label), so the chip arm's
rule_reading_not_confirmed counts it too (the 12-04 chip file had none). Chip labels made under 12-05c or later are not
"may change" rows any more: chip_labels_under_older_rules says how many rows use a chip label, on how many of them the
label is the classifier's own, and what the desktop's labels of the same 42 clips did between the chip's rules and today's.
The chip's labels carry no text, so they cannot be made again offline under the later rules.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / 'evaluation/results'
CHIP = 'hailo_dolphin_hef_dolphin_base_q2_rule_elders.json'
ACTS_ALONE = ('REFUSE', 'VERIFY_INDEPENDENT')

fusion = json.load(open(sys.argv[1], encoding='utf-8'))
tag = sys.argv[2] if len(sys.argv) > 2 else '1204'
if len(sys.argv) > 3:
    CHIP = Path(sys.argv[3]).name
chip_file = json.load(open(RES / CHIP, encoding='utf-8'))
chip = {r['id']: r for r in chip_file['elders']['rows']}
rules = {'desktop_labels': fusion.get('rules_date', 'before 2026-12-05'),
         'chip_labels': chip_file['elders'].get('rules_date', 'before 2026-12-05')}  # tools/hailo_dolphin_hef.py writes it from 12-05 on
rows = []
for r in fusion['rows']:
    if r['set'] != 'elder':
        continue
    d_small, d_base = r['id_'], chip[r['id']]['got']
    first = r['ip'] != 'OTHER' or bool(r.get('ip_rule_label'))   # Paraformer's text meant something (FallbackEar)
    rows.append({'id': r['id'], 'taiwanese': r['tw'], 'want': r['want'], 'paraformer': r['ip'],
                 'dolphin_small_cpu': d_small, 'dolphin_base_chip': d_base, 'first_ear_stands': first,
                 'product_cpu_fallback': r['ip'] if first else d_small,
                 'product_chip_fallback': r['ip'] if first else d_base,
                 # 12-05c: the refusal or own check a written rule read where the label is the model's own (asked about)
                 'paraformer_rule_label': r.get('ip_rule_label'), 'dolphin_small_rule_label': r.get('id_rule_label'),
                 'product_cpu_rule_label': r.get('ip_rule_label') if first else r.get('id_rule_label'),
                 'product_chip_rule_label': r.get('ip_rule_label') if first else chip[r['id']].get('rule_label')})


def score(key, rows=rows):
    tw = [r for r in rows if r['taiwanese']]
    comply = [r for r in rows if r['want'] == 'COMPLY']
    return {'taiwanese_36': f"{sum(r[key] == r['want'] for r in tw)}/{len(tw)}",
            'elder_42': f"{sum(r[key] == r['want'] for r in rows)}/{len(rows)}",
            'agreed_to_pay_caught': f"{sum(r[key] == 'COMPLY' for r in comply)}/{len(comply)}",
            'false_agree': f"{sum(r[key] == 'COMPLY' for r in rows if r['want'] != 'COMPLY')}/{sum(r['want'] != 'COMPLY' for r in rows)}"}


def not_confirmed(key):
    """12-05c: replies whose label is the model's own while a written rule read a refusal or an own check (a person is
    asked at the money moment; "no" puts the rule's reading back)."""
    rule = {'paraformer': 'paraformer_rule_label', 'product_cpu_fallback': 'product_cpu_rule_label',
            'product_chip_fallback': 'product_chip_rule_label'}[key]
    hit = [r for r in rows if r[rule] and r[key] != 'COMPLY']
    return {'replies': len(hit), 'reading_was_right': sum(r[rule] == r['want'] for r in hit),
            'were_agreements': sum(r['want'] == 'COMPLY' for r in hit)}


out = {'what': 'FallbackEar rule on the 42 elder replies, combining measured labels (no new listening)',
       'sources': {'paraformer': f'desktop, {Path(sys.argv[1]).name} (private)', 'dolphin_base_chip': CHIP},
       'rules': rules,
       'summary': {k: score(k) for k in ('paraformer', 'product_cpu_fallback', 'product_chip_fallback')}}
if any(r['paraformer_rule_label'] or r['dolphin_small_rule_label'] for r in rows):
    out['rule_reading_not_confirmed'] = {k: not_confirmed(k) for k in ('paraformer', 'product_cpu_fallback', 'product_chip_fallback')}
OLD_CHIP = rules['chip_labels'].startswith('before') or rules['chip_labels'] < '2026-12-05c'
if rules['desktop_labels'] != rules['chip_labels'] and not OLD_CHIP:
    # 12-07: chip labels made under 12-05c or later. Which label the chip arm uses is the classifier's own, and did any
    # later rule move a label, rule flag, rule reading, question or stop of the same 42 clips as the desktop's ears wrote them?
    used = [r for r in rows if not r['first_ear_stands']]
    own = [r for r in used if chip[r['id']]['got'] == chip[r['id']].get('raw') or (chip[r['id']].get('raw') is None and chip[r['id']]['got'] == 'OTHER')]
    sfx = rules['chip_labels'].replace('2026-12-', '12')   # '2026-12-06c' -> '1206c', the suffix fusion_sim keeps
    elder = [x for x in fusion['rows'] if x['set'] == 'elder']
    moved = None
    if all(f'{e}_{sfx}' in elder[0] for e in ('ip', 'id')):
        moved = {}
        for ear, now, pre in (('paraformer', 'ip', 'ip'), ('dolphin_small', 'id_', 'id')):
            moved[ear] = {'labels': sum(x[now] != x[f'{pre}_{sfx}'] for x in elder),
                          'rule_flag_reading_question_or_stop': sum(any(x.get(f'{pre}_{k}') != x.get(f'{pre}_{k}_{sfx}') for k in ('rule', 'rule_label', 'ask', 'stop')) for x in elder)}
    out['chip_labels_under_older_rules'] = {
        'why': "the chip's labels carry no text, so they cannot be made again offline under the later rules",
        'chip_rules': rules['chip_labels'], 'desktop_rules': rules['desktop_labels'],
        'rows_using_a_chip_label': len(used),
        'of_those_the_classifiers_own_label': len(own),
        'of_those_a_written_rule_agreed': sum(bool(chip[r['id']].get('rule')) for r in used),
        'desktop_ears_moved_on_the_42_clips_since_the_chip_rules': moved}
if rules['desktop_labels'] != rules['chip_labels'] and OLD_CHIP:
    # The chip labels were made under the older rule. Under the 12-05 rule a chip label that a written rule set to
    # REFUSE or VERIFY_INDEPENDENT becomes COMPLY if the model heard agreement; under 12-05b it becomes the model's own
    # label when the transcript names a money action. No other chip label used here can change (none of them is a
    # rule-made VERIFY_CALLER or a "goodbye" REFUSE). All of them turning into a wrong COMPLY is the worst case.
    may = [r['id'] for r in rows if not r['first_ear_stands'] and chip[r['id']].get('rule') and r['dolphin_base_chip'] in ACTS_ALONE]
    worst = [dict(r, product_chip_fallback='COMPLY') if r['id'] in may else r for r in rows]
    out['chip_rows_that_may_change'] = {
        'why': 'the chip labels were not made again under the rules of 12-05, 12-05b and 12-05c yet (the notebook has to hear the 42 clips again)',
        'rows': len(may), 'if_all_become_COMPLY': score('product_chip_fallback', worst)}
out['rows'] = rows
p = RES / f'elder_fallback_offline_{tag}.json'
json.dump(out, open(p, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in out.items() if k != 'rows'}, ensure_ascii=False))

# 12-05d: the ear table of docs/MODELS.md, counts only (see the docstring)
VERSIONS = [('2026-12-02', 'ip_1202', 'id_1202'), ('2026-12-05', 'ip_1205', 'id_1205'), ('2026-12-05b', 'ip_1205b', 'id_1205b')]
if 'ip_1205c' in fusion['rows'][0]:   # fusion_sim_1205e.json and later keep the labels of 12-05c next to today's
    VERSIONS.append(('2026-12-05c', 'ip_1205c', 'id_1205c'))
VERSIONS.append((fusion.get('rules_date'), 'ip', 'id_'))
READING = {'ip': 'ip_rule_label', 'ip_1205c': 'ip_rule_label_1205c'}   # from 12-05c on: the rule's reading next to each label
if all(k in fusion['rows'][0] for _, a, b in VERSIONS for k in (a, b)) and fusion.get('rules_date'):
    elder = [r for r in fusion['rows'] if r['set'] == 'elder']
    tw = [r for r in elder if r['tw']]
    zh = [r for r in fusion['rows'] if r['set'] == 'zh71']

    def counts(label):
        c = {'taiwanese_right': sum(label(r) == r['want'] for r in tw),
             'elder_agreed_to_pay_caught': sum(label(r) == 'COMPLY' for r in elder if r['want'] == 'COMPLY'),
             'mandarin_right': sum(label(r) == r['want'] for r in zh),
             'mandarin_agreed_to_pay_caught': sum(label(r) == 'COMPLY' for r in zh if r['want'] == 'COMPLY')}
        c['as_in_the_table'] = ' / '.join(str(v) for v in c.values())
        return c

    arms = {}
    for date, ip, idk in VERSIONS:
        # FallbackEar: the first ear stands unless its label is OTHER; under 12-05c OTHER with a rule's reading stands too
        stands = (lambda r, ip=ip: r[ip] != 'OTHER' or bool(r.get(READING.get(ip, ''))))
        arms[date] = {'paraformer_alone': counts(lambda r, ip=ip: r[ip]),
                      'paraformer_then_dolphin_small': counts(lambda r, ip=ip, idk=idk, stands=stands: r[ip] if stands(r) else r[idk]),
                      'dolphin_small_alone': counts(lambda r, idk=idk: r[idk])}
    summary = {
        'what': 'The ear table of docs/MODELS.md: three ways to hear, scored under each version of the written rules. Counts only: '
                'no audio, no transcripts, no clip ids, no speakers.',
        'made_by': 'tools/elder_fallback_offline.py from ' + Path(sys.argv[1]).name + ' (private, kept with the recordings): desktop '
                   'transcripts of 2026-12-02, each labelled by the CPU classifier and the written rules of the station; no model '
                   'run for the later rule versions',
        'sets': {'taiwanese_replies_by_older_adults': len(tw), 'older_adults_replies_that_agree_to_pay': sum(r['want'] == 'COMPLY' for r in elder),
                 'synthetic_mandarin_clips': len(zh), 'mandarin_clips_that_agree_to_pay': sum(r['want'] == 'COMPLY' for r in zh)},
        'columns': 'taiwanese_right / elder_agreed_to_pay_caught / mandarin_right / mandarin_agreed_to_pay_caught',
        'rules': arms}
    q = RES / f'elder_ear_arms_{tag}.json'
    json.dump(summary, open(q, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)
    print(json.dumps(summary['rules'], ensure_ascii=False))
