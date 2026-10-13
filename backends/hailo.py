"""Hailo-10H backend: ASUS UGen300 (Stage II target).

Whisper-Small (default; Whisper-Base selectable) and Qwen2.5-1.5B-Instruct, compiled HEFs
from the Hailo GenAI model zoo, called through the official HailoRT Python API:
  hailo_platform.VDevice + hailo_platform.genai.Speech2Text / LLM
Requires HailoRT 5.x and Python >= 3.10 in a separate environment (see docs/NPU_PORT.md).

NPU-specific design:
* One shared VDevice keeps both models resident in the accelerator's 8 GB.
* Two "classifier personas" are prefilled once and snapshotted with LLM.save_context(),
  as Hailo's own agent example does (the snapshot is bytes held on the host): the intent
  labeller and the YES/NO money-moment check. Each turn restores a snapshot
  (load_context) and sends only the participant's reply. Whether restoring beats
  re-prefilling the ~650-token prefix is a Stage II measurement. Start-up runs an
  exact-label self-test; if it fails, start-up fails and --backend auto uses the CPU.
* Decoding uses llm.generate() as a streaming context, as hailo-apps' streaming.py does,
  with only the arguments used there (prompt, temperature, seed, max_generated_tokens).
  A deadline breaks out of the token loop, which stops decoding; a watchdog thread
  covers a device that hangs before the first token, and no call ever overlaps one
  that is still running.
* The host trims silence and cuts speech at pauses into <=10 s windows for the HEF,
  replacing the Silero VAD the CPU path gets from faster-whisper.
* Fail fast: short device timeouts, an exact-label self-test at start-up, and every
  device handle released if start-up fails half-way (no leaked VDevice on the kit).

Status: written against the published API and contract-tested with a stub
(tests/test_hailo_adapter.py). It has NOT yet run on UGen300 hardware.
"""
import concurrent.futures
import importlib
import os
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np

from .common import (CONFIRM_FEWSHOT, FEWSHOT, confirm_messages, decide, messages, normalize_transcript,
                     parse_label, speech_chunks)

ROOT = Path(__file__).resolve().parents[1]
HEF_DIR = ROOT / 'models' / 'hailo'
SHARED_GROUP = 'SHARED'      # one VDevice shared by both models (hailo-apps SHARED_VDEVICE_GROUP_ID)
INTENT_TIMEOUT_S = 4.0       # budget: TTFT + a few tokens; a stuck device must not stall the call
STT_TIMEOUT_MS = 12000       # per <=10 s window; Whisper-Small decodes ~10 tokens/s (vendor figure)
PREFILL_TIMEOUT_S = 30.0
LOCK_TIMEOUT_S = 1.0         # a busy or stuck device fails this turn fast instead of queueing


class SelfTestFailed(RuntimeError):
    """Deterministic: retrying start-up will not help, so --backend auto goes straight to the CPU."""


class _Held:
    """Context manager releasing a lock that was acquired with a timeout."""

    def __init__(self, lock):
        self.lock = lock

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.lock.release()


def first_token(out):
    """The first word of a model reply, upper-cased: 'COMPLY.' -> 'COMPLY', 'no' -> 'NO'."""
    m = re.search(r'[A-Za-z_]+', str(out))
    return m.group(0).upper() if m else ''


def _user(text):
    return [{'role': 'user', 'content': [{'type': 'text', 'text': text}]}]


