"""CPU backend (Stage I): faster-whisper Whisper-Base INT8 + llama.cpp Qwen2.5-1.5B Q4_K_M."""
import os
import threading
import time
from pathlib import Path

from .common import ASR_PROMPT, LABEL_GRAMMAR, confirm_messages, decide, messages, normalize_transcript, parse_label

ROOT = Path(__file__).resolve().parents[1]


class CpuBackend:
    device = 'CPU'
    stt_model = 'Whisper-Base · INT8'
    llm_model = 'Qwen2.5-1.5B · Q4_K_M'

    def __init__(self, threads=6):
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
        from faster_whisper import WhisperModel
        from llama_cpp import Llama
        self.threads = threads
        self.lock = threading.Lock()
        self.stt = WhisperModel(str(ROOT / 'models' / 'whisper-base'), device='cpu', compute_type='int8',
                                cpu_threads=threads, local_files_only=True)
        # n_gpu_layers=0: an installed NVIDIA GPU is deliberately not used.
        self.llm = Llama(model_path=str(ROOT / 'models' / 'qwen' / 'qwen2.5-1.5b-instruct-q4_k_m.gguf'),
                         n_gpu_layers=0, n_ctx=1536, n_threads=threads, verbose=False, seed=17, chat_format='chatml')
        # Warm-up so the first participant turn is not a cold start (prompt prefix gets cached).
        self.raw_intent('我要掛電話了')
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

    self_check = True

    def confirm_comply(self, text):
        with self.lock:
            r = self.llm.create_chat_completion(messages=confirm_messages(text), max_tokens=3, temperature=0)
        return 'YES' in r['choices'][0]['message']['content'].upper()

    def intent(self, text, constrained=False):
        start = time.perf_counter()
        raw = self.raw_intent(text, constrained)
        final, guarded = decide(text, raw, self.confirm_comply if self.self_check else None)
        return {'intent': final, 'raw_model_intent': raw, 'guard_applied': guarded,
                'backend': 'cpu', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def transcribe_samples(self, samples, language='zh', prompt=True):
        start = time.perf_counter()
        with self.lock:
            segments, _ = self.stt.transcribe(samples, language=language, beam_size=3, vad_filter=True,
                                              condition_on_previous_text=False,
                                              initial_prompt=ASR_PROMPT.get(language) if prompt else None)
            text = normalize_transcript(''.join(s.text for s in segments).strip(), language)
        return {'text': text[:240], 'backend': 'cpu', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def health(self):
        return {'threads': self.threads}

    def release(self):
        self.llm = None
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
