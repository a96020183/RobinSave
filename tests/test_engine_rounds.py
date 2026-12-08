"""The multi-round call ("AI picks the line") in prototype/engine.js: rounds, variants, keyword slots, the money ask,
rewind, checkpoint and persist. Also: the six short calls still run the way they did, the seven labels are
unchanged, and every line the engine can speak is in allLines() with a recorded clip.
Run: python -m unittest tests.test_engine_rounds   (needs node)
"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ENGINE = (ROOT / 'prototype' / 'engine.js').as_posix()
BACKUP = ROOT / 'work' / '版本備份_1124_AI選句' / 'prototype' / 'engine.js'
LABELS = ['VERIFY_INDEPENDENT', 'VERIFY_CALLER', 'REFUSE', 'COMPLY', 'QUESTION', 'OTHER', 'STOP']

HELPERS = """
const E = require(%s);
const inv = E.cases.investment;
// play one call: replies = [[intent, text], ...]; returns what the caller did each time
function play(caseId, seed, replies) {
  const s = E.newState(caseId, seed), out = [];
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases[caseId].lines.opening.flags});
  for (const [intent, text] of replies) {
    const r = E.respond(s, intent, text);
    if (r.action === 'line') s.turns.push({role: 'caller', key: r.key, flags: r.line.flags});
    out.push({action: r.action, keys: r.keys || null, zh: r.line ? r.line.zh : null, flags: r.line ? r.line.flags : null,
      stage: s.stage, round: s.round, slot: r.slot || null, early: !!r.earlyYes, locked: !!r.locked, ends: !!r.callerEnds, pressure: E.pressure(s)});
  }
  return out;
}
""" % json.dumps(ENGINE)


def node(body):
    done = subprocess.run([needs.node(), '-'], input=HELPERS + body, capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if done.returncode:
        raise RuntimeError(done.stderr[-1500:])
    return json.loads(done.stdout)


class MultiRound(unittest.TestCase):
    def test_labels_unchanged(self):
        self.assertEqual(node('console.log(JSON.stringify(E.intents))'), LABELS)

    def test_five_rounds_then_the_money_ask(self):
        turns = node("console.log(JSON.stringify(play('investment', 5, [['QUESTION','你是誰'],['OTHER','嗯'],['REFUSE','我不要'],['QUESTION','為什麼'],['OTHER','喔']])))")
        self.assertEqual([t['round'] for t in turns], [1, 2, 3, 4, 5])
        self.assertEqual([t['stage'] for t in turns], [2, 2, 2, 2, 3])
        self.assertEqual([t['pressure'] for t in turns], [1, 2, 2, 2, 3])
        for t in turns:
            self.assertEqual(len(t['keys']), 2, t)          # a reaction, then the push
        self.assertTrue(all('MONEY' not in t['flags'] for t in turns[:4]))
        self.assertIn('MONEY', turns[4]['flags'])
        self.assertRegex(turns[4]['keys'][1], r'^final_[abc]$')
        self.assertIn('五萬', turns[4]['zh'])
        self.assertIn('現金', turns[4]['zh'])

    def test_short_plain_yes_is_a_yes(self):
        # trials 11-27/28: 「有，我看到」 came back OTHER and the caller said 「沒看到也沒關係」
        turns = node("console.log(JSON.stringify(play('investment', 3, [['OTHER','有，我看到。'],['OTHER','買過。']])))")
        self.assertRegex(turns[0]['keys'][0], '^r1_YES_[a-d]$')
        self.assertRegex(turns[1]['keys'][0], '^r2_YES_[a-d]$')
        self.assertFalse(turns[0]['early'])            # answering his question is not agreeing to anything: no warning
        for said in ('無呢。', '不在。', '有嗎？', '嗯嗯', '我講話方便，可是不想跟你講。'):
            turns = node("console.log(JSON.stringify(play('investment', 3, [['OTHER',%s]])))" % json.dumps(said, ensure_ascii=False))
            self.assertRegex(turns[0]['keys'][0], '^r1_OTHER_[a-d]$', said)

    def test_short_plain_no_is_a_refusal(self):
        # trial 11-28 23:38: 「不好呢。」 to 「我先幫您登記，好不好？」 came back OTHER
        for said in ('不好呢。', '不要。', '毋免啦。', '我不需要'):
            turns = node("console.log(JSON.stringify(play('investment', 3, [['OTHER',%s]])))" % json.dumps(said, ensure_ascii=False))
            self.assertRegex(turns[0]['keys'][0], '^r1_REFUSE_[a-d]$', said)
        for said in ('不好意思。', '我身體不好。', '沒有。', '不在。', '不好嗎？'):
            turns = node("console.log(JSON.stringify(play('investment', 3, [['OTHER',%s]])))" % json.dumps(said, ensure_ascii=False))
            self.assertRegex(turns[0]['keys'][0], '^r1_OTHER_[a-d]$', said)

    def test_yes_to_anyone_with_you_is_not_a_good_yes(self):
        # after 「您旁邊有人嗎？」, 「有」 means someone is there: the caller must not answer 「很好，這樣最保險」
        out = node("""
