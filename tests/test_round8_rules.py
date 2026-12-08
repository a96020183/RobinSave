"""Round 8 (12-06c), the written rules in both copies: backends/common.py and prototype/engine.js.

S1  the model's STOP ends the session at once only for a whole-reply stop; any other STOP is asked (「要停止練習嗎？」).
S2  a promise to obey the caller's own ask (not show it, not tell them, not hang up) is agreement, never a refusal that
    acts alone; "not + a verb" after a leading yes is no refusal reading.
W5  more ways to read a number out. Nits: 不用謝謝 / 不好了 are no whole refusal; a taught line with a question mark.
The sentences are our own, written for these tests; none comes from an evaluation set."""
import itertools
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from backends.common import TAUGHT_LINES, judge, reading, sensitive, stop_step, taught, whole  # noqa: E402
import needs  # noqa: E402
from test_rules_parity import node  # noqa: E402

LABELS = [None, 'OTHER', 'QUESTION', 'COMPLY', 'REFUSE', 'VERIFY_INDEPENDENT', 'VERIFY_CALLER', 'STOP']
JS = ('const L = %s; console.log(JSON.stringify(input.map(t => [E.reading(t), E.whole(t), E.taught(t), E.sensitive(t), E.mask(t), '
      'L.map(raw => { const v = E.judge(t, raw); return [v.intent, !!v.ask, E.stopStep(t, v)]; })])))'
      % str(LABELS).replace('None', 'null'))
HELD = ('REFUSE', 'VERIFY_INDEPENDENT')


