"""Run 12 (gate G1): run a Whisper that WE compiled (hailo-whisper + DFC 5.3.0, on the desktop) on the UGen300.

    python tools/hailo_whisper_hef.py [--pack planb_hef/stock_base_5s] [--limit 0] [--audio-dir DIR]

Why: HailoRT genai Speech2Text only runs Hailo's own Whisper-Base/Small HEFs. To have a Taiwanese ear on the chip we
fine-tune Whisper-Base and compile it ourselves. That HEF is a plain encoder + decoder pair run through the InferModel
API (as hailo-apps' speech_recognition example does), with the token embedding and the decoding loop on the host.
G1 asks only: does a HEF we compiled run on this stick at all, how fast, and how close to the genai Whisper-Base.

A pack folder holds: encoder.hef, decoder.hef, token_embedding.npy, onnx_add_input.npy, mel_80.npy,
multilingual.tiktoken, pack.json (window seconds, decoder length, prefix tokens).

The 71 Mandarin clips (evaluation/clips) each run once. Per clip: encoder ms, decoder steps, total seconds; overall
median/p95 and CER against the references (Simplified-folded, as hailo_ear_speed). Writes
evaluation/results/hailo_whisper_hef_<pack>.json. Nothing else should use the chip meanwhile (stop the station).
"""
import argparse
import base64
import json
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'evaluation'))
from hailo_harness import CLIPS, RES, ROOT, write, zh_clips  # noqa: E402

EOT = 50257


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return {'n': len(xs), 'median': round(statistics.median(xs), 3),
            'p95': round(xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], 3), 'max': round(xs[-1], 3)}


class Vocab:
    """Whisper's multilingual BPE (tiktoken rank file): id -> bytes. Text tokens are the ids below EOT."""

    def __init__(self, path):
        self.b = {}
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            if line.strip():
                tok, rank = line.split()
                self.b[int(rank)] = base64.b64decode(tok)

    def decode(self, ids):
        return b''.join(self.b.get(int(i), b'') for i in ids if int(i) < EOT).decode('utf-8', errors='ignore')


class Mel:
    """Whisper's log-mel (80 bins, 25 ms window, 10 ms hop), numpy only, normalised over the window like the export."""

    def __init__(self, filters, win_s):
        self.f, self.n = filters, win_s * 16000
        self.hann = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 400)).astype(np.float32)  # periodic, as torch

    def __call__(self, a):
        a = np.asarray(a, dtype=np.float32)[:self.n]
        a = np.pad(a, (0, self.n - len(a)))
        p = np.pad(a, 200, mode='reflect')
        frames = np.lib.stride_tricks.sliding_window_view(p, 400)[::160]  # n/160 + 1 frames
        mag = np.abs(np.fft.rfft(frames * self.hann, axis=1)) ** 2
        mel = self.f @ mag[:-1].T  # drop the last frame, as whisper does
        log = np.log10(np.maximum(mel, 1e-10))
        log = np.maximum(log, log.max() - 8.0)
        return ((log + 4.0) / 4.0).astype(np.float32)  # (80, win*100)


def trim_silence(a, top_db=35):
    """The app trims leading/trailing silence before the window (hailo-whisper's VAD step, roughly)."""
    a = np.asarray(a, dtype=np.float32)
    if len(a) < 400:
        return a
    fr = np.lib.stride_tricks.sliding_window_view(a, 400)[::160]
    db = 10 * np.log10(np.maximum((fr ** 2).mean(1), 1e-12))
    on = np.where(db > db.max() - top_db)[0]
    return a[on[0] * 160: on[-1] * 160 + 400] if len(on) else a


