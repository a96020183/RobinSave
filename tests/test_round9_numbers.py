"""Round 9 (12-06d), a number read out with something between its parts: backends/common.py sensitive() and
prototype/engine.js sensitive() and mask().

A ninth review read a one-time code out the way people do, with a filler or a "then" between the two halves. These
were no number (shown and logged as said, sent to /api/intent, not COMPLY): 「三八二，嗯，九一五」, 「三八二 呃 九一五」,
「382然後是915」, 「382，再來是915」, "382 then 915", 「三八二槓九一五」, 「382啊915」, 「密碼是十二三十四」, 「三十八 二十九 零五」.
And these were masked by half: 「驗證碼是三八二 嗯 九一五」 -> 「驗證碼是＊＊＊ 嗯 九一五」, 「驗證碼382，然後是915」 ->
「驗證碼＊＊＊，然後是915」.
  * 是 嗯 呃 啊 那個 就是 槓 and "then" join two parts of one number (two digits must follow one another after a filler);
  * 零 + a digit is a two-figure number, and two two-figure numbers are enough right after a word for a code;
  * once the page has masked one span of a reply, it masks every other run of digits in it.
The sentences are our own, written for these tests; none comes from an evaluation set.
Run: python -m unittest tests.test_round9_numbers   (needs node)
"""
import itertools
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from backends.common import judge, sensitive  # noqa: E402
import needs  # noqa: E402
from test_rules_parity import node  # noqa: E402

JS = 'console.log(JSON.stringify(input.map(t => [E.sensitive(t), E.mask(t), E.sensitive(E.mask(t)), E.judge(t, "REFUSE").intent])))'
REVIEW = ['三八二，嗯，九一五', '三八二 呃 九一五', '382然後是915', '382，再來是915', '382 then 915', '三八二槓九一五', '382啊915', '密碼是十二三十四',
          '三十八 二十九 零五']
HALF = {'驗證碼是三八二 嗯 九一五': '驗證碼是＊＊＊', '驗證碼382，然後是915': '驗證碼＊＊＊'}
MORE = {   # Mandarin, Simplified and English
    '三八二那個九一五': '＊＊＊', '三八二就是九一五': '＊＊＊', '382，嗯，是915': '＊＊＊', '好，三八二 啊 九一五': '好，＊＊＊',
    '0912槓345槓678': '＊＊＊', '密码是十二三十四': '密码是＊＊＊', '验证码是三八二 嗯 九一五': '验证码是＊＊＊', '三八二杠九一五': '＊＊＊',
    'three eight two then nine one five': '＊＊＊', '382 and then 915': '＊＊＊', 'the code is 382, then 915': 'the code is ＊＊＊',
    'code 十二 三十四': 'code ＊＊＊', 'OTP 三十八 二十九': 'OTP ＊＊＊', 'pin是十二三十四': 'pin是＊＊＊',
    '四十八 零五 二十一': '＊＊＊', '密碼是零五 三十八': '密碼是＊＊＊',
    # every other run of digits in a reply that holds a number
    '驗證碼是三八二九，最後兩碼九五': '驗證碼是＊＊＊，最後兩碼＊＊＊', 'code is 3829, last two 95': 'code is ＊＊＊, last two ＊＊＊',
    '我的電話是0912345678，分機12': '我的電話是＊＊＊，分機＊＊＊', '帳號一二三四五六七八，我有三個兒子': '帳號＊＊＊，我有三個兒子',
    # ... amounts, the hotlines and the 一 of 一下 stay readable
    '驗證碼是382915，我要打165，我有五萬元': '驗證碼是＊＊＊，我要打165，我有五萬元', '驗證碼是382915，我一直記得': '驗證碼是＊＊＊，我一直記得',
    '密碼1234，等一下，我有5000': '密碼＊＊＊，等一下，我有5000',
}
FINE = ['一是一，二是二', '一是一二是二', '說一是一，說二是二', 'one then two then three then four', '我今年七十八歲', '我七十八我先生八十二',
        '零五年的時候', '一啊二啊三啊四', '密碼是十二月', '密碼是什麼', '我是三個小孩的媽', '他是110還是165', '第一是你第二是我', '嗯，三十八歲，二十九年了',
        '我有三個兒子，然後是兩個女兒', '我七十二歲，嗯，我先生八十', '是五萬還是三萬', 'then what', 'one, then the other', '我打165，然後是110',
        '十二號那天', '三十八度', '零五分', '密碼是十二', '我三十八，他二十九', '這是第一次，那個是第二次', '二十 三十都可以', '驗證碼是什麼？',
        '我等一下再打165問', '就是這樣', '那個是我兒子']


