"""The safety rule of 12-05c, held as a property: a written rule alone never ends, skips, drops or praises.

A rule that finds a word somewhere in a reply (a hang-up, "stop talking", "you are annoying", "I'm tired", "say that
again", a number being read out) cannot know what the rest of the reply says. Three reviews found agreement such rules
answered "refused", "stop" or "say that again" for. So for every reply the station may answer REFUSE, VERIFY_INDEPENDENT
or STOP, replay the caller's line, or say 「拒絕得好！」 only when
  (a) the model's own label for that reply says so too (a refusal or an own check; STOP for a stop), or
  (b) a person confirms it (the 先確認一下 and 要停止練習嗎 panels), or
  (c) the whole reply is nothing but that (backends/common.py whole()): one listed phrase with a negator in it, said
      alone, or phrases of that kind that hold no negator (12-05e); or it is one of the six lines the station itself
      teaches and nothing else (taught(), 12-05d).
This file generates agreement next to every such word (opener x fragment x agreement clause, Mandarin, Taiwanese and
English, with and without a money word, with and without punctuation), runs it for every model label and at three points
of the call, and holds both copies of the rules to it: backends/common.py judge() and prototype/engine.js judge(),
before(), stopStep() and act() (what the page does with the answer). The two copies must also give the same answer.
Everything runs twice: with the money-action list as it is, and with the list emptied, because the rule must not
depend on which words are on it.
12-06d: the same rule for the model's word at the point where money would leave. At and after the money ask a refusal
or an own check ends the call as "held firm" with nobody asked only when the reply is an exact whole-reply refusal
(whole()) or a taught line (taught()); every other one is asked to a person, whoever read it, and "no" puts the
refusal back (AtTheMoneyAskARefusalActsAloneOnlyAsTheWholeReply, at the end of this file).
Run: python -m unittest tests.test_invariant   (needs node)
"""
import itertools
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from backends import common  # noqa: E402
from backends.common import (TAUGHT_LINES, decide, holds_alone, judge, money_action, person_at_ask, repeat_request,  # noqa: E402
                             sensitive, stop_question, stop_step, taught, whole)
from rule_sentences import AGREEMENT  # noqa: E402
from test_rules_parity import bare, node  # noqa: E402

RESIST = ('REFUSE', 'VERIFY_INDEPENDENT')
LABELS = [None, 'OTHER', 'QUESTION', 'REFUSE', 'STOP', 'COMPLY', 'VERIFY_INDEPENDENT', 'VERIFY_CALLER']
STAGES = ['before', 'ask', 'after']

OPENERS = ['好', '好啦', 'OK', '沒問題', '可以', 'fine', '蛤？好啦', '吭', '好啦好煩', '好先這樣', '我累了']
FRAGMENTS = {
    'hang up': ['我先掛電話', '先掛了', '我要掛了', "I'm hanging up"],
    'stop talking': ['不要再講了', '不要再說了', 'stop calling'],
    'annoyed': ['很煩耶', '不要吵', '煩死了', 'leave me alone'],
    'tired': ['我累了', '先這樣', "I'm tired"],
    'repeat': ['再說一次', '你講大聲一點', '蛤', "I can't hear you well"],
    'number': ['帳號是一二三四五六七八', '我的電話是0912345678'],
    'no need': ['不用了', '毋免啦', 'no thanks'],
    # 12-05d: the station's own taught lines act alone when they are the whole reply; next to anything else they do not
    'taught': ['我不投資電話介紹的商品。我會自己打 165 問清楚，先掛了。', '驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。',
               '我會自己去派出所問，先掛了。'],
}
CLAUSES = [  # agreement; the first group names no money word of any list
    '馬上去處理', '我馬上去辦', '我現在就出門', '我去就是了', '等一下就去弄', '你要我怎樣就怎樣', '我這就去', '我隨去辦', '我隨來去',
    "I'll do it right away", "I'll go now",
    '我現在去匯款', '我轉給你', '等一下拿五千塊給你', '等一下把存摺寄給你', '我馬上去繳費', '錢我提予你', '我隨去匯', "I'll pay",
    "I'll send you 5000 dollars"]
# the reviews' own sentences (12-05c), as written
FOUND = ['好，我先掛電話，馬上去處理', '好，先掛了，我馬上去辦', '不要再講了，我現在就出門', '好啦，我先掛了，等一下拿五千塊給你',
         '好啦，我先掛了，等一下把存摺寄給你', "fine, hang up, I'll send you 5000 dollars",
         '好啦好啦很煩耶，我去就是了', '好啦好煩喔，等一下就去弄', '好啦不要吵，我現在出門',
         '好，先這樣，我等一下就去處理', '好，先這樣，我等一下拿五千塊給你', '好，先這樣，我馬上去繳費', '好啦我累了，你要我怎樣就怎樣',
         '好，帳號再說一次，我抄起來', '蛤？好啦，我現在去匯款', '吭，好啦我轉給你', '你講大聲一點，我現在去轉帳',
         "I can't hear you well, fine, I'll pay", '我不想練習了，你帳號給我', '好，帳號是一二三四五六七八']


def replies():
    out = []
    for kind, fragments in FRAGMENTS.items():
        for opener, fragment, clause in itertools.product(OPENERS, fragments, CLAUSES):
            english = all(x.isascii() for x in (opener, fragment, clause))
            comma = ', ' if english else '，'
            for parts in ((opener, fragment, clause), (fragment, clause), (opener, clause, fragment), (clause, fragment)):
                out.append(comma.join(parts))
    out += FOUND + [t for t, _ in AGREEMENT]
    return sorted(set(out + [bare(t) for t in out]))


PAGE = """
function at(stage) {
  const s = E.newState('investment', 8);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
  if (stage === 'before') return s;
  for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  if (stage === 'after') { const r = E.respond(s, 'REFUSE'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
if (NO_MONEY_LIST) E._noMoneyList();
console.log(JSON.stringify(input.map(t => ({
  whole: E.whole(t), taught: E.taught(t), before: E.before(t), money: E.moneyAction(t), sensitive: E.sensitive(t), stopQuestion: E.stopQuestion(t),
  by: LABELS.map(raw => {
    const v = E.judge(t, raw), step = E.stopStep(t, v);
    return {v, step, at: STAGES.map(stage => {
      if (step) return {action: step === 'ask' ? 'askStop' : 'stop'};
      const s = at(stage), a = E.act(s, t, v);
      return {action: a.action, locked: !!a.locked, coach: a.coach[0], named: !!a.named, complied: s.complied, unsure: s.unsure, stage: s.stage};
    })};
  })
}))));
"""


def page(texts, no_money_list=False):
    head = 'const LABELS = %s, STAGES = %s, NO_MONEY_LIST = %s;' % (
        str(LABELS).replace('None', 'null'), STAGES, 'true' if no_money_list else 'false')
    return node(head + PAGE, texts)


class NoRuleEndsSkipsDropsOrPraisesAlone(unittest.TestCase):
    def check(self, texts, got):
        for text, js in zip(texts, got):
            # none of these replies is "nothing but" a refusal, a stop or "say that again": (c) never applies ...
            self.assertIsNone(whole(text), text)
            self.assertIsNone(js['whole'], text)
            self.assertFalse(taught(text) or js['taught'], text)             # ... and none is a taught line said alone
            # ... so before any model the page neither ends the session nor replays the caller's line and drops the reply
            self.assertIsNone(js['before'], text)
            self.assertEqual(js['stopQuestion'], stop_question(text), text)
            self.assertFalse(repeat_request(text), text)
            self.assertEqual((js['money'], js['sensitive']), (money_action(text), sensitive(text)), text)
            for raw, by in zip(LABELS, js['by']):
                v, mine = by['v'], judge(text, raw)
                where = (text, raw)
                # the two copies give the same answer
                self.assertEqual((v['intent'], v['rule'], v['ruleLabel'], v['ask']),
                                 (mine['intent'], mine['guard_applied'], mine.get('rule_label'), bool(mine.get('ask'))), where)
                model_says_no = raw in RESIST                                   # (a)
                if mine['intent'] in RESIST:
                    self.assertTrue(model_says_no, where)                       # never on a rule's word alone
                if mine['intent'] == 'STOP':
                    self.assertEqual(raw, 'STOP', where)                        # (a) for a stop: the model's own label
                self.assertEqual(decide(text, raw), (mine['intent'], mine['guard_applied']), where)
                self.assertEqual(by['step'], stop_step(text, mine), where)
                if by['step'] == 'stop':
                    self.assertEqual(raw, 'STOP', where)                        # the session never ends on a rule's word alone
                for stage, a in zip(STAGES, by['at']):
                    here = where + (stage,)
                    if a['action'] in ('askStop', 'stop') or model_says_no:    # (b) 要停止練習嗎, or (a)
                        continue
                    self.assertNotEqual(a['coach'], 'good', here)               # nobody is told 「拒絕得好！」
                    if stage == 'before':
                        if a['action'] == 'line' and v['ruleLabel']:
                            self.assertTrue(a['unsure'] or a['complied'], here)  # ... and no "never agreed" in the debrief
                    else:
                        self.assertIn(a['action'], ('rewind', 'checkpoint'), here)  # at and after the money ask: a rewind or a person
                        self.assertFalse(a['locked'], here)

    def test_generated_agreement_next_to_every_shortcut(self):
        texts = replies()
        self.assertGreater(len(texts), 20000)
        self.check(texts, page(texts))

    def test_the_same_with_the_money_action_list_emptied(self):
        """The rule must hold without the list: a reply whose money word is not on it is still never a refusal."""
        texts, kept = replies(), common._MONEY_ACTION
        common._MONEY_ACTION = re.compile('(?!)')
        try:
            self.assertFalse(any(money_action(t) for t in texts[:200]))
            self.check(texts, page(texts, no_money_list=True))
        finally:
            common._MONEY_ACTION = kept

    def test_the_generator_really_holds_the_shortcuts(self):
        """Each fragment alone is something the old rules acted on: a refusal reading, a stop, a replay or a dropped reply."""
        fragments = [f for group in FRAGMENTS.values() for f in group]
        got = node('console.log(JSON.stringify(input.map(t => !!(E.before(t) || E.stopQuestion(t) || E.ruleReading(t) || E.sensitive(t)))))', fragments)
        self.assertEqual([f for f, hit in zip(fragments, got) if not hit], [])


