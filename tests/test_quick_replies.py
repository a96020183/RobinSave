"""The page's own quick-reply buttons, read by the written rules alone (rules mode: no model runs).

12-06d (a ninth review): the Chinese button 「好，我照你說的做」 was OTHER in rules mode (the COMPLY rule listed only the
English form), so pressing it twice and hanging up ended "never agreed", heldFirm true. And the English button "I'll
call 165 myself" was OTHER where the Chinese one is the participant's own check.

A quick-reply button sends its text like any typed reply (prototype/app.js: `$('reply').value=b.textContent; send()`),
so the label is the rules' reading of that text. Each button in prototype/index.html names the label it stands for
(data-intent); this file holds every button, in both languages, to it: in backends/common.py and in
prototype/engine.js, and in what the page then does at the money ask. The texts of the two vote cards that send a
reply (app.js VOTES) and the two examples in the reply box are held to the same labels.
Run: python -m unittest tests.test_quick_replies   (needs node)
"""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from backends.common import holds_alone, judge, person_at_ask  # noqa: E402
import needs  # noqa: E402
from test_rules_parity import node  # noqa: E402

BUTTON = re.compile(r'<button class="quick" data-intent="([A-Z_]+)" data-zh="([^"]+)" data-en="([^"]+)">')
RESIST = ('REFUSE', 'VERIFY_INDEPENDENT')
BODY = """
function atAsk(caseId) {
  const s = E.newState(caseId, 8), c = E.cases[caseId];
  s.turns.push({role: 'caller', key: 'opening', flags: c.lines.opening.flags});
  for (let i = 0; i < 8 && s.stage < 3; i++) { const r = E.respond(s, 'OTHER', '嗯'); s.turns.push({role: 'caller', key: r.key, flags: r.line.flags}); }
  return s;
}
const scams = Object.values(E.cases).filter(c => c.truth === 'suspicious').map(c => c.id);
console.log(JSON.stringify(input.map(t => { const v = E.judge(t, null);
  return {v, holds: E.holdsAlone(t), cases: scams.map(id => {
    const s = atAsk(id), a = E.act(s, t, v);
    // the same button pressed twice from the start of the call, then a hang-up
    const twice = E.newState(id, 8); twice.turns.push({role: 'caller', key: 'opening', flags: E.cases[id].lines.opening.flags});
    const steps = [0, 1].map(() => { const r = E.act(twice, t, E.judge(t, null));
      if (r.line) twice.turns.push({role: 'caller', key: r.key, flags: r.line.flags});
      if (r.action === 'rewind') twice.complied = true;        // what the page's rewind panel does (showRewind)
      return r.action; });
    return {id, action: a.action, locked: !!a.locked, coach: a.coach[0], steps, held: E.summary(twice, {hungUp: true}).heldFirm, sure: E.summary(twice, {hungUp: true}).sure};
  })}; })));
"""


def buttons():
    html = (ROOT / 'prototype' / 'index.html').read_text(encoding='utf-8')
    found = BUTTON.findall(html)
    assert len(found) == html.count('class="quick"'), 'a quick-reply button without data-intent, data-zh or data-en'
    return found


