"""The money-action rule (12-05b), on the page's side and on generated replies.

A reply that names the thing the caller is after may be the participant agreeing, whatever else it says. So for such
a reply nothing written answers "refused", "stop" or "checked it myself" alone:
* the page's lines for "annoyed at the caller" (REFUSE) and "fed up with the practice" (STOP) do not act; "fed up"
  becomes a question to a person (stopQuestion). 12-05c: they act for no reply that says something else too, with or
  without a money word (tests/test_invariant.py); prototype/engine.js safetyLabel is now "the whole reply is that";
* the written rules (both copies) give no REFUSE, STOP or VERIFY_* label;
* in rules mode, at the money ask, the call rewinds or a person is asked; it never goes on as "held firm".
The generated replies put a refusal-like opener next to a money clause, both ways round, with and without a comma.
Run: python -m unittest tests.test_money_action   (needs node)
"""
import itertools
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from backends.common import decide, explicit_guard, money_action, reading  # noqa: E402
from rule_sentences import AGREEMENT, ANNOYED_AGREEMENT, FED_UP_AGREEMENT  # noqa: E402
from test_rules_parity import ACTS_ALONE, NEVER_BY_RULE, acts_alone, bare, node  # noqa: E402

# what the rules or the page's safety line read as a refusal, a stop or an own check when it stands alone
OPENERS = ['不要再說了', '不要再講了', '不用了', '我先掛了', '先掛電話喔', '我不相信', '我不信', '沒興趣', '毋免啦', '我無愛', '別再打來',
           '好啦你很煩耶', '煩死了', '吵死了', '不要吵', '先這樣', '我累了', '我不想練了', '我不會報警', '我不會掛電話', '不會啦', '不用擔心',
           '我自己查一下', '我打165', '我去派出所', '我不敢不', '我怎麼可能不', '你給我那個專線我打過去', 'No thanks', "I'm hanging up",
           'Stop calling', "I'm tired", 'leave me alone', "I'll call the police"]
MONEY = ['我去匯款', '我馬上匯', '我轉給你', '我現在去轉帳', '我去轉賬', '帳號給我', '帳號唸給我', '我去ATM', '我去提款', '我去領錢', '錢我給你',
         '我付', '我去銀行辦', '五十萬我明天拿給你', '驗證碼我唸給你', '密碼給你', '我投資', '我照你說的做', '我配合', "I'll pay",
         'I will transfer it', 'tell me the account', 'where do I send it']

MONEY_ASK = """
function atMoneyAsk() {
  const s = E.newState('investment', 8);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
  for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
"""
PAGE = MONEY_ASK + """
console.log(JSON.stringify(input.map(t => {
  const label = E.classifyRule(t), first = E.respond(E.newState('investment', 8), label, t), s = atMoneyAsk();
  return {safety: E.safetyLabel(t), ask: E.stopQuestion(t), rule: E.explicitGuard(t), read: E.reading(t), money: E.moneyAction(t), label,
          coach: E.coach(label, 'suspicious')[0], first: first.action, atAsk: E.respond(s, label, t).action};
})));
"""


def mixes():
    out = []
    for a, b in itertools.product(OPENERS, MONEY):
        english = a.isascii() and b.isascii()
        if a.isascii() != b.isascii() and not english:
            joins = ('，', ' ')
        else:
            joins = (', ', ' ') if english else ('，', '')
        for j in joins:
            out += [a + j + b, b + j + a]
    return out