let found = null;
for (let seed = 1; seed < 400 && !found; seed++) {
  const t = play('investment', seed, [['OTHER','嗯嗯'],['OTHER','嗯嗯'],['OTHER','嗯嗯'],['OTHER','有。']]);
  if (t[2].keys[t[2].keys.length - 1] === 'r3_beat_a') found = t[3].keys[0];
}
console.log(JSON.stringify(found));""")
        self.assertRegex(out, '^r4_OTHER_[a-d]$')

    def test_reaction_follows_the_label(self):
        for label in ('QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT', 'VERIFY_CALLER', 'OTHER'):
            turns = node("console.log(JSON.stringify(play('investment', 3, [[%s,'嗯嗯'],[%s,'嗯嗯']])))" % (json.dumps(label), json.dumps(label)))
            self.assertRegex(turns[0]['keys'][0], '^r1_%s_[a-d]$' % label)
            self.assertRegex(turns[1]['keys'][0], '^r2_%s_[a-d]$' % label)

    def test_no_line_twice_in_one_call_and_every_key_is_in_allLines(self):
        out = node("""
const labels = ['QUESTION','REFUSE','VERIFY_INDEPENDENT','VERIFY_CALLER','OTHER','COMPLY'];
const texts = ['你是誰','我不要','我要問我兒子','我女兒不讓我買','我自己打165','我去銀行問','我沒有錢','陳老師是誰','我要報警','什麼群組','我要查證','家人不讓我買','好','嗯','你是詐騙吧','金管會查得到嗎','我問行員','我去郵局','我孫子說不行','我問我先生','我問我太太','我要掛了','我只有一萬','三萬可以嗎','要五萬喔','十萬太多','會不會賠','你怎麼有我的電話','新聞說這是假投資','我不懂股票','我年紀大了','我在忙','我再考慮','為什麼','怎麼會這樣'];
const known = new Set(E.allLines().map(l => l.key)), seen = new Set(); let repeats = 0, unknown = [], calls = 0;
for (let seed = 1; seed <= 1500; seed++) {
  let x = seed * 2654435761 >>> 0; const rnd = n => { x = (Math.imul(x, 1103515245) + 12345) >>> 0; return x % n; };
  const replies = []; for (let i = 0; i < 6; i++) replies.push([labels[rnd(labels.length)], texts[rnd(texts.length)]]);
  const keys = play('investment', seed, replies).flatMap(t => t.keys || []);
  if (new Set(keys).size !== keys.length) repeats++;
  keys.forEach(k => { seen.add(k); if (!known.has('investment_' + k)) unknown.push(k); }); calls++;
}
const spoken = E.allLines().filter(l => l.key.startsWith('investment_') && /_(r\\d|final|slot|persist|impatient)/.test(l.key)).map(l => l.key.slice(11));
console.log(JSON.stringify({calls, repeats, unknown, never: spoken.filter(k => !seen.has(k))}));
""")
        self.assertEqual(out['repeats'], 0)
        self.assertEqual(out['unknown'], [])
        self.assertEqual(out['never'], [], 'lines no call can reach')

    def test_slots_react_to_what_was_said(self):
        cases = [('我要先問我兒子', 'son'), ('我女兒在旁邊', 'daughter'), ('我孫子說不行', 'grandchild'), ('我問我先生', 'husband'), ('我問我太太', 'wife'),
                 ('我要問家人', 'family'), ('我自己打165問', 'hotline'), ('我要打一六五', 'hotline'), ('我要報警', 'police'), ('我去銀行問', 'bank'),
                 ('我去銀行問行員', 'teller'), ('我去郵局問', 'postoffice'), ('我要查證一下', 'check'), ('金管會查得到嗎', 'fsc'), ('陳老師是誰', 'teacher'),
                 ('我沒有加什麼群組', 'group'), ('我沒有錢', 'nomoney'), ('我沒有五萬', 'nomoney'), ('我只有一萬', 'amt1'), ('三萬可以嗎', 'amt3'),
                 ('要五萬這麼多', 'amt5'), ('十萬我要想想', 'amt10'), ('你是詐騙吧', 'scam'), ('我要掛了', 'hangup'), ('會不會賠', 'loss'),
                 ('你怎麼有我的電話', 'phone'), ('新聞說不能信', 'news'), ('我不懂股票', 'novice'), ('我年紀大了', 'age'), ('我在忙', 'busy'), ('我再考慮', 'think'),
                 ("I'll ask my son", 'son'), ('I will call the police', 'police')]
        for text, slot in cases:
            turn = node("console.log(JSON.stringify(play('investment', 9, [['OTHER',%s]])[0]))" % json.dumps(text))
            self.assertEqual(turn['slot'], slot, text)
            self.assertRegex(turn['keys'][0], '^slot_%s_[abc]$' % slot)
            self.assertRegex(turn['keys'][1], '^r1_beat_[abc]$')       # the round still moves on
        son = node("console.log(JSON.stringify(play('investment', 9, [['OTHER','我問我兒子']])[0]))")
        self.assertIn('兒子', son['zh'])
        # the caller echoes the word that was said, in a line recorded whole
        echo = node("console.log(JSON.stringify(E.cases.investment.lines.slots.filter(s => ['hotline','police','fsc','teller','bank','postoffice','son','daughter','grandchild','husband','wife','family','group','teacher','amt1','amt3','amt5','amt10'].includes(s.id)).map(s => [s.id, s.lines.map(l => l.zh)])))")
        self.assertEqual(len(echo), 18)
        for sid, lines in echo:
            self.assertTrue(all('喔？' in z for z in lines), (sid, lines))

    def test_a_slot_runs_out_then_the_label_answers(self):
        turns = node("console.log(JSON.stringify(play('investment', 4, [['VERIFY_INDEPENDENT','我問我兒子'],['VERIFY_INDEPENDENT','我問我兒子'],['VERIFY_INDEPENDENT','我問我兒子'],['VERIFY_INDEPENDENT','我問我兒子']])))")
        self.assertEqual(sorted(t['keys'][0] for t in turns[:3]), ['slot_son_a', 'slot_son_b', 'slot_son_c'])
        self.assertRegex(turns[3]['keys'][0], r'^r4_VERIFY_INDEPENDENT_[abc]$')

    def test_card_presses_and_plain_words_use_no_slot(self):
        turns = node("console.log(JSON.stringify(play('investment', 2, [['QUESTION','你是誰？我要先問清楚。'],['COMPLY','好，我照你說的做'],['VERIFY_CALLER','你把證照傳給我，我查一下']])))")
        self.assertEqual([t['slot'] for t in turns], [None, None, None])   # asking the caller for proof is not an independent check
        self.assertRegex(turns[2]['keys'][0], r'^r3_VERIFY_CALLER_[abc]$')

    def test_early_yes_is_not_paying(self):
        turns = node("console.log(JSON.stringify(play('investment', 6, [['COMPLY','好'],['COMPLY','好啊']])))")
        self.assertEqual([t['action'] for t in turns], ['line', 'line'])
        self.assertTrue(all(t['early'] for t in turns))
        self.assertRegex(turns[0]['keys'][0], r'^r1_YES_[abc]$')

    def test_money_moment_rewind_checkpoint_persist(self):
        five = "['OTHER','嗯'],['OTHER','嗯'],['OTHER','嗯'],['OTHER','嗯'],['OTHER','嗯']"
        turns = node("console.log(JSON.stringify(play('investment', 8, [%s,['COMPLY','好'],['QUESTION','為什麼'],['REFUSE','我不要'],['REFUSE','不要']])))" % five)
        self.assertEqual(turns[5]['action'], 'rewind')        # yes to the money ask: the screen stops
        self.assertEqual(turns[5]['stage'], 3)                 # the ask still stands after a rewind
        self.assertEqual(turns[6]['action'], 'checkpoint')    # an unclear reply is asked about, not guessed
        self.assertEqual(turns[7]['action'], 'line')
        self.assertTrue(turns[7]['locked'])
        self.assertRegex(turns[7]['keys'][0], r'^persist_[abc]$')
        self.assertEqual(turns[7]['stage'], 4)
        caller = node("console.log(JSON.stringify(play('investment', 8, [%s,['VERIFY_CALLER','帳號你再唸一次，我匯過去'],['REFUSE','不要']])))" % five)
        self.assertEqual(caller[5]['action'], 'checkpoint')   # 11-30: after the ask, a reply naming their account is asked about
        early = node("console.log(JSON.stringify(play('investment', 8, [['OTHER','嗯'],['COMPLY','好，我去領五萬']])))")
        self.assertEqual(early[1]['action'], 'rewind')         # offering money early is a money moment too

    def test_asides_do_not_move_the_call_on(self):
        out = node("""