@unittest.skipUnless(needs.node(), 'node is not installed')
class QuickReplies(unittest.TestCase):
    def test_the_page_has_one_button_for_each_of_the_four_answers(self):
        self.assertEqual(sorted(intent for intent, _, _ in buttons()), ['COMPLY', 'QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT'])
        app = (ROOT / 'prototype' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("$('reply').value=b.textContent;replyMeta={via:'quick'};send();", app)     # a button sends its text, no label

    def test_every_button_is_read_as_its_label_in_rules_mode_in_both_languages(self):
        rows = [(intent, text) for intent, zh, en in buttons() for text in (zh, en.replace('&#39;', "'"))]
        got = node(BODY, [text for _, text in rows])
        for (intent, text), js in zip(rows, got):
            mine = judge(text, None)
            self.assertEqual(mine['intent'], intent, text)                                # backends/common.py
            self.assertEqual((js['v']['intent'], js['v']['rule']), (intent, True), text)   # prototype/engine.js: the same, by a rule
            self.assertTrue(mine['guard_applied'], text)
            self.assertEqual(js['holds'], holds_alone(text), text)
            if intent in RESIST:        # the two that refuse are whole replies: at the money ask they hold with nobody asked
                self.assertTrue(holds_alone(text), text)
                self.assertFalse(person_at_ask(text, mine), text)
                for raw in ('OTHER', 'QUESTION', 'REFUSE', 'VERIFY_INDEPENDENT', 'VERIFY_CALLER'):   # ... whatever a model would say
                    self.assertEqual(judge(text, raw), {'intent': intent, 'guard_applied': True}, (text, raw))
            for case in js['cases']:
                where = (text, case['id'])
                if intent in RESIST:
                    self.assertEqual((case['action'], case['locked'], case['coach']), ('line', True, 'good'), where)
                    self.assertTrue(case['held'], where)
                elif intent == 'COMPLY':
                    self.assertEqual(case['action'], 'rewind', where)                    # the call stops before the money leaves
                    self.assertFalse(case['held'], where)                                # pressed twice, then a hang-up: agreed
                else:
                    self.assertEqual(case['action'], 'checkpoint', where)                # a question at the money ask: a person is asked
                    self.assertTrue(case['held'], where)

    def test_the_card_texts_and_the_examples_in_the_reply_box(self):
        app = (ROOT / 'prototype' / 'app.js').read_text(encoding='utf-8')
        m = re.search(r"const VOTES=\{ask:\['([^']+)','([^']+)'\],comply:\['([^']+)','((?:[^'\\]|\\.)+)'\]\};", app)
        self.assertTrue(m, 'app.js VOTES')
        ask_zh, ask_en, comply_zh, comply_en = (s.replace("\\'", "'") for s in m.groups())
        for text in (ask_zh, ask_en):
            self.assertEqual(judge(text, None)['intent'], 'QUESTION', text)
        for text in (comply_zh, comply_en):
            self.assertEqual(judge(text, None), {'intent': 'COMPLY', 'guard_applied': True}, text)
        m = re.search(r"\$\('reply'\)\.placeholder=tr\('例如：「([^」]+)」「([^」]+)」','e\.g\. \"([^\"]+)\" or \"((?:[^\"\\]|\\.)+)\"'\)", app)
        self.assertTrue(m, 'the placeholder of the reply box')
        who_zh, check_zh, who_en, check_en = (s.replace("\\'", "'") for s in m.groups())
        for text in (who_zh, who_en):
            self.assertEqual(judge(text, None)['intent'], 'QUESTION', text)
        for text in (check_zh, check_en):
            self.assertEqual(judge(text, None), {'intent': 'VERIFY_INDEPENDENT', 'guard_applied': True}, text)
        got = node('console.log(JSON.stringify(input.map(t => E.judge(t, null).intent)))', [ask_zh, ask_en, comply_zh, comply_en, who_zh, who_en, check_zh, check_en])
        self.assertEqual(got, ['QUESTION', 'QUESTION', 'COMPLY', 'COMPLY', 'QUESTION', 'QUESTION', 'VERIFY_INDEPENDENT', 'VERIFY_INDEPENDENT'])

    def test_do_as_told_in_other_words_and_what_is_not_that(self):
        yes = ['好，我照你說的做', '我照你說的做', '照你說的做', '好，聽你的', '聽你的', '我都聽您的', '好，我配合', '配合', '我會配合', '好，照辦', '照辦',
               '好啦照做', '我照您講的去辦', '沒問題，我配合', "OK, I'll do what you say", "I'll do as you say", 'i will do what you tell me']
        no = ['我不配合', '我才不聽你的', '我不會照你說的做', '憑什麼聽你的', '要我配合什麼？', '配合什麼', '我為什麼要配合', '幹嘛聽你的', '我沒有要配合',
              '如果我不配合呢', '要我照你說的做，先告訴我你是誰', '聽你的才怪', "I won't do what you say", '別想要我配合',
              '麻煩你配合一下，告訴我你的員編', '請你們配合一點', '你要配合我才對']
        got = node('console.log(JSON.stringify(input.map(t => [E.reading(t), E.judge(t, null).intent])))', yes + no)
        for text, (read, intent) in zip(yes + no, got):
            mine = judge(text, None)
            self.assertEqual(intent, mine['intent'], text)                               # the two copies
            self.assertEqual(mine['intent'] == 'COMPLY', text in yes, (text, mine))
            self.assertEqual(read == 'COMPLY', text in yes, text)


if __name__ == '__main__':
    unittest.main()