class HailoBackend:
    device = 'ASUS UGen300 · Hailo-10H'
    llm_model = 'Qwen2.5-1.5B-Instruct · HEF'

    def __init__(self, stt_hef=None, llm_hef=None, warm_up=True):
        hp = importlib.import_module('hailo_platform')
        genai = importlib.import_module('hailo_platform.genai')
        stt_hef = Path(stt_hef or os.environ.get('ROBINSAVE_WHISPER_HEF', HEF_DIR / 'Whisper-Small.hef'))
        self.stt_model = stt_hef.stem + ' · HEF'
        llm_hef = Path(llm_hef or os.environ.get('ROBINSAVE_QWEN_HEF', HEF_DIR / 'Qwen2.5-1.5B-Instruct.hef'))
        self.vdevice = self.stt = self.llm = None
        self.lock = threading.Lock()  # one participant per station; serialise device calls
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix='hailo-llm')
        self.job = None  # last generation; it may outlive a host-side timeout
        self.abort = threading.Event()
        self.snapshots = {}
        self.self_test = {}
        try:
            params = hp.VDevice.create_params()
            params.group_id = SHARED_GROUP
            self.vdevice = hp.VDevice(params)
            self.stt = genai.Speech2Text(self.vdevice, str(stt_hef))
            self.llm = genai.LLM(self.vdevice, str(llm_hef))
            self.task = genai.Speech2TextTask.TRANSCRIBE
            self._snapshot('intent', lambda t: messages(t, structured=True), FEWSHOT)
            self._snapshot('confirm', lambda t: confirm_messages(t, structured=True), CONFIRM_FEWSHOT)
            if warm_up:
                warm = (0.1 * np.sin(np.linspace(0, 2000, 16000))).astype(np.float32)
                self.transcribe_samples(warm, 'zh')
        except Exception:
            self.release()  # a half-opened device must not stay claimed
            raise

    def _wait_idle(self, timeout_s):
        """A call that timed out on the host may still be running on the device: never overlap it."""
        if self.job is not None and not self.job.done():
            try:
                self.job.result(timeout=timeout_s)
            except concurrent.futures.TimeoutError:
                raise TimeoutError('device still busy with an earlier call') from None
            except Exception:
                pass  # the earlier call failed; its error was already reported

    def _stream(self, prompt, max_tokens):
        out = []
        with self.llm.generate(prompt=prompt, temperature=0.1, seed=17, max_generated_tokens=max_tokens) as gen:
            for token in gen:
                out.append(str(token))
                if self.abort.is_set():
                    break  # leaving the context stops decoding on the device
        return ''.join(out)

    def _generate(self, prompt, max_tokens, timeout_s):
        """Streamed generation with the public arguments only; the host enforces the time limit."""
        self.abort.clear()
        self.job = self.pool.submit(self._stream, prompt, max_tokens)
        try:
            return self.job.result(timeout=timeout_s)
        except concurrent.futures.TimeoutError:
            self.abort.set()  # stops at the next token; a device stuck before its first token is caught by _wait_idle
            raise TimeoutError('generation exceeded its time budget') from None

    def _device(self):
        if not self.lock.acquire(timeout=LOCK_TIMEOUT_S):
            raise TimeoutError('device busy')
        return _Held(self.lock)

    def _snapshot(self, name, builder, fewshot):
        """Prefill system prompt + examples once; the last example is the self-test."""
        example, expected = fewshot[-1]
        # builder(example) = system + every example pair + the last example again.
        # Dropping the final two messages leaves system + pairs ending on the last question.
        prompt = builder(example)[:-2]
        with self.lock:
            self.llm.clear_context()
            out = self._generate(prompt, 4, PREFILL_TIMEOUT_S)
            self.self_test[name] = {'expected': expected, 'got': out.strip()[:20], 'passed': first_token(out) == expected}
            if not self.self_test[name]['passed']:
                # A quantised model that misreads a known example must not classify participants.
                raise SelfTestFailed(f'Hailo self-test failed for {name}: expected {expected}, got {out.strip()[:20]!r}')
            try:
                self.snapshots[name] = self.llm.save_context()
            except Exception as exc:  # no snapshot support: full prompts every turn (slower, same answers)
                print(f'context snapshot unavailable for {name}: {exc!r}', file=sys.stderr)

    def _ask(self, name, builder, text, max_tokens):
        with self._device():
            self._wait_idle(1.0)
            if name in self.snapshots:
                self.llm.load_context(self.snapshots[name])
                prompt = _user(text)
            else:
                self.llm.clear_context()  # system messages are only accepted on a fresh context
                prompt = builder(text)
            return self._generate(prompt, max_tokens, INTENT_TIMEOUT_S)

    def raw_intent(self, text, constrained=None):
        # No decoding grammar on this path: a strict parser maps output to one of 7 labels (else OTHER).
        return parse_label(self._ask('intent', lambda t: messages(t, structured=True), text, 6))

    def confirm_comply(self, text):
        return first_token(self._ask('confirm', lambda t: confirm_messages(t, structured=True), text, 3)) == 'YES'

    def intent(self, text, constrained=None):
        start = time.perf_counter()
        raw = self.raw_intent(text)
        final, guarded = decide(text, raw, self.confirm_comply)
        return {'intent': final, 'raw_model_intent': raw, 'guard_applied': guarded,
                'backend': 'hailo', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def transcribe_samples(self, samples, language='zh', prompt=True):
        # prompt is accepted for interface parity; the HEF API has no initial-prompt input.
        start = time.perf_counter()
        parts = []
        with self._device():
            self._wait_idle(1.0)
            for chunk in speech_chunks(samples):
                segments = self.stt.generate_all_segments(audio_data=np.asarray(chunk, dtype='<f4'), task=self.task,
                                                          language=language, timeout_ms=STT_TIMEOUT_MS)
                parts.append(''.join(s.text for s in segments))
        text = normalize_transcript(''.join(parts).strip(), language)
        return {'text': text[:240], 'backend': 'hailo', 'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def health(self):
        return {'self_test': self.self_test, 'context_snapshots': sorted(self.snapshots)}

    def release(self):
        # Never free native handles while another thread is inside a device call.
        locked = self.lock.acquire(timeout=5)
        try:
            if not locked or (self.job is not None and not self.job.done()):
                print('release skipped: a device call is still running', file=sys.stderr)
                return
            for obj in (self.llm, self.stt, self.vdevice):
                if obj is None:
                    continue
                try:
                    obj.release()
                except Exception:
                    pass
            self.llm = self.stt = self.vdevice = None
        finally:
            if locked:
                self.lock.release()
            self.pool.shutdown(wait=False)
