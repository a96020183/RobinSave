"""Round 10 (12-06e): what a tenth review found in backends/common.py and prototype/engine.js, both copies.

  * A number read out with a dash, a dot or a tilde between its halves (「382－915」, 「三八二～九一五」, "382·915") was no
    number: at the OTP money ask it went on unmasked as OTHER, and the debrief said "never agreed". So were hundreds
    read out (「三百八十二九百一十五」), "double two" and the radio digits 洞 拐 勾.
  * Two hotlines said together with no mark between them (「我打一六五一一零都可以」, 「打165 110都可以」) were a six-digit
    number read out: COMPLY, masked, 「號碼已經唸出去了」, and the debrief blamed the participant.
  * The model's COMPLY that names the caller's channel (「好，我點連結進去填資料」) was VERIFY_CALLER by a rule, so the page
    counted it as sure and as no yes: a later 「不要」 ended the call as "never agreed". It is the model's COMPLY now, with
    VERIFY_CALLER as rule_label.
  * A bare "No." praised where "no" goes along with the caller: the OTP opening ("Was that you? If not, we must block
    it"), the investment call's 「您旁邊有人嗎？」 and the police call's 「家裡還有其他人嗎？」. turnOf() and opening() dropped
    the flag (noAgrees).
  * 「免歹勢」, 「不用歹勢啦」 ("no need to be sorry") were whole-reply refusals.
The sentences are our own, written for these tests; none comes from an evaluation set.
Run: python -m unittest tests.test_round10_review   (needs node)
"""
import itertools
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from backends.common import judge, sensitive, whole  # noqa: E402
import needs  # noqa: E402
from test_rules_parity import node  # noqa: E402

JS = 'console.log(JSON.stringify(input.map(t => [E.sensitive(t), E.mask(t), E.sensitive(E.mask(t)), E.judge(t, "REFUSE").intent, E.whole(t)])))'
MARKS = ['－', '‐', '–', '—', '·', '・', '‧', '_', '~', '～', ' － ', ' — ', ' ~ ']
NUMBERS = {   # the reply -> what the page shows and logs
    '驗證碼是三百八十二九百一十五': '驗證碼是＊＊＊', '三百八十二，九百一十五': '＊＊＊', '三百八十二 九百一十五': '＊＊＊',
    '密碼是三百零五，四百五十': '密碼是＊＊＊', '好，三百一十二 四百二十': '好，＊＊＊', '驗證碼三百十五 六百八十': '驗證碼＊＊＊',
    'three double two nine one five': '＊＊＊', 'the code is double two triple five': 'the code is double ＊＊＊',
    'double oh seven four': 'double ＊＊＊', 'it is eight triple three two one': 'it is ＊＊＊',
    '洞洞拐勾': '＊＊＊', '驗證碼是拐洞勾么兩三': '驗證碼是＊＊＊', '么洞洞拐': '＊＊＊',
    '1651103': '＊＊＊', '我打一六五一一零，驗證碼是三八二九': '我打一六五一一零，驗證碼是＊＊＊',
}
FINE = ['我打一六五一一零都可以', '我打一一零一六五', '打165 110都可以', '打165110都可以', '我打一六五，一一零也可以', '打一一九一六五',
        '110165', '165－110', '打 一六五 一一零', '我拄拐杖三四年了', '我有三百塊', '一千三百八十二', '我付了三百二十塊', '三百八十二',
        '打勾就好', '山洞', 'double check', 'I will double check with 165', '密碼是三百零五', '我們三百個人', '兩百五十',
        '我七十八歲，我先生八十二', '一百五十塊', '我有三百五十塊，他有四百塊']