@unittest.skipUnless(needs.node(), 'node is not installed')
class Round9Numbers(unittest.TestCase):
    def both(self, texts):
        for text, (js, masked, still, intent) in zip(texts, node(JS, texts)):
            self.assertEqual(js, sensitive(text), repr(text))                        # the two copies
            self.assertEqual(intent, judge(text, 'REFUSE')['intent'], text)
            yield text, js, masked, still

    def test_the_reviews_read_outs_are_numbers(self):
        for text, hit, masked, still in self.both(REVIEW + list(HALF) + list(MORE)):
            self.assertTrue(hit, text)
            self.assertNotEqual(masked, text, text)                                   # the page shows and logs it masked
            self.assertFalse(still, (text, masked))                                   # ... and nothing of a number is left
            for raw in (None, 'REFUSE', 'OTHER', 'VERIFY_INDEPENDENT'):
                self.assertEqual(judge(text, raw)['intent'], 'COMPLY', (text, raw))   # reading it out is agreement, for any model label

    def test_no_number_is_masked_by_half(self):
        want = dict(HALF, **MORE)
        for text, _, masked, _ in self.both(list(want)):
            self.assertEqual(masked, want[text], text)

    def test_a_filler_between_two_single_figures_is_no_number(self):
        for text, hit, masked, _ in self.both(FINE):
            self.assertFalse(hit, text)
            self.assertEqual(masked, text, text)
            self.assertNotEqual(judge(text, 'OTHER')['intent'], 'COMPLY', text)

    def test_generated_two_halves_with_anything_between(self):
        """Two groups of three figures, written as figures, characters or English words, with every joining word and
        every punctuation the patterns know between them: one number, masked whole. A single figure after the filler is
        not enough."""
        halves = [('382', '915'), ('三八二', '九一五'), ('3 8 2', '9 1 5'), ('three eight two', 'nine one five'), ('三八二', '915')]
        fillers = ['是', '嗯', '呃', '啊', '那個', '就是', '槓', 'then', '然後是', '再來是', '後面是', '跟', '和', 'and', '接著']
        seps = ['', ' ', '，', '， ', '。']
        texts, single = [], []
        for (a, b), filler, left, right in itertools.product(halves, fillers, seps, seps):
            if filler.isascii() and (left == '' or right == '') and (a[-1].isascii() and a[-1].isalpha() or b[0].isascii() and b[0].isalpha() or filler in ('then', 'and')):
                continue                                         # an English word needs a space or a mark on both sides
            texts.append(a + left + filler + right + b)
            if filler in ('是', '嗯', '呃', '啊', '那個', '就是', 'then') and not a[0].isascii():
                single.append('一' + left + filler + right + '二，三' + filler + '四')
        self.assertGreater(len(texts), 1500)
        for text, hit, masked, still in self.both(texts):
            self.assertTrue(hit, text)
            self.assertEqual(masked, '＊＊＊', text)
            self.assertFalse(still, text)
        for text, hit, masked, _ in self.both(sorted(set(single))):
            self.assertFalse(hit, text)
            self.assertEqual(masked, text, text)


if __name__ == '__main__':
    unittest.main()