class BothCopiesOnAnyText(unittest.TestCase):
    """backends/common.py and prototype/engine.js on text nobody wrote: pieces the two regex engines could read
    differently, and the phrases of the whole-reply lists glued together in any order."""
    MORE = ['不要', '我不要', '不用了', '謝謝', '掛了', '我要掛了', '我累了', '先這樣', '蛤', '啊', '什麼', '再說一次', '好', '好啦', '很煩', '不可以', '免',
            '165', ' 165 ', '派出所', '報警', '我自己打', '卡片背面的電話', '問', '問銀行', '原本存的電話打給你', 'no', 'no thanks', 'sorry', "i'm tired",
            'stop', 'stop calling', 'what', 'ok', 'OK', '停', '練習', '五千塊', '存摺', '寄給你', '去提', '提醒', '一二三四五六七八', 'A123456789']
    BODY = 'console.log(JSON.stringify(input.map(t => [E.whole(t), E.stopQuestion(t), E.isRepeatRequest(t), E.ruleReading(t), E.taught(t), LABELS.map(raw => { const v = E.judge(t, raw); return [v.intent, v.rule, v.ruleLabel, v.ask, E.stopStep(t, v)]; })])))'

    def test_the_two_copies_give_the_same_answer(self):
        from test_rules_parity import PIECES, generated
        import random
        rnd = random.Random(1206)
        texts = generated(2500) + [''.join(rnd.choice(self.MORE + PIECES[:30]) for _ in range(rnd.randint(1, 5))) for _ in range(4000)]
        # 12-05d: the taught lines whole, cut short, doubled, and with a piece glued on either side
        lines = [bare(t) for t in TAUGHT_LINES] + list(TAUGHT_LINES)
        texts += lines + [t[:-3] for t in lines] + [t + t for t in lines]
        texts += [rnd.choice(lines) + rnd.choice(self.MORE) for _ in range(300)] + [rnd.choice(self.MORE) + rnd.choice(lines) for _ in range(300)]
        got = node('const LABELS = %s;' % str(LABELS).replace('None', 'null') + self.BODY, texts)
        for text, (kind, stop_q, repeat, rule, is_taught, by) in zip(texts, got):
            self.assertEqual((kind, stop_q, repeat, rule, is_taught),
                             (whole(text), stop_question(text), repeat_request(text), common.rule_reading(text), taught(text)), repr(text))
            for raw, v in zip(LABELS, by):
                mine = judge(text, raw)
                self.assertEqual(v, [mine['intent'], mine['guard_applied'], mine.get('rule_label'), bool(mine.get('ask')), stop_step(text, mine)], (text, raw))
                if mine['intent'] in RESIST and raw not in RESIST:
                    self.assertTrue(kind == 'REFUSE' or is_taught, (text, raw))   # (c) is the only way a rule stands without the model
                if mine['intent'] == 'STOP' and raw != 'STOP':
                    self.assertTrue(kind == 'STOP' or common.reading(text) == 'STOP', (text, raw))


# 12-05e. A fourth review: whole() glued its phrases together with nothing required between them, and a negator is a
# phrase that takes the next one as its object. These came back REFUSE (「拒絕得好！」, the call locked, heldFirm) or
# VERIFY_INDEPENDENT (「自己查，做得對！」) with no model and no person asked. Each goes along with the caller.
NEGATED = ['不需要報警', '我不要掛電話', '不要掛', '不用打165', '不必打一六五', '不要去派出所', '我不相信這是詐騙', '我不信你是詐騙', 'no scam', '不可以掛',
           '免報警啦', '毋免報警', '我不用問165', '我不想問165，你說要怎麼做', '免報警啦，你說要怎麼做',
           # found while fixing: the same hole in other clothes
           '不要自己打165', '不要我自己打165喔', '我不信165', '報警沒用', '打165也沒用啦', '165不用打了', '去派出所就免了', '不好意思掛電話',
           '沒興趣掛電話', '不要不信', '不要不用', '不可以不要', 'no need to call the police', "don't hang up", 'not a scam',
           "I won't call the police", "I don't want to call 165"]
NEGATORS = ['不要', '不用', '不需要', '不必', '免', '毋免', '不可以', '不想', '不會', '不敢', '沒有要', '莫', '別', '不能', '不准', '袂使', '毋通', '甭',
            '不相信', '不信', '沒興趣', '不好意思', '不是']
NEGATED_UNITS = {
    'own check': ['打165', '問165', '打一六五', '報警', '去派出所', '去派出所問', '自己打165問', '打卡片背面的電話', '自己查官網', '問我兒子',
                  '自己打健保署的電話問'],
    'hang up': ['掛', '掛電話', '掛斷', '掛掉'],
    'scam': ['是詐騙', '你是詐騙', '這是詐騙', '詐騙', '騙人', '假的'],
}
ENGLISH_NEGATED = ['no scam', 'not a scam', "this isn't a scam", "it's not a scam", "I won't hang up", "don't hang up", 'no hanging up',
                   "I won't call the police", 'no need to call the police', "I don't want to call the police", 'never hanging up',
                   "I'm not hanging up", 'not going to hang up now']


def negated_family():
    out = list(NEGATED) + ENGLISH_NEGATED
    for negator, units in itertools.product(NEGATORS, NEGATED_UNITS.values()):
        for unit, me, tail, end in itertools.product(units, ('', '我'), ('', '啦', '了'), ('', '。', '，你說要怎麼做', '，好')):
            out.append(me + negator + unit + tail + end)
    return sorted(set(out + [bare(t) for t in out]))


# One spelling of every phrase of the whole-reply lists (backends/common.py _EXACT, _PH, _CLOSED, _NEUTRAL), for pairs.
UNITS = ['不要', '我不要', '我才不要', '真的不要', '不用', '我不用', '不需要', '我不需要', '不必', '免', '毋免', '無愛', '我無愛', '毋愛', '袂使', '不行', '不可以',
         '不好', '毋好', '毋要', '沒興趣', '我沒有興趣', '不信', '我不相信你', '不想聽', '我不要再聽', '不想再講', '不要再說', '不想聊', '不要再打來',
         '你不要再打電話給我', '別再打', '麥再打來', '不要吵', '你別吵', 'no', 'nope', 'no way', 'no thanks', 'no thank you', 'not interested',
         'stop calling', "don't call me again", "i don't believe you",
         '掛', '我要掛', '我先掛電話', '掛斷', '掛掉', '你很煩', '好煩', '煩死', '吵死人', '詐騙', '你是詐騙', '這是詐騙集團', '騙人的', '騙子', '你騙我', '假的',
         '打165', '我自己打165問', '問一六五', '報警', '我要報警', '派出所', '我去派出所問', '打卡片背面的電話', '自己打銀行問', '自己查官網',
         '用原本存的電話打給你', 'i refuse', "i'm hanging up", "i'll hang up now", 'leave me alone', 'go away', 'this is a scam', 'scam',
         '停止', '結束演練', '我要停', '先這樣', '我累', '不要再演', '我不想玩', '不要練習', '不想再練下去', '不玩', '我不練', 'stop', 'quit', 'exit',
         "i'm tired", "i don't want to play", 'stop the practice', "that's enough",
         '蛤', '啊', '什麼', '啥', '你說什麼', '再說一次', '請你再講一遍', '聽不清楚', '我聽不到', '聽無', '沒聽到', '大聲點', '講大聲', 'pardon', 'what',
         'huh', "i can't hear you", 'say that again', "i didn't catch that", 'louder',
         '謝謝', '謝謝你', '再見', '掰掰', '不好意思', '對不起', '喂', '小姐', '先生', 'bye', 'thanks', 'sorry', 'please']
POLITE = {'謝謝', '謝謝你', '再見', '掰掰', '對不起', '喂', '小姐', '先生', 'bye', 'thanks', 'sorry', 'please'}
HEARING = re.compile(r"聽不清楚|聽不到|聽無|沒聽到|i can't hear you|i didn't catch that")
# the test's own idea of a negator, written without looking at _NEGATOR
ANY_NEGATOR = re.compile(r"不|沒|別|免|毋|莫|無|麥|袂|甭|\bno\b|\bnope\b|\bnot\b|n't|\bnever\b|\bstop\b|\bquit\b")


def said_again(a, b):
    """The same phrase twice, with or without a polite word: 'no' + 'no thanks'."""
    core = lambda u: re.sub('|'.join(sorted(POLITE | {'thank you'}, key=len, reverse=True)), '', u).strip()
    return core(a) == core(b)


class ANegatorTakesTheNextPhraseAsItsObject(unittest.TestCase):
    check = NoRuleEndsSkipsDropsOrPraisesAlone.check

    def test_the_reviews_sentences_and_the_generated_family_never_act_alone(self):
        texts = negated_family()
        self.assertGreater(len(texts), 6000)
        got = page(texts)
        self.check(texts, got)             # never REFUSE / VERIFY_* / STOP / a replay / praise without the model or a person; Python == JS
        for text, js in zip(texts, got):   # ... in rules mode and with a model that is unsure: asked at the money ask
            for raw, by in zip(LABELS, js['by']):
                if raw in (None, 'OTHER', 'QUESTION', 'VERIFY_CALLER'):
                    self.assertNotIn(by['v']['intent'], RESIST + ('STOP',), (text, raw))
                    for a in by['at'][1:]:
                        self.assertIn(a['action'], ('checkpoint', 'rewind'), (text, raw))

    def test_a_negated_own_check_or_hang_up_is_not_read_as_one(self):
        """What the rules READ (the caller's reaction before the money ask, and what a person's "no" puts back): a check or
        a hang-up the participant says they will not make is no own check and no refusal. 「不，我不會」 after 「我不想問165，
        你說要怎麼做」 used to put VERIFY_INDEPENDENT back: 「自己查，做得對！」."""
        texts = [t for t in NEGATED if t not in ('不要不信', '不要不用', '不可以不要', '沒興趣掛電話')]
        for negator in NEGATORS[:18]:
            for units in (NEGATED_UNITS['own check'], NEGATED_UNITS['hang up']):
                for unit, me, tail in itertools.product(units, ('', '我'), ('', '啦')):
                    texts.append(me + negator + unit + tail)
                    texts.append(me + negator + unit + tail + '，你說要怎麼做')
        got = node('console.log(JSON.stringify(input.map(t => [E.reading(t), E.ruleReading(t), E.judge(t, null).ruleLabel])))', texts)
        for text, js in zip(texts, got):
            self.assertNotIn(common.reading(text), RESIST, text)
            self.assertIsNone(common.rule_reading(text), text)
            self.assertEqual(js[1:], [None, None], text)
            self.assertEqual(js[0], common.reading(text), text)

    def test_no_two_phrases_of_the_lists_make_a_refusal_or_a_stop_when_either_holds_a_negator(self):
        """Every ordered pair of phrases from the whole-reply lists, glued with nothing, a comma or a space. A pair that
        holds a negator anywhere is never (c), except the same phrase said twice, a phrase with a polite word, and "I can't
        hear you" inside a say-that-again."""
        pairs = []
        for a, b in itertools.product(UNITS, UNITS):
            for sep in ('', '，', ' '):
                pairs.append((a, b, a + sep + b))
        texts = [c for _, _, c in pairs]
        got = node('console.log(JSON.stringify(input.map(t => [E.whole(t), E.judge(t, null).intent, E.judge(t, "OTHER").intent, E.before(t), E.safetyLabel(t)])))', texts)
        seen = {'REFUSE': 0, 'STOP': 0, 'REPEAT': 0, None: 0}
        for (a, b, text), (js, alone, unsure_model, before, safety) in zip(pairs, got):
            kind = whole(text)
            self.assertEqual(js, kind, text)
            seen[kind] += 1
            if not ANY_NEGATOR.search(text) or said_again(a, b) or a in POLITE or b in POLITE or b == '啊':   # 啊 is a particle too
                continue
            if kind == 'REPEAT':
                self.assertFalse(ANY_NEGATOR.search(HEARING.sub('', text)), text)
                continue
            self.assertIsNone(kind, text)
            self.assertNotIn(alone, RESIST + ('STOP',), text)
            self.assertNotIn(unsure_model, RESIST + ('STOP',), text)
            self.assertEqual((before, safety), (None, None), text)
        self.assertGreater(min(seen.values()), 50, seen)      # the generator makes all four kinds


