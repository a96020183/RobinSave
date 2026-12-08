"""The Taiwanese second ear (12-02): our Whisper-Base distilled from Breeze-ASR-26 on public Taiwanese recordings
(TaigiSpeech older adults CC BY 4.0, Common Voice 15/27 CC0), 10 s window, writes Mandarin characters.

Split in two so that the chip does what it is fast at: the ENCODER runs on the UGen300 (our own DFC-compiled HEF, ~0.12 s for 10 s on the
chip), the DECODER runs on the host CPU with a key/value cache (ONNX, onnxruntime), so no 24-token cap and no
re-running the whole decoder per character as the all-on-chip build did (79 ms a step, p95 1.70 s).
The same class runs the encoder on the CPU (onnxruntime) or the laptop's iGPU (OpenVINO) for the fair comparison.

A pack folder holds: encoder.hef (chip) and/or encoder_model.onnx (CPU/iGPU), decoder_model.onnx,
decoder_with_past_model.onnx, mel_80.npy, multilingual.tiktoken, pack.json (window_s, prefix).
transcribe() returns text, the mean probability of the chosen tokens (a confidence the host can read, which
HailoRT's Speech2Text does not give), and timings."""
import base64
import json
import time
from pathlib import Path

import numpy as np

EOT = 50257


class Vocab:
    def __init__(self, path):
        self.b = {}
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            if line.strip():
                tok, rank = line.split()
                self.b[int(rank)] = base64.b64decode(tok)

    def decode(self, ids):
        return b''.join(self.b.get(int(i), b'') for i in ids if int(i) < EOT).decode('utf-8', errors='ignore')


class Mel:
    """Whisper's log-mel (80 bins, 25 ms, 10 ms hop), numpy only, normalised over the window (validated against
    Whisper's own to 1.6e-5 on the desktop, 12-01)."""

    def __init__(self, filters, win_s):
        self.f, self.n = filters, int(win_s * 16000)
        self.hann = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 400)).astype(np.float32)

    def __call__(self, a):
        a = np.asarray(a, dtype=np.float32)[:self.n]  # one window: longer speech is cut here (TwEar says so: cut='audio')
        a = np.pad(a, (0, self.n - len(a)))
        p = np.pad(a, 200, mode='reflect')
        frames = np.lib.stride_tricks.sliding_window_view(p, 400)[::160]
        mag = np.abs(np.fft.rfft(frames * self.hann, axis=1)) ** 2
        mel = self.f @ mag[:-1].T
        log = np.log10(np.maximum(mel, 1e-10))
        log = np.maximum(log, log.max() - 8.0)
        return ((log + 4.0) / 4.0).astype(np.float32)  # (80, frames)