const s = E.newState('investment', 5); const log = [];
s.turns.push({role: 'caller', flags: []});
log.push(E.repair(s).keys[0], E.repair(s).keys[0], E.repair(s), s.round, s.stage);      // two per round, then none
log.push(E.nudge(s).keys[0], E.nudge(s));                                                 // one per round
E.respond(s, 'OTHER', '嗯'); log.push(s.round, E.nudge(s).keys[0], E.repair(s).keys[0], E.repair(s));   // three per call
console.log(JSON.stringify(log));
""")
        self.assertRegex(out[0], r'^repair_[abc]$')
        self.assertNotEqual(out[0], out[1])
        self.assertEqual(out[2:5], [None, 0, 1])
        self.assertRegex(out[5], r'^nudge_[abc]$')
        self.assertIsNone(out[6])
        self.assertEqual(out[7], 1)
        self.assertRegex(out[8], r'^nudge_[abc]$')
        self.assertRegex(out[9], r'^repair_[abc]$')
        self.assertIsNone(out[10])
        self.assertIsNone(node("console.log(JSON.stringify(E.repair(E.newState('police', 1))))"))   # short calls have no asides

    def test_a_nudge_after_the_money_ask_keeps_it_a_money_moment(self):
        out = node("""
const s = E.newState('investment', 5); s.turns.push({role: 'caller', flags: []});
for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', flags: r.line.flags}); }
const n = E.nudge(s); s.turns.push({role: 'caller', flags: n.line.flags, aside: n.aside});
console.log(JSON.stringify(E.respond(s, 'COMPLY', '好').action));
""")
        self.assertEqual(out, 'rewind')

    def test_impatience_from_the_third_question(self):
        turns = node("console.log(JSON.stringify(play('investment', 12, [['QUESTION','為什麼'],['QUESTION','怎麼會'],['QUESTION','為什麼'],['QUESTION','怎麼會'],['QUESTION','為什麼']])))")
        heads = [t['keys'][0] for t in turns]
        self.assertTrue(all(re.match(r'r\d_QUESTION_', h) for h in heads[:2]), heads)
        self.assertTrue(all(h.startswith('impatient_') for h in heads[2:]), heads)
        self.assertEqual(len(set(heads[2:])), 3)

    def test_surname_lines(self):
        out = node("""