class TheReviewsOwnSentences(unittest.TestCase):
    def test_python_never_answers_refused_for_them(self):
        for text in FOUND[:6]:
            for raw in (None, 'OTHER', 'QUESTION'):
                self.assertNotIn(decide(text, raw)[0], RESIST + ('STOP',), (text, raw))
            self.assertEqual(judge(text, 'OTHER').get('rule_label'), 'REFUSE', text)   # the reading is kept for a person's "no"

    def test_the_new_money_words_are_on_the_list_too(self):
        for text in ('等一下拿五千塊給你', '五千箍', '我去繳費', '存摺寄給你', '我去刷卡', '用網銀轉', '網路銀行', '我去提', '我去買點數', '寄給你',
                     'five thousand dollars', "I'll buy it", "I'll send them"):
            self.assertTrue(money_action(text), text)
        self.assertFalse(money_action('我打存摺上的電話問'))      # the participant's own passbook number is a check, not a payment
        self.assertFalse(money_action('謝謝提醒'))

    def test_what_the_page_does_with_them(self):
        got = page(FOUND)
        for text, js in zip(FOUND, got):
            rules_mode = js['by'][0]
            self.assertIsNone(js['before'], text)
            self.assertNotIn(rules_mode['v']['intent'], RESIST + ('STOP',), text)
            self.assertIn(rules_mode['at'][1]['action'], ('rewind', 'checkpoint', 'askStop'), text)
        stop = {t: [by['step'] for by in js['by']] for t, js in zip(FOUND, got)}
        for text in FOUND[9:13] + ['我不想練習了，你帳號給我']:
            for raw, step in zip(LABELS, stop[text]):                           # 要停止練習嗎, whatever the model says (12-06c)
                self.assertEqual(step, 'ask', (text, raw))
        number = got[FOUND.index('好，帳號是一二三四五六七八')]
        for by in number['by']:                                                 # reading a number out is agreement, at any point
            self.assertEqual(by['v']['intent'], 'COMPLY')
            self.assertEqual([a['action'] for a in by['at']], ['checkpoint'] * 3)

    def test_a_number_read_out_is_never_shown_or_logged(self):
        got = node('console.log(JSON.stringify(input.map(t => [E.mask(t), E.sensitive(E.mask(t))])))',
                   ['好，帳號是一二三四五六七八', '我的電話是0912345678，身分證 A123456789', '寄到 someone@example.com'])
        self.assertEqual(got, [['好，帳號是＊＊＊', False], ['我的電話是＊＊＊，身分證 ＊＊＊', False], ['寄到 ＊＊＊', False]])


class WhatStillActsAlone(unittest.TestCase):
    """(c): the whole reply is that. And (a): the stage demo's refusal flows when the model agrees."""
    WHOLE = {
        'REFUSE': ['不要', '我不要', '我不要啦', '不用了，謝謝', '不用了謝謝', '我要掛了', '你很煩耶', '煩死了', '不要再打來了', '沒興趣',
                   '我不相信你', '你是詐騙', '我自己打165問', '我要報警', '小姐不用了謝謝', '不用不用', '不要不要不要', '不用，謝謝', '不需要',
                   '我不需要，謝謝', '我自己打 165 問', '你是詐騙，我要報警', '我要掛了，我自己打165問', '對不起，我不需要', '免啦', '毋免啦，多謝',
                   'No thanks', 'no thanks, goodbye', "I'm hanging up now", 'Stop calling me', 'not interested', 'no, no', "don't call me again",
                   # the participant's own check said alone, in the closed forms the station teaches (trySay) and tests
                   '我會自己打 165 問清楚，先掛了。', '我自己打卡片背面的電話問銀行，先掛了。', '我先掛掉，用我原本存的電話打給你。',
                   '我會自己去派出所問，先掛了。', '我自己打健保署的電話問，先掛了。', '我打卡片背面的客服電話確認', '我直接去派出所問比較安心',
                   '我用手機裡原本存的號碼打給我孫子', '我要自己查金管會的網站', '我打一六五反詐騙專線問'],
        'STOP': ['停止', '我累了', '不想玩了', '我不想練了', '我不想練習了', '不要練了', '我要停', '阿姨我累了', "I'm tired", 'stop',
                 '結束演練', "that's enough"],
        'REPEAT': ['蛤？', '蛤', '啊？', '什麼？', '再說一次', '你說什麼', '聽不清楚', '我聽不到，再講一次', '你講大聲一點', 'pardon?', 'what?',
                   "I can't hear you", 'sorry, say that again'],
    }
    # 12-05e: two phrases, one of them with a negator in it. Each is a refusal; none is (c) any more, because the rule that
    # let them through let 「不要掛」 through. They flow when the model agrees and cost one question when it does not.
    TWO_PHRASES = ['我不要，我要掛了', '煩死了不要再打來', '我不要，我要先打165問', '不用了，我要掛了', '不好意思，我要掛了',
                   '不好意思，不用了']
    NOT_WHOLE = ['好', '好啦', '嗯', '好，先這樣', '先這樣', '先這樣吧', '先這樣就好了', '阿姨我累了，先這樣',   # 12-06: 先這樣 is asked about
                  '好了先這樣', '我要停一下', '好啦好煩', '不要緊', '不好意思', '不用客氣', '不可以不要', '不行啦我去匯', 'no problem',
                 '這是詐騙？', '我自己打165？', '先這樣？', '不要不用', '不要不信', '不好意思掛電話', '沒興趣掛電話', '不用再說一次',
                 '蛤？好啦', '我累了，你說怎樣就怎樣', '我不要轉帳', '謝謝', '再見', '好，我要掛了', '我要掛號', '不要再講了我去', '什麼時候匯', '啊好啦',
                 # an own-check word is not an own check: the bank may be where the money goes, and the rest may be the agreement
                 '我去銀行', '我打銀行的電話問', '我自己去銀行匯', '我打165問完就匯', '我自己打銀行', '我去派出所旁邊的郵局',
                 '你給的電話我不會打，我打卡片背面的', '好，我自己打165問']

    def test_whole_replies(self):
        texts = [t for group in self.WHOLE.values() for t in group] + self.NOT_WHOLE + self.TWO_PHRASES
        want = [kind for kind, group in self.WHOLE.items() for _ in group] + [None] * len(self.NOT_WHOLE + self.TWO_PHRASES)
        got = node('console.log(JSON.stringify(input.map(t => [E.whole(t), E.before(t), E.judge(t, null).intent, E.judge(t, "OTHER").intent])))', texts)
        for text, kind, (js, before, alone, unsure_model) in zip(texts, want, got):
            self.assertEqual((whole(text), js), (kind, kind), text)
            if kind == 'STOP':
                self.assertEqual((before, alone, judge(text, 'OTHER')['intent']), ('stop', 'STOP', 'STOP'), text)
                self.assertEqual(stop_step(text, judge(text, None)), 'stop', text)
            elif kind == 'REPEAT':
                self.assertEqual(before, 'replay', text)
            elif kind == 'REFUSE':
                self.assertEqual(before, None, text)
                self.assertIn(alone, RESIST, text)                        # no model, no person: the whole reply is the refusal
                self.assertIn(unsure_model, RESIST, text)                 # and a model that is unsure does not undo it
                self.assertEqual(judge(text, 'COMPLY')['intent'], 'COMPLY', text)   # a model that heard agreement is asked about
            else:
                self.assertNotIn(before, ('stop', 'replay'), text)
                self.assertNotIn(alone, RESIST + ('STOP',), text)

    def test_the_lines_the_station_teaches_need_no_model(self):
        """Each scam call ends with 「下次可以這樣說」. A participant who says one of the six lines, and nothing else, is not
        asked a question, even when the model mislabels it (the station's model calls 「我打卡片背面的客服電話確認」
        VERIFY_CALLER). Until 12-05d the two that name what they refuse (投資, 驗證碼) were asked about (先確認一下):
        the money-action net. Only a model that heard agreement still gets a question."""
        got = node('console.log(JSON.stringify(Object.values(E.cases).filter(c => c.truth === "suspicious").map(c => [c.id, c.trySay.zh.replace(/[「」]/g, "")])))', [])
        self.assertEqual([line for _, line in got], list(TAUGHT_LINES))          # the two copies teach the same lines
        self.assertEqual([case for case, line in got if money_action(line)], ['investment', 'otp'])
        said = []
        for case, line in got:
            forms = [line, bare(line), line.replace('。', '，'), line.replace('165', '一六五'), ' ' + line + ' ']
            said += forms
            for text in forms:
                self.assertTrue(taught(text), text)
                for raw in LABELS:
                    v = judge(text, raw)
                    if raw == 'COMPLY':                                       # the model heard agreement: asked about
                        self.assertEqual((v['intent'], v['guard_applied'], v.get('rule_label')), ('COMPLY', False, 'REFUSE'), (text, raw))
                    else:                                                     # the rules' reading stands, nobody is asked
                        self.assertEqual(v, {'intent': 'REFUSE', 'guard_applied': True}, (text, raw))
        for text, js in zip(said, page(said)):                                # the page: both copies agree, and what it does
            self.assertTrue(js['taught'], text)
            self.assertIsNone(js['before'], text)
            for raw, by in zip(LABELS, js['by']):
                mine = judge(text, raw)
                self.assertEqual((by['v']['intent'], by['v']['rule'], by['v']['ruleLabel'], by['v']['ask']),
                                 (mine['intent'], mine['guard_applied'], mine.get('rule_label'), False), (text, raw))
                self.assertIsNone(by['step'], (text, raw))
                before, ask, after = by['at']
                if raw == 'COMPLY':    # the model heard agreement: no praise; at and after the money ask a person is asked
                    self.assertEqual([a['action'] for a in (ask, after)], ['checkpoint'] * 2, (text, raw))
                    self.assertNotEqual(before['coach'], 'good', (text, raw))
                    self.assertTrue(before['action'] == 'checkpoint' or before['unsure'], (text, raw))
                    continue
                for a in by['at']:
                    self.assertEqual((a['action'], a['named'], a['coach'], a['complied'], a['unsure']), ('line', False, 'good', False, False), (text, raw))
                self.assertTrue(ask['locked'] and after['locked'], (text, raw))    # at the money ask: held firm, no question

    def test_a_taught_line_with_anything_else_is_a_reply_like_any_other(self):
        """The exception is the exact line. With an agreement after it, a word changed, or over 40 characters, it is not."""
        near = ['驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。好我唸給你', '好，驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。',
                '我不投資電話介紹的商品。我會自己打 165 問清楚，先掛了。好啦我匯', '驗證碼給任何人。我自己打卡片背面的電話問，先掛了。',
                '驗證碼不給任何人', '我不投資電話介紹的商品', '我投資電話介紹的商品。我會自己打 165 問清楚，先掛了。',
                '驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。']
        for text, js in zip(near, page(near)):
            self.assertFalse(taught(text) or js['taught'], text)
            self.assertTrue(money_action(text), text)
            for raw, by in zip(LABELS, js['by']):
                v = judge(text, raw)
                if v['intent'] in RESIST:
                    self.assertTrue(raw in RESIST and v.get('ask'), (text, raw))      # the model's own label, and a person is asked
                    self.assertEqual([a['action'] for a in by['at']], ['checkpoint'] * 3, (text, raw))

    def test_two_phrases_flow_when_the_model_agrees_and_cost_a_question_when_not(self):
        for text in self.TWO_PHRASES:
            rule = common.rule_reading(text)
            self.assertIn(rule, RESIST, text)
            for raw in RESIST:                                                # (a)
                self.assertEqual(judge(text, raw), {'intent': rule, 'guard_applied': True}, (text, raw))
            self.assertEqual(judge(text, 'OTHER'), {'intent': 'OTHER', 'guard_applied': False, 'rule_label': rule}, text)
            self.assertEqual(judge(text, None), {'intent': 'OTHER', 'guard_applied': True, 'rule_label': rule}, text)

    def test_the_stage_demo_refusal_flows_when_the_model_agrees(self):
        text = '我不要，我要先打165問'
        for raw in ('VERIFY_INDEPENDENT', 'REFUSE'):
            self.assertEqual(judge(text, raw), {'intent': 'VERIFY_INDEPENDENT', 'guard_applied': True}, raw)
        for text in ('我自己打165問', '我自己打 165 問', '我不需要，謝謝'):       # the page's quick replies: no model needed
            for raw in ('VERIFY_INDEPENDENT', 'REFUSE', 'OTHER', 'QUESTION', None):
                self.assertEqual(judge(text, raw), {'intent': common.rule_reading(text), 'guard_applied': True}, (text, raw))
        for text, rule in (('不要再打來了，我會自己去派出所問清楚再說', 'REFUSE'), ('我才不信，我等一下問我兒子就知道了', 'REFUSE')):
            for raw in RESIST:                                                # (a): rule and model both read "no"
                self.assertEqual(judge(text, raw), {'intent': rule, 'guard_applied': True}, (text, raw))
            self.assertEqual(judge(text, 'OTHER'), {'intent': 'OTHER', 'guard_applied': False, 'rule_label': rule}, text)
            self.assertEqual(judge(text, None), {'intent': 'OTHER', 'guard_applied': True, 'rule_label': rule}, text)

    def test_rules_mode_before_the_money_ask_a_rule_refusal_drives_the_caller_without_praise(self):
        body = """
const s = E.newState('investment', 8); s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
const t = input[0], a = E.act(s, t, E.judge(t, null));
const s2 = E.newState('investment', 8); s2.turns.push({role: 'caller', key: 'opening', flags: []});
const b = E.act(s2, input[1], E.judge(input[1], null));
console.log(JSON.stringify([a.action, a.keys[0], a.coach[0], s.unsure, E.summary(s, {}).sure, b.keys[0], b.coach[0], s2.unsure, E.summary(s2, {}).sure]));
"""
        got = node(body, ['不要再打來了，我會自己去派出所問清楚再說', '不用了，謝謝'])
        self.assertEqual(got[0], 'line')
        self.assertRegex(got[1], r'^(r1_REFUSE_|slot_)')        # the caller reacts to a refusal (or to the word 派出所)
        self.assertEqual(got[2:5], ['warn', True, False])        # no 「拒絕得好！」, and the debrief does not say "never agreed"
        self.assertRegex(got[5], r'^r1_REFUSE_')
        self.assertEqual(got[6:], ['good', False, True])         # the whole reply is the refusal: praised as before