class HefWhisper:
    def __init__(self, pack, vdevice=None):
        import hailo_platform as hp
        self.hp, pack = hp, Path(pack)
        self.cfg = json.loads((pack / 'pack.json').read_text(encoding='utf-8'))
        self.win, self.seq = self.cfg['window_s'], self.cfg['decoder_seq']
        self.prefix = self.cfg['prefix']  # e.g. [SOT, <|zh|>, <|transcribe|>, <|notimestamps|>]
        self.emb = np.load(pack / 'token_embedding.npy').astype(np.float32)
        self.add = np.load(pack / 'onnx_add_input.npy').astype(np.float32)
        self.mel = Mel(np.load(pack / 'mel_80.npy').astype(np.float32), self.win)
        self.vocab = Vocab(pack / 'multilingual.tiktoken')
        if vdevice is None:
            params = hp.VDevice.create_params()
            if hasattr(hp, 'HailoSchedulingAlgorithm'):
                params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
            vdevice = hp.VDevice(params)
        self.vdevice = vdevice
        self.enc = vdevice.create_infer_model(str(pack / 'encoder.hef'))
        self.dec = vdevice.create_infer_model(str(pack / 'decoder.hef'))
        for m in (self.enc, self.dec):
            m.set_batch_size(1)
            for n in m.input_names:
                m.input(n).set_format_type(hp.FormatType.FLOAT32)
            for n in m.output_names:
                m.output(n).set_format_type(hp.FormatType.FLOAT32)
        self.dec_in = sorted(self.dec.input_names, key=lambda n: int(re.findall(r'\d+', n)[-1]))  # input_layer1 (audio), 2 (tokens)

        def order(n):
            nums = re.findall(r'\d+', n.split('/')[-1])
            return int(nums[-1]) if nums else 0
        self.dec_out = sorted(self.dec.output_names, key=order)  # the vocabulary comes back in 4 slices
        self._ectx, self._dctx = self.enc.configure(), self.dec.configure()
        self.ec, self.dc = self._ectx.__enter__(), self._dctx.__enter__()
        self.shapes = {'enc_in': list(self.enc.input().shape), 'enc_out': list(self.enc.output().shape),
                       'dec_in': {n: list(self.dec.input(n).shape) for n in self.dec_in},
                       'dec_out': {n: list(self.dec.output(n).shape) for n in self.dec_out}}

    def _tokens(self, ids):
        x = self.emb[ids] + self.add  # (seq, d): embedding lookup + positional term, on the host as the export expects
        return np.ascontiguousarray(x.reshape(self.dec.input(self.dec_in[1]).shape), dtype=np.float32)

    def transcribe(self, samples, timeout_ms=5000):
        t0 = time.perf_counter()
        m = self.mel(trim_silence(samples))  # (80, frames)
        x = np.ascontiguousarray(m.T[None, None], dtype=np.float32)  # NHWC (1, 1, frames, 80)
        x = x.reshape(self.enc.input().shape)
        b = self.ec.create_bindings(output_buffers={self.enc.output().name: np.empty(self.enc.output().shape, np.float32)})
        b.input().set_buffer(x)
        self.ec.run([b], timeout_ms)
        feats = np.ascontiguousarray(b.output().get_buffer().reshape(self.dec.input(self.dec_in[0]).shape), dtype=np.float32)
        t_enc = time.perf_counter() - t0
        ids = np.zeros(self.seq, dtype=np.int64)
        ids[:len(self.prefix)] = self.prefix
        out, steps, probs = [], 0, []
        for i in range(len(self.prefix) - 1, self.seq - 1):
            bufs = {n: np.empty(self.dec.output(n).shape, np.float32) for n in self.dec_out}
            d = self.dc.create_bindings(output_buffers=bufs)
            d.input(self.dec_in[0]).set_buffer(feats)
            d.input(self.dec_in[1]).set_buffer(self._tokens(ids))
            self.dc.run([d], timeout_ms)
            logits = np.concatenate([d.output(n).get_buffer().reshape(self.seq, -1) for n in self.dec_out], axis=1)[i].copy()
            for t in set(out[-4:]):  # hailo-whisper: repetition penalty 1.5 over the last 4 tokens, not on , .
                if t not in (11, 13):
                    logits[t] /= 1.5
            nxt = int(np.argmax(logits))
            steps += 1
            if nxt == EOT:
                break
            probs.append(float(1.0 / np.exp(logits.astype(np.float64) - logits[nxt]).sum()))  # softmax prob of the chosen token
            out.append(nxt)
            ids[i + 1] = nxt
        return {'text': self.vocab.decode(out), 'enc_s': round(t_enc, 4), 'steps': steps,
                'p_mean': round(float(np.mean(probs)), 4) if probs else 0.0, 'p_min': round(float(np.min(probs)), 4) if probs else 0.0,
                'secs': round(time.perf_counter() - t0, 4), 'vocab_width': int(sum(self.dec.output(n).shape[-1] for n in self.dec_out))}

    def release(self):
        for ctx in (self._dctx, self._ectx):
            try:
                ctx.__exit__(None, None, None)
            except Exception:
                pass
        try:
            self.vdevice.release()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack', default='planb_hef/stock_base_5s')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--audio-dir', default='', help='optional: a folder of wav files to transcribe too (no references)')
    args = ap.parse_args()
    import opencc
    from backends.common import decode_audio
    from benchmark import edit_distance, norm_zh
    from hailo_meta import meta
    cc = opencc.OpenCC('t2s')
    pack = ROOT / args.pack
    name = pack.name
    out_path = RES / f'hailo_whisper_hef_{name}.json'
    report = {'meta': meta(device=True), 'pack': json.loads((pack / 'pack.json').read_text(encoding='utf-8')), 'clips': []}
    t = time.perf_counter()
    try:
        w = HefWhisper(pack)
    except Exception as exc:
        report['load_error'] = repr(exc)[:600]
        write(out_path, report)
        print('LOAD FAILED', exc)
        raise
    report['load_s'] = round(time.perf_counter() - t, 2)
    report['shapes'] = w.shapes
    print('loaded in', report['load_s'], 's', w.shapes, flush=True)
    clips = zh_clips(args.limit or None)
    errs = ref_len = 0
    secs = []
    try:
        w.transcribe(decode_audio((CLIPS / (clips[0]['id'] + '.wav')).read_bytes()))  # warm-up, not counted
        for c in clips:
            r = w.transcribe(decode_audio((CLIPS / (c['id'] + '.wav')).read_bytes()))
            ref, hyp = norm_zh(c['text'], cc), norm_zh(r['text'], cc)
            e = edit_distance(ref, hyp)
            errs, ref_len = errs + e, ref_len + len(ref)
            secs.append(r['secs'])
            report['clips'].append({'id': c['id'], 'ref': c['text'], **r, 'errors': e})
            print(c['id'], r['secs'], r['steps'], r['text'], flush=True)
        if args.audio_dir:
            report['extra'] = {}
            ad = Path(args.audio_dir)
            refs = json.loads((ad / 'refs.json').read_text(encoding='utf-8')) if (ad / 'refs.json').exists() else {}
            sc = {'teacher': [0, 0], 'desktop_v3': [0, 0]}  # [errors, ref chars]: chip vs teacher, chip vs desktop model
            for f in sorted(ad.glob('*.wav')):
                r = w.transcribe(decode_audio(f.read_bytes()))
                for k in sc:
                    if f.stem in refs and refs[f.stem].get(k):
                        ref = norm_zh(refs[f.stem][k], cc)
                        r[f'errors_vs_{k}'] = edit_distance(ref, norm_zh(r['text'], cc))
                        sc[k][0] += r[f'errors_vs_{k}']; sc[k][1] += len(ref)
                report['extra'][f.stem] = r
                print(f.stem, r['secs'], r['text'], flush=True)
            if refs:
                report['extra_summary'] = {'clips': len(report['extra']),
                                           'reply_s': stats([v['secs'] for v in report['extra'].values()]),
                                           **{f'cer_vs_{k}': round(e / max(1, n), 4) for k, (e, n) in sc.items()}}
                print(json.dumps(report['extra_summary'], ensure_ascii=False), flush=True)
    finally:
        w.release()
    report['summary'] = {'reply_s': stats(secs), 'enc_s': stats([c['enc_s'] for c in report['clips']]),
                         'mandarin_cer': round(errs / max(1, ref_len), 4), 'clips': len(report['clips'])}
    write(out_path, report)
    print(json.dumps(report['summary'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