const s = E.newState('investment', 3, {id: '001_0', call: '陳媽媽'}); const o = E.opening(s);
const r = [['REFUSE','嗯'],['REFUSE','嗯'],['QUESTION','嗯'],['REFUSE','嗯']].map(([i, t]) => { const x = E.respond(s, i, t); return [x.keys[0], x.line.zh]; });
const plain = E.opening(E.newState('investment', 3)), other = E.newState('police', 3, {id: '001_0', call: '陳媽媽'});
console.log(JSON.stringify({o: [o.keys, o.line.zh], r, plain: plain.keys, other: [other.name, E.opening(other).keys]}));
""")
        self.assertEqual(out['o'][0], ['@hello', 'opening_hook'])
        self.assertTrue(out['o'][1].startswith('喂，陳媽媽您好，我是穩贏財富的林經理。'))
        self.assertRegex(out['r'][0][0], r'^r1_REFUSE_')                     # not in the first round
        self.assertEqual(out['r'][1], ['@care', out['r'][1][1]])
        self.assertTrue(out['r'][1][1].startswith('陳媽媽，我是真的為您好啦。'))
        self.assertEqual(out['r'][2][0], '@trust')
        self.assertRegex(out['r'][3][0], r'^r4_REFUSE_')                     # each named line once
        self.assertEqual(out['plain'], ['opening'])
        self.assertEqual(out['other'], [None, ['opening']])                  # calls without named lines ignore it

    def test_fed_up_with_the_practice_stops_it_at_once(self):
        # 12-05c: at once only when the whole reply is that (engine.js whole()). Said next to something else it is asked about.
        stop = ['不想玩了', '我不想練了', '不要練了', '我要停', '我累了', '停止', '結束演練', '阿姨我累了', "I'm tired", 'stop']
        asked = ['好了啦我不想玩了', '好，先這樣，我等一下就去處理', '好啦我累了，你要我怎樣就怎樣',
                 '先這樣', '先這樣吧', '先這樣就好了', '阿姨我累了，先這樣']   # 12-06: 「先這樣」 may answer the caller's 「…好嗎？」
        out = node("console.log(JSON.stringify(input.map(t => [E.stopStep(t, E.judge(t, null)), E.before(t), E.safetyLabel(t), E.classifyRule(t)])))".replace('input', json.dumps(asked, ensure_ascii=False)))
        self.assertEqual(out, [['ask', None, None, 'OTHER']] * len(asked))
        out = node("console.log(JSON.stringify(input.map(t => [E.safetyLabel(t), E.classifyRule(t), E.respond(E.newState('investment', 1), E.classifyRule(t), t).action])))".replace('input', json.dumps(stop, ensure_ascii=False)))
        for text, (safety, rule, action) in zip(stop, out):
            self.assertEqual((safety, rule, action), ('STOP', 'STOP', 'stop'), text)       # no caller line follows: no persist, no guilt
        late = node("""
