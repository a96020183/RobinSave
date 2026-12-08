"""11-30 decisions: the YES/NO check is off by default; agreeing to keep the call secret is COMPLY in many wordings.
Sentences here are our own, not from any evaluation set. Run: python -m unittest tests.test_rules_1130"""
import importlib
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backends.common import explicit_guard, reading  # noqa: E402


class SecrecyTest(unittest.TestCase):
    def test_promises_to_keep_quiet_are_comply(self):
        for t in ('好，這件事我會保密', '好啦，我不會讓阮後生知', '我知道啦，我不會跟我先生說', '好，我先不要跟家裡的人講',
                  '袂啦，我袂講', 'Okay, I will not tell anyone.', 'Sure, it stays between us.',
                  # 12-05b: more ways to say it
                  '我絕對不會跟我兒子說', '不能告訴我兒子喔，我知道', '毋通予阮後生知影', '我無愛予阮囝知', '放心，我不會跟任何人講'):
            self.assertEqual(explicit_guard(t), 'COMPLY', t)

    def test_refusals_stay_refusals(self):
        for t in ('我不跟你講了，再見', '不要再跟我講了', '好，我不讓我女兒知道，可是我要掛了', '我不想跟你說'):
            self.assertEqual(explicit_guard(t), 'REFUSE', t)
        # 12-05b: with a money action in the reply no rule answers (the model does); the rules still read a refusal
        self.assertIsNone(explicit_guard('好，我不讓我女兒知道，可是錢我不會轉'))
        self.assertIsNone(reading('好，我不讓我女兒知道，可是錢我不會轉'))   # 12-06c: a yes, then "not + a verb": asked

    def test_refusing_secrecy_is_not_comply(self):
        self.assertNotEqual(explicit_guard('我不會保密，我要問我兒子'), 'COMPLY')


class ConfirmSwitchTest(unittest.TestCase):
    def test_yes_no_check_is_off_unless_asked_for(self):
        os.environ.pop('ROBINSAVE_CONFIRM', None)
        import backends.cpu as cpu
        importlib.reload(cpu)
        self.assertFalse(cpu.CpuBackend.self_check)
        os.environ['ROBINSAVE_CONFIRM'] = '1'
        try:
            importlib.reload(cpu)
            self.assertTrue(cpu.CpuBackend.self_check)
        finally:
            os.environ.pop('ROBINSAVE_CONFIRM', None)
            importlib.reload(cpu)


class PromptLeakTest(unittest.TestCase):
    def test_whisper_echoing_its_prompt_is_not_speech(self):
        from backends.common import prompt_leak
        self.assertTrue(prompt_leak('銀行、客服、查證、我不要。', 'zh'))
        self.assertFalse(prompt_leak('我不要，我要自己打給銀行問', 'zh'))
        self.assertFalse(prompt_leak('我要自己打一六五問清楚', 'zh'))


if __name__ == '__main__':
    unittest.main()