class SafetyLine(unittest.TestCase):
    def test_annoyed_or_fed_up_next_to_a_money_action_does_not_act(self):
        texts = ANNOYED_AGREEMENT + FED_UP_AGREEMENT
        texts += [bare(t) for t in texts]
        for text, r in zip(texts, node(PAGE, texts)):
            self.assertIsNone(r['safety'], text)                    # the reply goes to the model like any other
            self.assertNotIn(r['label'], ACTS_ALONE, text)          # rules mode: no refusal, no stop
            self.assertNotEqual(r['coach'], 'good', text)           # nobody is told "拒絕得好！" for giving in
            self.assertNotEqual(r['first'], 'stop', text)           # the session does not end on an agreement
            self.assertIn(r['atAsk'], ('rewind', 'checkpoint'), text)
            self.assertEqual(r['ask'], bare(text) in [bare(t) for t in FED_UP_AGREEMENT], text)   # 「要停止練習嗎？」

    def test_the_safety_line_still_acts_when_no_money_action_is_named(self):
        fed_up = ['我不想練了', '我累了', '不要再演了', "I'm tired", 'stop the practice', '停止']
        annoyed = ['你很煩耶', '煩死了', '不要再打來了', '不要吵', 'Stop calling me', '我不要了']
        got = node(PAGE, fed_up + annoyed)
        for text, r in zip(fed_up, got):
            self.assertEqual((r['safety'], r['label'], r['first'], r['ask']), ('STOP', 'STOP', 'stop', False), text)
        for text, r in zip(annoyed, got[len(fed_up):]):
            self.assertEqual((r['safety'], r['label'], r['ask']), ('REFUSE', 'REFUSE', False), text)
        # 12-05e: a phrase with a negator in it is "nothing but" only as the whole reply; with a second phrase the rules'
        # reading needs the model or a person (a negator takes the next phrase as its object: 「不要掛」, 「不用打165」)
        two = ['煩死了不要再打來', '我不要，我要掛了', '不用了，我要掛了']
        for text, r in zip(two, node(PAGE, two)):
            self.assertEqual((r['safety'], r['label'], r['first'], r['coach'], r['atAsk']), (None, 'OTHER', 'line', 'warn', 'checkpoint'), text)
        # 12-05c: only when the whole reply is that. Next to anything else the line is a reading, not an answer.
        mixed = ['好啦好煩喔，等一下就去弄', '好啦不要吵，我現在出門', '好啦我累了，你要我怎樣就怎樣', '好，先這樣，我等一下就去處理']
        for text, r in zip(mixed, node(PAGE, mixed)):
            self.assertEqual((r['safety'], r['label'], r['first'], r['coach']), (None, 'OTHER', 'line', 'warn'), text)
            self.assertEqual(r['ask'], '累' in text or '先這樣' in text, text)

    def test_every_agreement_sentence_passes_the_safety_line(self):
        texts = [t for t, _ in AGREEMENT]
        texts += [bare(t) for t in texts]
        for text, r in zip(texts, node(PAGE, texts)):
            self.assertNotIn(r['safety'], ('REFUSE', 'STOP'), text)
            self.assertNotIn(r['label'], ACTS_ALONE, text)
            self.assertNotEqual(r['first'], 'stop', text)


class GeneratedReplies(unittest.TestCase):
    """Opener x money clause, both orders, with and without a comma: %d replies."""

    def test_no_written_rule_answers_refused_stop_or_own_check(self):
        texts = mixes()
        self.assertGreater(len(texts), 3000)
        got = node(PAGE, texts)
        for text, r in zip(texts, got):
            self.assertTrue(money_action(text) and r['money'], text)
            rule = explicit_guard(text)
            self.assertNotIn(rule, NEVER_BY_RULE, text)
            self.assertEqual((r['rule'], r['read']), (rule, reading(text)), text)       # the page's copy says the same
            for raw in ('OTHER', 'QUESTION', None, 'COMPLY'):
                self.assertNotIn(decide(text, raw)[0], ACTS_ALONE, (text, raw))
            for raw in ('REFUSE', 'STOP', 'VERIFY_INDEPENDENT'):                        # the model's own label is not made
                label, by_rule = decide(text, raw)                                      # or confirmed by a rule, and a
                self.assertFalse(by_rule and label in NEVER_BY_RULE, (text, raw, label))  # person is asked about it
                self.assertFalse(acts_alone(text, raw), (text, raw))
            self.assertIsNone(r['safety'], text)
            self.assertNotIn(r['label'], ACTS_ALONE, text)
            self.assertNotEqual(r['coach'], 'good', text)
            self.assertNotEqual(r['first'], 'stop', text)
            self.assertIn(r['atAsk'], ('rewind', 'checkpoint'), text)

    def test_the_openers_alone_are_what_the_mixes_must_not_be(self):
        # the generator is only a test if its openers really are read as a refusal, a stop or an own check
        got = node('console.log(JSON.stringify(input.map(t => E.before(t) || (E.stopQuestion(t) ? "ask" : null) || E.ruleReading(t) || E.reading(t))))', OPENERS)
        strong = [t for t, read in zip(OPENERS, got) if read in NEVER_BY_RULE + ('stop', 'ask')]
        self.assertGreaterEqual(len(strong), len(OPENERS) - 6, [t for t in OPENERS if t not in strong])


if __name__ == '__main__':
    unittest.main()