def trim_silence(a, top_db=35, frame=2048, hop=512):
    """librosa.effects.trim(a, top_db=35) in numpy (the model was trained on librosa's trim): RMS over centred
    2048-sample frames every 512, frames within top_db of the loudest are speech."""
    a = np.asarray(a, dtype=np.float32)
    if len(a) == 0:
        return a
    p = np.pad(a, frame // 2, mode='constant')
    if len(p) < frame:
        return a
    fr = np.lib.stride_tricks.sliding_window_view(p, frame)[::hop]
    mse = (fr.astype(np.float64) ** 2).mean(1)
    db = 10 * np.log10(np.maximum(mse, 1e-10) / max(mse.max(), 1e-10))
    on = np.where(db > -top_db)[0]
    if not len(on):
        return a[:0]
    return a[on[0] * hop: min(len(a), (on[-1] + 1) * hop)]


class HefEncoder:
    """The encoder on the UGen300 through InferModel, on a VDevice the station already holds (shared with YOLOX)."""

    def __init__(self, path, vdevice):
        import hailo_platform as hp
        self.m = vdevice.create_infer_model(str(path))
        self.m.set_batch_size(1)
        self.m.input().set_format_type(hp.FormatType.FLOAT32)
        self.m.output().set_format_type(hp.FormatType.FLOAT32)
        self._ctx = self.m.configure()
        self.c = self._ctx.__enter__()
        self.name = 'UGen300 (Hailo-10H) HEF'

    def __call__(self, mel):  # mel (80, frames) -> (1, frames/2, 512)
        x = np.ascontiguousarray(mel.T[None, None].reshape(self.m.input().shape), dtype=np.float32)
        b = self.c.create_bindings(output_buffers={self.m.output().name: np.empty(self.m.output().shape, np.float32)})
        b.input().set_buffer(x)
        self.c.run([b], 5000)
        return b.output().get_buffer().reshape(1, -1, 512).astype(np.float32)

    def release(self):
        try:
            self._ctx.__exit__(None, None, None)
        except Exception:
            pass


class OnnxEncoder:
    """The same encoder on the CPU (onnxruntime) or through OpenVINO (CPU or the iGPU), to compare the UGen300 with what
    the host already has (evaluation/results/tw_ear_compare_*.json)."""

    def __init__(self, path, engine='ort', device='CPU', threads=2, frames=1000):
        self.engine = engine
        if engine in ('ort', 'dml'):  # dml: the same ONNX on a GPU through DirectML, device = its id
            from .room import ort_session
            self.s, where = ort_session(path, threads, int(device) if engine == 'dml' else None)
            self.engine = 'ort'
            self.inp = self.s.get_inputs()[0].name
            self.name = f'onnxruntime CPU ({threads} threads)' if engine == 'ort' else where
        else:
            import openvino as ov
            core = ov.Core()
            m = core.read_model(str(path))
            m.reshape({m.inputs[0].get_any_name(): [1, 80, frames]})  # static shape: the iGPU plugin is much faster than with a dynamic batch
            self.cm = core.compile_model(m, device)
            self.name = f'OpenVINO {device} ({core.get_property(device, "FULL_DEVICE_NAME")})'

    def __call__(self, mel):
        x = np.ascontiguousarray(mel[None], dtype=np.float32)  # (1, 80, frames)
        if self.engine == 'ort':
            return self.s.run(None, {self.inp: x})[0]
        return self.cm([x])[self.cm.output(0)]

    def release(self):
        pass


def penalise(logits, recent, by=1.5, keep=(11, 13)):
    """Repetition penalty, in place: each token among `recent` (not , and .) becomes less likely. A positive logit is
    divided by `by`, a negative one multiplied by it (dividing a negative logit would make the token more likely)."""
    for t in set(recent):
        if t not in keep:
            logits[t] = logits[t] / by if logits[t] > 0 else logits[t] * by
    return logits


class CachedDecoder:
    """Greedy decoding on the host CPU with a key/value cache (optimum's Whisper export: first step without past,
    then one token at a time with past). Same rules as the chip build: forced prefix, repetition penalty 1.5 over
    the last 4 tokens (not on , .), stop at EOT or after max_new tokens (self.cut then says the reply was cut short).
    The penalty is the standard one since 12-05: a positive logit is divided by 1.5, a negative one multiplied by it.
    Before, both were divided, which made a negative logit of a recent token less negative. On the desktop (encoder
    on the CPU) the two rules write the same tokens for all 110 synthetic clips and all 42 older adults' clips (793
    penalised logits were negative, none became the choice), so no measured result changes; on the chip encoder this
    was not re-run."""

    def __init__(self, first, with_past, threads=2):
        import onnxruntime as ort
        so = ort.SessionOptions(); so.intra_op_num_threads = threads
        self.s0 = ort.InferenceSession(str(first), so, providers=['CPUExecutionProvider'])
        self.s1 = ort.InferenceSession(str(with_past), so, providers=['CPUExecutionProvider'])
        self.in0 = [i.name for i in self.s0.get_inputs()]
        self.in1 = [i.name for i in self.s1.get_inputs()]
        self.out0 = [o.name for o in self.s0.get_outputs()]
        self.out1 = [o.name for o in self.s1.get_outputs()]

    def __call__(self, enc, prefix, max_new=40):
        feed = {'input_ids': np.array([prefix], np.int64), 'encoder_hidden_states': enc,
                'cache_position': np.arange(len(prefix), dtype=np.int64)}
        r = dict(zip(self.out0, self.s0.run(None, {k: v for k, v in feed.items() if k in self.in0})))
        pos = len(prefix)  # position of the next token fed with the cache
        past = {k.replace('present', 'past_key_values'): v for k, v in r.items() if k.startswith('present')}
        logits = r['logits'][0, -1].astype(np.float64)
        out, probs = [], []
        self.cut = True  # cleared when the reply ends by itself (EOT) inside max_new tokens
        for _ in range(max_new):
            penalise(logits, out[-4:])
            nxt = int(np.argmax(logits))
            if nxt == EOT:
                self.cut = False
                break
            probs.append(float(1.0 / np.exp(logits - logits[nxt]).sum()))
            out.append(nxt)
            feed = {'input_ids': np.array([[nxt]], np.int64), 'encoder_hidden_states': enc,
                    'cache_position': np.array([pos], np.int64), **past}
            r = dict(zip(self.out1, self.s1.run(None, {k: v for k, v in feed.items() if k in self.in1})))
            pos += 1
            for k, v in r.items():
                if k.startswith('present') and '.encoder.' not in k:
                    past[k.replace('present', 'past_key_values')] = v
            logits = r['logits'][0, -1].astype(np.float64)
        return out, probs


def join_parts(pack):
    """Files over GitHub's 100 MB limit travel as name.part00, name.part01, ...: join them once."""
    groups = {}
    for p in sorted(Path(pack).glob('*.part[0-9][0-9]')):
        groups.setdefault(p.name.rsplit('.part', 1)[0], []).append(p)
    for name, parts in groups.items():
        target = Path(pack) / name
        if not target.exists() or target.stat().st_size != sum(p.stat().st_size for p in parts):
            with open(target, 'wb') as fo:
                for p in parts:
                    fo.write(p.read_bytes())


class TwEar:
    stt_model ='Taiwanese Whisper-Base (ours, distilled from Breeze-ASR-26)'

    def __init__(self, pack, encoder='hef', vdevice=None, device='CPU', threads=2):
        pack = Path(pack)
        join_parts(pack)
        self.cfg = json.loads((pack / 'pack.json').read_text(encoding='utf-8'))
        self.win = self.cfg.get('window_s', 10)
        self.prefix = self.cfg.get('prefix', [50258, 50260, 50359, 50363])
        self.mel = Mel(np.load(pack / 'mel_80.npy').astype(np.float32), self.win)
        self.vocab = Vocab(pack / 'multilingual.tiktoken')
        self.dec = CachedDecoder(pack / 'decoder_model.onnx', pack / 'decoder_with_past_model.onnx', threads=threads)  # before the chip
        if encoder == 'hef':
            self.enc = HefEncoder(pack / 'encoder.hef', vdevice)
        else:
            self.enc = OnnxEncoder(pack / 'encoder_model.onnx', engine={'cpu': 'ort', 'dml': 'dml'}.get(encoder, 'openvino'), device=device,
                                   threads=threads, frames=int(self.win * 100))
        self.where = self.enc.name + ' encoder + host CPU decoder'

    def transcribe(self, samples, encoder_lock=None):
        t0 = time.perf_counter()
        speech = trim_silence(samples)
        if len(speech) < 1600:  # under 0.1 s of sound: Whisper would hallucinate ("thanks for watching")
            return {'text': '', 'p_mean': 0.0, 'tokens': 0, 'mel_s': 0.0, 'enc_s': 0.0, 'dec_s': 0.0, 'cut': None,
                    'secs': round(time.perf_counter() - t0, 4), 'where': self.where}
        # A reply longer than the window loses its end, and one that needs more than 40 tokens stops there. Neither
        # happened on our 152 test clips; when it does the caller is told instead of getting a text that looks whole.
        cut = ['audio'] if len(speech) > self.mel.n else []
        m = self.mel(speech)
        t1 = time.perf_counter()
        if encoder_lock is not None:
            with encoder_lock():
                enc = self.enc(m)
        else:
            enc = self.enc(m)
        t2 = time.perf_counter()
        ids, probs = self.dec(enc, self.prefix)
        if getattr(self.dec, 'cut', False):
            cut.append('tokens')
        t3 = time.perf_counter()
        return {'text': self.vocab.decode(ids), 'p_mean': round(float(np.mean(probs)), 4) if probs else 0.0,
                'tokens': len(ids), 'mel_s': round(t1 - t0, 4), 'enc_s': round(t2 - t1, 4), 'dec_s': round(t3 - t2, 4),
                'cut': '+'.join(cut) or None,  # 'audio' (over the window), 'tokens' (over 40), 'audio+tokens', or None
                'secs': round(t3 - t0, 4), 'where': self.where}

    def release(self):
        self.enc.release()
