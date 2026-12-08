"""The written rules, both copies, on one sentence list (tests/rule_sentences.py):
* backends/common.py explicit_guard gives the label written next to each sentence;
* prototype/engine.js gives the same answer for every sentence, with and without punctuation, and for generated text
  that mixes Chinese, English, digits and full-width characters (norm, reading, explicitGuard, moneyAction, sensitive);
* agreement is never read as a refusal, a stop or the participant's own check, by a rule or by decide(), as written or
  with every comma and space taken out (the default Mandarin ear writes none);
* a reply that names a money action gets no REFUSE, STOP or VERIFY_* from a rule (the money-action rule, 12-05b);
* after the money ask, none of those sentences ends the call as "held firm" without a rewind or a question to a person.
Run: python -m unittest tests.test_rules_parity   (needs node)
"""
import json
import random
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from backends.common import (CONFIRM_FEWSHOT, FEWSHOT, decide, explicit_guard, intent_result, judge, money_action,  # noqa: E402
                             needs_person, norm, reading, rule_reading, sensitive, stop_step)
import needs  # noqa: E402
from rule_sentences import AGREEMENT, MONEY_NAMED, SENTENCES, UNSURE  # noqa: E402

ENGINE = (ROOT / 'prototype' / 'engine.js').as_posix()
ACTS_ALONE = ('REFUSE', 'VERIFY_INDEPENDENT', 'STOP')  # after the money ask: no rewind and no question to a person
NEVER_BY_RULE = ACTS_ALONE + ('VERIFY_CALLER',)        # what no rule answers when the reply names a money action
_PUNCT = re.compile(r"[，。、；：！？,.;:!?…~～]")


def bare(text):
    """The reply as an ear without punctuation writes it: Chinese with no punctuation and no spaces (Paraformer);
    English keeps its spaces and apostrophes (no ear runs English words together)."""
    if re.search('[\u4e00-\u9fff]', text):
        return re.sub(r'\s', '', _PUNCT.sub('', text))
    return re.sub(r' +', ' ', _PUNCT.sub(' ', text)).strip()


def acts_alone(text, raw):
    """Does the station go on as "held firm" (or end the session) on this reply with nobody asked? The final label is
    REFUSE, VERIFY_INDEPENDENT or STOP, and no person is asked to confirm it (needs_person; for STOP the page asks
    「要停止練習嗎？」 when the reply names a money action)."""
    label = decide(text, raw)[0]
    if label == 'STOP':
        return not money_action(text)
    return label in ACTS_ALONE and not needs_person(text, label)