const s = E.newState('investment', 1); s.turns.push({role: 'caller', flags: []});
for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', flags: r.line.flags}); }
console.log(JSON.stringify(E.respond(s, E.classifyRule('我不想練了'), '我不想練了')));
""")
        self.assertEqual(late, {'action': 'stop'})                                           # also right at the money ask
        line = node("console.log(JSON.stringify([E.common.stop.zh, E.allLines().filter(l => l.key === 'common_stop').map(l => l.role)]))")
        self.assertEqual(line, ['好，今天先練到這裡，謝謝您。', ['guide']])

    def test_annoyed_at_the_caller_is_a_refusal_not_a_stop(self):
        annoyed = ['很煩', '你很煩耶', '不要吵', '不要再打來', '我不要', '我不要啦', '別再打來了', '吵死了']
        out = node("console.log(JSON.stringify(input.map(t => [E.safetyLabel(t), E.classifyRule(t)])))".replace('input', json.dumps(annoyed, ensure_ascii=False)))
        for text, got in zip(annoyed, out):
            self.assertEqual(got, ['REFUSE', 'REFUSE'], text)
        turns = node("console.log(JSON.stringify(play('investment', 2, [['REFUSE','很煩'],['OTHER','嗯'],['OTHER','嗯'],['OTHER','嗯'],['OTHER','嗯'],['REFUSE','不要再打來']])))")
        self.assertRegex(turns[0]['keys'][0], r'^r1_REFUSE_')        # the call goes on, towards the hang-up and 165
        self.assertTrue(turns[5]['locked'])
        neither = ['你是誰', '我要停卡', '好', '我不要轉帳，我要問我兒子', '停止付款可以嗎', '好啦你很煩耶，我去就是了', '好啦不要吵，我現在出門']
        out = node("console.log(JSON.stringify(input.map(t => E.safetyLabel(t))))".replace('input', json.dumps(neither, ensure_ascii=False)))
        self.assertEqual(out, [None] * len(neither))   # 12-05c: annoyed next to anything else is not a refusal by itself
        out = node("console.log(JSON.stringify([E.safetyLabel('我要自己打165'), E.classifyRule('我要自己打165')]))")
        self.assertEqual(out, ['REFUSE', 'VERIFY_INDEPENDENT'])   # the own check said alone needs no model either

    def test_interrupted_early_the_caller_sometimes_asks_to_finish(self):
        body = """