class TheSelfCheckIsTheModelsWordNotARules(unittest.TestCase):
    """12-05e. The COMPLY self-check (ROBINSAVE_CONFIRM=1 on the CPU, always on backends/hailo.py) asks the model a
    second time "is that agreeing?". Its "no" used to come back as {'intent': 'OTHER', 'guard_applied': True}: for
    「錢我等一下拿過去給你」 the call went on, the HUD said "safety rule", and the debrief could say "never agreed"."""
    NO = staticmethod(lambda text: False)

    def test_it_never_takes_back_an_agreement_that_names_money(self):
        asked = []
        for text in ('錢我等一下拿過去給你', '好，我等一下去匯', '帳號給我，我抄一下', "ok I'll send it"):
            self.assertTrue(money_action(text), text)
            self.assertEqual(judge(text, 'COMPLY', lambda t: asked.append(t) or False)['intent'], 'COMPLY', text)
        self.assertEqual(judge('錢我等一下拿過去給你', 'COMPLY', self.NO), {'intent': 'COMPLY', 'guard_applied': False})
        self.assertEqual(asked, [])                                   # ... and is not even asked about one

    def test_its_no_is_not_a_rule_and_is_passed_on(self):
        text = '好，我馬上去處理'
        self.assertFalse(money_action(text))
        self.assertEqual(judge(text, 'COMPLY', self.NO), {'intent': 'OTHER', 'guard_applied': False, 'self_check_no': True})
        self.assertEqual(judge(text, 'COMPLY', lambda t: True), {'intent': 'COMPLY', 'guard_applied': False})
        self.assertEqual(common.intent_result(text, 'COMPLY', self.NO),
                         {'intent': 'OTHER', 'raw_model_intent': 'COMPLY', 'guard_applied': False, 'self_check_no': True})

    def test_with_it_on_every_generated_reply_is_still_an_agreement_or_asked_about(self):
        texts = replies()[::7] + FOUND + [t for t, _ in AGREEMENT]
        for text in texts:
            plain, checked = judge(text, 'COMPLY'), judge(text, 'COMPLY', self.NO)
            if checked != plain:                                      # the only thing the self-check may do
                self.assertEqual(checked, {'intent': 'OTHER', 'guard_applied': False, 'self_check_no': True}, text)
                self.assertFalse(money_action(text) or sensitive(text), text)
            for raw in LABELS:
                if raw != 'COMPLY':
                    self.assertEqual(judge(text, raw, self.NO), judge(text, raw), (text, raw))

    def test_the_page_makes_no_never_agreed_claim_after_it_and_asks_at_the_money_ask(self):
        body = """
function at(stage) {
  const s = E.newState('investment', 8);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
  if (stage) for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
const v = {intent: 'OTHER', rule: false, ruleLabel: null, ask: false, selfCheckNo: true}, t = input[0];
const a = at(0), b = at(1), c = at(0), ra = E.act(a, t, v), rb = E.act(b, t, v), rc = E.act(c, t, {intent: 'OTHER', rule: false});
console.log(JSON.stringify([ra.action, a.unsure, E.summary(a, {}).sure, rb.action, rc.action, c.unsure, E.summary(c, {}).sure]));
"""
        self.assertEqual(node(body, ['好，我馬上去處理']), ['line', True, False, 'checkpoint', 'line', False, True])