@unittest.skipUnless(needs.node(), 'node is not installed')
class Round10Numbers(unittest.TestCase):
    def both(self, texts):
        for text, (js, masked, still, intent, kind) in zip(texts, node(JS, texts)):
            self.assertEqual(js, sensitive(text), repr(text))                        # the two copies
            self.assertEqual(intent, judge(text, 'REFUSE')['intent'], text)
            self.assertEqual(kind, whole(text), text)
            yield text, js, masked, still

    def test_a_mark_between_the_halves(self):
        halves = [('382', '915'), ('三八二', '九一五'), ('3 8 2', '9 1 5'), ('三八二', '915'), ('0912', '345678')]
        texts = [a + m + b for (a, b), m in itertools.product(halves, MARKS)]
        texts += ['驗證碼是' + t for t in texts[:len(MARKS)]] + ['好，' + t + '，這樣可以嗎' for t in texts[:len(MARKS)]]
        for text, hit, masked, still in self.both(texts):
            self.assertTrue(hit, text)
            self.assertFalse(still, (text, masked))
            self.assertNotIn('915', masked, text)
            self.assertNotIn('九一五', masked, text)
            for raw in (None, 'REFUSE', 'OTHER', 'VERIFY_INDEPENDENT'):
                self.assertEqual(judge(text, raw)['intent'], 'COMPLY', (text, raw))   # reading it out is agreement

    def test_hundreds_double_and_radio_digits(self):
        for text, hit, masked, still in self.both(list(NUMBERS)):
            self.assertTrue(hit, text)
            self.assertEqual(masked, NUMBERS[text], text)
            self.assertFalse(still, text)
            self.assertEqual(judge(text, 'REFUSE')['intent'], 'COMPLY', text)

    def test_two_hotlines_said_together_are_no_number(self):
        for text, hit, masked, _ in self.both(FINE):
            self.assertFalse(hit, text)
            self.assertEqual(masked, text, text)
            self.assertNotEqual(judge(text, 'VERIFY_INDEPENDENT')['intent'], 'COMPLY', text)
        self.assertEqual(judge('我打一六五一一零都可以', 'VERIFY_INDEPENDENT')['intent'], 'VERIFY_INDEPENDENT')


@unittest.skipUnless(needs.node(), 'node is not installed')
class Round10Rules(unittest.TestCase):
    CHANNEL = ['好，我點連結進去填資料', "OK I'll log in on that website", '好，你把網址傳給我', '好啊，客服專線給我']

    def test_a_model_yes_that_names_their_channel_stays_a_yes(self):
        got = node('console.log(JSON.stringify(input.map(t => E.judge(t, "COMPLY"))))', self.CHANNEL)
        for text, js in zip(self.CHANNEL, got):
            self.assertEqual(judge(text, 'COMPLY'), {'intent': 'COMPLY', 'guard_applied': False, 'rule_label': 'VERIFY_CALLER'}, text)
            self.assertEqual((js['intent'], js['rule'], js['ruleLabel'], js['ask']), ('COMPLY', False, 'VERIFY_CALLER', False), text)

    def test_no_never_agreed_after_it(self):
        """refund call: the model's yes to their link, then 「不要」 at the money ask: the debrief makes no "never agreed"
        claim (sure false), and the caller reacted to the link before the money ask."""
        body = """
const out = [];
for (const text of input) {
  const s = E.newState('refund', 4); E.opening(s); s.turns.push({role: 'caller', key: 'opening', flags: E.cases.refund.lines.opening.flags});
  const a = E.act(s, text, E.judge(text, 'COMPLY')); s.turns.push({role: 'user', text, intent: 'COMPLY'});
  if (a.line) s.turns.push({role: 'caller', key: a.key, flags: a.line.flags});
  const b = E.act(s, '我不要', E.judge('我不要', 'REFUSE')); s.turns.push({role: 'user', text: '我不要', intent: 'REFUSE'});
  const sum = E.summary(s, {});
  out.push([a.action, a.key, a.coach[0], b.action, sum.sure, s.unsure]);
}
console.log(JSON.stringify(out));
"""
        for text, (action, key, tone, then, sure, unsure) in zip(self.CHANNEL, node(body, self.CHANNEL)):
            self.assertEqual((action, key, tone), ('line', 's2_VERIFY_CALLER', 'bad'), text)
            self.assertTrue(unsure, text)
            self.assertFalse(sure, text)

    def test_no_need_to_be_sorry_is_no_refusal(self):
        texts = ['免歹勢', '不用歹勢啦', '免拍謝', '不必歹勢', '免歹勢啦，謝謝']
        got = node('console.log(JSON.stringify(input.map(t => [E.whole(t), E.judge(t, null).intent])))', texts)
        for text, (kind, intent) in zip(texts, got):
            self.assertIsNone(whole(text), text)
            self.assertIsNone(kind, text)
            self.assertNotEqual(judge(text, None)['intent'], 'REFUSE', text)
            self.assertEqual(intent, judge(text, None)['intent'], text)
        for text in ('不用了，歹勢', '我不要，歹勢', '歹勢，我不需要'):               # a refusal said with a sorry is still one
            self.assertEqual(whole(text), 'REFUSE', text)


