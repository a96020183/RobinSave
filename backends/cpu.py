"""CPU backend (Stage I): faster-whisper Whisper-Base INT8 + llama.cpp Qwen2.5-1.5B Q4_K_M."""
import os
import statistics
import sys
import threading
import time
from pathlib import Path

from .common import (ASR_PROMPT, JOBS, LABEL_GRAMMAR, confirm_messages, intent_result, messages, normalize_transcript, parse_label,
                     prompt_leak, sensitive)

ROOT = Path(__file__).resolve().parents[1]


def need_model(path, what):
    """Before a loader is handed a path: a model that is not on disk is a FileNotFoundError that names the folder and
    the command. faster-whisper answered a missing models/whisper-base with ValueError("Invalid model size ..."), and
    the station's rules-mode notice then gave only the general hint."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f'{what} is not in {path.parent} (looked for {path.name}). Fetch the CPU models first, '
                                f'with the Python that runs the station: {sys.executable} tools/prepare_models.py')
    return str(path)


class CpuBackend:
    device = 'CPU'
    stt_model = 'Whisper-Base · INT8'
    llm_model = 'Qwen2.5-1.5B · Q4_K_M'

    def __init__(self, threads=6, stt=True):
        """stt=False loads only the classifier (the UGen300's hybrid mode keeps speech on the chip)."""
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
        if stt:
            from faster_whisper import WhisperModel  # on Windows, load before llama_cpp
        from llama_cpp import Llama
        self.threads = threads
        self.lock = threading.Lock()
        gguf = need_model(ROOT / 'models' / 'qwen' / 'qwen2.5-1.5b-instruct-q4_k_m.gguf', 'The classifier (Qwen2.5-1.5B GGUF)')
        if stt:
            need_model(ROOT / 'models' / 'whisper-base' / 'model.bin', 'Whisper-Base')
        self.stt = WhisperModel(str(ROOT / 'models' / 'whisper-base'), device='cpu', compute_type='int8',
                                cpu_threads=threads, local_files_only=True) if stt else None
        # n_gpu_layers=0: an installed NVIDIA GPU is deliberately not used.
        self.llm = Llama(model_path=gguf, n_gpu_layers=0, n_ctx=1536, n_threads=threads, verbose=False, seed=17, chat_format='chatml')
        # Two classifier personas, two contexts (the CPU twin of the Hailo path's two context snapshots): in one
        # context every switch to the YES/NO prompt and back re-prefills ~650 tokens, measured at ~10 s on two
        # cores. The weights are memory-mapped once; each context keeps its own prompt cache. With little RAM,
        # ROBINSAVE_ONE_CONTEXT=1 keeps one context and caches both prefixes in RAM instead (~0.8 s a call).
        if not self.self_check:
            self.llm_confirm = self.llm  # no YES/NO check: no second context (saves RAM on the kit)
        elif os.environ.get('ROBINSAVE_ONE_CONTEXT') == '1':
            from llama_cpp import LlamaRAMCache
            self.llm.set_cache(LlamaRAMCache(capacity_bytes=1 << 30))
            self.llm_confirm = self.llm
        else:
            self.llm_confirm = Llama(model_path=gguf, n_gpu_layers=0, n_ctx=1536, n_threads=threads, verbose=False, seed=17,
                                     chat_format='chatml')
        # Warm-up so the first participant turn is not a cold start (prompt prefix gets cached).
        self.raw_intent('我要掛電話了')
        if self.self_check:
            self.confirm_comply('好，我現在去匯款')
        if self.stt is not None:
            import numpy as np
            self.transcribe_samples(np.zeros(16000, dtype=np.float32), 'zh')

    def raw_intent(self, text, constrained=False):
        # Default: free decoding + strict parser, identical to the Hailo path (same prompt, same parser).
        # constrained=True adds a GBNF label grammar; kept for comparison in the benchmark.
        kwargs = {}
        if constrained:
            from llama_cpp import LlamaGrammar
            if not hasattr(self, '_grammar'):
                self._grammar = LlamaGrammar.from_string(LABEL_GRAMMAR, verbose=False)
            kwargs['grammar'] = self._grammar
        with self.lock:
            result = self.llm.create_chat_completion(messages=messages(text), max_tokens=8, temperature=0, **kwargs)
        return parse_label(result['choices'][0]['message']['content'])

    self_check = os.environ.get('ROBINSAVE_CONFIRM', '0') == '1'  # 11-30 holdout4: the check cut COMPLY recall 16/25 -> 8/25

    def confirm_comply(self, text):
        with self.lock:
            r = self.llm_confirm.create_chat_completion(messages=confirm_messages(text), max_tokens=3, temperature=0)
        return 'YES' in r['choices'][0]['message']['content'].upper()

    def intent(self, text, constrained=False):
        start = time.perf_counter()
        raw = self.raw_intent(text, constrained)
        out = intent_result(text, raw, self.confirm_comply if self.self_check else None)
        return {**out, 'backend': 'cpu', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def transcribe_samples(self, samples, language='zh', prompt=True, beam=3):
        start = time.perf_counter()
        with self.lock:
            segments, _ = self.stt.transcribe(samples, language=language, beam_size=beam, vad_filter=True,
                                              condition_on_previous_text=False,
                                              initial_prompt=ASR_PROMPT.get(language) if prompt else None)
            text = normalize_transcript(''.join(s.text for s in segments).strip(), language)
        leaked = prompt and prompt_leak(text, language)
        if leaked:
            text = ''  # the prompt came back, not the speaker: treat as not heard (the page asks again)
        return {'text': text[:240], 'prompt_leak': bool(leaked), 'backend': 'cpu', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def health(self):
        return {'threads': self.threads}

    def release(self):
        self.llm = self.llm_confirm = None
        self.stt = None


class SmallStt:
    """Whisper-Small on CPU, loaded only for the older-adult voice check (server.py --compare-small),
    so the same recording can be scored with the station's Base model and the Stage II Small model."""
    stt_model = 'Whisper-Small · INT8'

    def __init__(self, threads=4):
        os.environ['HF_HUB_OFFLINE'] = '1'
        from faster_whisper import WhisperModel
        self.lock = threading.Lock()
        self.stt = WhisperModel(str(ROOT / 'models' / 'whisper-small'), device='cpu', compute_type='int8',
                                cpu_threads=threads, local_files_only=True)

    transcribe_samples = CpuBackend.transcribe_samples  # identical settings to the station's speech path


class BaseStt(SmallStt):
    """Whisper-Base on the host CPU: the last speech fallback on the kit if Mandarin fails on both Whisper HEFs."""
    stt_model = 'Whisper-Base · INT8'

    def __init__(self, threads=2):
        os.environ['HF_HUB_OFFLINE'] = '1'
        from faster_whisper import WhisperModel
        self.lock = threading.Lock()
        self.stt = WhisperModel(str(ROOT / 'models' / 'whisper-base'), device='cpu', compute_type='int8',
                                cpu_threads=threads, local_files_only=True)


class ParaformerStt:
    """Paraformer-zh (sherpa-onnx int8 export) on the host CPU: Mandarin only, non-autoregressive, about 0.1 s a reply.
    Published results on speakers aged 75-85 put it far ahead of Whisper; it has no Hailo build, so it is the host's ear
    while the UGen300 carries the classifier and the camera. Output is Simplified; normalize_transcript turns it to zh-TW."""
    stt_model = 'Paraformer-zh · int8 (host)'

    def __init__(self, threads=2, folder=None):
        import sherpa_onnx
        folder = Path(folder or ROOT / 'models' / 'paraformer')
        self.lock = threading.Lock()
        self.rec = sherpa_onnx.OfflineRecognizer.from_paraformer(
            paraformer=str(folder / 'model.int8.onnx'), tokens=str(folder / 'tokens.txt'), num_threads=threads,
            sample_rate=16000, feature_dim=80, decoding_method='greedy_search')

    def transcribe_samples(self, samples, language='zh', prompt=True, beam=1):
        if language != 'zh':
            raise ValueError('Paraformer-zh hears Mandarin only')
        start = time.perf_counter()
        with self.lock:
            st = self.rec.create_stream()
            st.accept_waveform(16000, samples)
            self.rec.decode_stream(st)
            text = normalize_transcript(st.result.text.strip(), 'zh')
        return {'text': text[:240], 'backend': 'cpu', 'stt_engine': 'paraformer', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}


def model_dir(base, pattern):
    """The first folder under base whose name matches pattern. Folders only: a downloaded archive
    (dolphin-small.tar.bz2) left next to the folder it was unpacked into also matches, and sorts before it."""
    for p in sorted(Path(base).glob(pattern)):
        if p.is_dir():
            return p
    raise FileNotFoundError(f'no model folder {pattern} in {base}')


class SherpaEar:
    """A sherpa-onnx ear for Mandarin AND Taiwanese Hokkien (12-01, real elders reading 6 sentences, 6 of 7 in Taiwanese):
      qwen3  Qwen3-ASR-0.6B int8: Mandarin CER 5.5% (Paraformer 7.1%) on our 71 clips; intent right 57/71 (Paraformer 55);
             Taiwanese intent 18/36 (Paraformer 10/36). TaigiSpeech (elderly Taiwanese) reports 63.65% vs Whisper-Base 15%.
             About 1.5 s a reply on a desktop i5: speed on the N150 decides whether it is the main ear.
      dolphin Dolphin small CTC int8: Taiwanese intent 19/36, Mandarin 10.5% / 53 of 71, 0.24 s a reply.
    Output may be Simplified or Taiwanese Han characters (家己、阮囝、唔免); normalize_transcript makes it zh-TW."""

    def __init__(self, kind='qwen3', threads=4, folder=None):
        import sherpa_onnx as so
        base = Path(folder or ROOT / 'models' / 'asr_tw')
        self.kind, self.lock = kind, threading.Lock()
        if kind == 'qwen3':
            q = model_dir(base, '*qwen3-asr*')
            self.rec = so.OfflineRecognizer.from_qwen3_asr(conv_frontend=str(q / 'conv_frontend.onnx'), encoder=str(q / 'encoder.int8.onnx'),
                                                          decoder=str(q / 'decoder.int8.onnx'), tokenizer=str(q / 'tokenizer'), num_threads=threads)
            self.stt_model = 'Qwen3-ASR-0.6B · int8 (host, Mandarin + Taiwanese)'
        elif kind == 'dolphin':
            d = model_dir(base, '*dolphin-small*')
            self.rec = so.OfflineRecognizer.from_dolphin_ctc(model=str(next(d.glob('model*.onnx'))), tokens=str(d / 'tokens.txt'), num_threads=threads)
            self.stt_model = 'Dolphin-small · int8 (host, Mandarin + Taiwanese)'
        else:
            raise ValueError(kind)

    def transcribe_samples(self, samples, language='zh', prompt=True, beam=1):
        if language != 'zh':
            raise ValueError('this ear hears Mandarin and Taiwanese only')
        start = time.perf_counter()
        with self.lock:
            st = self.rec.create_stream()
            st.accept_waveform(16000, samples)
            self.rec.decode_stream(st)
            text = normalize_transcript(st.result.text.strip(), 'zh')
        return {'text': text[:240], 'backend': 'cpu', 'stt_engine': self.kind, 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}


class FallbackEar:
    """Mandarin ear first, Taiwanese ear when it makes no sense (12-02, desktop, offline on the same transcripts):
    Paraformer hears; the station's own classifier labels its text; only if that text is empty or labelled OTHER
    with no rule reading ('heard nothing meaningful') does Dolphin-small's transcript of the same audio go to the
    station instead.
      42 real elder clips (6 Taiwanese readers): Taiwanese intent 8/36 -> 17/36, elders' 'agreed to pay' 4/7 -> 7/7.
      71 Mandarin clips: unchanged (57/71, 'agreed to pay' 11/11): clear Mandarin never reaches the second ear.
    The rule was picked on those same 42 clips, so treat 17/36 as optimistic. Dolphin runs in parallel from the start,
    so the fallback costs no extra listening time; the label computed here is handed to the next intent() call."""

    def __init__(self, first, second, classify):
        self.first, self.second, self.classify = first, second, classify
        self.stt_model = first.stt_model + ' → ' + second.stt_model + ' if it hears nothing'
        self._last = None  # (text, intent result) for the station's next intent() call
        self.counts = {'heard': 0, 'second_used': 0}

    def take_cached(self, text):
        last, self._last = self._last, None
        if last is not None and last[0].strip() == (text or '').strip():
            return dict(last[1], cached=True)
        return None

    def transcribe_samples(self, samples, language='zh', *a, **k):
        if language != 'zh':
            raise ValueError('Mandarin and Taiwanese only')
        start = time.perf_counter()
        box = {}

        def hear_second():
            try:
                box['d'] = self.second.transcribe_samples(samples, language)
                self.counts['second_ran'] = self.counts.get('second_ran', 0) + 1
            except Exception as exc:
                box['err'] = repr(exc)[:160]
                self.counts['second_failed'] = self.counts.get('second_failed', 0) + 1
        t = threading.Thread(target=hear_second, name='taiwanese-ear', daemon=True)
        t.start()
        p = dict(self.first.transcribe_samples(samples, language))
        self.counts['heard'] += 1
        label, failed = None, False
        if sensitive(p.get('text') or ''):
            # something like a phone or account number was heard: this text is never sent to a model (here or in
            # /api/intent). The page counts it as agreement from the text alone (12-05c: reading a number out is giving
            # in), shows it with the number masked and reminds the participant never to read one out
            self.counts['not_labelled_identifier'] = self.counts.get('not_labelled_identifier', 0) + 1
            p.update(ear_used='first', elapsed_ms=round((time.perf_counter() - start) * 1000, 2))
            return p
        if (p.get('text') or '').strip():
            try:
                label = self.classify(p['text'])
            except Exception:
                failed = True  # the classifier failed, not the ear: keep Paraformer's text; intent() will try again
        # 12-05c: OTHER with a rule_label is not "heard nothing": the written rules read a refusal or an own check in
        # Paraformer's text and the model did not say so too (common.judge()). That text stays; the page asks about it.
        if failed or (label is not None and (label.get('intent') != 'OTHER' or label.get('rule_label'))):
            if label is not None:
                self._last = (p['text'], label)
            p.update(ear_used='first', elapsed_ms=round((time.perf_counter() - start) * 1000, 2))
            return p
        t.join(5.0)
        d = dict(box.get('d') or {})
        if not (d.get('text') or '').strip():
            if label is not None:
                self._last = (p['text'], label)
            p.update(ear_used='first', second_error=box.get('err'), elapsed_ms=round((time.perf_counter() - start) * 1000, 2))
            return p
        self.counts['second_used'] += 1
        d.update(ear_used='second', first_text=p.get('text', ''), elapsed_ms=round((time.perf_counter() - start) * 1000, 2))
        return d

    def health(self):
        """/api/health: how often the Taiwanese ear's text was used, and which Dolphin heard (the chip, or its CPU spare)."""
        out = {'fallback_ear': dict(self.counts)}
        h = getattr(self.second, 'health', None)
        if h is not None:
            try:
                out.update(h())
            except Exception as exc:
                out['dolphin'] = {'error': repr(exc)[:160]}
        else:
            out['dolphin'] = {'switch': 'off', 'serving': 'host CPU', 'model': getattr(self.second, 'stt_model', None),
                              'served': {'cpu': self.counts.get('second_ran', 0)}}
        return out


class ChipDolphinEar:
    """The FallbackEar's Taiwanese ear (Dolphin) heard on the UGen300. On by default since 12-04 when the pack
    planb_hef/dolphin_base_q2 is there (ROBINSAVE_DOLPHIN_ON_CHIP=0 keeps Dolphin on the CPU; backends._dolphin_pack_on_chip).
    The chip child holds Dolphin-base (backends/dolphin_hef.py) next to the person detector, the card detector and the
    Taiwanese second ear's encoder; this proxy sends the samples there (a speech call: camera calls yield to it).
    The CPU Dolphin (SherpaEar('dolphin'), the spare) hears the turn instead when:
      the chip is not up yet / restarting / did not load Dolphin (memory, contexts: the reason is in /api/health),
      the slot stays busy past chip_process.WAIT_S['dolphin'] (ROBINSAVE_DOLPHIN_CHIP_WAIT_S, 1.5 s),
      the call fails. A hung or gone child is replaced (FallbackBackend.primary_down, as for the camera); two Dolphin
      errors in a row leave Dolphin on the CPU for that chip process (a new child tries again).
    Measured on the UGen300 (12-03, evaluation/results/hailo_dolphin_hef_dolphin_base_q2_masked_elders.json): 0.381 s a
    reply, Mandarin CER 19.2%, Taiwanese elders 16/36 with the rules of that day (CPU Dolphin 17/36)."""

    def __init__(self, spare=None, keep=200):
        self.spare = spare  # the CPU Dolphin; cpu_kit sets it
        self.chip = None    # FallbackBackend whose primary is a ChipProcess, bound once the child is up
        self.counts, self.cpu_why = {'chip': 0, 'cpu': 0}, {}
        self.chip_s, self.keep = [], keep
        self.strikes, self.off_for, self.last_error = 0, None, None
        self._lock = threading.Lock()

    @property
    def stt_model(self):
        return 'Dolphin-base · HEF (UGen300) / ' + getattr(self.spare, 'stt_model', 'no CPU Dolphin') + ' as spare'

    def bind(self, chip):
        self.chip = chip

    def why_not_chip(self):
        fb = self.chip
        if fb is None:
            return 'chip not up'
        if fb.primary_failed:
            return 'chip restarting'
        p = fb.primary
        if not getattr(p, 'dolphin_on_chip', False):
            return 'not loaded on the chip'
        # 12-06: off_for is the chip child's number (fb.recoveries, as the camera's generation()). It was id(p), and a
        # new ChipProcess can get the id of the one that was freed: Dolphin then stayed on the CPU for the new child too.
        if self.off_for is not None and self.off_for == getattr(fb, 'recoveries', 0):
            return 'chip Dolphin failed twice'
        return None

    def _failed(self, fb, p, exc):
        from . import FATAL_WORDS, is_timeout
        from .chip_process import ChipBusy, ChipGone, ChipHung
        if isinstance(exc, ChipBusy):
            return 'chip busy'
        self.last_error = (time.strftime('%H:%M:%S'), repr(exc)[:200])
        if isinstance(exc, (ChipHung, ChipGone)) or any(k in str(exc) for k in FATAL_WORDS):
            fb.primary_down(exc, p)  # replaced in the background, as for the camera; the CPU hears meanwhile (p: the child that failed)
            return 'chip restarting'
        if is_timeout(exc):
            return 'chip timeout'
        with self._lock:
            # 12-06c: the strikes are about ONE chip child. They outlived a restart: one error on child 1, then one on
            # child 2, and child 2 was marked "failed twice" after a single error. A child that has been replaced since
            # takes no strike and no mark: the new one starts clean.
            if p is not fb.primary:
                return 'chip error'
            child = getattr(fb, 'recoveries', 0)
            if getattr(self, 'strikes_of', None) != child:
                self.strikes, self.strikes_of = 0, child
            self.strikes += 1
            if self.strikes >= 2:
                self.strikes = 0
                self.off_for = child
                print(f'Dolphin on the chip failed twice, the CPU Dolphin hears from now on: {exc!r}', flush=True)
        return 'chip error'

    def transcribe_samples(self, samples, language='zh', *a, **k):
        if language != 'zh':
            raise ValueError('this ear hears Mandarin and Taiwanese only')
        start = time.perf_counter()
        why = self.why_not_chip()
        if why is None:
            fb = self.chip
            p = fb.primary
            try:
                r = p.dolphin(samples)
                self.strikes = 0
                with self._lock:
                    self.counts['chip'] += 1
                    if r.get('chip_s') is not None:
                        self.chip_s = (self.chip_s + [float(r['chip_s'])])[-self.keep:]
                text = normalize_transcript((r.get('text') or '').strip(), 'zh')
                ms = round((time.perf_counter() - start) * 1000, 2)
                JOBS.add('dolphin', ms, 'chip')
                return {'text': text[:240], 'backend': 'hailo', 'stt_engine': 'dolphin-chip', 'masked': r.get('masked'),
                        'chip_s': r.get('chip_s'), 'elapsed_ms': ms}
            except Exception as exc:
                why = self._failed(fb, p, exc)
        with self._lock:
            self.counts['cpu'] += 1
            self.cpu_why[why] = self.cpu_why.get(why, 0) + 1
        if self.spare is None:
            return {'text': '', 'stt_engine': 'none', 'dolphin_cpu_why': why}
        t0 = time.perf_counter()
        r = dict(self.spare.transcribe_samples(samples, language))
        JOBS.add('dolphin', (time.perf_counter() - t0) * 1000, 'cpu')
        r['dolphin_cpu_why'] = why
        return r

    def health(self):
        why = self.why_not_chip()
        s = sorted(self.chip_s)
        info = (getattr(getattr(self.chip, 'primary', None), 'info', None) or {}) if self.chip is not None else {}
        return {'dolphin': {'switch': 'on (default when the pack is there; ROBINSAVE_DOLPHIN_ON_CHIP=0 turns it off)', 'serving': 'UGen300' if why is None else 'host CPU',
                            'why_not_chip': why, 'served': dict(self.counts), 'cpu_why': dict(self.cpu_why),
                            'chip_s_median': round(statistics.median(s), 4) if s else None,   # true median (until 12-05: the upper of the two middle values)
                            'chip_s_p95': s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))] if s else None,
                            'chip_load_error': info.get('dolphin_error'), 'chip_check': info.get('dolphin_check'),
                            'last_error': self.last_error, 'cpu_spare': getattr(self.spare, 'stt_model', None)}}


