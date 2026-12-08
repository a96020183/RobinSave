"""Dolphin-base on the UGen300: the host side of backends/dolphin_hef.py, checked against what the desktop emulator ran
(12-04, chip-vs-emulator audit). No hardware.

1. Features: av decode -> trim_silence -> kaldi fbank -> (x - mean) * invstd -> silence-row padding, packed NHWC
   (80, 1027, 1), must match the desktop emulator's input (planb/q2/feats.py, golden summary in
   tests/dolphin_feats_golden.json). Skipped without kaldi_native_fbank / av.
2. transcribe(): the buffer handed to the chip is exactly those features in NHWC order, float32, contiguous; the output
   is read back as (frames, vocab), greedy CTC collapses repeats and blanks, the script mask picks the best allowed token.
Run: python -m unittest tests.test_dolphin_hef_host
"""
import importlib.util
import json
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
needs.packages('numpy')   # skipped, with the reason, in a Python that has no AI packages
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backends import dolphin_hef  # noqa: E402
from backends.dolphin_hef import Fbank, HefDolphin, trim_silence  # noqa: E402

GOLDEN = json.loads((Path(__file__).resolve().parent / 'dolphin_feats_golden.json').read_text(encoding='utf-8'))
PACK_CFG = ROOT / 'planb_hef' / 'dolphin_base_q0' / 'pack.json'  # same frames, mean/invstd, silence row as q2 (12-04 check)
HAVE_FEATS = all(importlib.util.find_spec(m) for m in ('kaldi_native_fbank', 'av'))


def clip_path(k):
    return ROOT / ('planb_hef/taigi_check' if k.endswith('_tw') else 'evaluation/clips') / f'{k}.wav'


@unittest.skipUnless(HAVE_FEATS and PACK_CFG.exists(), 'needs kaldi_native_fbank, av and planb_hef/dolphin_base_q0/pack.json')
class FeaturesMatchEmulator(unittest.TestCase):
    def test_golden_clips(self):
        from backends.common import decode_audio
        cfg = json.loads(PACK_CFG.read_text(encoding='utf-8'))
        fb = Fbank(cfg)
        for k, g in GOLDEN['clips'].items():
            with self.subTest(clip=k):
                x, n = fb(trim_silence(decode_audio(clip_path(k).read_bytes())))
                self.assertEqual(x.shape, (cfg['frames'], 80))
                self.assertLess(n, cfg['frames'])
                nhwc = x.T.reshape(80, cfg['frames'], 1)
                # Windows and Linux kaldi fbank differ by <= 3.4e-4 per value (1% of the chip's 0.031 input step)
                np.testing.assert_allclose(nhwc[:, :, 0].mean(1), g['band_mean'], atol=1e-4)
                np.testing.assert_allclose(nhwc[:, :, 0].mean(0), g['frame_mean'], atol=1e-4)


class FakeBuf:
    def __init__(self, arr=None):
        self.arr = arr

    def set_buffer(self, a):
        self.arr = a

    def get_buffer(self):
        return self.arr


class FakeBindings:
    def __init__(self, outs):
        self.inp, self.outs = FakeBuf(), {n: FakeBuf(a) for n, a in outs.items()}

    def input(self):
        return self.inp

    def output(self, n):
        return self.outs[n]


class FakeConfigured:
    def __init__(self, logits):
        self.logits, self.seen = logits, None

    def create_bindings(self, output_buffers):
        self.b = FakeBindings(output_buffers)
        return self.b

    def run(self, bindings, timeout_ms):
        self.seen = bindings[0].input().get_buffer().copy()
        bindings[0].output('dolphin_base/conv106').get_buffer()[...] = self.logits


class Shape:
    def __init__(self, shape):
        self.shape = shape


class FakeModel:
    def __init__(self, frames, out_shape):
        self._in, self._out = Shape((80, frames, 1)), Shape(out_shape)

    def input(self, n=None):
        return self._in

    def output(self, n=None):
        return self._out


class StubFbank:
    frames = 12

    def __call__(self, samples):
        x = np.arange(self.frames * 80, dtype=np.float32).reshape(self.frames, 80) / 100
        return x, 9


class TranscribeHostSide(unittest.TestCase):
    def make(self, logits, tokens, mask_on=True):
        w = object.__new__(HefDolphin)
        w.fb, w.tokens, w.mask_on, w.device_lock = StubFbank(), tokens, mask_on, None
        w.allowed = np.array([i == 0 or dolphin_hef.allowed_token(t) for i, t in enumerate(tokens)])
        w.outs = ['dolphin_base/conv106']
        w.m = FakeModel(StubFbank.frames, (1, logits.shape[0], logits.shape[1]))
        w.c = FakeConfigured(logits[None])
        return w

    def test_chip_input_is_nhwc_float32_of_the_features(self):
        tokens = ['<blk>', '我', '要']
        logits = np.zeros((3, 3), np.float32)
        w = self.make(logits, tokens)
        w.transcribe(np.zeros(1600, np.float32))
        x, _ = StubFbank()(None)
        self.assertEqual(w.c.seen.dtype, np.float32)
        self.assertEqual(w.c.seen.shape, (80, StubFbank.frames, 1))
        self.assertTrue(w.c.seen.flags['C_CONTIGUOUS'])
        np.testing.assert_array_equal(w.c.seen[:, :, 0], x.T)  # bin-major: [mel bin, frame]

    def test_greedy_ctc_and_script_mask(self):
        tokens = ['<blk>', '我', '要', '▁', '안', '救']
        # frames: 我 我 blank 要 안(best) / 救 second
        logits = np.full((5, 6), -5.0, np.float32)
        for f, t in enumerate([1, 1, 0, 2, 4]):
            logits[f, t] = 3.0
        logits[4, 5] = 2.0
        r = self.make(logits, tokens).transcribe(np.zeros(1600, np.float32))
        self.assertEqual(r['text'], '我要救')
        self.assertTrue(r['masked'])
        r = self.make(logits, tokens, mask_on=False).transcribe(np.zeros(1600, np.float32))
        self.assertEqual(r['text'], '我要안')
        self.assertFalse(r['masked'])

    def test_device_lock_held_around_the_run(self):
        held = []

        @contextmanager
        def lock():
            held.append(True)
            yield

        w = self.make(np.zeros((2, 2), np.float32), ['<blk>', '我'])
        w.device_lock = lock
        w.transcribe(np.zeros(1600, np.float32))
        self.assertEqual(held, [True])


if __name__ == '__main__':
    unittest.main()