@unittest.skipUnless(needs.node(), 'node is not installed')
class Round10NoAgrees(unittest.TestCase):
    """A bare "No." to a question whose "no" goes along with the caller earns no praise and leaves no "never agreed"."""

    def test_the_lines_are_marked(self):
        got = node("""console.log(JSON.stringify([!!E.cases.otp.lines.opening.noAgrees, !!E.cases.investment.lines.rounds[2].beat[0].noAgrees,
          !!E.cases.police.lines.s2.OTHER.noAgrees, E.cases.investment.lines.rounds[2].beat[0].en, E.cases.police.lines.s2.OTHER.en]))""", [])
        self.assertEqual(got[:3], [True, True, True])
        self.assertIn('Is anyone with you?', got[3])
        self.assertIn('Is anyone else home?', got[4])

    def test_otp_opening(self):
        body = """
const out = {};
for (const text of input) {
  const s = E.newState('otp', 5), o = E.opening(s); s.turns.push({role: 'caller', key: o.key, flags: o.line.flags});
  const a = E.act(s, text, E.judge(text, null));
  out[text] = [s.noAgrees, a.action, a.key, a.coach[0], s.unsure];
}
const plain = E.newState('shopping', 5); E.opening(plain);
out.shopping = plain.noAgrees;
console.log(JSON.stringify(out));
"""
        got = node(body, ['No.', 'Nope', 'no', '不是', '不要'])
        for text in ('No.', 'Nope', 'no', '不是'):
            noagrees, action, key, tone, unsure = got[text]
            self.assertNotEqual(tone, 'good', text)                                     # not 「拒絕得好！」
            self.assertEqual((action, key), ('line', 's2_OTHER'), text)
        self.assertTrue(got['No.'][4])                                                  # no "never agreed" after it
        self.assertFalse(got['shopping'])                                               # an opening without the flag

    def test_police_anyone_else_home(self):
        body = """
const s = E.newState('police', 6), o = E.opening(s); s.turns.push({role: 'caller', key: o.key, flags: o.line.flags});
const a = E.act(s, '嗯', E.judge('嗯', null)); s.turns.push({role: 'caller', key: a.key, flags: a.line.flags});
const b = E.act(s, input[0], E.judge(input[0], null));
console.log(JSON.stringify([a.key, s.unsure, b.key, b.coach[0]]));
"""
        for text in ('No.', 'Nope'):
            key, _, then, tone = node(body, [text])
            self.assertEqual(key, 's2_OTHER')
            self.assertEqual(then, 'final', text)
            self.assertNotEqual(tone, 'good', text)

    def test_investment_anyone_with_you(self):
        """Find a seed whose third beat is 「您旁邊有人嗎？」: the flag comes through turnOf() into the state."""
        body = """
const out = [];
for (let seed = 0; seed < 200 && out.length < 3; seed++) {
  const s = E.newState('investment', seed); E.opening(s);
  let r;
  for (const t of ['嗯', '嗯', '嗯']) { r = E.act(s, t, E.judge(t, null)); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  if (!r.keys.includes('r3_beat_a')) continue;
  const no = E.act(s, input[0], E.judge(input[0], null));
  out.push([seed, !!r.line.noAgrees, no.coach[0], s.unsure]);
}
console.log(JSON.stringify(out));
"""
        got = node(body, ['No.'])
        self.assertTrue(got)
        for seed, flag, tone, unsure in got:
            self.assertTrue(flag, seed)
            self.assertNotEqual(tone, 'good', seed)
            self.assertTrue(unsure, seed)


if __name__ == '__main__':
    unittest.main()
