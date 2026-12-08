"""Dolphin-base on the UGen300 (12-02 to 12-04): DataoceanAI's Minnan-trained CTC ASR, compiled by us for the
Hailo-10H. One pass, no autoregressive decoder: fbank on the host, one HEF call, greedy CTC on the host, with a script
mask that allows only Chinese and Latin tokens (12-03: unmasked, the chip wrote Korean on 5 of 60 Taiwanese clips).

Measured on the UGen300 (evaluation/results/hailo_dolphin_hef_dolphin_base_q2_masked_elders.json): 0.381 s a reply on
the chip, Mandarin CER 19.2%, Taiwanese elders 16/36 intent (Dolphin on the CPU: 17/36). HEF 131 MB, 31 contexts.

Used by tools/hailo_dolphin_hef.py (the bench) and by the chip child (backends/chip_process.py) as the FallbackEar's
Taiwanese ear (backends/cpu.ChipDolphinEar is the parent's proxy): on by default since 12-04 when this pack is there,
ROBINSAVE_DOLPHIN_ON_CHIP=0 keeps Dolphin on the CPU.

A pack folder holds: dolphin.hef (or dolphin.hef.part00, part01, ... joined on first run), tokens.txt, pack.json
(frames, mean/invstd, silence feature row, output order).
"""
import json
import os
import re
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'planb_hef' / 'dolphin_base_q2'


def trim_silence(a, top_db=35):
    """Leading/trailing silence trimmed before the window (as the bench measured it: tools/hailo_whisper_hef.py)."""
    a = np.asarray(a, dtype=np.float32)
    if len(a) < 400:
        return a
    fr = np.lib.stride_tricks.sliding_window_view(a, 400)[::160]
    db = 10 * np.log10(np.maximum((fr ** 2).mean(1), 1e-12))
    on = np.where(db > db.max() - top_db)[0]
    return a[on[0] * 160: on[-1] * 160 + 400] if len(on) else a


def join_parts(pack):
    pack = Path(pack)
    hef = pack / 'dolphin.hef'
    parts = sorted(pack.glob('dolphin.hef.part*'))
    if parts and (not hef.exists() or hef.stat().st_size != sum(p.stat().st_size for p in parts)):
        with open(hef, 'wb') as fo:
            for p in parts:
                fo.write(p.read_bytes())
    return hef


def pack_ready(pack):
    """None if the pack can be loaded, else why not (shown in /api/health)."""
    pack = Path(pack)
    if not (pack / 'pack.json').exists() or not (pack / 'tokens.txt').exists():
        return f'no Dolphin pack at {pack}'
    if not (pack / 'dolphin.hef').exists() and not list(pack.glob('dolphin.hef.part*')):
        return f'no dolphin.hef in {pack}'
    return None


class Fbank:
    """Dolphin's features: kaldi fbank (80 bins, 25 ms / 10 ms, no dither, no snip edges), then (x - mean) * invstd."""

    def __init__(self, cfg):
        import kaldi_native_fbank as knf
        self.knf = knf
        self.mean = np.array(cfg['mean'], np.float32)
        self.inv = np.array(cfg['invstd'], np.float32)
        self.sil = np.array(cfg['silence_row'], np.float32)
        self.frames = cfg['frames']

    def __call__(self, samples):
        o = self.knf.FbankOptions()
        o.frame_opts.dither = 0
        o.frame_opts.samp_freq = 16000
        o.frame_opts.snip_edges = False
        o.mel_opts.num_bins = 80
        f = self.knf.OnlineFbank(o)
        f.accept_waveform(16000, np.asarray(samples, np.float32).tolist())
        f.input_finished()
        x = np.stack([f.get_frame(i) for i in range(f.num_frames_ready)]).astype(np.float32) if f.num_frames_ready else np.zeros((0, 80), np.float32)
        x = (x - self.mean) * self.inv
        out = np.tile(self.sil, (self.frames, 1))
        n = min(len(x), self.frames)
        out[:n] = x[:n]
        return out, len(x)


def allowed_token(t):
    """Chinese characters (CJK blocks, CJK punctuation, full-width forms, bopomofo), ASCII and the word marker."""
    for ch in t:
        o = ord(ch)
        if not (o < 128 or ch == '▁' or 0x3000 <= o <= 0x303F or 0x3100 <= o <= 0x312F or 0x31A0 <= o <= 0x31BF
                or 0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF
                or 0x20000 <= o <= 0x2FA1F or o in (0x2018, 0x2019, 0x201C, 0x201D, 0x2026)):
            return False
    return True


