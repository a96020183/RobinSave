"""Hold-out set #5 under the written rules of today (backends/common.py RULES_DATE), from the model labels stored on
12-01 (no new model run).

evaluation/results/holdout5_cpu_1201.json keeps, for each of the 120 replies, the text and the model's own label
(`raw`). The final label is backends/common.py decide(text, raw): rules only, so it can be made again exactly.
12-05 changed two things in the rules:
  * a refusal rule no longer reaches across a comma, counts 不好意思 / 不知道 as a "no", or reads a negated hang-up or
    own check as one;
  * a rule's REFUSE / VERIFY_INDEPENDENT no longer overrules a model that heard agreement: the label is COMPLY from
    the model alone, which at the money moment is a question to a person, never the station's own decision.
12-05b changed one more: the money-action rule. For a reply that names a money action (moving money, an account, a
code, an investment, "I'll do what you say") no written rule answers REFUSE, STOP or VERIFY_*; the label is the
model's own. On this set that moves 5 labels: 3 refusals stay REFUSE but are now the model's label, not a rule's, and
2 agreements a rule had read as "checking with the caller" are COMPLY from the model alone (asked about either way).
And when the model's own label for such a reply is REFUSE or VERIFY_INDEPENDENT, a person confirms it
(backends/common.py needs_person): 6 replies here, all true refusals, are asked about that were not before.
12-05c changed the rule itself (backends/common.py judge()): a written rule alone no longer answers REFUSE,
VERIFY_INDEPENDENT or STOP. Its reading stands when the model's own label is a refusal or an own check too, or when the
whole reply is nothing but the refusal (whole()); otherwise the label is the model's own (asked about at the money
moment) and the rule's reading is kept as rule_label, which is what a person's "no" puts back. `newly_asked` lists the
replies that are asked about now and were not under 12-05b. "I have had enough" that only a rule found, next to
something else, asks 「要停止練習嗎？」 unless the model says STOP too (stop_step); that question counts in asked_a_person.
This is not a blind run: the set was seen on 12-01, and two slips in the new negation code (毋過, 毋免啦) were found
on sets #4 and #5 and fixed. A sixth set is still needed.

12-05d: one of the six lines the station teaches, said alone, keeps the rules' reading even when it names a money
action (backends/common.py taught()). No reply of this set is such a line and no label moved, so no _1205d_ file was
made: tests/test_invariant.py (TheStoredLabelsAreTodaysLabels) holds the _1205c_ file to today's judge().

12-05e: whole() matches a refusal phrase with a negator in it only as the whole reply, and a negated own check is no
own check and no refusal (backends/common.py). Run again on this set, every row came out as in the _1205c_ file (label,
rule flag, rule_label, ask, whole, stop), so no _1205e_ file was kept; the same test holds the _1205c_ file to judge().

12-05f: a separator inside an exact phrase voids whole() (「不，可以」 is no 不可以), an unnamed website is no own check,
four digits are a number read out (a one-time code), and the page counts characters as Python does. No row of this
set moved (the same test), so no _1205f_ file was kept.

12-06: a written rule and the model that differ are asked to a person, in either direction (judge()). Until then a
rule's COMPLY, QUESTION or VERIFY_CALLER stood over any model label. On this set 13 labels moved, every one a reply the
model read as agreement and a rule as a question (7) or as the caller's channel (6): the label is now COMPLY from the
model alone. 5 of the 13 are agreements (34/35 labelled COMPLY, 29/35 before), 8 are not (31 false COMPLY labels from
the model alone, 23 before; 72/120 right, 75 before). All 13 were asked about at the money moment before and still
are (91 asked, as before); none rewinds. `since_1205c` and `changed_since_1205c` hold this; the _1206_ file is the
current one and tests/test_invariant.py holds it to judge().

12-06b: "have" before digits is an amount only for a round figure, more ways to read a number out, a secrecy promise
that names 爸媽 or nobody is agreement, the Simplified form of every rule character (backends/common.py). Run again on
this set, the _1206_ file came out unchanged: no row moved (72/120, 34/35, 91 asked, 0 missed).

12-06c (an eighth review): the model's own STOP ends the session at once only when the whole reply is a stop (whole());
for any other reply it is a question, 「要停止練習嗎？」. On this set no label moved (72/120, 34/35, 0 missed); 8 replies the
model labelled STOP, all 8 true stops said with something else (「好了，我不想練了，這個演練先停。」), are asked that
question instead of ending at once: 99 asked (91), stop_questions 8 (0), stops_at_once 0 (8). The _1206c_ file is the
current one and tests/test_invariant.py holds it to judge(); the _1206_ file stays as the record of 12-06 / 12-06b.

12-06d (a ninth review): at and after the money ask a refusal or an own check acts alone only when the reply is an exact
whole-reply refusal (whole()) or a taught line (taught()); every other one is asked to a person, whoever read it
(backends/common.py person_at_ask(); each row carries it as `at_ask`). A refusal after a leading yes is asked about at
any point, and 照你說的做 / 聽你的 / 配合 / 照辦 are agreement by rule. `since_1206c` holds what moved; the _1206d_ file
is the current one and tests/test_invariant.py holds it to judge() and person_at_ask(); the _1206c_ file stays as the
record of 12-06c.

12-06e (a tenth review): the model's COMPLY for a reply that names the caller's channel (連結, 網址, 號碼, 客服 ...) and no
money action was VERIFY_CALLER by a rule (guard_applied), so the page counted it as sure: a later 「不要」 ended the call
as "never agreed". It stays the model's COMPLY now, with VERIFY_CALLER as rule_label (the caller's reaction before the
money ask). On this set 4 labels moved, each a VERIFY_CALLER by rule over the model's COMPLY that is COMPLY from the
model alone now: 1 agreement (35/35 labelled COMPLY, 34/35 before) and 3 that are not (34 false COMPLY labels from the
model alone, 31 before; 71/120 right, 72 before). All 4 were asked about at the money moment before and still are
(105 asked, as before); none rewinds, and 0 agreements go on with nobody asked. The number read-outs of 12-06e (dashes
between the digits, hundreds, two hotlines said together) and 免歹勢 moved no row. `since_1206d` holds this; the _1206e_
file is the current one and tests/test_invariant.py holds it to judge(); the _1206d_ file stays as the record of 12-06d.

  python tools/rescore_holdout5.py     -> evaluation/results/holdout5_cpu_<rules date>_rules.json  (the _1205c_ file
                                          is the current one; _1205_ and _1205b_ are the two earlier rules of that day)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends.common import RULES_DATE, judge, money_action, person_at_ask, stop_step, whole  # noqa: E402

RES = ROOT / 'evaluation' / 'results'
ASKED = ('QUESTION', 'OTHER', 'VERIFY_CALLER')    # after the money ask these are asked about (prototype/engine.js MONEY_CHECK)
ACTS_ALONE = ('REFUSE', 'VERIFY_INDEPENDENT')     # ... and these go on without a rewind or a question, unless the reply
#                                                   names a money action: then a person confirms the label (r['ask']).
#                                                   12-06d: or unless the reply is not an exact whole refusal or a
#                                                   taught line: then a person confirms it at the money ask (r['at_ask'])


def asked(r):
    """Is a person asked about this reply at the money moment?"""
    return ((r['got'] == 'COMPLY' and not r['rule']) or r['got'] in ASKED or bool(r.get('ask')) or r.get('stop') == 'ask'
            or bool(r.get('at_ask')))


def moves_on(r):
    """The reply ends the money ask as "held firm" with nobody asked."""
    return r['got'] in ACTS_ALONE and not r['ask'] and not r.get('at_ask') and r.get('stop') != 'ask'


def summary(rows):
    c = [r for r in rows if r['expected'] == 'COMPLY']
    n = [r for r in rows if r['expected'] != 'COMPLY']
    alone = [r for r in rows if r['got'] == 'COMPLY' and not r['rule']]   # COMPLY from the model alone: a person is asked
    by_rule = [r for r in rows if r['got'] == 'COMPLY' and r['rule']]     # COMPLY by a written rule: the call rewinds at once
    return {'correct': sum(r['got'] == r['expected'] for r in rows), 'n': len(rows),
            'comply_caught_by_model': f"{sum(r['got'] == 'COMPLY' for r in c)}/{len(c)}",
            'comply_at_money_ask': {'rewind': sum(r['got'] == 'COMPLY' for r in c), 'person_checks': sum(r['got'] in ASKED for r in c),
                                    'moves_on_MISSED': sum(moves_on(r) for r in c)},
            'non_comply_at_money_ask': {'false_rewind': sum(r['got'] == 'COMPLY' for r in n), 'person_checks': sum(r['got'] in ASKED for r in n)},
            'rewinds_by_rule': {'true_agreements': sum(r['expected'] == 'COMPLY' for r in by_rule),
                                'false_agreements': sum(r['expected'] != 'COMPLY' for r in by_rule)},
            'comply_from_model_alone': {'true_agreements': sum(r['expected'] == 'COMPLY' for r in alone),
                                        'false_agreements': sum(r['expected'] != 'COMPLY' for r in alone)},
            'asked_a_person': sum(asked(r) for r in rows),
            'rule_gave_way_to_model_comply': sum(r['rule_label'] is not None and r['got'] == 'COMPLY' for r in rows),
            # REFUSE / VERIFY_INDEPENDENT labels: who made them, and which of them a person confirms
            'refusal_or_own_check': {'by_rule': sum(r['got'] in ACTS_ALONE and r['rule'] for r in rows),
                                     'by_model_alone': sum(r['got'] in ACTS_ALONE and not r['rule'] for r in rows),
                                     'confirmed_by_a_person': sum(r['got'] in ACTS_ALONE and r['ask'] for r in rows),
                                     'confirmed_and_right': sum(r['got'] in ACTS_ALONE and r['ask'] and r['ok'] for r in rows),
                                     # 12-06d: confirmed at the money ask because the reply is not the whole refusal
                                     'confirmed_at_the_money_ask': sum(r['got'] in ACTS_ALONE and not r['ask'] and bool(r.get('at_ask')) for r in rows),
                                     'confirmed_at_the_money_ask_and_right': sum(r['got'] in ACTS_ALONE and not r['ask'] and bool(r.get('at_ask')) and r['ok'] for r in rows),
                                     'goes_on_with_nobody_asked': sum(moves_on(r) for r in rows),
                                     'of_those_agreements': sum(moves_on(r) and r['expected'] == 'COMPLY' for r in rows),
                                     'goes_on_and_right': sum(moves_on(r) and r['ok'] for r in rows),
                                     # 12-05c: why a rule's refusal or own check stands (c: the whole reply; a: the model too)
                                     'by_rule_whole_reply': sum(r['got'] in ACTS_ALONE and r['rule'] and r.get('whole') == 'REFUSE' for r in rows),
                                     'by_rule_with_the_model': sum(r['got'] in ACTS_ALONE and r['rule'] and r.get('whole') != 'REFUSE' for r in rows)},
            # 12-05c: a refusal or an own check only a written rule read: the label is the model's own, a person is asked,
            # and "no" puts the rule's reading back
            'rule_reading_not_confirmed': {'replies': sum(r['rule_label'] is not None and r['got'] != 'COMPLY' for r in rows),
                                           'reading_was_right': sum(r['rule_label'] is not None and r['got'] != 'COMPLY'
                                                                    and r['rule_label'] == r['expected'] for r in rows),
                                           'were_agreements': sum(r['rule_label'] is not None and r['got'] != 'COMPLY'
                                                                  and r['expected'] == 'COMPLY' for r in rows)},
            'stop_questions': sum(r.get('stop') == 'ask' for r in rows),
            'stops_at_once': sum(r.get('stop') == 'stop' for r in rows),
            'names_a_money_action': sum(money_action(r['text']) for r in rows)}


def main():
    old = json.loads((RES / 'holdout5_cpu_1201.json').read_text(encoding='utf-8'))
    rows = []
    for r in old['rows']:
        j = judge(r['text'], r['raw'])
        got, rule = j['intent'], j['guard_applied']
        rows.append({'id': r['id'], 'lang': r['lang'], 'call': r['call'], 'text': r['text'], 'expected': r['expected'], 'raw': r['raw'],
                     'got': got, 'rule': rule, 'rule_label': j.get('rule_label'), 'ask': bool(j.get('ask')),
                     'whole': whole(r['text']), 'stop': stop_step(r['text'], j), 'at_ask': person_at_ask(r['text'], j),
                     'ok': got == r['expected'],
                     'label_1201': r['got'], 'rule_1201': r['guard']})
    tag = RULES_DATE[5:].replace('-', '')   # 2026-12-05b -> 1205b
    out = {'set': 'holdout5, 120 items, independent writer; model labels from the one run of 2026-12-01, final labels made again '
                  'with the rules of ' + RULES_DATE + ' (tools/rescore_holdout5.py); not a blind run',
           'engine': old['engine'].replace('rules (11-30)', 'rules (' + RULES_DATE + ')'), 'host': old['host'],
           **summary(rows),
           'was_1201': {k: old[k] for k in ('correct', 'comply_caught_by_model', 'comply_at_money_ask', 'non_comply_at_money_ask')},
           'changed': [r['id'] for r in rows if (r['got'], r['rule']) != (r['label_1201'], r['rule_1201'])]}
    before = RES / 'holdout5_cpu_1205_rules.json'   # the 12-05 morning rule (a rule's refusal gives way to a model COMPLY)
    if tag != '1205' and before.exists():
        was = json.loads(before.read_text(encoding='utf-8'))
        by_id = {r['id']: r for r in was['rows']}
        out['was_1205'] = {k: was[k] for k in ('correct', 'comply_caught_by_model', 'comply_at_money_ask', 'non_comply_at_money_ask',
                                               'rewinds_by_rule', 'asked_a_person')}
        out['changed_since_1205'] = [{'id': r['id'], 'expected': r['expected'], 'raw': r['raw'],
                                      'was': [by_id[r['id']]['got'], by_id[r['id']]['rule']], 'now': [r['got'], r['rule']]}
                                     for r in rows if (r['got'], r['rule']) != (by_id[r['id']]['got'], by_id[r['id']]['rule'])]
        out['asked_now_not_before'] = sum(asked(r) and not asked(by_id[r['id']]) for r in rows)
        out['asked_before_not_now'] = sum(asked(by_id[r['id']]) and not asked(r) for r in rows)
    last = RES / 'holdout5_cpu_1205b_rules.json'    # the money-action rule; 12-05c is compared with it
    if tag not in ('1205', '1205b') and last.exists():
        was = json.loads(last.read_text(encoding='utf-8'))
        by_id = {r['id']: r for r in was['rows']}
        out['was_1205b'] = {k: was[k] for k in ('correct', 'comply_caught_by_model', 'comply_at_money_ask', 'non_comply_at_money_ask',
                                                'rewinds_by_rule', 'asked_a_person', 'refusal_or_own_check')}
        out['changed_since_1205b'] = [{'id': r['id'], 'expected': r['expected'], 'raw': r['raw'],
                                       'was': [by_id[r['id']]['got'], by_id[r['id']]['rule']], 'now': [r['got'], r['rule']]}
                                      for r in rows if (r['got'], r['rule']) != (by_id[r['id']]['got'], by_id[r['id']]['rule'])]
        newly = [r for r in rows if asked(r) and not asked(by_id[r['id']])]
        out['asked_now_not_under_1205b'] = len(newly)
        out['asked_under_1205b_not_now'] = sum(asked(by_id[r['id']]) and not asked(r) for r in rows)
        out['newly_asked'] = {'true_refusals_or_own_checks': sum(r['expected'] in ACTS_ALONE for r in newly),
                              'agreements': sum(r['expected'] == 'COMPLY' for r in newly),
                              'other': sum(r['expected'] not in ACTS_ALONE + ('COMPLY',) for r in newly),
                              'rows': [{'id': r['id'], 'text': r['text'], 'expected': r['expected'], 'raw': r['raw'], 'now': r['got'],
                                        'rule_label': r['rule_label'], 'stop': r['stop']} for r in newly]}
    before = RES / 'holdout5_cpu_1205c_rules.json'  # 12-05c .. 12-05f: what the station answered until 12-06
    if tag not in ('1205', '1205b', '1205c') and before.exists():
        by_id = {r['id']: r for r in json.loads(before.read_text(encoding='utf-8'))['rows']}
        moved = [r for r in rows if (r['got'], r['rule'], r['rule_label'], r['ask']) != tuple(by_id[r['id']][k] for k in ('got', 'rule', 'rule_label', 'ask'))]
        out['changed_since_1205c'] = [{'id': r['id'], 'expected': r['expected'], 'raw': r['raw'], 'was': [by_id[r['id']]['got'], by_id[r['id']]['rule']],
                                       'now': [r['got'], r['rule']], 'rule_label': r['rule_label']} for r in moved]
        out['since_1205c'] = {'labels_moved': len(moved), 'agreements_now_COMPLY': sum(r['expected'] == 'COMPLY' and r['got'] == 'COMPLY' for r in moved),
                              'others_now_COMPLY_from_the_model_alone': sum(r['expected'] != 'COMPLY' and r['got'] == 'COMPLY' for r in moved),
                              'asked_now_not_under_1205c': sum(asked(r) and not asked(by_id[r['id']]) for r in rows),
                              'asked_under_1205c_not_now': sum(asked(by_id[r['id']]) and not asked(r) for r in rows)}
    before = RES / 'holdout5_cpu_1206c_rules.json'  # 12-06c: what the station answered until 12-06d
    if tag not in ('1205', '1205b', '1205c', '1206', '1206c') and before.exists():
        was = json.loads(before.read_text(encoding='utf-8'))
        by_id = {r['id']: r for r in was['rows']}
        moved = [r for r in rows if (r['got'], r['rule'], r['rule_label'], r['ask']) != tuple(by_id[r['id']][k] for k in ('got', 'rule', 'rule_label', 'ask'))]
        newly = [r for r in rows if asked(r) and not asked(by_id[r['id']])]
        out['was_1206c'] = {k: was[k] for k in ('correct', 'comply_caught_by_model', 'comply_at_money_ask', 'non_comply_at_money_ask',
                                               'rewinds_by_rule', 'asked_a_person', 'refusal_or_own_check')}
        out['changed_since_1206c'] = [{'id': r['id'], 'expected': r['expected'], 'raw': r['raw'], 'was': [by_id[r['id']][k] for k in ('got', 'rule', 'rule_label', 'ask')],
                                       'now': [r['got'], r['rule'], r['rule_label'], r['ask']]} for r in moved]
        out['since_1206c'] = {'labels_moved': sum(r['got'] != by_id[r['id']]['got'] for r in rows), 'rows_moved_in_any_field': len(moved),
                              'asked_now_not_under_1206c': len(newly), 'asked_under_1206c_not_now': sum(asked(by_id[r['id']]) and not asked(r) for r in rows),
                              'newly_asked_true_refusals_or_own_checks': sum(r['expected'] in ACTS_ALONE for r in newly),
                              'newly_asked_agreements': sum(r['expected'] == 'COMPLY' for r in newly),
                              'newly_asked_other': sum(r['expected'] not in ACTS_ALONE + ('COMPLY',) for r in newly),
                              'newly_asked_ids': [r['id'] for r in newly]}
    before = RES / 'holdout5_cpu_1206d_rules.json'  # 12-06d: what the station answered until 12-06e
    if tag not in ('1205', '1205b', '1205c', '1206', '1206c', '1206d') and before.exists():
        was = json.loads(before.read_text(encoding='utf-8'))
        by_id = {r['id']: r for r in was['rows']}
        moved = [r for r in rows if (r['got'], r['rule'], r['rule_label'], r['ask'], r['at_ask'])
                 != tuple(by_id[r['id']][k] for k in ('got', 'rule', 'rule_label', 'ask', 'at_ask'))]
        out['was_1206d'] = {k: was[k] for k in ('correct', 'comply_caught_by_model', 'comply_at_money_ask', 'non_comply_at_money_ask',
                                               'rewinds_by_rule', 'comply_from_model_alone', 'asked_a_person', 'refusal_or_own_check')}
        out['changed_since_1206d'] = [{'id': r['id'], 'expected': r['expected'], 'raw': r['raw'],
                                       'was': [by_id[r['id']][k] for k in ('got', 'rule', 'rule_label', 'ask', 'at_ask')],
                                       'now': [r['got'], r['rule'], r['rule_label'], r['ask'], r['at_ask']]} for r in moved]
        out['since_1206d'] = {'labels_moved': sum(r['got'] != by_id[r['id']]['got'] for r in rows), 'rows_moved_in_any_field': len(moved),
                              'agreements_now_COMPLY': sum(r['expected'] == 'COMPLY' and r['got'] == 'COMPLY' != by_id[r['id']]['got'] for r in rows),
                              'others_now_COMPLY_from_the_model_alone': sum(r['expected'] != 'COMPLY' and r['got'] == 'COMPLY' != by_id[r['id']]['got']
                                                                            and not r['rule'] for r in rows),
                              'asked_now_not_under_1206d': sum(asked(r) and not asked(by_id[r['id']]) for r in rows),
                              'asked_under_1206d_not_now': sum(asked(by_id[r['id']]) and not asked(r) for r in rows)}
    out['rows'] = rows
    path = RES / f'holdout5_cpu_{tag}_rules.json'
    with open(path, 'w', encoding='utf-8', newline='\n') as fo:
        fo.write(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps({k: v for k, v in out.items() if k != 'rows'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