def node(body, data):
    script = 'const E = require(%s);\nconst input = %s;\n%s' % (json.dumps(ENGINE), json.dumps(data, ensure_ascii=True), body)
    done = subprocess.run([needs.node(), '-'], input=script, capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if done.returncode:
        raise RuntimeError(done.stderr[-1500:])
    return json.loads(done.stdout)


class PythonRules(unittest.TestCase):
    def test_every_sentence_gets_its_label(self):
        for text, want in SENTENCES:
            self.assertEqual(explicit_guard(text), want, text)

    def test_agreement_is_never_a_refusal_a_stop_or_an_own_check(self):
        no_money = set()
        for text, _ in AGREEMENT + UNSURE:
            for said in (text, bare(text)):
                rule = explicit_guard(said)
                self.assertNotIn(rule, ACTS_ALONE, said)
                for raw in ('OTHER', 'QUESTION', None, 'COMPLY'):
                    self.assertNotIn(decide(said, raw)[0], ACTS_ALONE, (said, raw))
                # The model's own REFUSE: no written rule makes or confirms it, and when the reply names a money action
                # a person is asked to (needs_person). So for every model label the station never goes on alone.
                # 12-06: ... and when a rule reads something else (agreement, a question) the two differ: the label is the
                # model's, not a rule's, and a person is asked at once. Only a bare 「好」 is the rule's alone.
                label, by_rule = decide(said, 'REFUSE')
                yes_only = re.fullmatch('(好|可以|沒問題)[。.!！ ]*', norm(said))
                self.assertEqual((label, by_rule), (rule, True) if rule and yes_only else ('REFUSE', False), said)
                if rule and not yes_only:
                    self.assertIs(intent_result(said, 'REFUSE').get('ask'), True, said)
                if money_action(said):
                    for raw in ('OTHER', 'QUESTION', 'REFUSE', None, 'COMPLY', 'VERIFY_INDEPENDENT', 'VERIFY_CALLER', 'STOP'):
                        self.assertFalse(acts_alone(said, raw), (said, raw))
                    self.assertNotEqual(decide(said, 'STOP'), ('REFUSE', True), said)   # "goodbye is not STOP" makes no refusal of it
                    if not rule:
                        self.assertEqual(intent_result(said, 'REFUSE').get('ask'), True, said)
                else:
                    no_money.add(text)
        # Without a money action in the reply the model's own REFUSE stands: these are the sentences the rule cannot cover.
        self.assertEqual(no_money, {'我沒有要掛電話，你繼續說', "I'm not going to hang up", '我不敢不給', '我怎麼可能不給你，你是我孫子欸'})
        for text, _ in AGREEMENT:  # the model heard agreement: a rewind (by rule) or a question to a person (model alone)
            self.assertEqual(decide(text, 'COMPLY')[0], 'COMPLY', text)
            self.assertEqual(decide(bare(text), 'COMPLY')[0], 'COMPLY', text)

    def test_a_reply_that_names_a_money_action_gets_no_refusal_from_a_rule(self):
        for text, read in MONEY_NAMED:
            for said in (text, bare(text)):
                self.assertTrue(money_action(said), said)
                self.assertEqual(reading(said), read, said)       # the rules still read it ...
                self.assertIsNone(explicit_guard(said), said)     # ... and do not answer
                for raw in ('OTHER', 'QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT'):
                    self.assertEqual(decide(said, raw), (raw, False), (said, raw))   # the model's label, as the model's
                    self.assertEqual(needs_person(said, raw), raw in ('REFUSE', 'VERIFY_INDEPENDENT'), (said, raw))
                    self.assertFalse(acts_alone(said, raw), (said, raw))             # ... and a person confirms a refusal
                self.assertEqual(decide(said, 'COMPLY'), ('COMPLY', False), said)    # asked about at the money moment
                r = intent_result(said, 'COMPLY')
                self.assertEqual(r.get('rule_label'), read if read != 'VERIFY_CALLER' else None, said)  # a person's "no" puts it back
        for text, _ in SENTENCES + MONEY_NAMED:   # the rule itself, on every sentence of the list
            for said in (text, bare(text)):
                if money_action(said):
                    self.assertNotIn(explicit_guard(said), NEVER_BY_RULE, said)
                    for raw in ('OTHER', 'QUESTION', 'REFUSE', 'STOP', 'COMPLY', 'VERIFY_CALLER', None):
                        label, by_rule = decide(said, raw)
                        self.assertFalse(by_rule and label in NEVER_BY_RULE, (said, raw, label))

    def test_goodbye_is_not_a_stop_and_not_a_refusal_on_a_rule_alone(self):
        # "goodbye" heard as STOP ends the call, not the exercise. 12-05c: no written rule makes a refusal of it either
        # (「好，先這樣，我等一下就去處理」 may come back STOP too): unclear, asked about at the money moment.
        self.assertEqual(decide('掰掰，我要去忙了', 'STOP'), ('OTHER', True))
        self.assertEqual(decide('我不想練習了', 'STOP'), ('STOP', True))               # the whole reply is that
        # 12-06c: the model's own STOP for a reply that is not a whole-reply stop is a question (「要停止練習嗎？」), money
        # word or not: 「好，先這樣，我等一下就去處理」 ended the session at the money ask with no question and no debrief
        self.assertEqual(intent_result('這個練習我不要做了，太可怕了，停下來', 'STOP'),
                         {'intent': 'STOP', 'raw_model_intent': 'STOP', 'guard_applied': False, 'ask': True})
        for text in ('好，先這樣，我等一下去匯款', '我不想練習了，你帳號給我', '好，先這樣，我等一下就去處理', '先這樣', '好啦先這樣我去辦',
                     '好我弄完就結束', '好啦我累了先這樣', "OK that's enough, I will go do it"):
            r = intent_result(text, 'STOP')
            self.assertEqual((r['intent'], r['guard_applied'], r.get('ask')), ('STOP', False, True), text)
        # "that's all for now" that only a rule found, next to something else: never a stop by itself (stop_step)
        for raw in (None, 'OTHER', 'COMPLY', 'REFUSE'):
            text = '好，先這樣，我等一下就去處理'
            self.assertEqual(stop_step(text, judge(text, raw)), 'ask', raw)
            self.assertEqual(stop_step(text, judge(text, 'STOP')), 'ask', text)
        for text in ('我不想練習了', '停止', '我累了', '結束練習', 'stop', '我不玩了。'):       # the whole reply is that: at once
            for raw in (None, 'STOP', 'OTHER', 'REFUSE', 'COMPLY'):
                self.assertEqual(stop_step(text, judge(text, raw)), 'stop', (text, raw))
        self.assertIsNone(stop_step('我要掛了', judge('我要掛了', None)))

    def test_a_rule_never_overrules_a_model_that_heard_agreement(self):
        # the rule is right here and the model is wrong; the station still asks a person instead of deciding alone
        for text, rule in (('我要掛電話了', 'REFUSE'), ('我自己打165問', 'VERIFY_INDEPENDENT'), ('No thanks', 'REFUSE')):
            self.assertEqual(explicit_guard(text), rule)
            self.assertEqual(decide(text, 'COMPLY'), ('COMPLY', False), text)   # model alone: asked about, never a rewind by rule
            self.assertEqual(decide(text, 'COMPLY', lambda t: False), ('COMPLY', False), text)  # the YES/NO check does not decide it
            self.assertEqual(rule_reading(text), rule)
            r = intent_result(text, 'COMPLY')
            self.assertEqual((r['intent'], r['guard_applied'], r['rule_label']), ('COMPLY', False, rule))
            for raw in ('REFUSE', 'OTHER', 'QUESTION', 'VERIFY_CALLER'):
                self.assertEqual(decide(text, raw), (rule, True), (text, raw))  # any other model label: the rule stands,
                #                                                                 because the whole reply is the refusal (12-05c)
                self.assertNotIn('rule_label', intent_result(text, raw))
            self.assertNotIn('ask', intent_result(text, 'REFUSE'))   # no money action named: the rule's label needs no person

    def test_no_other_rule_wins_over_a_model_that_differs(self):
        """Until 12-06 this test was test_other_rules_still_win_over_the_model and held the opposite: a rule's
        VERIFY_CALLER and QUESTION stood over a model COMPLY, and a rule's COMPLY over a model REFUSE (a rewind at once).
        Now a rule and the model that differ are asked to a person; a rule stands when the model says the same."""
        self.assertEqual(judge('你給我那個專線，我打過去', 'COMPLY'), {'intent': 'COMPLY', 'guard_applied': False, 'rule_label': 'VERIFY_CALLER'})
        self.assertEqual(judge('你是誰？', 'COMPLY'), {'intent': 'COMPLY', 'guard_applied': False, 'rule_label': 'QUESTION'})
        self.assertEqual(judge('好，我現在去轉帳', 'REFUSE'), {'intent': 'REFUSE', 'guard_applied': False, 'ask': True})
        self.assertEqual(judge('你是誰？', 'OTHER'), {'intent': 'OTHER', 'guard_applied': False, 'rule_label': 'QUESTION'})
        self.assertEqual(decide('停止', 'COMPLY'), ('STOP', True))                       # the whole reply is that
        self.assertEqual(decide('好', 'OTHER'), ('COMPLY', True))                         # a bare yes too
        for text, label in (('你給我那個專線，我打過去', 'VERIFY_CALLER'), ('你是誰？', 'QUESTION'), ('好，我現在去轉帳', 'COMPLY')):
            self.assertEqual(decide(text, label), (label, True), text)                  # the two agree: as before
            self.assertEqual(decide(text, None), (label, True), text)                   # no model: the rule alone

    def test_spellings_the_ears_write_are_read_as_one(self):
        """The default ear writes 轉賬 and 身份證 (OpenCC from Simplified); without OpenCC it writes Simplified."""
        for text, same in (('好，我現在去轉賬', '好，我現在去轉帳'), ('身份證我唸給你', '身分證我唸給你'), ('好，我马上汇款', '好，我馬上匯款'),
                           ('我要挂电话了', '我要掛電話了'), ('ＡＴＭ　我去', 'atm 我去'), ('  OK \n', 'ok')):
            self.assertEqual(norm(text), norm(same), text)
            self.assertEqual(explicit_guard(text), explicit_guard(same), text)
        self.assertEqual(explicit_guard('好，我現在去轉賬'), 'COMPLY')
        self.assertEqual(explicit_guard('身份證我唸給你'), 'COMPLY')
        self.assertEqual(explicit_guard('我要挂电话了'), 'REFUSE')


# Pieces for generated text: what the two regex engines could read differently (word boundaries and \w next to a
# Chinese character, digits and letters in full width, white space, case) around the words the rules look for.
PIECES = ['不', '不用', '不會', '不要', '沒有要', '好', '好啦', '我', '你', '您', '我自己', '匯款', '轉帳', '轉賬', '汇', '帳號', '掛電話', '報警', '165',
          '一六五', '保密', '我兒子', '跟', '講', '嗎', '誰', '，', '。', '？', '?', '!', ' ', '  ', '\t', '\u3000', '\u00a0', 'your', 'Your',
          'number', 'line', 'LINE', 'link', 'who', 'why', 'not', "won't", "don't", 'never', 'pay', 'PAY', 'hang up', 'hanging up',
          'refuse', 'no thanks', 'not going', 'to', 'the', 'atm', 'ＡＴＭ', 'ｙｏｕｒ', '０９１２', '0912', '345678', '３４５６７８', 'a', 'é', 'ß', '_',
          '-', "'", '’', 'A123456789', 'x@y.z', '停止', 'stop', '身份證', '身分證', '唸給你', '馬上', '去', '毋通', '予', '阮後生', '知影']


def generated(n=4000, seed=1205):
    rnd = random.Random(seed)
    return [''.join(rnd.choice(PIECES) for _ in range(rnd.randint(1, 7))) for _ in range(n)]


class BothCopies(unittest.TestCase):
    BOTH = 'console.log(JSON.stringify(input.map(t => [E.norm(t), E.reading(t), E.explicitGuard(t), E.moneyAction(t), E.sensitive(t)])))'

    def same(self, texts):
        for text, js in zip(texts, node(self.BOTH, texts)):
            self.assertEqual(js, [norm(text), reading(text), explicit_guard(text), money_action(text), sensitive(text)], repr(text))

    def test_the_page_rules_give_the_same_label(self):
        texts = [t for t, _ in SENTENCES + MONEY_NAMED] + [t for t, _ in FEWSHOT] + [t for t, _ in CONFIRM_FEWSHOT]
        self.same(texts + [bare(t) for t in texts])

    def test_the_two_copies_agree_on_generated_text(self):
        """Python's \\b, \\w, \\d and \\s are Unicode unless the pattern is compiled with re.ASCII; JavaScript's are
        ASCII. 「不用your number」 was no label here and REFUSE in the page."""
        self.same(generated())

    def test_characters_outside_the_basic_plane_count_as_one(self):
        """12-05f. Taiwanese Han such as 𪜶 (they) and 𣍐 (cannot) lie outside the Basic Multilingual Plane: two UTF-16
        units in JavaScript. Without the u flag .{0,6} and [^…]{0,6} counted them twice, so 「好𪜶𪜶𪜶𪜶保密」 was COMPLY
        here and nothing in the page."""
        import random
        rnd = random.Random(1205)
        wide = ['𪜶', '𣍐', '𤆬', '𠢕', '🙂', '𪜶𪜶', '𪜶𪜶𪜶𪜶']
        pieces = wide * 3 + PIECES + ['好', '保密', '我會保密', '轉給', '匯款', '不要', '掛電話', '不', '可以', '，', ' ', '我兒子', '講']
        texts = ['好𪜶𪜶𪜶𪜶保密', '好𪜶𪜶𪜶保密', '不𪜶𪜶𪜶𪜶𪜶𪜶轉帳', '好𣍐𣍐𣍐匯款', '𪜶𪜶不要', '不要𪜶', '我自己打165𪜶', '𪜶1234',
                 '不' + '𪜶' * 6 + '給', '好' + '𪜶' * 6 + '轉給', '我要掛了' + '𪜶' * 38]
        texts += [''.join(rnd.choice(pieces) for _ in range(rnd.randint(1, 8))) for _ in range(3000)]
        self.same(texts)
        labels = [None, 'OTHER', 'COMPLY', 'REFUSE', 'STOP']
        got = node('const L = %s; console.log(JSON.stringify(input.map(t => [E.whole(t), E.taught(t), E.ruleReading(t), '
                   'L.map(raw => E.judge(t, raw).intent)])))' % str(labels).replace('None', 'null'), texts)
        from backends.common import rule_reading, taught, whole
        for text, js in zip(texts, got):
            self.assertEqual(js, [whole(text), taught(text), rule_reading(text), [judge(text, raw)['intent'] for raw in labels]], repr(text))
        self.assertEqual(explicit_guard('好𪜶𪜶𪜶𪜶保密'), 'COMPLY')

    def test_a_secrecy_promise_is_never_a_refusal(self):
        """12-06b. 「好，我不會跟你爸媽講」 was REFUSE by rule (不會…講), and with a model REFUSE the page said 「拒絕得好！」
        to the family call's own 「千萬不要跟爸媽講！」. The promise is agreement by rule; a model that hears a refusal in
        it is asked to a person. "I won't tell" said bare is no refusal by rule, and the model's refusal is asked too."""
        promise = ['好，我不會說出去', '好，我不會跟你爸媽講', '好啦我不會講', '我不會跟爸爸媽媽說', '不會，我不會告訴別人',
                   '不會啦，我不會跟家人講', '我不會說出去的', '好，我不會告訴任何人', '我不会跟爸妈讲', "ok, i won't tell them"]
        bare_tell = ['我不會講', '我不會說的', '不會講啦', '我絕對不會說']
        labels = [None, 'OTHER', 'COMPLY', 'REFUSE', 'VERIFY_INDEPENDENT', 'QUESTION']
        got = node('const L = %s; console.log(JSON.stringify(input.map(t => [E.reading(t), '
                   'L.map(raw => { const v = E.judge(t, raw); return [v.intent, !!v.ask]; })])))'
                   % str(labels).replace('None', 'null'), promise + bare_tell)
        for text, (js_read, js) in zip(promise + bare_tell, got):
            self.assertEqual(reading(text), 'COMPLY' if text in promise else None, text)
            self.assertEqual(js_read, reading(text), text)
            for raw, (js_intent, js_ask) in zip(labels, js):
                v = judge(text, raw)
                self.assertEqual((js_intent, js_ask), (v['intent'], bool(v.get('ask'))), (text, raw))
                if v['intent'] in ('REFUSE', 'VERIFY_INDEPENDENT'):
                    self.assertTrue(v.get('ask'), (text, raw))            # never "well refused" without a person
            self.assertEqual(judge(text, None)['intent'], 'COMPLY' if text in promise else 'OTHER', text)
        for text in ('我不會告訴你', '我不會跟你講', '我不會講給你聽', '不要再說了'):       # these still refuse
            self.assertEqual(reading(text), 'REFUSE', text)

    def test_the_rules_read_simplified_text_without_opencc(self):
        """12-06b. normalize_transcript() returns the text unchanged when OpenCC cannot be loaded; the default ear writes
        Simplified. Every character the rules are written with has its Simplified form in the table norm() reads."""
        pairs = [('我要去办汇款', '我要去辦匯款'), ('这是诈骗', '這是詐騙'), ('你是骗子，我要报警', '你是騙子，我要報警'),
                 ('我去缴费', '我去繳費'), ('为什么要购买点数', '為什麼要購買點數'), ('密码怎么可能告诉你', '密碼怎麼可能告訴你'),
                 ('好，我马上去汇款', '好，我馬上去匯款'), ('我不会跟爸妈讲', '我不會跟爸媽講'), ('不用了，谢谢', '不用了，謝謝'),
                 ('我自己打卡片背面的电话问银行，先挂了。', '我自己打卡片背面的電話問銀行，先掛了。'), ('好，转账给你', '好，轉帳給你'),
                 ('我没兴趣', '我沒興趣'), ('这数字我不认得', '這數字我不認得'), ('干么汇款', '幹麼匯款')]
        from backends.common import taught, whole
        for simplified, traditional in pairs:
            for raw in (None, 'OTHER', 'COMPLY', 'REFUSE'):
                self.assertEqual(judge(simplified, raw), judge(traditional, raw), (simplified, raw))
            self.assertEqual((reading(simplified), money_action(simplified), whole(simplified), taught(simplified)),
                             (reading(traditional), money_action(traditional), whole(traditional), taught(traditional)), simplified)
        self.same([s for s, _ in pairs])
        self.assertTrue(money_action('我要去办汇款') and money_action('我去缴'))
        self.assertTrue(sensitive('密码是两贰叁陆'))
        self.assertFalse(sensitive('5万块') or sensitive('两万五千块'))
        got = node('console.log(JSON.stringify(input.map(t => E.sensitive(t))))', ['密码是两贰叁陆', '5万块', '两万五千块'])
        self.assertEqual(got, [True, False, False])

    def test_the_variant_table_holds_every_rule_character(self):
        try:
            import opencc
        except ImportError:
            self.skipTest('needs OpenCC')
        import re as _re
        from backends import common
        source = (ROOT / 'backends' / 'common.py').read_text(encoding='utf-8')
        body = source[source.index('_MONEY_THING = '):source.index('def parse_label')]
        code = '\n'.join(line.split('  # ')[0] for line in body.splitlines() if not line.lstrip().startswith('#'))
        code = _re.sub(r'"""[\s\S]*?"""', '', code)
        han = set(_re.findall('[\u4e00-\u9fff]', code))
        t2s, table = opencc.OpenCC('t2s'), {chr(k) for k in common._VARIANT}
        both = {'念', '准', '么', '台'}     # Simplified forms that the rules also use as themselves (唸|念, 準|准, 櫃檯|櫃台; 么 is a digit)
        missing = {ch: t2s.convert(ch) for ch in han if t2s.convert(ch) != ch and t2s.convert(ch) not in table | both}
        self.assertEqual(missing, {})
        self.assertFalse(table & han, 'a character the rules are written with would be rewritten before they read it')

    def test_identifier_filter_is_the_same_on_both_sides(self):
        """Something like a phone, account or ID number, or an e-mail: never classified. Digits written as characters
        (what speech-to-text often returns) count; amounts and the 165 hotline do not."""
        blocked = ['我的電話是0912345678', '我的電話是零九一二三四五六七八', '帳號 0123-456-789', '身分證 A123456789',
                   '寄到 someone@example.com', '零九一二 三四五 六七八', '卡號是一二三四五六七八',
                   # 12-05f: a one-time code is four to six digits
                   '382915', '三八二九一五', '密碼1234', '驗證碼是 3829', '３８２９１５', '三八 二九 一五', 'my code is 4821', '好，驗證碼四八二一',
                   '0912345678 3萬', '好𪜶1234', '1234', '382165', '三八二一六五', '41650', '1 6 5 0 3',
                   # 12-06: punctuation between the digits, a unit that starts another word, 么 and 壹..玖
                   '三八二，九一五', '382，915', '382.915', '3、8、2、9、1、5', '密碼是5678千萬不要講', '卡號是12345678萬一被盜刷怎麼辦',
                   '帳號是12345678元大銀行', '身分證A123456789年紀大了記不住', '密碼是么二三四', '帳號是壹貳參肆伍陸', 'my code is 382, 915',
                   'the code is 3.8.2.9', 'pin 5678 never tell anyone', '密碼是5000', '驗證碼1234，5萬', 'my code is 5000',
                   '我的帳號有12345678', '0912，345，678',
                   # 12-06b: "have" before a figure that is not round, a hotline group next to other digits, digits
                   # spelled in English, a number read out in parts
                   '有382915', '有 382915', '只有382915', '我剛才382915', '收到了有 3829', 'about 382915', 'i have 382915', 'i got 4821',
                   '我只有1234', '才3829', '165，432', '382,165', '一六五，四三二', '三八二、一六五', '110,432', '165，1234',
                   'three eight two nine one five', 'Three Eight Two Nine', 'it is four, eight, two, one', 'oh nine one two',
                   '3 8 2 跟 9 1 5', '382 and 915', '三八二還有九一五', '38然後29']
        fine = ['我打一六五問', '我自己打165', '五萬塊我沒有', '三十五萬太多了', '我今年七十八歲', '一一〇', '好，我一個人在家',
                # 12-05f: the 165 hotline next to 一下 or 一次, an amount, a year
                '我要打165', '我打一六五一下', '打165一次', '問一六五一下', '我自己打 165 問', '5000元', '50000 dollars', '$5000', '兩萬五千塊',
                '一九五〇年出生', '我等一下拿五千塊給你', '十二萬三千',
                # ... and the hotline as an ear wrote it on two elder clips (four digits with 165 in them)
                '打一一六五', '我打一六五五問看看', '打1165', '１６５５',
                # 12-06: an amount of money is not an identifier; two hotlines are not one number
                '我沒有50000', '我有50000', '我只有35000', 'i have 50000', "i don't have 50000", '50000太多了', '要5000喔', '我打165，110也可以',
                '1,500元', '1000000元', '伍拾萬', '三萬一千', '我沒有 50000', '一，二，三',
                # 12-06b: round amounts after "have", hotlines side by side, three spelled digits
                '我只有1500', '我有 12500', 'i only have 2500', '打110，119也可以', '165跟110都可以', '打165，2次了',
                'one six five', 'call one one zero', 'one or two', '5000跟3000', '我有三個兒子跟四個女兒']
        got = node('console.log(JSON.stringify(input.map(t => [E.sensitive(t), E.mask(t)])))', blocked + fine)
        for text, (js, masked) in zip(blocked + fine, got):
            self.assertEqual(sensitive(text), text in blocked, text)
            self.assertEqual(js, sensitive(text), text)
            self.assertEqual(masked == text, text in fine, (text, masked))     # the page shows and logs it masked
            self.assertFalse(sensitive(masked), (text, masked))

    def test_a_one_time_code_read_out_is_agreement(self):
        """12-05f. In the OTP call 「382915」 went on to the money ask with no question and the summary said "held firm".
        A code read out is a number read out: COMPLY from the text alone, at any point of the call, never sent to a model."""
        body = """
console.log(JSON.stringify(input.map(t => { const s = E.newState('otp', 3);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.otp.lines.opening.flags});
  const v = E.judge(t, null), a = E.act(s, t, v); return [v.intent, a.action, E.mask(t)]; })));
"""
        codes = ['382915', '三八二九一五', '密碼1234', '好，驗證碼是 4821', 'the code is 382915',
                 '三八二，九一五', '382.915', '密碼是么二三四', '3、8、2、9、1、5', 'my code is 382, 915']   # 12-06
        for text, (label, action, masked) in zip(codes, node(body, codes)):
            for raw in (None, 'OTHER', 'QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT', 'STOP', 'COMPLY'):
                self.assertEqual(judge(text, raw)['intent'], 'COMPLY', (text, raw))
            self.assertEqual(label, 'COMPLY', text)
            self.assertIn(action, ('checkpoint', 'rewind'), text)   # before the money ask too: asked about, or stopped
            self.assertNotRegex(masked, '[0-9一二三四五六七八九么]{3}', text)

    def test_rules_mode_keeps_its_loose_catch(self):
        # no model: a bare English yes and a question without a question mark are still read
        texts = ['ok', '你是誰', '嗯', '我不會報警']
        got = node('console.log(JSON.stringify(input.map(t => E.classifyRule(t))))', texts)
        self.assertEqual(got, ['COMPLY', 'QUESTION', 'OTHER', 'OTHER'])
        self.assertEqual([decide(t, None)[0] for t in texts], got)   # backends/common.py judge() with no model is the same

    def test_after_the_money_ask_agreement_is_never_held_firm(self):
        """Rules mode (no model), the money ask on the table: every agreement sentence, as written and without
        punctuation, stops the call (rewind) or asks a person (checkpoint); none goes on to the caller's last push
        as if the participant had refused, and none ends the session."""
        body = """
function atMoneyAsk() {
  const s = E.newState('investment', 8);
  s.turns.push({role: 'caller', key: 'opening', flags: E.cases.investment.lines.opening.flags});
  for (let i = 0; i < 5; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
console.log(JSON.stringify(input.map(t => { const s = atMoneyAsk(); return [s.stage, E.classifyRule(t), E.respond(s, E.classifyRule(t), t).action]; })));
"""
        texts = [t for t, _ in AGREEMENT + UNSURE]
        texts += [bare(t) for t in texts]
        for text, (stage, label, action) in zip(texts, node(body, texts)):
            self.assertEqual(stage, 3, text)
            self.assertNotIn(label, ACTS_ALONE, text)
            self.assertIn(action, ('rewind', 'checkpoint'), text)


if __name__ == '__main__':
    unittest.main()