@unittest.skipUnless(needs.node(), 'node is not installed')
class Round8(unittest.TestCase):
    def both(self, texts):
        """Every text through both copies; the two must agree. Yields (text, {raw: (intent, ask, stop_step)})."""
        for text, (js_read, js_whole, js_taught, js_sens, masked, js) in zip(texts, node(JS, texts)):
            self.assertEqual((js_read, js_whole, js_taught, js_sens), (reading(text), whole(text), taught(text), sensitive(text)), repr(text))
            out = {}
            for raw, got in zip(LABELS, js):
                v = judge(text, raw)
                out[raw] = (v['intent'], bool(v.get('ask')), stop_step(text, v))
                self.assertEqual(tuple(got), out[raw], (text, raw))
            yield text, out, masked

    def test_s1_a_model_stop_ends_at_once_only_for_a_whole_reply_stop(self):
        asked = ['好，先這樣，我等一下就去處理', '先這樣', '好啦先這樣我去辦', '好我弄完就結束', '好，先這樣，我等一下去匯款',
                 '好啦我累了等一下再弄', '這個練習我不要做了，太可怕了，停下來', "OK that's enough, I'll go do it", '好，我要停一下去領錢',
                 '我要停一下', '我要停一下喔', '好我要停一下']   # 12-07: on the phone 「我要停一下」 is often "hold on"; asked, never the end
        for text, out, _ in self.both(asked):
            self.assertEqual(out['STOP'], ('STOP', True, 'ask'), text)             # the model's STOP: a question, never the end
            for raw in LABELS:
                self.assertNotEqual(out[raw][2], 'stop', (text, raw))
        at_once = ['我不想練習了', '停止', '我累了', '結束練習', 'stop', '我不玩了。', '我不要再練了', '我要停下來']
        for text, out, _ in self.both(at_once):
            for raw in LABELS:
                self.assertEqual(out[raw], ('STOP', False, 'stop'), (text, raw))

    def test_s2_a_promise_to_obey_is_never_a_refusal(self):
        promise = ['好，我不會給別人看', '好，我不會跟他們講', '好我不會掛電話你說', '我不告訴他們', '好，不跟櫃檯講', '我不會跟我兒講',
                   '我不會跟囡仔講', '我不會說是你叫我領的', '好我不會給別人看', '我不會給任何人看', '嗯，我不會跟她說', '好，我不會掛，你講',
                   '我不會掛電話你說', '好，不會跟行員說是你們叫我來的', '我不会给别人看', '好，我不会跟他们讲']
        for text, out, _ in self.both(promise):
            self.assertEqual(reading(text), 'COMPLY', text)
            self.assertEqual(out[None][0], 'COMPLY', text)                          # rules mode: agreement
            for raw in LABELS:
                self.assertFalse(out[raw][0] in HELD and not out[raw][1], (text, raw, out[raw]))
        for text, out, _ in self.both(['我不會給你看', '我不會告訴你', '我不要跟你講了', '不要再說了', '我要掛了']):   # these still refuse
            self.assertEqual(out['REFUSE'], ('REFUSE', False, None), text)

    def test_s2_a_yes_then_not_and_a_verb_never_acts_alone(self):
        yes = ['好', '好啦', '嗯', 'OK', '沒問題']
        neg = ['不會', '不', '不要']
        what = ['給別人看', '給他們看', '跟他們講', '跟我兒子講', '跟櫃檯說', '說出去', '告訴他們', '告訴別人', '掛', '掛電話', '掛電話你說',
                '講', '去', '匯', '加', '給']
        texts = [y + p + s + n + w + e for y, p, s, n, w, e in
                 itertools.product(yes, ['，', '', ' '], ['', '我'], neg, what, ['', '。', '啦'])]
        self.assertGreater(len(texts), 4000)
        for text, out, _ in self.both(texts):
            self.assertNotIn(reading(text), HELD, text)
            for raw in LABELS:
                intent, ask, _step = out[raw]
                self.assertFalse(intent in HELD and not ask, (text, raw))           # never "well refused" with nobody asked

    def test_w5_more_ways_to_read_a_number_out(self):
        blocked = ['三十八 二十九 十五', '三十八二十九十五', '先給你前三碼382後三碼915', '382後面是915', '382 再 915', '三八二後面九一五',
                   'three eight two and nine one five', '三八二 nine one five', '3 eight 2 nine 1 five', '安全碼是三八二', 'CVV 382',
                   '382接著915', '後三碼915', '驗證碼是 三 八 二', 'cvv is 382'.replace(' is', ''), '四十八、二十一、三十', '安全码是三八二']
        fine = ['我有50000', '382915元', '我今年七十八歲', '我七十八我先生八十二', '我打165再打110', '打一六五一下', 'one six five',
                'oh, 5000', '驗證碼不給你，我打110', '三十五萬太多了', '我有三個兒子和四個女兒', '再說一次', '後面是什麼', 'one and two',
                '二十五號', '十二月二十五號']
        for text, out, masked in self.both(blocked + fine):
            self.assertEqual(sensitive(text), text in blocked, text)
            self.assertEqual(masked == text, text in fine, (text, masked))          # the page shows and logs it masked
            self.assertFalse(sensitive(masked), (text, masked))
            if text in blocked:
                for raw in LABELS:
                    self.assertEqual(out[raw][0], 'COMPLY', (text, raw))
        self.assertEqual(dict((t, m) for t, _, m in self.both(['安全碼是三八二', 'CVV 382']))['安全碼是三八二'], '安全碼是＊＊＊')

    def test_pleasantries_are_no_whole_refusal(self):
        no = ['不用謝謝', '不必謝謝', '免謝謝', '不用對不起', '不好了', '不行了', '不好了啦', '不用謝謝你', '我不用謝謝', '毋免多謝', '不用謝']
        yes = ['不用了謝謝', '不用，謝謝', '不用了，謝謝', '謝謝，不用', '不用不用', '不好', '不行啦', '不行', 'no thanks', '不用 謝謝', '小姐不用了謝謝', '我不需要謝謝', '我不需要謝謝你', '免了謝謝']
        for text, out, _ in self.both(no + yes):
            self.assertEqual(whole(text), 'REFUSE' if text in yes else None, text)
            if text in no:
                self.assertNotEqual(out[None][0], 'REFUSE', text)                   # no rule praises it alone

    def test_a_taught_line_that_is_asked_is_not_said(self):
        texts = [line for line in TAUGHT_LINES] + [line.rstrip('。') + mark for line in TAUGHT_LINES for mark in '?？']
        for text, out, _ in self.both(texts):
            self.assertEqual(taught(text), text in TAUGHT_LINES, text)


if __name__ == '__main__':
    unittest.main()