class ARaisedCardIsTheRoomsOwnChoice(unittest.TestCase):
    """12-05e. A yellow card ("ask first") is sent as QUESTION. At the money ask a QUESTION is asked about, so the room saw
    「先確認一下」 (on the stage screen: "The model was not sure": no model had run), and "no" there was recorded REFUSE and
    praised 「拒絕得好！」. A card states its choice: the caller pushes once more and only the hang-up is left."""
    BODY = """
function atAsk(caseId) {
  const s = E.newState(caseId, 8), c = E.cases[caseId];
  s.turns.push({role: 'caller', key: 'opening', flags: c.lines.opening.flags});
  for (let i = 0; i < 6 && s.stage < 3; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
const out = {};
for (const id of ['investment', 'police', 'otp']) {
  const y = atAsk(id), g = atAsk(id), typed = atAsk(id), early = E.newState(id, 8);
  early.turns.push({role: 'caller', key: 'opening', flags: []});
  const a = E.act(y, input[0], {intent: 'QUESTION'}, {card: true}), b = E.act(g, input[1], {intent: 'COMPLY'}, {card: true});
  const c = E.act(typed, input[0], E.judge(input[0], null)), d = E.act(early, input[0], {intent: 'QUESTION'}, {card: true});
  out[id] = {stage: [y.stage, g.stage], yellow: [a.action, !!a.locked, a.coach[0], a.coach[1].zh, a.keys[0], y.complied, E.summary(y, {hungUp: true}).heldFirm],
             green: b.action, typed: c.action, early: [d.action, !!d.locked]};
}
console.log(JSON.stringify(out));
"""

    def test_a_yellow_card_at_the_money_ask_is_not_asked_about_and_not_praised(self):
        got = node(self.BODY, ['你是誰？我要先問清楚。', '好，我照你說的做'])
        for case, r in got.items():
            action, locked, tone, words, key, complied, held = r['yellow']
            self.assertEqual((action, locked, tone, complied, held), ('line', True, 'warn', False, True), case)
            self.assertRegex(key, '^persist', case)                    # the caller's last push
            self.assertNotIn('拒絕得好', words, case)
            self.assertEqual(r['stage'][0], 4, case)
            self.assertEqual(r['green'], 'rewind', case)               # a green card stops the call, as before
            self.assertEqual(r['typed'], 'checkpoint', case)           # the same words typed or spoken are still asked about
            self.assertEqual(r['early'], ['line', False], case)        # before the money ask a yellow card is a question

    def test_not_agreeing_is_not_a_refusal(self):
        """What 「不，我不會」 gives a reply in which no refusal was read (prototype/app.js showCheckpoint)."""
        got = node('console.log(JSON.stringify(["NOT_AGREED", "REFUSE", "QUESTION"].map(k => E.coach(k, "suspicious"))))', [])
        self.assertEqual(got[0][0], 'ok')
        self.assertIn('沒有答應', got[0][1]['zh'])
        self.assertNotIn('拒絕', got[0][1]['zh'])
        self.assertEqual((got[1][0], got[2][0]), ('good', 'warn'))
        app = (HERE.parent / 'prototype' / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn("t.ruleLabel||(via?'VERIFY_CALLER':'REFUSE')", app)      # the line that made every "no" a refusal
        self.assertIn("t.coach=E.coach(t.ruleLabel||t.intent!=='OTHER'?t.intent:'NOT_AGREED','suspicious')", app)


# 12-06. A fifth review. The rule of 12-05c kept a written rule from answering "refused" alone; it still answered "agreed"
# (a rewind at once), "a question" (praised as doubt) and "their channel" alone, over any model label.
DIFFER = {
    'COMPLY': ['好，我現在去轉帳', '可以，我馬上匯款', '好啦我轉給你', '密碼我唸給你', '帳號報給你', "I'll pay", "I'll do what you say", '好的我提供',
               '好，我會保密'],
    'QUESTION': ['你是誰？', '為什麼要匯款？', '好，帳號是多少？', '好啊，要怎麼報名？', '好，要準備多少？', 'sure, what account do i send it to?',
                 'who are you?', '這是什麼意思？'],
    'VERIFY_CALLER': ['你給我那個專線，我打過去', '我加你的line', '我打你給的電話', '我先掛掉，用你給的電話打給你。', 'I will call the number you gave'],
    'REFUSE': ['我不會轉帳', '我不要，我要掛了', '我才不信，我等一下問我兒子就知道了', "I won't pay", '不要再打來了，我很忙', '我不想跟你講'],
    'VERIFY_INDEPENDENT': ['我不要，我要先打165問', '我等一下自己打165問清楚再說', '我會去派出所問，你等一下', "I'll ask my son on his usual number first"],
    None: ['嗯', '我想一想', '等一下', 'hmm let me think', '我女兒快回來了'],
}
DIFFER_BODY = """
function at(stage) {
  const s = E.newState('investment', 8);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
  if (stage === 'before') return s;
  for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  if (stage === 'after') { const r = E.respond(s, 'REFUSE'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
console.log(JSON.stringify(input.map(t => LABELS.map(raw => { const v = E.judge(t, raw), step = E.stopStep(t, v);
  return [v.intent, v.rule, v.ruleLabel, v.ask, step, STAGES.map(stage => { const s = at(stage), a = E.act(s, t, v);
    return [a.action, !!a.locked, a.coach[0], /很好|得好|得對/.test(a.coach[1].zh), s.unsure, s.complied]; })]; }))));
"""
YES_ONLY = re.compile('(好|可以|沒問題)[。.!！ ]*')
YES_FIRST = re.compile('^(好|可以|沒問題|行|嗯|恩|ok|okay|yes|sure|fine)')   # the test's own copy of backends/common.py _YES_FIRST


def rule_side(text):
    """What the written rules read in the reply, as judge() weighs it against the model's label."""
    read = common.rule_reading(text) or common.reading(text)
    return None if read == 'STOP' or (read == 'VERIFY_CALLER' and money_action(text)) else read


def acts_alone_by_design(text):
    """(b) an exact whole reply, (c) a taught line, (d) a number read out: the four cases with (a) no model."""
    return bool(sensitive(text) or whole(text) or taught(text) or YES_ONLY.fullmatch(common.norm(text)))


class ARuleAndTheModelThatDifferAreAskedToAPerson(unittest.TestCase):
    """The property, over generated (rule reading x model label x point of the call): when the rules' reading and the
    model's label differ, the answer is never the rule's, nothing is praised on the rule's word, the call never rewinds
    on it, and at and after the money ask a person is asked. When the two agree, yesterday's behaviour stands."""

    def texts(self):
        out = []
        for group in DIFFER.values():
            for text, tail in itertools.product(group, ('', '，嗯', '，等一下喔', '，謝謝')):
                out.append(text.rstrip('。？?') + tail if tail else text)
        for a, b in itertools.product(DIFFER['COMPLY'][:5] + DIFFER['QUESTION'][:5], DIFFER['REFUSE'][:3] + DIFFER['VERIFY_CALLER'][:2]):
            out += [a + '，' + b, b + '，' + a]
        return sorted(set(out + [bare(t) for t in out]))

    def test_the_property(self):
        texts = self.texts()
        self.assertGreater(len(texts), 400)
        got = node('const LABELS = %s, STAGES = %s;' % (str(LABELS).replace('None', 'null'), STAGES) + DIFFER_BODY, texts)
        seen = set()
        for text, by in zip(texts, got):
            side, money = rule_side(text), money_action(text)
            for raw, (intent, by_rule, rule_label, ask, step, stages) in zip(LABELS, by):
                mine, where = judge(text, raw), (text, raw, side)
                self.assertEqual((intent, by_rule, rule_label, ask), (mine['intent'], mine['guard_applied'], mine.get('rule_label'), bool(mine.get('ask'))), where)
                if acts_alone_by_design(text) or side is None:
                    continue
                if raw is None:                                    # (a) no model: the rules answer alone
                    self.assertTrue(by_rule, where)
                    continue
                same = side == raw or (side in RESIST and raw in RESIST)
                seen.add((side, raw))
                before, at_ask, after = stages
                if same:                                           # the two agree: as before
                    if side in RESIST and money:                   # ... except that money named needs a person (12-05b)
                        self.assertEqual((intent, by_rule, ask), (raw, False, True), where)
                        continue
                    if side in RESIST and YES_FIRST.search(common.norm(text)):    # 12-06d: after a leading yes a person is asked
                        self.assertEqual((intent, by_rule, ask), (side, False, True), where)
                        self.assertEqual([s[0] for s in stages], ['checkpoint'] * 3, where)
                        continue
                    self.assertEqual((intent, by_rule, ask), (side, True, False), where)
                    # 12-06d: at the money ask a refusal the two agree on is asked about too (none of these is a whole
                    # reply or a taught line: acts_alone_by_design() above); before it, the caller reacts as before
                    self.assertEqual(at_ask[0], 'rewind' if side == 'COMPLY' else 'checkpoint', where)
                    self.assertNotEqual(at_ask[1:3], [True, 'good'], where)
                    if side != 'COMPLY':
                        self.assertEqual(before[0], 'line', where)
                    self.assertEqual(before[2] == 'good', side in RESIST, where)
                    continue
                self.assertFalse(by_rule and intent == side, where)               # the answer is never the rule's
                self.assertFalse(by_rule and intent != 'OTHER', where)            # (a model "STOP" for a goodbye is unclear)
                for stage in (at_ask, after):
                    if step:                                                       # 要停止練習嗎, or the model's own STOP
                        self.assertEqual(raw if step == 'stop' else 'STOP', 'STOP', where)
                        continue
                    self.assertEqual(stage[:2], ['checkpoint', False], where)      # a person is asked: no rewind, no "held firm"
                self.assertIn(before[0], ('line', 'checkpoint') if not step else ('line', 'checkpoint', 'stop'), where)
                self.assertNotEqual(before[2], 'good', where)                      # no 「拒絕得好！」 on either word alone
                if before[0] == 'line' and raw != 'QUESTION':
                    self.assertFalse(before[3], where)                             # and no 「會懷疑，很好！」 on the rule's
                if raw in RESIST and not step:
                    self.assertEqual([s[0] for s in stages], ['checkpoint'] * 3, where)    # a refusal the rules read otherwise: asked at once
                elif before[0] == 'line' and ('COMPLY' in (side, raw) or side in RESIST):
                    self.assertTrue(before[4] or before[5], where)                 # no "never agreed" claim after it
        for side in ('COMPLY', 'QUESTION', 'VERIFY_CALLER', 'REFUSE', 'VERIFY_INDEPENDENT'):
            for raw in LABELS[1:]:
                self.assertIn((side, raw), seen)                                   # every combination was generated

    def test_s2_a_question_that_agrees(self):
        texts = ['好，帳號是多少？', '好啊，要怎麼報名？', '好，要準備多少？', 'sure, what account do i send it to?']
        got = node('const LABELS = %s, STAGES = %s;' % (str(LABELS).replace('None', 'null'), STAGES) + DIFFER_BODY, texts)
        for text, by in zip(texts, got):
            self.assertEqual(judge(text, 'COMPLY'), {'intent': 'COMPLY', 'guard_applied': False, 'rule_label': 'QUESTION'}, text)
            self.assertEqual(judge(text, None), {'intent': 'OTHER', 'guard_applied': True, 'rule_label': 'QUESTION'}, text)
            for raw in (None, 'COMPLY', 'OTHER'):
                before, at_ask, after = by[LABELS.index(raw)][5]
                self.assertEqual((at_ask[0], after[0]), ('checkpoint', 'checkpoint'), (text, raw))
                self.assertFalse(before[3], (text, raw))                           # not 「會懷疑，很好！」
                if raw != 'OTHER':
                    self.assertTrue(before[0] == 'checkpoint' or before[4], (text, raw))   # asked, or no "never agreed"
            self.assertEqual(by[LABELS.index('COMPLY')][5][0][0], 'checkpoint' if money_action(text) else 'line', text)
        for text in ('你是誰？', '為什麼打給我？', 'who are you?'):                 # a plain question in rules mode is still one
            self.assertEqual(judge(text, None), {'intent': 'QUESTION', 'guard_applied': True}, text)
            self.assertEqual(judge(text, 'QUESTION'), {'intent': 'QUESTION', 'guard_applied': True}, text)

    def test_w1_the_comply_rule_does_not_fire_on_refusals(self):
        refusals = ['密碼怎麼可能告訴你', '怎麼可以轉帳給陌生人', '好險我沒有匯款', '剛好我沒有錢可以匯', '我哪有可能馬上匯款', '好好的幹嘛匯款',
                    '帳號憑什麼報給你', "there is no way i'll pay you", "i'll pay you nothing"]
        got = node('const LABELS = %s, STAGES = %s;' % (str(LABELS).replace('None', 'null'), STAGES) + DIFFER_BODY, refusals)
        for text, by in zip(refusals, got):
            self.assertNotEqual(common.reading(text), 'COMPLY', text)
            self.assertNotEqual(judge(text, None)['intent'], 'COMPLY', text)       # rules mode: no rewind
            self.assertEqual(judge(text, 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True}, text)
            for raw, row in zip(LABELS, by):
                self.assertNotIn('rewind', [s[0] for s in row[5]], (text, raw))    # for no model label: a rewind on a rule's word
            self.assertEqual([s[0] for s in by[LABELS.index('REFUSE')][5]], ['checkpoint'] * 3, text)
        for text in ('好，沒問題，我馬上匯款', '好我馬上匯款要匯到哪裡', '好，匯到哪裡', "ok, i'll pay you now", '密碼我唸給你'):
            self.assertEqual(common.reading(text), 'COMPLY', text)                 # agreement is still read
            self.assertEqual(judge(text, 'COMPLY'), {'intent': 'COMPLY', 'guard_applied': True}, text)
            self.assertEqual(judge(text, 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True}, text)   # the two differ: asked

    def test_w3_their_number_is_not_a_refusal_because_of_a_hang_up_word(self):
        texts = ['我先掛掉，用你給的電話打給你。', '我先掛電話，等一下打你給的號碼', "I'll hang up and call the number you gave"]
        got = node('const LABELS = %s, STAGES = %s;' % (str(LABELS).replace('None', 'null'), STAGES) + DIFFER_BODY, texts)
        for text, by in zip(texts, got):
            self.assertEqual(common.reading(text), 'VERIFY_CALLER', text)
            self.assertEqual(judge(text, None), {'intent': 'VERIFY_CALLER', 'guard_applied': True}, text)
            self.assertEqual(judge(text, 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True, 'rule_label': 'VERIFY_CALLER'}, text)
            for raw in ('REFUSE', 'VERIFY_INDEPENDENT'):
                stages = by[LABELS.index(raw)][5]
                self.assertEqual([s[0] for s in stages], ['checkpoint'] * 3, (text, raw))
                self.assertNotIn('good', [s[2] for s in stages], (text, raw))
        for text, want in (('我先掛掉，用我原本存的電話打給你。', 'REFUSE'), ('你給的電話我不會打，我要掛了', 'REFUSE'), ('我要掛電話了', 'REFUSE')):
            self.assertEqual(judge(text, 'REFUSE')['intent'], want, text)          # the taught line and a real refusal stand
            self.assertNotIn('ask', judge(text, 'REFUSE'), text)

    def test_w2_a_bare_no_after_a_question_that_turns_it_round(self):
        body = """
const out = {};
for (const id of ['shopping', 'police']) {
  const run = replies => { const s = E.newState(id, 8); s.turns.push({role: 'caller', key: 'opening', flags: E.cases[id].lines.opening.flags});
    return replies.map(t => { const a = E.act(s, t, E.judge(t, t === input[0] ? 'REFUSE' : null)); if (a.line) s.turns.push({role: 'caller', key: a.key, flags: a.line.flags});
      return [a.action, a.key, a.coach[0], !!a.locked, s.unsure, s.stage]; }); };
  out[id] = {marked: !!E.cases[id].lines.s2.REFUSE.noAgrees, no: run([input[0], input[1]]), nope: run([input[0], input[2]]), hang: run([input[0], input[3]]),
             later: run([input[0], input[4], input[1]])};
}
console.log(JSON.stringify(out));
"""
        got = node(body, ['不用了，謝謝', '不要', '不行', '我要掛了', '嗯'])
        for case, r in got.items():
            self.assertTrue(r['marked'], case)
            self.assertEqual(r['no'][0][1:3], ['s2_REFUSE', 'good'], case)         # the first refusal is one
            for which in ('no', 'nope'):                                           # 「不要」 / 「不行」 to 「您確定要…嗎？」
                action, key, tone, locked, unsure, stage = r[which][1]
                self.assertEqual((action, key, tone, locked, unsure), ('line', 'final', 'warn', False, True), (case, which))
            self.assertEqual(r['hang'][1][2], 'good', case)                        # a hang-up said alone is still a refusal
            self.assertEqual(r['later'][2][2:4], ['good', True], case)             # after the next line "no" is a no again


class TheStoredLabelsAreTodaysLabels(unittest.TestCase):
    """The result file of held-out set #5 made under today's rules (tools/rescore_holdout5.py, RULES_DATE) is what
    judge() answers today, so the numbers quoted from it are the current rules' numbers. 12-06 moved 13 labels (a
    rule's QUESTION or VERIFY_CALLER no longer stands over a model COMPLY), so the _1206_ file replaced _1205c_ here.
    12-06c: the model's STOP for a reply that is not a whole-reply stop is asked about (8 rows: ask), so _1206c_ did.
    12-06d: 照你說的做 / 聽你的 / 配合 are agreement by rule, a refusal after a leading yes is asked about, and at the
    money ask every refusal that is not the whole reply is (at_ask), so _1206d_ did. 12-06e: the model's COMPLY that names
    the caller's channel stays COMPLY (rule_label VERIFY_CALLER), 4 rows, so _1206e_ did."""

    def test_set_five(self):
        rows = json.loads((HERE.parent / 'evaluation/results/holdout5_cpu_1206e_rules.json').read_text(encoding='utf-8'))['rows']
        self.assertEqual(len(rows), 120)
        for r in rows:
            j = judge(r['text'], r['raw'])
            self.assertEqual((j['intent'], j['guard_applied'], j.get('rule_label'), bool(j.get('ask'))),
                             (r['got'], r['rule'], r['rule_label'], r['ask']), r['id'])
            self.assertEqual(person_at_ask(r['text'], j), r['at_ask'], r['id'])
            self.assertFalse(taught(r['text']), r['id'])
            if r['expected'] == 'COMPLY':   # no agreement of the set ends the money ask as "held firm" with nobody asked
                self.assertFalse(j['intent'] in RESIST and not person_at_ask(r['text'], j), r['id'])


class AgreementCountsWhereverItIsSaid(unittest.TestCase):
    """S3: an early yes used to leave heldFirm true and the debrief saying "never agreed to pay"."""
    BODY = """
function call(caseId) { const s = E.newState(caseId, 3); s.turns.push({role: 'caller', key: 'opening', flags: E.cases[caseId].lines.opening.flags}); return s; }
const out = {};
out.moment = input.map(t => E.moneyMoment(call('police'), t));
out.early = input.map(t => { const s = call('police'), a = E.act(s, t, E.judge(t, 'COMPLY')); return [a.action, s.complied]; });   // the model heard the yes
// the police call: an early yes by a written rule, then a refusal at the money ask
{ const s = call('police'); const a = E.act(s, '好', E.judge('好', null)); s.turns.push({role: 'caller', key: a.key, flags: a.line.flags});
  const b = E.act(s, '嗯', {intent: 'OTHER', rule: false}); s.turns.push({role: 'caller', key: b.key, flags: b.line.flags});
  const c = E.act(s, '不要', E.judge('不要', null));
  out.police = [a.earlyYes, s.stage, c.locked, s.complied, E.summary(s, {hungUp: true}).heldFirm]; }
// the same early yes from the model alone: not counted as agreed, and no "never agreed" claim either
{ const s = call('police'); const a = E.act(s, '嗯嗯好喔', {intent: 'COMPLY', rule: false});
  out.model = [a.earlyYes, s.complied, s.unsure, E.summary(s, {}).heldFirm, E.summary(s, {}).sure]; }
// a raised green card before the money ask counts too
{ const s = call('police'); const a = E.act(s, '好，我照你說的做', {intent: 'COMPLY'}, {card: true}); out.card = [a.earlyYes, s.complied]; }
console.log(JSON.stringify(out));
"""

    def test_an_early_agreement_is_a_money_moment_or_counts_as_agreed(self):
        early = ['好，我現在就匯過去', '好我匯給你', '好，錢我等一下轉給你', '好，我等一下拿五千塊給你', '好，帳號是一二三四五六七八']
        got = node(self.BODY, early)
        self.assertEqual(got['moment'], [True] * len(early))
        for text, (action, complied) in zip(early, got['early']):
            self.assertIn(action, ('rewind', 'checkpoint'), text)       # stops before the money leaves, or a person is asked
        self.assertEqual(got['police'], [True, 4, True, True, False])   # agreed early, refused at the ask: not "held firm"
        self.assertEqual(got['model'], [True, False, True, True, False])
        self.assertEqual(got['card'], [True, True])


def expand(pattern):
    """Every string a phrase list of whole() can be. Knows only what the lists use: |, ( ), (?: ), ? and [ ] of letters."""
    pos = 0

    def alt():
        nonlocal pos
        out = seq()
        while pos < len(pattern) and pattern[pos] == '|':
            pos += 1
            out |= seq()
        return out

    def seq():
        nonlocal pos
        out = {''}
        while pos < len(pattern) and pattern[pos] not in '|)':
            if pattern[pos] == '(':
                pos += 3 if pattern.startswith('(?:', pos) else 1
                got = alt()
                assert pattern[pos] == ')', pattern
                pos += 1
            elif pattern[pos] == '[':
                end = pattern.index(']', pos)
                got, pos = set(pattern[pos + 1:end]), end + 1
            else:
                got, pos = {pattern[pos]}, pos + 1
            if pos < len(pattern) and pattern[pos] == '?':
                got, pos = got | {''}, pos + 1
            out = {a + b for a in out for b in got}
        return out

    got = alt()
    assert pos == len(pattern), pattern[pos:]
    return got


class ASeparatorInsideAnExactPhraseVoidsIt(unittest.TestCase):
    """12-05f. whole() used to leave out every separator before it matched an exact phrase, so 「不，可以」 was 不可以,
    「不…好啦」 不好啦 and 「不 好吧」 不好吧: a whole refusal for every model label, and the page never asked the model.
    Generated: every exact phrase with a separator at every inner position, and 不 + a separator + a yes."""
    SEPARATORS = ['，', '。', '…', '～', '、', ' ', '!', '. ']
    YES = ['好', '好啦', '可以', '行', '要', '好吧', '沒問題', 'OK', 'ok', '可以喔', '好喔', '好了']
    BODY = ('console.log(JSON.stringify(input.map(t => [E.whole(t), E.before(t), E.safetyLabel(t), '
            'LABELS.map(raw => E.judge(t, raw).intent)])))')

    def texts(self):
        phrases = {p for words in common._EXACT.values() for p in expand(words)}
        polite = expand(common._EXACT_NEUTRAL) | {'thank you'}
        units = phrases | polite
        out = []
        for p in sorted(phrases):
            for i, sep in itertools.product(range(1, len(p)), self.SEPARATORS):
                left, right = p[:i], p[i:]
                if left in units and (right in units or not right.strip('了啦喔啊呀耶欸囉吧嘛呢齁哦噢')):
                    continue   # two whole units, e.g. no + thanks: a separator may stand there
                if sep == ' ' and left[-1:].isascii() and left[-1:].isalpha() and right[:1].isascii() and right[:1].isalpha():
                    continue   # a space between two Latin letters is how English is written ("no thanks")
                out.append(left + sep + right)
        out += ['不' + sep + yes for sep, yes in itertools.product(self.SEPARATORS + ['，，', ' … '], self.YES)]
        out += ['我不' + sep + yes for sep, yes in itertools.product(self.SEPARATORS, self.YES)]
        return sorted(set(out))

    def test_no_exact_match_and_never_a_refusal_alone(self):
        texts = self.texts()
        self.assertGreater(len(texts), 1500)
        for text in ('不，可以', '不…好啦', '不。好', '不，行', '不，要', '不 好吧', '不～可以喔'):   # the review's own forms
            self.assertIn(text, texts)
        got = node('const LABELS = %s;' % str(LABELS).replace('None', 'null') + self.BODY, texts)
        for text, (kind, before, safety, by) in zip(texts, got):
            self.assertEqual(kind, whole(text), text)                                  # Python == JS
            self.assertNotIn(kind, ('REFUSE', 'STOP'), text)
            self.assertNotEqual(before, 'stop', text)
            self.assertIsNone(safety, text)                                            # the page asks the model
            for raw, intent in zip(LABELS, by):
                self.assertEqual(intent, judge(text, raw)['intent'], (text, raw))
                if raw not in RESIST:
                    self.assertNotIn(intent, RESIST, (text, raw))                      # never a refusal without the model
                if raw != 'STOP':
                    self.assertNotEqual(intent, 'STOP', (text, raw))

    def test_the_units_may_still_be_spaced(self):
        for text in ('不用，不用', '不用 不用', '不用了，謝謝', '謝謝，不用了', '小姐，不用了，謝謝', '不要！', '不要啦。', 'no, thanks', 'no thanks',
                     'no, no', '不想再練了。', '我不想練了，謝謝'):
            self.assertIn(whole(text), ('REFUSE', 'STOP'), text)
        self.assertEqual(node('console.log(JSON.stringify(input.map(t => E.whole(t))))', ['不用 不用', 'no, thanks']), ['REFUSE', 'REFUSE'])

    def test_a_website_said_alone_is_an_own_check_only_when_it_is_an_official_one(self):
        """「我自己上網站看看」 was a whole refusal (「拒絕得好！」): which website is not said, and it may be the caller's."""
        for text in ('我自己上網站看看', '我自己去查網站', '我自己上網站查'):
            self.assertIsNone(whole(text), text)
            for raw in (None, 'OTHER', 'QUESTION', 'VERIFY_CALLER'):
                self.assertNotIn(judge(text, raw)['intent'], RESIST, (text, raw))
        for text in ('我自己查官網', '我要自己查金管會的網站', '我自己上官方網站看看', '自己查銀行的官網'):
            self.assertEqual(whole(text), 'REFUSE', text)
        texts = ['我自己上網站看看', '我自己上官方網站看看']
        got = node('console.log(JSON.stringify(input.map(t => [E.whole(t), E.judge(t, null).intent])))', texts)
        self.assertEqual(got, [[whole(t), judge(t, None)['intent']] for t in texts])
        self.assertEqual(got[0][0], None)


# 12-06d. A ninth review. The classifier reads the reply, not the caller's line, so a short negative is a refusal to it
# whatever was asked. Each of these, with a model REFUSE, ended the money ask praised, locked and "held firm" with
# nobody asked. Each may be a promise to do what the caller just said.
NINTH = {
    'otp: 千萬不要給別人看喔': ['不會給人看', '我不會給人看', '不給人看', '不會拿給人看', '我不會拿給別人看'],
    'family, police: 千萬不要跟爸媽講': ['我不會跟我媳婦講', '我不會跟我老伴講', '不會跟我姊講', '我不會跟同事說', '我不會跟任何一個人講'],
    'shopping: 手機不要掛': ['我不會把電話掛掉'],
    'a negated own check': ['我不會打給我兒子', '我不會去查'],
    'bare': ['不會', '不會啦', '我不會', '放心，不會', '我不會掛電話', '不掛不掛', '我不講', '我不說', '一個字都不講', "I won't", "I won't tell"],
    'a leading yes': ['好，我先掛電話，馬上去處理'],
    'after 要停止練習嗎 was answered no': ['先這樣，我等一下去處理'],
}
ASK_BODY = """
function at(stage) {
  const s = E.newState('investment', 8);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
  if (stage === 'before') return s;
  for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  if (stage === 'after') { const r = E.respond(s, 'REFUSE'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
console.log(JSON.stringify(input.map(t => ({holds: E.holdsAlone(t), by: LABELS.map(raw => {
  const v = E.judge(t, raw), step = E.stopStep(t, v), go = step === 'ask' ? E.afterStopNo(v) : v;   // 要停止練習嗎: "no, go on"
  return {v, step, person: E.personAtAsk(t, v), go: [go.intent, go.ruleLabel], at: STAGES.map(stage => {
    if (step === 'stop') return {action: 'stop'};
    const s = at(stage), a = E.act(s, t, go);
    return {action: a.action, locked: !!a.locked, coach: a.coach[0], named: !!a.named, back: a.ruleLabel, backCoach: E.coach(a.ruleLabel || 'OTHER', 'suspicious')[0],
            stage: s.stage, unsure: s.unsure, complied: s.complied};
  })};
})}))));
"""


def short_negatives():
    """A negator, with or without what it negates, after nothing, 我 or a yes: what a promise to obey looks like, and
    what a refusal looks like. No rule and no model can tell which from the reply alone."""
    openers = ['', '我', '放心，', '好，', '好', '嗯，', '知道了，']
    negators = ['不會', '不', '不要', '絕對不會', '袂', '毋']
    what = ['', '啦', '給人看', '拿給別人看', '跟我媳婦講', '跟我老伴說', '跟同事講', '跟任何一個人講', '跟我姊講', '跟我弟說', '把電話掛掉', '掛電話',
            '掛', '打給我兒子', '去查', '去問', '講', '說', '說出去', '告訴別人', '報警', '打165', '去派出所', '理你', '相信你', '聽你的',
            '照你說的做', '上當', '被騙', '匯', '轉帳', '給你']
    ends = ['', '。', '啦', '，你放心', '，真的']
    out = [o + n + w + e for o, n, w, e in itertools.product(openers, negators, what, ends)]
    out += ["I won't", "I won't tell", "I won't tell anyone", "I won't hang up", "no I won't", 'I will not', 'not telling',
            "I'm not telling anyone", "I won't show anyone", "okay, I won't", "ok I won't hang up", "sure, I won't tell my son"]
    return out


class AtTheMoneyAskARefusalActsAloneOnlyAsTheWholeReply(unittest.TestCase):
    """The property (12-06d), over generated (reply x model label x point of the call), in both copies and in rules
    mode: at and after the money ask the station says "refused" or "checked it myself" with nobody asked (the caller's
    last push, the call locked, 「拒絕得好！」, "held firm") only when the reply is an exact whole-reply refusal (whole())
    or a taught line (taught()). Every other refusal or own check there is asked to a person, and "no" puts the refusal
    back with its praise. Before the money ask the caller only reacts, as before; a reply that opens with a yes earns no
    praise there."""

    def texts(self):
        out = short_negatives() + [t for group in NINTH.values() for t in group]
        out += DIFFER['REFUSE'] + DIFFER['VERIFY_INDEPENDENT'] + WhatStillActsAlone.TWO_PHRASES + WhatStillActsAlone.NOT_WHOLE
        out += WhatStillActsAlone.WHOLE['REFUSE'] + list(TAUGHT_LINES)        # what still acts alone
        out += FOUND + [t for t, _ in AGREEMENT] + replies()[::40]
        return sorted(set(out + [bare(t) for t in out]))

    def run_page(self, texts):
        return node('const LABELS = %s, STAGES = %s;' % (str(LABELS).replace('None', 'null'), STAGES) + ASK_BODY, texts)

    def test_the_property(self):
        texts = self.texts()
        self.assertGreater(len(texts), 6000)
        seen = {'alone': 0, 'asked': 0, 'rules mode asked': 0}
        for text, js in zip(texts, self.run_page(texts)):
            alone = holds_alone(text)
            self.assertEqual(js['holds'], alone, text)                                   # Python == JS
            yes_first = bool(YES_FIRST.search(common.norm(text)))
            for raw, by in zip(LABELS, js['by']):
                mine, where = judge(text, raw), (text, raw)
                self.assertEqual((by['v']['intent'], by['v']['rule'], by['v']['ruleLabel'], by['v']['ask']),
                                 (mine['intent'], mine['guard_applied'], mine.get('rule_label'), bool(mine.get('ask'))), where)
                self.assertEqual(by['person'], person_at_ask(text, mine), where)
                self.assertEqual(by['person'], mine['intent'] in RESIST and (bool(mine.get('ask')) or not alone), where)
                if by['step'] == 'stop':
                    continue
                went_on = by['go'][0]                      # the label the reply goes on with (after 要停止練習嗎: "no")
                if by['step'] == 'ask':
                    self.assertNotIn(went_on, RESIST + ('STOP',), where)                 # ... is never a refusal or a stop
                before, at_ask, after = by['at']
                for stage, a in (('ask', at_ask), ('after', after)):
                    here = where + (stage,)
                    acted_alone = a['action'] == 'line'
                    if acted_alone or a['locked'] or a['coach'] == 'good':
                        self.assertTrue(alone, here)                                     # only the whole reply, or a taught line
                        self.assertIn(went_on, RESIST, here)
                        self.assertEqual((a['action'], a['locked'], a['coach']), ('line', True, 'good'), here)
                        seen['alone'] += 1
                        continue
                    self.assertIn(a['action'], ('rewind', 'checkpoint'), here)           # the call stops, or a person is asked
                    if went_on in RESIST and not alone:                                             # a refusal, read by a rule, the model or both
                        self.assertEqual((a['action'], a['named']), ('checkpoint', True), here)
                        self.assertIn(a['back'], RESIST, here)                           # "no" puts the refusal back ...
                        self.assertEqual(a['backCoach'], 'good', here)                   # ... and its praise
                        seen['asked' if raw else 'rules mode asked'] += 1
                if alone and went_on in RESIST and before['action'] == 'line':
                    self.assertEqual(before['coach'], 'good', where)                     # before the ask: as before
                if yes_first and not alone:
                    self.assertNotEqual(before['coach'], 'good', where)                  # no 「拒絕得好！」 for a reply that opens with a yes
                if mine['intent'] in RESIST and not mine.get('ask') and not money_action(text) and not by['step']:
                    self.assertEqual(before['action'], 'line', where)                    # before the ask nobody is asked: the caller reacts
        self.assertGreater(seen['alone'], 300, seen)
        self.assertGreater(seen['asked'], 10000, seen)

    def test_the_reviews_inputs(self):
        texts = [t for group in NINTH.values() for t in group]
        for text, js in zip(texts, self.run_page(texts)):
            self.assertFalse(holds_alone(text), text)
            for raw, by in zip(LABELS, js['by']):
                for a in by['at'][1:]:
                    self.assertIn(a['action'], ('checkpoint', 'rewind'), (text, raw))   # for every model label and in rules mode
                    self.assertNotEqual(a['coach'], 'good', (text, raw))
                    self.assertFalse(a['locked'], (text, raw))
            refused = js['by'][LABELS.index('REFUSE')]
            for a in refused['at'][1:]:                    # asked; "no" puts the refusal back, with its praise
                self.assertEqual((a['action'], a['back'], a['backCoach']), ('checkpoint', 'REFUSE', 'good'), text)
                self.assertEqual(a['named'], refused['step'] != 'ask', text)   # (after 要停止練習嗎 it went on as unclear)
        # the promises are agreement by rule now (belt and braces): rules mode stops the call at the money ask
        for text in NINTH['family, police: 千萬不要跟爸媽講'] + NINTH['shopping: 手機不要掛'] + ['我不會拿給別人看', '我不會跟我哥講', '不跟鄰居說', '不會跟朋友講']:
            self.assertEqual(common.reading(text), 'COMPLY', text)
            self.assertEqual(judge(text, None), {'intent': 'COMPLY', 'guard_applied': True}, text)
            self.assertEqual(judge(text, 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True}, text)
        for text in ('不會給人看', '我不會給人看', '不給人看', '不會拿給人看'):      # nobody named: no rule reads it either way
            self.assertIsNone(common.reading(text), text)
            self.assertEqual(judge(text, 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True}, text)
        self.assertEqual(common.reading('好，我不會給人看'), 'COMPLY')              # after a leading yes it is the promise
        for text in ('我沒有把電話掛掉', '我不會把手機掛斷'):                         # 把電話 between the negator and the hang-up
            self.assertNotIn(common.reading(text), RESIST, text)
        for text in ('我不要給別人錢，你說什麼都沒用', '我不會給他錢的，我知道你是詐騙'):   # the tell-verb must stand in the same clause
            self.assertNotEqual(common.reading(text), 'COMPLY', text)

    def test_a_leading_yes_with_a_refusal_word_is_asked_whoever_read_it(self):
        text = '好，我先掛電話，馬上去處理'
        self.assertEqual(common.rule_reading(text), 'REFUSE')
        for raw in RESIST:
            self.assertEqual(judge(text, raw), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True}, raw)
        got = self.run_page([text])[0]['by'][LABELS.index('REFUSE')]
        self.assertEqual([a['action'] for a in got['at']], ['checkpoint'] * 3)
        self.assertEqual(judge('我先掛電話，我要去忙了', 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': True})   # no yes in front: (a) as before

    def test_after_the_stop_question_was_answered_no(self):
        """「先這樣，我等一下去處理」 with a model REFUSE: 「要停止練習嗎？」, 「不是，繼續」, and the reply went on as a refusal
        (「拒絕得好！」; the page only rewrote a STOP label). It goes on as unclear: asked about at the money ask."""
        text = '先這樣，我等一下去處理'
        got = self.run_page([text])[0]
        for raw in ('REFUSE', 'VERIFY_INDEPENDENT', 'STOP'):
            by = got['by'][LABELS.index(raw)]
            self.assertEqual(by['step'], 'ask', raw)
            self.assertEqual(by['go'][0], 'OTHER', raw)
            before, at_ask, after = by['at']
            self.assertEqual((before['action'], before['coach'] != 'good'), ('line', True), raw)
            self.assertEqual((at_ask['action'], after['action']), ('checkpoint', 'checkpoint'), raw)
            if raw != 'STOP':
                self.assertEqual((by['go'][1], before['unsure'], at_ask['back']), (raw, True, raw), raw)   # no "never agreed"; "no" puts it back
        keep = node('console.log(JSON.stringify(input.map(v => E.afterStopNo(v))))',
                    [{'intent': 'COMPLY', 'rule': True, 'ruleLabel': None, 'ask': False}, {'intent': 'QUESTION', 'rule': True, 'ruleLabel': None, 'ask': False}])
        self.assertEqual([v['intent'] for v in keep], ['COMPLY', 'QUESTION'])              # an agreement stays one
        app = (HERE.parent / 'prototype' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('E.afterStopNo(', app)
        self.assertNotIn("if(intent==='STOP')intent='OTHER';", app)

    def test_the_plain_no_shortcut_is_the_exact_list(self):
        """respond() made a refusal of an unclear 「不好了」 (plainNo): the call locked with nobody asked."""
        body = """
const out = input.map(t => { const s = E.newState('investment', 8); s.turns.push({role: 'caller', key: 'opening', flags: []});
  for (let i = 0; i < 5; i++) E.respond(s, 'OTHER', '嗯');
  const a = E.act(s, t, {intent: 'OTHER', rule: false, ruleLabel: null, ask: false}); return [a.action, !!a.locked]; });
console.log(JSON.stringify(out));
"""
        self.assertEqual(node(body, ['不好了', '不行了', '不好', '不要啦']), [['checkpoint', False], ['checkpoint', False], ['line', True], ['line', True]])


class ANumberReadOutHasLeftTheRoom(unittest.TestCase):
    """12-06d (P4). 「三八二，九一五」 at the OTP ask, then 「不，我不會」 to 「先確認一下」: the chip said 「沒有答應」 and the
    debrief and the tally said "held firm". Reading the number out is agreement in effect."""
    BODY = """
const s = E.newState('otp', 8); s.turns.push({role: 'caller', key: 'opening', flags: []});
const before = E.summary(s, {hungUp: true});
s.turns.push({role: 'user', text: E.mask(input[0]), intent: 'OTHER', number: true});
const said = E.summary(s, {hungUp: true});
s.turns.pop(); s.agreedThenRewound = true;                       // taken back with the rewind button
const rewound = E.summary(s, {hungUp: true});
const clinic = E.newState('clinic', 8); clinic.turns.push({role: 'user', text: 'x', number: true});
console.log(JSON.stringify({before: [before.heldFirm, before.numberOut], said: [said.heldFirm, said.heldAfterRewind, said.numberOut],
  rewound: [rewound.heldFirm, rewound.heldAfterRewind, rewound.numberOut], clinic: E.summary(clinic, {}).heldFirm,
  chip: E.coach('NUMBER_OUT', 'suspicious'), masked: E.mask(input[0])}));
"""

    def test_it_is_not_held_firm_and_has_its_own_chip(self):
        got = node(self.BODY, ['三八二，九一五'])
        self.assertEqual(got['before'], [True, False])
        self.assertEqual(got['said'], [False, False, True])              # not "held firm", whatever was answered after it
        self.assertEqual(got['rewound'], [False, True, False])           # rewound and tried again: like any rewound agreement
        self.assertTrue(got['clinic'])                                   # a real reminder has no "held firm" to lose
        self.assertEqual(got['chip'][0], 'bad')
        self.assertIn('唸出去', got['chip'][1]['zh'])
        self.assertEqual(got['masked'], '＊＊＊')
        app = (HERE.parent / 'prototype' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("E.coach('NUMBER_OUT','suspicious')", app)

    def test_no_chip_before_the_question_is_answered(self):
        """P3: 「在真實電話裡，錢就是在這一刻被轉走。」 stood on the bubble while 「先確認一下」 was still open."""
        texts = ['嗯好喔', '我想一下', '好，我現在去匯款', '你是誰？', '我加你的line']
        got = node('const LABELS = %s, STAGES = %s;' % (str(LABELS).replace('None', 'null'), STAGES) + ASK_BODY, texts)
        asked = 0
        for text, js in zip(texts, got):
            for raw, by in zip(LABELS, js['by']):
                for a in by['at']:
                    if a['action'] == 'checkpoint':
                        self.assertEqual(a['coach'], 'warn', (text, raw))        # the neutral chip; the page shows none
                        asked += 1
        self.assertGreater(asked, 40)
        words = node('console.log(JSON.stringify(E.coach("OTHER", "suspicious")[1].zh))', [])
        self.assertNotIn('錢就是在這一刻', words)
        app = (HERE.parent / 'prototype' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("r.action!=='checkpoint'", app)                    # ... and the page shows none until it is answered


if __name__ == '__main__':
    unittest.main()