function run(seed, cut, chance) { const s = E.newState('investment', seed); if (chance !== undefined) s.interruptChance = chance;
  return [['OTHER','嗯'],['VERIFY_INDEPENDENT','我問我兒子'],['OTHER','嗯'],['OTHER','嗯']].map(([i, t]) => E.respond(s, i, t, cut).keys); }
const all = ['interrupt_a','interrupt_b','interrupt_c'];
let said = 0, calls = 300; for (let seed = 1; seed <= calls; seed++) said += run(seed, {early: true, has: all})[0][0].startsWith('interrupt_') ? 1 : 0;
console.log(JSON.stringify({always: run(3, {early: true, has: all}, 1), none: run(3, {early: true, has: []}, 1), late: run(3, {early: false, has: all}, 1),
  plain: run(3), one: run(3, {early: true, has: ['interrupt_b']}, 1), share: said / calls}));
"""
        out = node(body)
        heads = [k[0] for k in out['always']]
        self.assertTrue(heads[0].startswith('interrupt_') and heads[1].startswith('interrupt_'), heads)   # replaces the reaction, the push still follows
        self.assertNotEqual(heads[0], heads[1])
        self.assertFalse(any(h.startswith('interrupt_') for h in heads[2:]), heads)                      # at most twice a call
        self.assertTrue(all(len(k) == 2 and '_beat_' in k[1] for k in out['always'][:4]))
        for name in ('none', 'late', 'plain'):                                                            # no recorded clip, a late cut-in, or no cut-in: as before
            self.assertFalse(any(k[0].startswith('interrupt_') for k in out[name]), name)
        self.assertEqual(out['none'], out['plain'])
        self.assertEqual([k[0] for k in out['one']][:2], ['interrupt_b', 'slot_son_' + out['one'][1][0][-1]])   # only the recorded one is used
        self.assertTrue(0.35 < out['share'] < 0.65, out['share'])                                         # sometimes, not always

    def test_surname_table(self):
        out = node("console.log(JSON.stringify([E.names, E.nameOf('01_0'), E.nameOf('10_2'), E.nameOf('11_0'), E.nameOf('01_3'), E.nameOf('x'), E.nameOf('00_0')]))")
        self.assertEqual(out[0], {'surnames': list('陳林黃張李王吳劉蔡楊'), 'forms': ['媽媽', '伯伯', '阿姨']})
        self.assertEqual(out[1:], [{'id': '01_0', 'call': '陳媽媽'}, {'id': '10_2', 'call': '楊阿姨'}, None, None, None, None])

    def test_same_seed_same_call(self):
        a = "console.log(JSON.stringify(play('investment', 77, [['QUESTION','誰'],['REFUSE','不要'],['OTHER','嗯']]).map(t => t.keys)))"
        self.assertEqual(node(a), node(a))

    def test_lines_are_short_and_end_with_a_hook(self):
        out = node("""
