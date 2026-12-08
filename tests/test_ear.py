"""The host's Mandarin ear: server.py --ear paraformer sends zh speech to Paraformer on the host CPU and keeps
English speech and every classifier call on the backend (CPU or UGen300). Stubs only; no model is loaded.
Run: python tests/test_ear.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
from backends.cpu import EarSwitch  # noqa: E402


class Backend:
    stt_model = 'Whisper-Small · HEF'
    device = 'ASUS UGen300 · Hailo-10H'

    def __init__(self):
        self.calls = []

    def transcribe_samples(self, samples, language='zh', prompt=True):
        self.calls.append(('stt', language))
        return {'text': 'hello', 'stt_engine': 'hailo'}

    def intent(self, text):
        self.calls.append(('intent', text))
        return {'intent': 'REFUSE'}


class Ear:
    stt_model = 'Paraformer-zh · int8 (host)'

    def __init__(self):
        self.calls = []

    def transcribe_samples(self, samples, language='zh'):
        self.calls.append(language)
        return {'text': '我不要', 'stt_engine': 'paraformer'}


class EarSwitchTest(unittest.TestCase):
    def setUp(self):
        self.be, self.ear = Backend(), Ear()
        self.station = EarSwitch(self.be, self.ear)

    def test_a_health_error_is_said_not_swallowed(self):
        # 12-06c: both parts of EarSwitch.health() swallowed their errors
        def broken():
            raise RuntimeError('health broke')
        self.be.health = broken
        self.ear.health = lambda: {'ear': 'ok'}
        self.assertEqual(self.station.health(), {'health_error': 'RuntimeError: health broke', 'ear': 'ok'})
        self.be.health = lambda: {'backend': 'x'}
        self.ear.health = broken
        self.assertEqual(self.station.health(), {'backend': 'x', 'ear_health_error': 'RuntimeError: health broke'})

    def test_mandarin_goes_to_the_host_ear(self):
        self.assertEqual(self.station.transcribe_samples([0.0], 'zh')['stt_engine'], 'paraformer')
        self.assertEqual(self.ear.calls, ['zh'])
        self.assertEqual(self.be.calls, [])

    def test_english_and_the_classifier_stay_on_the_backend(self):
        self.assertEqual(self.station.transcribe_samples([0.0], 'en')['stt_engine'], 'hailo')
        self.assertEqual(self.station.intent('我不要')['intent'], 'REFUSE')
        self.assertEqual(self.be.calls, [('stt', 'en'), ('intent', '我不要')])
        self.assertEqual(self.ear.calls, [])

    def test_the_station_reports_both_ears(self):
        self.assertIn('Paraformer', self.station.stt_model)
        self.assertIn('Whisper-Small', self.station.stt_model)
        self.assertEqual(self.station.device, 'ASUS UGen300 · Hailo-10H')  # everything else passes through

class ModelDirTest(unittest.TestCase):
    """SETUP used to leave dolphin-small.tar.bz2 next to the unpacked folder; the archive matched the same pattern
    and came first, so Dolphin-small never loaded."""

    def test_an_archive_next_to_the_folder_is_not_taken_for_the_model(self):
        import tempfile
        from backends.cpu import model_dir
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'dolphin-small.tar.bz2').write_bytes(b'not a folder')
            folder = base / 'sherpa-onnx-dolphin-small-ctc-multi-lang-int8-2025-04-02'
            folder.mkdir()
            self.assertEqual(model_dir(base, '*dolphin-small*'), folder)

    def test_no_folder_is_an_error_the_kit_can_report(self):
        import tempfile
        from backends.cpu import model_dir
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'dolphin-small.tar.bz2').write_bytes(b'not a folder')
            with self.assertRaises(FileNotFoundError):
                model_dir(tmp, '*dolphin-small*')


class CpuKitTest(unittest.TestCase):
    def test_the_cpu_only_kit_hears_mandarin_with_paraformer_when_installed(self):
        import backends
        import backends.cpu as cpu
        import os
        saved = cpu.CpuBackend, cpu.ParaformerStt, cpu.SherpaEar, os.environ.get('ROBINSAVE_EAR')
        cpu.CpuBackend = lambda **kw: Backend()
        cpu.ParaformerStt = lambda threads=2: Ear()
        cpu.SherpaEar = lambda kind, threads=2: Ear()  # stub: no Dolphin model is loaded in tests
        os.environ.pop('ROBINSAVE_EAR', None)  # the default: Paraformer, then Dolphin when it hears nothing
        try:
            kit = backends.cpu_kit(threads=2)
        finally:
            cpu.CpuBackend, cpu.ParaformerStt, cpu.SherpaEar = saved[:3]
            if saved[3] is not None:
                os.environ['ROBINSAVE_EAR'] = saved[3]
        model = Path(__file__).resolve().parents[1] / 'models' / 'paraformer' / 'model.int8.onnx'
        if model.exists():
            self.assertIsInstance(kit, EarSwitch)
            self.assertEqual(kit.transcribe_samples([0.0], 'zh')['stt_engine'], 'paraformer')
        else:
            self.assertIsInstance(kit, Backend)


class FallbackEarTest(unittest.TestCase):
    """Paraformer first; Dolphin's text only when Paraformer's is empty or labelled OTHER; the label is reused."""

    class Hears:
        def __init__(self, text, fail=False):
            self.text, self.fail, self.calls = text, fail, 0
            self.stt_model = 'ear'

        def transcribe_samples(self, samples, language='zh'):
            self.calls += 1
            if self.fail:
                raise RuntimeError('ear down')
            return {'text': self.text, 'stt_engine': 'x'}

    def make(self, first, second, labels):
        from backends.cpu import FallbackEar
        be = Backend()
        be.intent = lambda text: (be.calls.append(('intent', text)), {'intent': labels.get(text, 'OTHER')})[1]
        return be, EarSwitch(be, FallbackEar(self.Hears(first), self.Hears(second), be.intent))

    def test_clear_mandarin_keeps_the_first_ear_and_labels_once(self):
        be, st = self.make('我不要', '灌面豆漿', {'我不要': 'REFUSE'})
        out = st.transcribe_samples([0.0], 'zh')
        self.assertEqual((out['text'], out['ear_used']), ('我不要', 'first'))
        self.assertEqual(st.intent('我不要')['intent'], 'REFUSE')
        self.assertEqual([c for c in be.calls if c[0] == 'intent'], [('intent', '我不要')])  # cached: no second call

    def test_nonsense_goes_to_the_taiwanese_ear(self):
        be, st = self.make('利史線', '我毋免多謝', {'我毋免多謝': 'REFUSE'})
        out = st.transcribe_samples([0.0], 'zh')
        self.assertEqual((out['text'], out['ear_used'], out['first_text']), ('我毋免多謝', 'second', '利史線'))
        self.assertEqual(st.intent('我毋免多謝')['intent'], 'REFUSE')

    def test_a_refusal_only_a_rule_read_is_not_nonsense(self):
        # 12-05c: the label is the model's OTHER, the rules' reading comes with it (rule_label): the first ear's text stays
        from backends.cpu import FallbackEar
        be = Backend()
        be.intent = lambda text: {'intent': 'OTHER', 'rule_label': 'VERIFY_INDEPENDENT'}
        st = EarSwitch(be, FallbackEar(self.Hears('我直接去我們這邊的派出所問'), self.Hears('灌面豆漿'), be.intent))
        out = st.transcribe_samples([0.0], 'zh')
        self.assertEqual((out['text'], out['ear_used']), ('我直接去我們這邊的派出所問', 'first'))

    def test_empty_first_ear_uses_the_second(self):
        be, st = self.make('', '你是誰', {'你是誰': 'QUESTION'})
        self.assertEqual(st.transcribe_samples([0.0], 'zh')['text'], '你是誰')

    def test_second_ear_failing_keeps_the_first(self):
        from backends.cpu import FallbackEar
        be = Backend()
        be.intent = lambda text: {'intent': 'OTHER'}
        st = EarSwitch(be, FallbackEar(self.Hears('嗯'), self.Hears('', fail=True), be.intent))
        out = st.transcribe_samples([0.0], 'zh')
        self.assertEqual((out['text'], out['ear_used']), ('嗯', 'first'))
        self.assertIn('ear down', out['second_error'])

    def test_a_different_text_is_labelled_again(self):
        be, st = self.make('我不要', 'x', {'我不要': 'REFUSE', '我要': 'COMPLY'})
        st.transcribe_samples([0.0], 'zh')
        self.assertEqual(st.intent('我要')['intent'], 'COMPLY')  # the volunteer edited the text: no stale label

    def test_a_transcript_with_a_number_is_not_labelled(self):
        # 12-05: speech-to-text writes digits as characters; such a transcript is handed back, never classified
        for heard in ('我的電話是零九一二三四五六七八', '帳號 0123-456-789 給你'):
            be, st = self.make(heard, '我毋免', {heard: 'COMPLY', '我毋免': 'REFUSE'})
            out = st.transcribe_samples([0.0], 'zh')
            self.assertEqual((out['text'], out['ear_used']), (heard, 'first'))
            self.assertEqual([c for c in be.calls if c[0] == 'intent'], [], heard)
            self.assertEqual(st.ear.counts['not_labelled_identifier'], 1)


@needs.installed('numpy')
class TaiwaneseEarTest(unittest.TestCase):
    """backends/tw_ear.py without its models: the repetition penalty, and the flag for a reply that was cut."""

    def test_the_penalty_makes_a_recent_token_less_likely_whatever_its_sign(self):
        import numpy as np
        from backends.tw_ear import penalise
        logits = np.array([3.0, -3.0, 6.0, -6.0, 9.0, -9.0, 1.0, -1.0])
        got = penalise(logits.copy(), [0, 1, 1, 6, 7])
        np.testing.assert_allclose(got, [2.0, -4.5, 6.0, -6.0, 9.0, -9.0, 1 / 1.5, -1.5])
        self.assertTrue(all(got[t] < logits[t] for t in (0, 1, 6, 7)))  # dividing a negative logit used to raise it
        kept = penalise(np.array([0.0] * 11 + [5.0, 0.0, -5.0]), [11, 13])
        self.assertEqual((kept[11], kept[13]), (5.0, -5.0))             # , and . are never penalised

    def ear(self, seconds_window=10, cut_tokens=False):
        import numpy as np
        from backends.tw_ear import TwEar
        ear = TwEar.__new__(TwEar)

        class Mel:
            n = seconds_window * 16000

            def __call__(self, a):
                return np.zeros((80, 10), np.float32)

        class Dec:
            cut = cut_tokens

            def __call__(self, enc, prefix):
                return [1, 2, 3], [0.9, 0.8, 0.7]

        class Vocab:
            def decode(self, ids):
                return '我不要'
        ear.mel, ear.dec, ear.vocab, ear.enc, ear.prefix, ear.where, ear.win = Mel(), Dec(), Vocab(), (lambda m: m), [0], 'stub', seconds_window
        return ear

    def speech(self, seconds):
        import numpy as np
        return (0.2 * np.random.default_rng(3).standard_normal(int(seconds * 16000))).astype(np.float32)

    def test_a_reply_inside_the_window_is_not_cut(self):
        out = self.ear().transcribe(self.speech(3))
        self.assertEqual((out['text'], out['cut'], out['tokens']), ('我不要', None, 3))

    def test_a_reply_longer_than_the_window_or_than_40_tokens_says_so(self):
        self.assertEqual(self.ear().transcribe(self.speech(12))['cut'], 'audio')
        self.assertEqual(self.ear(cut_tokens=True).transcribe(self.speech(3))['cut'], 'tokens')
        self.assertEqual(self.ear(cut_tokens=True).transcribe(self.speech(12))['cut'], 'audio+tokens')
        self.assertIsNone(self.ear().transcribe(self.speech(0.01))['cut'])  # nothing heard: nothing cut


if __name__ == '__main__':
    unittest.main(verbosity=2)