class HefDolphin:
    """vdevice=None opens its own VDevice (the bench) and releases it; a VDevice passed in (the station's chip child,
    shared with YOLOX, the card detector and the Taiwanese encoder) is left alone on release.
    device_lock: a callable returning a context manager held only around the chip run (the child's one device lock)."""
    stt_model = 'Dolphin-base q2 · HEF (UGen300)'

    def __init__(self, pack=PACK, vdevice=None, device_lock=None):
        import hailo_platform as hp
        self.hp, pack = hp, Path(pack)
        self.cfg = json.loads((pack / 'pack.json').read_text(encoding='utf-8'))
        self.fb = Fbank(self.cfg)
        self.tokens = [l.rstrip('\n').rsplit(' ', 1)[0] for l in (pack / 'tokens.txt').read_text(encoding='utf-8').splitlines()]
        # 12-03: Dolphin is multilingual; on 5 of 60 public Taiwanese clips the chip wrote Korean. The station only needs
        # Chinese characters and Latin letters, so every other script is masked before the greedy pick (the next best
        # allowed token wins). ROBINSAVE_DOLPHIN_ANY_SCRIPT=1 turns the mask off.
        self.allowed = np.array([i == 0 or allowed_token(t) for i, t in enumerate(self.tokens)])
        self.mask_on = os.environ.get('ROBINSAVE_DOLPHIN_ANY_SCRIPT') != '1'
        self.own_vdevice = vdevice is None
        self.device_lock = device_lock
        if vdevice is None:
            params = hp.VDevice.create_params()
            if hasattr(hp, 'HailoSchedulingAlgorithm'):
                params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
            vdevice = hp.VDevice(params)
        self.vdevice = vdevice
        self.m = vdevice.create_infer_model(str(join_parts(pack)))
        self.m.set_batch_size(1)
        for n in self.m.input_names:
            self.m.input(n).set_format_type(hp.FormatType.FLOAT32)
        for n in self.m.output_names:
            self.m.output(n).set_format_type(hp.FormatType.FLOAT32)
        order = self.cfg.get('output_order')  # from the compiled HAR on the desktop, if the vocabulary is split
        if order and set(order) == set(self.m.output_names):
            self.outs = order
        else:
            self.outs = sorted(self.m.output_names, key=lambda n: int((re.findall(r'\d+', n.split('/')[-1]) or ['0'])[-1]))
        self._ctx = self.m.configure()
        self.c = self._ctx.__enter__()
        self.shapes = {'in': list(self.m.input().shape), 'out': {n: list(self.m.output(n).shape) for n in self.outs}}

    def transcribe(self, samples, timeout_ms=10000):
        t0 = time.perf_counter()
        x, nfr = self.fb(trim_silence(samples))  # (frames, 80)
        t_feat = time.perf_counter() - t0
        inp = np.ascontiguousarray(x.T.reshape(self.m.input().shape), dtype=np.float32)  # NHWC (80, frames, 1)
        b = self.c.create_bindings(output_buffers={n: np.empty(self.m.output(n).shape, np.float32) for n in self.outs})
        b.input().set_buffer(inp)
        t1 = time.perf_counter()
        if self.device_lock is not None:
            with self.device_lock():
                self.c.run([b], timeout_ms)
        else:
            self.c.run([b], timeout_ms)
        t_chip = time.perf_counter() - t1
        logits = np.concatenate([b.output(n).get_buffer().reshape(-1, self.m.output(n).shape[-1]) for n in self.outs], axis=1)
        raw = self._greedy(logits.argmax(-1))
        allowed = self.allowed[:logits.shape[1]]
        text = self._greedy(np.where(allowed[None, :], logits, -np.inf).argmax(-1)) if self.mask_on else raw
        return {'text': text, 'masked': text != raw, 'feat_s': round(t_feat, 4), 'chip_s': round(t_chip, 4),
                'secs': round(time.perf_counter() - t0, 4), 'frames': int(nfr), 'cut': bool(nfr > self.fb.frames)}

    def _greedy(self, ids):
        out, prev = [], -1
        for i in ids:
            if i != prev and i != 0:
                out.append(self.tokens[i])
            prev = i
        return ''.join(out).replace('▁', ' ').strip()

    def release(self):
        try:
            self._ctx.__exit__(None, None, None)
        except Exception:
            pass
        if self.own_vdevice:
            try:
                self.vdevice.release()
            except Exception:
                pass