class EarSwitch:
    """The station's backend with a different Mandarin ear: zh speech goes to `ear` (Paraformer on the host),
    English speech and every classifier call go to the backend (CPU, or the UGen300)."""

    def __init__(self, backend, ear):
        self.backend, self.ear = backend, ear
        self.stt_model = ear.stt_model + ' (zh) + ' + getattr(backend, 'stt_model', '?') + ' (en)'

    def __getattr__(self, name):
        if name in ('backend', 'ear'):
            raise AttributeError(name)
        return getattr(self.backend, name)

    def transcribe_samples(self, samples, language='zh', *args, **kwargs):
        if language == 'zh':
            return self.ear.transcribe_samples(samples, language)
        return self.backend.transcribe_samples(samples, language, *args, **kwargs)

    def health(self):
        # 12-06c: an error is said in the answer (both were swallowed: /api/health then showed a station with no backend
        # or no ear and no reason), and the rest of health still goes out
        out = {}
        try:
            out = dict(self.backend.health())
        except Exception as exc:
            out = {'health_error': f'{type(exc).__name__}: {exc}'[:200]}
        h = getattr(self.ear, 'health', None)
        if h is not None:
            try:
                out.update(h())
            except Exception as exc:
                out['ear_health_error'] = f'{type(exc).__name__}: {exc}'[:200]
        return out

    def intent(self, text, *args, **kwargs):
        take = getattr(self.ear, 'take_cached', None)  # FallbackEar already labelled this exact text
        hit = take(text) if take else None
        return hit if hit is not None else self.backend.intent(text, *args, **kwargs)