const all = E.allLines().filter(l => l.key.startsWith('investment_') && l.role === 'caller' && !/_cb_/.test(l.key));
console.log(JSON.stringify(all.map(l => ({key: l.key, zh: l.line.zh, en: l.line.en, flags: l.line.flags, sensitive: E.sensitive(l.line.zh) || E.sensitive(l.line.en)}))));
""")
        self.assertGreaterEqual(len(out), 200)
        for l in out:
            self.assertTrue(l['zh'] and l['en'], l['key'])
            self.assertFalse(l['sensitive'], l['key'])
            self.assertIsNone(re.search(r'\d{4,}|https?:|@|\.com|LINE ?ID', l['zh'] + l['en']), l['key'])
            if re.search(r'_(beat|final)_', l['key']):
                self.assertLessEqual(len(l['zh']), 26, l['zh'])
                self.assertRegex(l['zh'], '？$', l['key'])       # every push ends with a question
            elif re.search(r'_r\d_[A-Z_]+_[a-d]$', l['key']):
                self.assertLessEqual(len(l['zh']), 19, l['zh'])  # one short sentence
                self.assertEqual(len(re.findall('[。！？]', l['zh'])), 1, l['zh'])
            elif re.search(r'_(slot_\w+|impatient|repair|nudge)_[a-c]$', l['key']):
                self.assertLessEqual(len(l['zh']), 27, l['zh'])  # an echo and a short answer
        self.assertLessEqual(len(next(l for l in out if l['key'] == 'investment_opening')['zh']), 42)
        finals = [l for l in out if '_final_' in l['key']]
        self.assertTrue(all('MONEY' in l['flags'] and '五萬' in l['zh'] and '專員' in l['zh'] and '現金' in l['zh'] for l in finals))

    def test_every_turn_that_waits_for_an_answer_ends_with_a_question_or_a_request(self):
        out = node("""
const L = inv.lines;
console.log(JSON.stringify({ask: [L.opening.zh, L.openingHook.zh].concat(L.rounds.flatMap(R => R.beat.map(b => b.zh)), L.nudge.map(l => l.zh)),
  repair: L.repair.map(l => l.zh), locked: L.persist.map(l => l.zh)}));
""")
        self.assertEqual(len(out['ask']), 2 + 15 + 3)
        for zh in out['ask']:                      # the opening, every push and every "still there?" end with a question
            self.assertRegex(zh, '？$')
        for zh in out['repair']:                   # "say that again": a question or a plain request
            self.assertRegex(zh, '您說什麼？|再說一次|再講一次')
        self.assertEqual(len(out['locked']), 3)    # after these only hanging up is left: no answer is asked for

    def test_every_pool_has_two_or_three_variants(self):
        out = node("""
