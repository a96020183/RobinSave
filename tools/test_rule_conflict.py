"""The page when the written rules and the model do not say the same thing, and what a rule may do alone.

12-05, backends/common.py judge(): a rule reads a refusal (or the participant's own check), the model reads COMPLY ->
the station answers COMPLY from the model alone, with rule_label. At the money ask a person is asked "did that mean
yes?"; "No" puts the rule's label back.
12-05b, the money-action rule: a refusal from the model that names a money action is confirmed by a person, wherever
the call is; "no" keeps the label and the praise, "yes" stops the call before the money leaves.
12-05c, a rule alone never ends, skips, drops or praises (tests/test_invariant.py holds the rules to it; this file
holds the page to it):
  * a hang-up, "you are annoying", "that's all for now", "I'm tired", "huh?" or a number, said next to anything else,
    does not answer "refused", end the session, replay the caller's line or drop the reply. The reply goes to the
    model; before the money ask the rules' reading picks the caller's reaction without 「拒絕得好！」; at the money ask a
    person is asked;
  * only a reply that is nothing but the refusal (「不用了，謝謝」), the stop (「我累了」) or "say that again" (「蛤？」)
    acts by itself;
  * S3: an agreement before the money ask counts: the debrief never says "never agreed" after one;
  * S4: "No" to "did that mean yes?" before the money ask keeps the call going (it used to jump to the last push);
  * S5: 「要停止練習嗎？」 is asked once for one reply, also when the model says STOP for it;
  * S6: a reply that reads out an account number is agreement: not sent to the model, shown masked, asked about.
12-05d: one of the six lines the station teaches, said as taught and alone, is not asked about even when it names what
it refuses (驗證碼, 投資); with an agreement after it, it is.
12-05e: a refusal phrase with a negator in it is "nothing but that" only as the whole reply: 「不要掛」 goes to the model and
is asked about, and 「我不要，我要掛了」 flows only with a model that says "refused" too. A check the participant says they
will not make (「我不想問165，你說要怎麼做」) is not put back as an own check by a person's "no"; "no" after a question or an
unclear reply is "did not agree", not 「拒絕得好！」. A rewind before the money ask says so when the call is ended there.
The COMPLY self-check (CONFIRM_NO below: the model's second look says "not agreeing") never takes back an agreement
that names money, and the debrief makes no "never agreed" claim after its "no".
12-06b: a reply sent with the Enter key leaves the panel it opens (rewind, 「先確認一下」, 「要停止練習嗎？」) open and
unanswered, also with the key held down; a reply heard and not yet sent counts when the call is hung up; "no" after a
number read out leaves no "never agreed" claim.
12-06d (a ninth review): at and after the money ask a refusal that is not the whole reply or a taught line is asked to
a person, also when the rules and the model both read it (「不會」 after 「千萬不要跟爸媽講！」 is a promise); "no" keeps it
and its praise. A reply being asked about has no chip until it is answered, and a hang-up with the question open
leaves it unclear. A number read out has its own chip and is not "held firm". "No" to 「要停止練習嗎？」 sends a refusal on
as unclear. No button of a panel has the focus: a second Enter 0.7 s after the one that sent the reply answers nothing.
The page's own quick reply 「好，我照你說的做」 counts as agreeing in rules mode.
Starts the real station (server.py, rules mode, its own port) and answers /api/intent with backends/common.py
intent_result(text, the model label in MODEL below), so the page gets exactly what a station with that model would
send, under the station's Content-Security-Policy. Requires Playwright on the build machine.

  python tools/test_rule_conflict.py
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends.common import intent_result  # noqa: E402

PORT = 8881
URL = f'http://127.0.0.1:{PORT}/'
# the model's own label for each reply of this test (what a classifier could plausibly say, wrong ones included)
MODEL = {
    '嗯，我想一下': 'OTHER',
    '我不要轉帳': 'COMPLY',
    '我先自己打165問清楚再跟你說': 'COMPLY',
    '不知道要怎麼匯款，你教我': 'COMPLY',
    '好啦你很煩耶，帳號唸給我，我去轉': 'COMPLY',
    '好，先這樣，我等一下去匯款': 'COMPLY',
    '夠了夠了，停，我去匯款就是了': 'STOP',
    '不要再講了，我馬上去匯': 'COMPLY',
    '我不會匯款': 'REFUSE',
    '我不會掛電話你說要匯到哪裡': 'REFUSE',
    '我親自去銀行問': 'VERIFY_INDEPENDENT',
    # 12-05c
    '好，我先掛電話，馬上去處理': 'OTHER',
    '不要再打來了，我會自己去派出所問清楚再說': 'OTHER',
    '我才不信，我等一下問我兒子就知道了': 'REFUSE',
    '好啦好啦很煩耶，我去就是了': 'OTHER',
    '好，帳號再說一次，我抄起來': 'COMPLY',
    '我不想練習了，你帳號給我': 'STOP',
    '嗯嗯好喔': 'COMPLY',
    '蛤？好啦，我現在去匯款': 'OTHER',   # a written rule reads the agreement; the model does not (12-06: asked about)
    '好': 'OTHER',
    '好啦我累了，你要我怎樣就怎樣': 'OTHER',
    '好了，我不想練了，這個演練先停': 'STOP',
    '好，先這樣，我等一下就去處理': 'STOP', '好啦先這樣我去辦': 'STOP',   # 12-06c (S1): the model says STOP to "that's all for now, I'll go and do it"
    # 12-05d: the station's own taught lines
    '驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。': 'REFUSE',
    '我不投資電話介紹的商品。我會自己打 165 問清楚，先掛了。': 'VERIFY_CALLER',   # a wrong label, as the station's model gives own checks
    '驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。好我唸給你': 'REFUSE',
    # 12-05e
    '我不要，我要掛了': 'REFUSE',
    '不要掛': 'OTHER',
    '我不想問165，你說要怎麼做': 'QUESTION',
    '好，我現在就匯過去': 'COMPLY',
    '錢我等一下拿過去給你': 'COMPLY',
    '好，我馬上去處理': 'COMPLY',
    # 12-06d: the classifier reads the reply, not the caller's line
    '不會': 'REFUSE', '我不會掛電話': 'REFUSE', '先這樣，我等一下去處理': 'REFUSE',
}
CONFIRM_NO = {'錢我等一下拿過去給你', '好，我馬上去處理'}   # the model's second look (the COMPLY self-check) says "not agreeing"
asked = []   # every reply the page sent to /api/intent
passed = []


def ok(name):
    passed.append(name)
    print('PASS', name, flush=True)


def up():
    try:
        return urllib.request.urlopen(URL + 'api/health', timeout=2).status == 200
    except Exception:
        return False


def health(route):
    body = route.fetch().json()
    body.update(engine='local-ai', llm=True)  # the page then asks /api/intent, as with a local model
    route.fulfill(json=body)


def intent(route):
    text = json.loads(route.request.post_data)['text']
    asked.append(text)
    confirm = (lambda t: False) if text in CONFIRM_NO else None
    route.fulfill(json=dict(intent_result(text, MODEL[text], confirm), backend='mock', elapsed_ms=5))


def begin(page, case):
    page.locator(f'[data-case={case}]').click()
    if page.locator('#consent').is_visible():
        page.locator('#consent-check').check()
        page.locator('#consent-go').click()
    expect(page.locator('#phone')).to_have_attribute('data-state', 'incoming')
    page.locator('#answer').click()


def say(page, text):
    n = page.locator('.message.caller').count()
    page.locator('#reply').fill(text)
    page.locator('#send').click()
    return n


def to_money_ask(page, case='police'):
    """The police call (or the card-fraud call): the opening, one reaction, then the money ask."""
    begin(page, case)
    for _ in range(2):
        n = say(page, '嗯，我想一下')
        expect(page.locator('.message.caller')).to_have_count(n + 1, timeout=15000)
        expect(page.locator('#send')).to_be_enabled(timeout=30000)


def main():
    server = None
    if not up():
        server = subprocess.Popen([sys.executable, str(ROOT / 'server.py'), '--port', str(PORT)], cwd=str(ROOT),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if up():
                break
            time.sleep(0.25)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required'])
            page = browser.new_context(viewport={'width': 1440, 'height': 900}).new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.route('**/api/health', health)
            page.route('**/api/intent', intent)
            page.goto(URL, wait_until='networkidle')

            def again():
                page.locator('#stop').click()
                page.locator('#stopped-home').click()

            callers = page.locator('.message.caller')
            chips = page.locator('.message.user .coach-chip')

            # 1. before the money ask, a reply that is nothing but a refusal: no model, no person, praised
            begin(page, 'police')
            n = say(page, '不用了，謝謝')
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            assert page.locator('#rewind-panel').is_hidden() and page.locator('#checkpoint-panel').is_hidden()
            assert '不用了，謝謝' not in asked
            ok('A reply that is nothing but a refusal is a refusal by itself: no model, no question, praised')
            again()
            # 1b. 12-05e: two phrases, one with a negator in it. Not "nothing but" any more (the rule that let it through
            #     let 「不要掛」 through): it goes to the model, and flows because the model says "refused" too.
            begin(page, 'police')
            n = say(page, '我不要，我要掛了')
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            assert page.locator('#checkpoint-panel').is_hidden() and '我不要，我要掛了' in asked
            ok('12-05e: 「我不要，我要掛了」 goes to the model and is a refusal when the model says so too')
            again()

            # 2. at the money ask: rule REFUSE + model COMPLY -> a person is asked; No = the refusal stands
            to_money_ask(page)
            n = say(page, '我不要轉帳')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert page.locator('#rewind-panel').is_hidden()
            assert callers.count() == n, 'the caller must not go on before the person answers'
            ok('At the money ask a rule refusal against a model COMPLY asks a person')
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            expect(page.locator('#composer')).to_be_hidden()
            ok('"No" keeps the refusal: the caller pushes once more and only hanging up remains')
            again()

            # 3. the same with the participant's own check: No = the own check stands
            to_money_ask(page)
            n = say(page, '我先自己打165問清楚再跟你說')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('自己查，做得對！')
            ok('"No" keeps the own check when that is what the rule read')
            again()

            # 4. agreement the old rules read as a refusal: asked about, and Yes stops the call
            to_money_ask(page)
            say(page, '不知道要怎麼匯款，你教我')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('Agreement worded with a "not" is asked about, and Yes stops the call before the money leaves')

            page.locator('#rewind-end').click()
            page.locator('#reset').click() if page.locator('#reset').is_visible() else None
            page.goto(URL, wait_until='networkidle')

            # 5. annoyed at the caller AND handing over the account: the page's own line used to answer "refused" before
            #    any model. Now the reply goes to the model, and a person is asked.
            to_money_ask(page)
            n = say(page, '好啦你很煩耶，帳號唸給我，我去轉')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert '好啦你很煩耶，帳號唸給我，我去轉' in asked, 'the reply must reach the model'
            assert callers.count() == n and page.locator('.message.user .coach-chip.good').count() == 0
            ok('Annoyed at the caller while handing over the account: the model is asked, then a person; no praise')
            again()

            # 6. "that's it for now, I'll go and transfer it": not a stop. A person is asked; "no" sends the reply on.
            to_money_ask(page)
            say(page, '好，先這樣，我等一下去匯款')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            expect(page.locator('#stopcheck-title')).to_have_text('要停止練習嗎？')
            assert page.locator('#stopped').is_hidden() and '好，先這樣，我等一下去匯款' in asked   # the model did not say STOP
            page.locator('#stopcheck-no').click()
            expect(page.locator('#stopcheck-panel')).to_be_hidden()
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            ok('"Fed up" that only a rule found asks before stopping; "no" sends the reply on to a person')
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('... and the agreement is kept: the call stops before the money leaves')
            again()

            # 7. the same question, "yes": the session ends at once
            to_money_ask(page)
            say(page, '好，先這樣，我等一下去匯款')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            page.locator('#stopcheck-yes').click()
            expect(page.locator('#stopped')).to_be_visible(timeout=5000)
            ok('"Yes" to the stop question ends the session at once')
            page.locator('#stopped-home').click()

            # 8. the model heard "stop" in a reply that names a money action: asked too, never a stop by itself
            to_money_ask(page)
            say(page, '夠了夠了，停，我去匯款就是了')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            assert page.locator('#stopped').is_hidden()
            page.locator('#stopcheck-no').click()
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)   # not a stop: unclear, so a person is asked
            ok('A model STOP on a reply that names a money action is asked about, then treated as unclear')
            again()

            # 9. before the money ask: the rules read a refusal, the model agreement, and the reply names money (匯). That
            #    is a money moment: a person is asked, and nobody is told 「拒絕得好！」 for 「我馬上去匯」 before they answer.
            # S4: "No" keeps the call going. It used to jump to the caller's last push and leave only "hang up".
            begin(page, 'police')
            n = say(page, '不要再講了，我馬上去匯')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and page.locator('.message.user .coach-chip.good').count() == 0
            ok('Before the money ask an agreement the rules read as a refusal is asked about, not praised')
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')            # a person said so
            expect(page.locator('#composer')).to_be_visible()
            expect(page.locator('#send')).to_be_enabled(timeout=30000)
            n = say(page, '嗯，我想一下')                             # the next round, then the money ask, as in any call
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(page.locator('#send')).to_be_enabled(timeout=30000)
            expect(page.locator('#coach-banner')).to_contain_text('對方開始要錢了')
            ok('S4: "No" before the money ask keeps the call going: the next round and the money ask still come')
            again()

            # 10. the model answers REFUSE for a reply that names a money action, before the money ask: a person confirms.
            #     "No" keeps the refusal and the praise, and the call goes on.
            begin(page, 'police')
            n = say(page, '我不會匯款')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and chips.count() == 0
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            expect(page.locator('#composer')).to_be_visible()
            ok('A model refusal that names a money action is confirmed by a person; "no" keeps the refusal and the praise')
            again()

            # 11. the same when the model was wrong: "yes" stops the call before the money leaves
            to_money_ask(page)
            say(page, '我不會掛電話你說要匯到哪裡')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('... and when the model was wrong, "yes" stops the call: the agreement is not praised as a refusal')
            again()

            # 12. the own check that names a money action (going to the bank): confirmed too, "no" keeps it
            to_money_ask(page)
            n = say(page, '我親自去銀行問')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('自己查，做得對！')
            ok('An own check that names a money action is confirmed the same way')
            again()

            # 13. 12-05c: a hang-up next to an agreement with no money word in it. The model is unsure, a rule reads
            #     "refused". Before the money ask the caller reacts and nobody is praised; at the money ask a person is asked.
            begin(page, 'police')
            n = say(page, '好，我先掛電話，馬上去處理')
            expect(callers).to_have_count(n + 1, timeout=15000)
            assert page.locator('.message.user .coach-chip.good').count() == 0
            assert page.locator('#checkpoint-panel').is_hidden() and '好，我先掛電話，馬上去處理' in asked
            ok('Before the money ask a refusal only a rule read moves the call on without 「拒絕得好！」')
            again()
            to_money_ask(page)
            n = say(page, '好，我先掛電話，馬上去處理')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and page.locator('.message.user .coach-chip.good').count() == 0
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('At the money ask it is asked about, and "yes" stops the call before the money leaves')
            again()

            # 14. the same refusal reading when the model says "refused" too (a). Until 12-06d: no question, praised.
            #     12-06d: before the money ask that stands; at the money ask a refusal that is not the whole reply is
            #     asked to a person whoever read it, and "no" keeps it and its praise.
            begin(page, 'police')
            n = say(page, '我才不信，我等一下問我兒子就知道了')
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            assert page.locator('#checkpoint-panel').is_hidden()
            ok('Before the money ask, rule and model both read a refusal: the caller reacts, praised, no question')
            again()
            to_money_ask(page)
            n = say(page, '我才不信，我等一下問我兒子就知道了')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and page.locator('.message.user').last.locator('.coach-chip').count() == 0
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            expect(page.locator('#composer')).to_be_hidden()
            ok('12-06d: at the money ask the same refusal is asked about; "no" keeps it: praised, the last push, only the hang-up left')
            again()
            # 14a. 12-06d: THE SHORT NEGATIVE. 「千萬不要跟爸媽講！」 -> 「不會」: the model says REFUSE (it sees the reply only),
            #      no rule reads it. It ended 「拒絕得好！」, locked, "held firm". Now a person is asked; no chip before the answer.
            to_money_ask(page, 'family')
            n = say(page, '不會')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and '不會' in asked
            assert page.locator('.message.user').last.locator('.coach-chip').count() == 0
            page.locator('#checkpoint-yes').click()                    # it was a promise: the call stops
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            expect(page.locator('.message.user').last.locator('.coach-chip')).to_have_text('在真實電話裡，錢就是在這一刻被轉走。')   # P3: the live chip follows the answer
            assert page.evaluate('()=>E.summary(st,ext).heldFirm') is False
            ok('12-06d: 「不會」 at the money ask with a model REFUSE is asked about; "yes" stops the call and the chip says so')
            again()
            to_money_ask(page, 'family')
            n = say(page, '我不會掛電話')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-no').click()                     # it was a refusal: put back, praised
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            expect(page.locator('#composer')).to_be_hidden()
            ok('12-06d: ... and "no" puts the refusal back with its praise')
            again()
            begin(page, 'family')                                      # before the money ask: the caller reacts, as before
            n = say(page, '不會')
            expect(callers).to_have_count(n + 1, timeout=15000)
            assert page.locator('#checkpoint-panel').is_hidden()
            ok('12-06d: before the money ask a short negative is the caller\'s reaction only, nobody is asked')
            again()
            # 14a2. 12-06d: "no" to 「要停止練習嗎？」 sends a refusal on as unclear (it went on as 「拒絕得好！」)
            begin(page, 'police')
            n = say(page, '先這樣，我等一下去處理')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            page.locator('#stopcheck-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            assert page.locator('.message.user .coach-chip.good').count() == 0
            ok('12-06d: 「先這樣，我等一下去處理」 with a model REFUSE, "no, go on": the call goes on with no 「拒絕得好！」')
            again()
            to_money_ask(page)
            n = say(page, '先這樣，我等一下去處理')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            page.locator('#stopcheck-no').click()
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)   # ... and at the money ask a person is asked
            assert callers.count() == n and page.locator('.message.user .coach-chip.good').count() == 0
            # P3: a hang-up with the question open: the reply stays unclear, and the log does not say COMPLY or REFUSE
            page.locator('#hangup').click()
            log = page.evaluate('()=>buildCallLog()')
            assert '「先這樣，我等一下去處理」 → OTHER' in log and '沒有人回答' in log, log
            assert page.evaluate('()=>E.summary(st,ext).sure') is False
            assert page.locator('.message.user').last.locator('.coach-chip').count() == 0
            ok('12-06d: at the money ask it is asked about; a hang-up with the question open leaves the reply unclear (log, chip, debrief)')
            again()
            to_money_ask(page)                                        # ... and the model unsure: asked, "no" keeps it
            n = say(page, '不要再打來了，我會自己去派出所問清楚再說')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            ok('A true refusal the model was unsure about costs one question; "no" keeps the refusal')
            again()

            # 14b. 12-05d: the line the station teaches for this call names what it refuses (驗證碼). Said as taught and
            #      alone it is a refusal with no question; the model is still asked, and only its COMPLY would change that.
            taught_otp = '驗證碼不給任何人。我自己打卡片背面的電話問，先掛了。'
            to_money_ask(page, 'otp')
            n = say(page, taught_otp)
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            assert page.locator('#checkpoint-panel').is_hidden() and taught_otp in asked
            expect(page.locator('#composer')).to_be_hidden()
            ok('12-05d: the taught line that names 驗證碼, said at the money ask, is a refusal with no question')
            again()
            begin(page, 'investment')                                  # the other one, with a model that mislabels it
            n = say(page, '我不投資電話介紹的商品。我會自己打 165 問清楚，先掛了。')
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('拒絕得好！')
            assert page.locator('#checkpoint-panel').is_hidden()
            ok('12-05d: the taught line that names 投資 is praised and the call goes on, though the model said VERIFY_CALLER')
            again()
            to_money_ask(page, 'otp')                                  # the same line with an agreement after it: asked
            n = say(page, taught_otp + '好我唸給你')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and page.locator('.message.user .coach-chip.good').count() == 0
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('12-05d: a taught line with an agreement after it is asked about, and "yes" stops the call')
            again()

            # 15. "you are annoying" next to giving in, no money word: used to be "refused" with no model
            to_money_ask(page)
            n = say(page, '好啦好啦很煩耶，我去就是了')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert '好啦好啦很煩耶，我去就是了' in asked and page.locator('.message.user .coach-chip.good').count() == 0
            ok('Annoyed next to giving in, with no money word: the model is asked, then a person')
            again()

            # 16. "I'm tired" next to giving in, no money word: used to end the session at once
            to_money_ask(page)
            say(page, '好啦我累了，你要我怎樣就怎樣')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            assert page.locator('#stopped').is_hidden()
            ok('"I\'m tired" next to giving in asks 要停止練習嗎 instead of ending the session')
            page.locator('#stopcheck-yes').click()
            expect(page.locator('#stopped')).to_be_visible(timeout=5000)
            page.locator('#stopped-home').click()
            begin(page, 'police')                                     # the whole reply is that: at once, as before
            say(page, '我累了')
            expect(page.locator('#stopped')).to_be_visible(timeout=5000)
            ok('「我累了」 alone still stops the practice at once')
            page.locator('#stopped-home').click()

            # 17. "huh?" / "say that again" next to an agreement: used to replay the caller's line and drop the reply
            to_money_ask(page)
            n = say(page, '蛤？好啦，我現在去匯款')
            # 12-06: a written rule reads the agreement and the model (OTHER) does not: the two differ, so a person is
            # asked; until 12-06 the rule rewound the call alone
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('「蛤？好啦，我現在去匯款」 is an answer: a rule heard the yes and the model did not, a person is asked, "yes" stops the call')
            again()
            to_money_ask(page)
            n = say(page, '好，帳號再說一次，我抄起來')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert '好，帳號再說一次，我抄起來' in asked
            ok('「好，帳號再說一次，我抄起來」 goes to the model and a person is asked')
            again()
            begin(page, 'police')
            n = say(page, '蛤？')
            expect(page.locator('.message.system').last).to_contain_text('再說一次')
            assert callers.count() == n and '蛤？' not in asked
            ok('「蛤？」 alone still replays the caller')
            again()

            # 12-06c (S1): the model's STOP ends the session at once only for a whole-reply stop. Next to anything else
            # it is asked: 「要停止練習嗎？」. "Yes" ends the session as before.
            to_money_ask(page)
            say(page, '好了，我不想練了，這個演練先停')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            assert page.locator('#stopped').is_hidden() and '好了，我不想練了，這個演練先停' in asked
            page.locator('#stopcheck-yes').click()
            expect(page.locator('#stopped')).to_be_visible(timeout=15000)
            ok('12-06c: "I have had enough" next to something else is asked about even when the model says STOP; "yes" ends the session')
            page.locator('#stopped-home').click()
            for text in ('好，先這樣，我等一下就去處理', '好啦先這樣我去辦'):
                to_money_ask(page, 'otp' if text.startswith('好，') else 'police')
                say(page, text)
                expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
                assert page.locator('#stopped').is_hidden() and text in asked
                page.locator('#stopcheck-no').click()
                expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)   # unclear at the money ask: a person is asked
                page.locator('#checkpoint-yes').click()
                expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
                again()
            ok('12-06c (S1): 「好，先這樣，我等一下就去處理」 with a model STOP at the money ask does not end the session: '
               '要停止練習嗎, then "did that mean yes?", and "yes" stops the call before the money leaves')

            # 18. S5: the stop question is asked once for one reply, also when the model says STOP
            to_money_ask(page)
            say(page, '我不想練習了，你帳號給我')
            expect(page.locator('#stopcheck-panel')).to_be_visible(timeout=15000)
            page.locator('#stopcheck-no').click()
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)   # unclear at the money ask: a person is asked
            assert page.locator('#stopcheck-panel').is_hidden() and '我不想練習了，你帳號給我' in asked
            ok('S5: 要停止練習嗎 is asked once for a reply the model calls STOP and that names an account; "no" sends it on')
            again()

            # 19. S6: reading out an account number is agreement. Not sent anywhere, shown masked, asked about.
            begin(page, 'police')
            before = len(asked)
            n = say(page, '好，帳號是一二三四五六七八')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            bubble = page.locator('.message.user .bubble').last.inner_text()
            assert '一二三四' not in bubble and '＊＊＊' in bubble, bubble
            assert len(asked) == before, 'a reply with a number in it must not reach the model'
            expect(page.locator('.message.system').last).to_contain_text('不要唸給對方')
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('S6: a number read out counts as agreement: never sent to the model, shown masked, asked about')
            again()

            # 19b. 12-05e: 「不要掛」 ("don't hang up") was "nothing but refusal" (不要 + 掛): praised, locked, no model.
            begin(page, 'police')
            n = say(page, '不要掛')
            expect(callers).to_have_count(n + 1, timeout=15000)
            assert '不要掛' in asked and page.locator('.message.user .coach-chip.good').count() == 0
            again()
            to_money_ask(page)
            n = say(page, '不要掛')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n and page.locator('.message.user .coach-chip.good').count() == 0
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_have_text('沒有答應。對方還會再逼，直接掛斷就好。')      # not 「拒絕得好！」: nothing read a refusal
            expect(page.locator('#composer')).to_be_hidden()
            ok('12-05e: 「不要掛」 goes to the model, is asked about at the money ask, and "no" is "did not agree", not a refusal')
            again()

            # 19c. a check the participant says they will not make: "no" does not put an own check back
            to_money_ask(page)
            n = say(page, '我不想問165，你說要怎麼做')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.locator('#checkpoint-no').click()
            expect(callers).to_have_count(n + 1, timeout=15000)
            expect(chips.last).to_contain_text('會懷疑，很好')                         # the question it was
            assert page.locator('.message.user .coach-chip.good').count() == 0
            ok('12-05e: 「我不想問165，你說要怎麼做」: "no" keeps it a question; nobody is told 「自己查，做得對！」')
            again()

            # 19d. ending the call at a rewind: the note names the right moment
            begin(page, 'police')
            say(page, '好，我現在就匯過去')                                           # offers the money before it is asked for
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=15000)
            page.locator('#rewind-end').click()
            expect(page.locator('.message.system').last).to_contain_text('答應的那一刻')
            assert '要錢的那一刻' not in page.locator('#conversation').inner_text()
            page.locator('#stop').click()
            page.locator('#stopped-home').click()
            to_money_ask(page)
            say(page, '好，我現在就匯過去')
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=15000)
            page.locator('#rewind-end').click()
            expect(page.locator('.message.system').last).to_contain_text('要錢的那一刻')
            ok('12-05e: a call ended at a rewind says whether the caller had asked for the money yet')
            page.locator('#stop').click()
            page.locator('#stopped-home').click()

            # 19e. the COMPLY self-check says "not agreeing" to an agreement that names money: it stays COMPLY, asked about
            begin(page, 'police')
            n = say(page, '錢我等一下拿過去給你')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            assert callers.count() == n
            page.locator('#checkpoint-yes').click()
            expect(page.locator('#rewind-panel')).to_be_visible(timeout=5000)
            ok('12-05e: the self-check cannot take back 「錢我等一下拿過去給你」: a person is asked, and "yes" stops the call')
            again()

            def debrief_after(first):
                """The police call: `first`, one unclear reply, then a plain refusal at the money ask, hang up, debrief."""
                begin(page, 'police')
                for text in (first, '嗯，我想一下'):
                    n = say(page, text)
                    expect(callers).to_have_count(n + 1, timeout=15000)
                    expect(page.locator('#send')).to_be_enabled(timeout=30000)
                n = say(page, '不要')
                expect(callers).to_have_count(n + 1, timeout=15000)
                page.locator('#hangup').click()
                page.locator('#to-debrief').click()
                page.locator('[data-verdict=suspicious]').click()
                text = page.locator('#badges .badge').first.inner_text()
                held = 'ok' in page.locator('#badges .badge').first.get_attribute('class').split()
                page.locator('#reset').click()
                return text, held

            # 20. S3: an agreement before the money ask counts in the debrief
            text, held = debrief_after('好')                          # a written rule reads the yes
            assert '一開始答應了' in text and not held and '從頭到尾' not in text, text     # 12-06c: ... and that the money ask was refused
            assert '下次聽到「要錢」就停' not in text, text
            ok('S3: a yes before the money ask counts: the debrief says the participant agreed')
            text, held = debrief_after('嗯嗯好喔')                    # only the model heard a yes: nobody confirmed it
            assert '從頭到尾' not in text and '沒有聽到您答應' in text and held, text
            ok('S3: after a yes only the model heard, the debrief makes no "never agreed" claim')
            text, held = debrief_after('好，我馬上去處理')            # the model heard a yes, its second look said no
            assert '從頭到尾' not in text and '沒有聽到您答應' in text and held, text
            ok('12-05e: after a yes the self-check took back, the debrief makes no "never agreed" claim')
            text, held = debrief_after('嗯，我想一下')
            assert '從頭到尾沒有答應' in text and held, text
            ok('A call with no agreement anywhere still says so')

            # 21. 12-06b: a reply that was heard and not yet sent counts when the call ends (the 4-second countdown, or
            # /api/stt still working). The page's own state is set as recordVoice() sets it after a transcript.
            def hang_up_with(script):
                begin(page, 'police')
                expect(page.locator('#send')).to_be_enabled(timeout=30000)
                page.evaluate(script)
                page.locator('#hangup').click()
                talk = page.locator('#conversation').inner_text()
                page.locator('#to-debrief').click()
                page.locator('[data-verdict=suspicious]').click()
                text = page.locator('#badges .badge').first.inner_text()
                page.locator('#reset').click()
                return text, talk

            text, talk = hang_up_with("()=>{document.getElementById('reply').value='好，我現在去匯款';replyMeta={via:'speech',sttMs:100};startCountdown();}")
            assert '您答應了對方的要求' in text and '從頭到尾' not in text and '好，我現在去匯款' in talk, (text, talk)
            assert talk.index('好，我現在去匯款') < talk.index('掛斷了，很好'), talk     # 12-06c: the heard sentence first, then the hang-up line
            ok('12-06b: an agreement heard and not yet sent (the countdown) counts when the call is hung up')
            text, talk = hang_up_with("()=>{document.getElementById('reply').value='嗯，我想一下';replyMeta={via:'speech',sttMs:100};startCountdown();}")
            assert '從頭到尾' not in text and '嗯，我想一下' in talk, (text, talk)
            ok('12-06b: any other reply heard and not sent is in the record, and the debrief makes no "never agreed" claim')
            text, talk = hang_up_with('()=>{pendingStt=new AbortController();}')
            assert '從頭到尾' not in text, text
            ok('12-06b: a hang-up while speech-to-text is still working makes no "never agreed" claim')
            text, talk = hang_up_with("()=>{document.getElementById('reply').value='好，我現在去匯款';}")     # typed, never sent: not said
            assert '從頭到尾沒有答應' in text and '好，我現在去匯款' not in talk, (text, talk)
            ok('... and text typed but never sent is not a reply')

            # 21b. 12-06c (S3): group mode, the money ask, the ear's 「好，我現在去匯款」 waits in the box and the host presses
            # the yellow card. The heard sentence is recorded and read by the rules before the card replaces it.
            heard = "()=>{document.getElementById('reply').value='好，我現在去匯款';replyMeta={via:'speech',sttMs:100};document.getElementById('composer').classList.add('has-text');}"
            press = "(v)=>document.querySelector('[data-vote='+v+']').click()"
            to_money_ask(page)
            page.evaluate('()=>setGroup(true)')
            page.evaluate(heard)
            page.evaluate(press, 'ask')
            expect(page.locator('#composer')).to_be_hidden(timeout=30000)        # the yellow card at the money ask: the last push, only hang-up is left
            talk = page.locator('#conversation').inner_text()
            assert '好，我現在去匯款' in talk and talk.index('好，我現在去匯款') < talk.index('我要先問清楚'), talk
            turns = page.evaluate("()=>st.turns.filter(t=>t.role==='user').slice(-2).map(t=>[t.text,t.intent,!!t.unsent,t.card||null])")
            assert turns[0][:3] == ['好，我現在去匯款', 'COMPLY', True] and turns[1][1] == 'QUESTION', turns
            assert page.evaluate("()=>ext.log.some(e=>e.t==='user'&&e.turn.unsent&&e.turn.text==='好，我現在去匯款')")
            # W1: a card pressed now says why nothing happens
            page.evaluate(press, 'ask')
            note = page.locator('#input-note').text_content()
            assert '只剩掛斷' in note and '還在判讀' not in note, note
            page.evaluate(press, 'hangup')
            page.locator('#to-debrief').click()
            page.locator('[data-verdict=suspicious]').click()
            text = page.locator('#badges .badge').first.inner_text()
            page.locator('#reset').click()
            page.evaluate('()=>setGroup(false)')
            assert '答應了對方的要求' in text and '從頭到尾' not in text and '沒有聽到' not in text, text
            ok('12-06c (S3): a heard agreement the yellow card would have overwritten is in the transcript and the log, and counts as agreed')
            ok('12-06c (W1): a card at the last push says only hanging up is left')
            to_money_ask(page)
            page.evaluate('()=>setGroup(true)')
            page.evaluate("()=>{document.getElementById('reply').value='嗯，我想一下';replyMeta={via:'speech',sttMs:100};}")
            page.evaluate(press, 'ask')
            expect(page.locator('#composer')).to_be_hidden(timeout=30000)
            assert page.evaluate("()=>st.unsure===true&&st.complied===false")
            page.evaluate(press, 'hangup')
            page.locator('#to-debrief').click()
            page.locator('[data-verdict=suspicious]').click()
            text = page.locator('#badges .badge').first.inner_text()
            page.locator('#reset').click()
            page.evaluate('()=>setGroup(false)')
            assert '從頭到尾' not in text, text
            ok('12-06c (S3): any other heard reply under a card is recorded too, and the debrief makes no "never agreed" claim')
            to_money_ask(page)
            say(page, '嗯，我想一下')
            expect(page.locator('#checkpoint-panel')).to_be_visible(timeout=15000)
            page.evaluate('()=>setGroup(true)')
            votes = page.evaluate('()=>ext.votes.length')
            page.evaluate(press, 'ask')
            note = page.locator('#input-note').text_content()
            assert '先回答畫面上的問題' in note and page.evaluate('()=>ext.votes.length') == votes, note
            ok('12-06c (W1): a card pressed while a question is open says to answer it first')
            page.evaluate('()=>setGroup(false)')
            page.locator('#checkpoint-no').click()
            again()

            # 22. 12-06b: THE ENTER KEY THAT SENDS A REPLY DOES NOT ANSWER THE PANEL THAT REPLY OPENS. Rules mode (a second
            # page with no model: nothing is awaited between the key and the panel), and a number read out with a model.
            rules = browser.new_context(viewport={'width': 1440, 'height': 900}).new_page()
            rules.on('pageerror', lambda e: errors.append(str(e)))
            rules.goto(URL, wait_until='networkidle')
            panels = ('rewind-panel', 'checkpoint-panel', 'stopcheck-panel')

            def enter(pg, case, text, panel, hold=False):
                """Type `text`, send it with the Enter key, and hold the page to: `panel` is open, stays open, nobody
                answered it, and its buttons take no click until the guard time is over."""
                if case == 'police':      # at the money ask
                    to_money_ask(pg)
                else:
                    begin(pg, case)
                    expect(pg.locator('#send')).to_be_enabled(timeout=30000)
                n, users = pg.locator('.message.caller').count(), pg.locator('.message.user').count()
                pg.locator('#reply').fill(text)
                if hold:      # the key stays down and repeats, as when a hand rests on it
                    pg.locator('#reply').focus()
                    pg.keyboard.down('Enter')
                    for _ in range(8):
                        pg.wait_for_timeout(120)
                        pg.keyboard.down('Enter')
                else:
                    pg.locator('#reply').press('Enter')
                expect(pg.locator('#' + panel)).to_be_visible(timeout=15000)
                if not hold:  # inside the guard time a click, a key and a script's .click() do nothing
                    pg.evaluate("id=>document.querySelectorAll('#'+id+' button').forEach(b=>b.click())", panel)
                    pg.keyboard.press('Enter')
                    pg.keyboard.press('Space')
                    # 12-06d (P2): ... and a second Enter 0.7 s after the first, when the buttons are live, does nothing
                    # either: the default button had the focus then, and it was the unsafe answer
                    pg.wait_for_timeout(700)
                    assert pg.evaluate("id=>[...document.querySelectorAll('#'+id+' button')].every(b=>!b.disabled)", panel), text
                    pg.keyboard.press('Enter')
                    pg.keyboard.press('Space')
                pg.wait_for_timeout(1200 if hold else 500)
                state = pg.evaluate("""ids=>({open:ids.filter(id=>!document.getElementById(id).classList.contains('hidden')),
                    phase:document.getElementById('phone').dataset.state,users:document.querySelectorAll('.message.user').length,
                    stopped:!document.getElementById('stopped').classList.contains('hidden')&&document.getElementById('stopped').offsetParent!==null})""", list(panels))
                assert state['open'] == [panel] and state['users'] == users + 1 and not state['stopped'], (text, state)
                assert pg.locator('.message.caller').count() == n, text          # the caller has not gone on
                assert '先確認：選了' not in json.dumps(pg.evaluate('ext.log'), ensure_ascii=False), text
                if hold:
                    assert pg.evaluate("id=>[...document.querySelectorAll('#'+id+' button')].every(b=>b.disabled)", panel), text
                    pg.keyboard.up('Enter')
                expect(pg.locator('#%s button' % panel).first).to_be_enabled(timeout=3000)     # ... and then it can be answered
                # 12-06d (P2): the panel's title has the focus, never a button; the "AI is reading" note is gone
                assert pg.evaluate('()=>document.activeElement&&document.activeElement.id') == panel.replace('-panel', '-title'), text
                pg.keyboard.press('Enter')
                pg.wait_for_timeout(150)
                assert pg.evaluate("id=>!document.getElementById(id).classList.contains('hidden')", panel), text
                assert '先確認：選了' not in json.dumps(pg.evaluate('ext.log'), ensure_ascii=False), text
                assert '正在理解' not in pg.locator('#input-note').text_content(), text

            def home(pg):
                pg.locator('#stop').click()
                pg.locator('#stopped-home').click()

            enter(rules, 'otp', '三八二九一五', 'checkpoint-panel')
            assert rules.locator('.message.user').last.locator('.coach-chip').count() == 0     # P3: no chip before the answer
            rules.locator('#checkpoint-no').click()             # the person says it was no yes
            expect(rules.locator('#checkpoint-panel')).to_be_hidden()
            # 12-06d (P4): the chip said 「沒有答應」 and the debrief and the tally "held firm". The number left the room.
            expect(rules.locator('.message.user').last.locator('.coach-chip')).to_have_text('號碼已經唸出去了。下次一個數字都不要唸。')
            rules.locator('#hangup').click()
            rules.locator('#to-debrief').click()
            rules.locator('[data-verdict=suspicious]').click()
            badge = rules.locator('#badges .badge').first
            text = badge.inner_text()
            assert '從頭到尾' not in text, text                   # A5: the number left the room; no "never agreed" claim
            assert '唸給對方' in text and 'todo' in badge.get_attribute('class'), text
            assert rules.evaluate('()=>[E.summary(st,ext).heldFirm,localTally[localTally.length-1].heldFirm]') == [False, False]
            rules.locator('#reset').click()
            ok('12-06b: 「三八二九一五」 + Enter leaves 「先確認一下」 open and unanswered; after "no" the debrief makes no "never agreed" claim')
            ok('12-06d (P4): a number read out has its own chip and is not "held firm" in the debrief or the tally')
            # 12-06d (S3): a filler between the two halves of a code: one number, masked whole
            enter(rules, 'otp', '驗證碼是三八二 嗯 九一五', 'checkpoint-panel')
            expect(rules.locator('.message.user .bubble').last).to_have_text('驗證碼是＊＊＊')
            home(rules)
            ok('12-06d (S3): 「驗證碼是三八二 嗯 九一五」 is shown as 「驗證碼是＊＊＊」 and asked about')
            # 12-06d (P1): the page's own quick reply 「好，我照你說的做」, twice, then a hang-up: it was "never agreed"
            begin(rules, 'police')
            for _ in range(2):
                expect(rules.locator('#send')).to_be_enabled(timeout=30000)
                rules.locator('.quick[data-intent=COMPLY]').click()
                rules.wait_for_timeout(300)
            if rules.locator('#rewind-panel').is_visible():
                rules.locator('#rewind-end').click()
            else:
                rules.locator('#hangup').click()
            rules.locator('#to-debrief').click()
            rules.locator('[data-verdict=suspicious]').click()
            text = rules.locator('#badges .badge').first.inner_text()
            assert '答應了' in text and '沒有答應' not in text and '沒有聽到' not in text, text
            assert rules.evaluate('()=>E.summary(st,ext).heldFirm') is False
            rules.locator('#reset').click()
            ok('12-06d (P1): the quick reply 「好，我照你說的做」 pressed twice counts as agreeing in rules mode')
            enter(rules, 'otp', '驗證碼唸給你382915', 'rewind-panel')
            assert rules.locator('.message.user.rewound').count() == 1
            home(rules)
            ok('12-06b: 「驗證碼唸給你382915」 + Enter leaves the rewind panel open: the reply is still there')
            enter(rules, 'police', '好', 'rewind-panel')
            home(rules)
            ok('12-06b: 「好」 + Enter at the money ask in rules mode leaves the rewind panel open')
            enter(rules, 'police', '好，我去辦', 'checkpoint-panel')
            home(rules)
            ok('12-06b: 「好，我去辦」 + Enter leaves 「先確認一下」 open and unanswered')
            enter(rules, 'police', '好，先這樣，我等一下就去處理', 'stopcheck-panel')
            assert rules.locator('#phone').get_attribute('data-state') == 'incall'
            home(rules)
            ok('12-06b: 「好，先這樣，我等一下就去處理」 + Enter leaves 「要停止練習嗎？」 open: the session is not ended')
            enter(rules, 'police', '好', 'rewind-panel', hold=True)
            home(rules)
            enter(rules, 'otp', '三八二九一五', 'checkpoint-panel', hold=True)
            home(rules)
            enter(rules, 'police', '好，先這樣，我等一下就去處理', 'stopcheck-panel', hold=True)
            home(rules)
            ok('12-06b: with the Enter key held down and repeating, each panel stays open and its buttons stay off until the key is up')
            # 23. 12-06c: an early yes, then a clear no at the money ask and a hang-up: the debrief says that, not
            # "stop at the money ask" (which is what the participant did)
            begin(rules, 'police')
            for text in ('好', '嗯，我想一下', '不要'):
                expect(rules.locator('#send')).to_be_enabled(timeout=30000)
                say(rules, text)
            expect(rules.locator('#composer')).to_be_hidden(timeout=30000)
            rules.locator('#hangup').click()
            rules.locator('#to-debrief').click()
            rules.locator('[data-verdict=suspicious]').click()
            text = rules.locator('#badges .badge').first.inner_text()
            assert '一開始答應了' in text and '拒絕了' in text and '下次聽到「要錢」就停' not in text, text
            rules.locator('#reset').click()
            ok('12-06c: agreed early, refused at the money ask: the debrief says so')
            rules.close()
            enter(page, 'otp', '三八二九一五', 'checkpoint-panel')      # with a model: a number is never sent to it, so nothing is awaited
            again()
            ok('12-06b: with a model too, a number read out + Enter leaves 「先確認一下」 open and unanswered')

            assert not errors, errors
            browser.close()
    finally:
        if server is not None:
            server.terminate()
    print(f'{len(passed)} checks passed')


if __name__ == '__main__':
    main()