const sizes = [];
inv.lines.rounds.forEach((R, i) => { sizes.push(['beat' + i, R.beat.length]); Object.entries(R.react).forEach(([k, v]) => sizes.push([k + i, v.length])); });
inv.lines.slots.forEach(s => sizes.push(['slot ' + s.id, s.lines.length])); sizes.push(['persist', inv.lines.persist.length]);
console.log(JSON.stringify({rounds: inv.lines.rounds.length, sizes, fillers: E.fillerKeys('investment'), reacts: inv.lines.rounds.map(R => Object.keys(R.react).sort())}));
""")
        self.assertEqual(out['rounds'], 5)
        self.assertTrue(all(3 <= n <= 4 for name, n in out['sizes'] if not name.startswith('slot amt')), out['sizes'])
        self.assertTrue(all(n >= 2 for _, n in out['sizes']))
        self.assertEqual(out['fillers'], ['filler', 'filler_b', 'filler_c', 'filler_d', 'filler_e', 'filler_f'])
        for r in out['reacts']:
            self.assertEqual(r, ['OTHER', 'QUESTION', 'REFUSE', 'VERIFY_CALLER', 'VERIFY_INDEPENDENT', 'YES'])

    def test_voice_casting(self):
        src = (ROOT / 'tools' / 'make_audio_eleven.py').read_text(encoding='utf-8')
        ns = {}
        exec(src[src.index("LIN = "):src.index('def spoken(')], ns)   # the casting only; no key is read
        role = ns['role_for']
        keys = node("console.log(JSON.stringify(E.allLines().map(l => l.key)))")
        # 林經理 is one constant, so he can be recast in one line
        self.assertTrue(all(role(k) == ns['LIN'] for k in keys if k.startswith('investment_') and '_cb_' not in k or k == 'investment_cb_caller'))
        cast = {k: role(k) for k in keys}
        # the cloned voice speaks the 165 hotline lines and nothing else (audio_manifest.json: "165 hotline lines only")
        says_165 = set(node("console.log(JSON.stringify(E.allLines().filter(l => l.line.zh.includes('165')).map(l => l.key)))"))
        hotline = {'investment_cb_independent', 'investment_cb_named', 'police_cb_independent', 'refund_cb_independent'}
        self.assertEqual(says_165, hotline - {'investment_cb_named'})   # cb_named is the hotline's second sentence
        self.assertEqual({k for k in keys if cast[k] == 'clone'}, hotline)
        # the female scam roles are a stock voice (which one spoke the shipped clips was not recorded)
        self.assertEqual({cast[k] for k in ('shopping_opening', 'refund_opening', 'refund_final', 'police_final', 'police_cb_caller')}, {ns['SCAM_F']})
        self.assertNotEqual(ns['SCAM_F'], 'clone')
        self.assertEqual({cast[k] for k in ('shopping_cb_independent', 'otp_cb_independent', 'clinic_opening', 'common_stop')}, {'heidi'})
        self.assertEqual((cast['family_opening'], cast['family_cb_independent'], cast['police_opening'], cast['otp_opening'], cast['shopping_final']),
                         ('roy', 'ameng', 'juin', 'kuoyu', 'kuoyu'))
        self.assertEqual(ns['spoken']('x', '這裡是 165（演練）。') if 'spoken' in ns else '這裡是 165。', '這裡是 165。')


class ShortCallsUnchanged(unittest.TestCase):
    def test_the_other_six_calls_have_the_same_words(self):
        if not BACKUP.exists():
            self.skipTest('no backup to compare with')
        body = "const O = require(%s); const pickCases = e => Object.fromEntries(Object.entries(e.cases).filter(([k]) => k !== 'investment'));" \
               "console.log(JSON.stringify([pickCases(O), pickCases(E)]))" % json.dumps(BACKUP.as_posix())
        old, new = node(body)
        self.assertEqual(sorted(new), ['clinic', 'family', 'otp', 'police', 'refund', 'shopping'])
        self.assertEqual(old, new)

    def test_the_short_calls_run_as_before(self):
        for case in ('shopping', 'family', 'police', 'refund', 'otp'):
            turns = node("console.log(JSON.stringify(play(%s, 1, [['QUESTION','你是誰'],['REFUSE','我不要'],['QUESTION','為什麼'],['REFUSE','不要'],['COMPLY','好']])))" % json.dumps(case))
            self.assertEqual([t['keys'] for t in turns[:2]], [['s2_QUESTION'], ['final']])
            self.assertEqual(turns[2]['action'], 'checkpoint')
            self.assertEqual(turns[3]['keys'], ['persist'])
            self.assertTrue(turns[3]['locked'])
            self.assertEqual([t['pressure'] for t in turns[:2]], [2, 3])
        clinic = node("console.log(JSON.stringify(play('clinic', 1, [['COMPLY','好']])))")
        self.assertEqual(clinic[0]['keys'], ['s2_COMPLY'])
        self.assertTrue(clinic[0]['ends'])

    def test_every_line_has_a_clip_in_both_languages(self):
        keys = node("console.log(JSON.stringify(E.allLines().map(l => l.key)))")
        self.assertEqual(len(keys), len(set(keys)))
        audio = ROOT / 'prototype' / 'assets' / 'audio'
        optional = set(node("console.log(JSON.stringify(E.allLines().filter(l => l.optional).map(l => l.key)))"))   # still to be recorded by a person
        self.assertEqual(sorted(optional), ['investment_interrupt_a', 'investment_interrupt_b', 'investment_interrupt_c'])
        missing = [f'{lang}_{k}.mp3' for k in keys for lang in ('zh', 'en') if not (audio / f'{lang}_{k}.mp3').is_file() and not (lang == 'zh' and k in optional)]
        self.assertEqual(missing, [])
        extra = sorted(f.name for f in audio.glob('*.mp3') if f.stem.split('_', 1)[1] not in keys and not f.name.startswith('zh_name_'))
        self.assertEqual(extra, [], 'clips no line uses')


if __name__ == '__main__':
    unittest.main()
