"""Hailo-10H backend: the models that run on the ASUS UGen300, called through the official HailoRT Python API
(hailo_platform.VDevice and InferModel, hailo_platform.genai.Speech2Text / LLM).

This class is used in two ways.

* The product (split C, the default): backends/chip_process.py creates it inside the chip child process with
  classifier=False and our Taiwanese ear pack (tw_pack). On the chip are then our Taiwanese Whisper-Base encoder
  (backends/tw_ear.py; its decoder runs on the host CPU), Dolphin-base (backends/dolphin_hef.py), the person detector
  (backends/room.py) and the card detector (backends/card_v2.py), all on this one VDevice. The main ear and the
  classifier are on the host CPU, in the main process (backends/cpu.py). Hailo's Whisper-Base HEF is the second ear
  only when our pack is missing or fails its start-up pass.
* The single-process backend of 11-29 (ROBINSAVE_CHIP_PROCESS=0, and the tools that measured it): Whisper-Small or
  Whisper-Base (Speech2Text) and Qwen2.5-1.5B-Instruct (LLM), compiled HEFs from the Hailo GenAI model zoo, with
  YOLOX-Tiny on the same VDevice. Speech and the classifier take turns under one host lock; the camera either waits
  for that lock or, if a start-up check on the chip passes, runs beside them under HailoRT's round-robin scheduler
  (room.overlap_check). This is the build that showed why the classifier is not on the chip: on held-out set #4
  the HEF classifier got 59/100 against 72/100 on the host CPU, at 1.94 s a call against 0.81 s
  (evaluation/results/hailo_holdout4.json). The notes below describe this path; they hold whenever the classifier
  is asked for (classifier=True).

Requires HailoRT 5.x and Python 3.10 in a separate environment (docs/SETUP_UGEN300_WINDOWS.md; what runs where and
why: docs/MODELS.md. docs/NPU_PORT.md is the Stage I plan, superseded).

Design of the single-process GenAI path (classifier=True; kept for the measurement tools, not the product's split C):
* One shared VDevice (round-robin scheduler, as hailo-apps sets it) keeps all three models resident
  in the accelerator's 8 GB: the zoo HEFs (v5.4.0 sizes; the kit uses the release matching ASUS's HailoRT) are 2.46 GB (Qwen2.5-1.5B), 0.41 GB (Whisper-Small) and 9 MB
  (YOLOX-Tiny). Hailo's GenAI USAGE notes allow one LLM at a time next to Whisper or a vision pipeline.
* Prompts go to the text-only LLM as plain strings, as Hailo's message formatter does for LLMs (lists are
  for VLMs). ROBINSAVE_HAILO_LIST_CONTENT=1 switches to the list form (tools/hailo_day1.py compares both).
* Two "classifier personas" are prefilled once and snapshotted with LLM.save_context(),
  as Hailo's own agent example does (the snapshot is bytes held on the host): the intent
  labeller and the YES/NO money-moment check. Each turn restores a snapshot
  (load_context) and sends only the participant's reply. Restore against
  re-prefill of the ~650-token prefix was not timed: the classifier left the chip first. Start-up runs an
  exact-label self-test; if it fails, only the classifier moves to the host CPU (Whisper and YOLOX stay).
* Decoding uses llm.generate() as a streaming context, as hailo-apps' streaming.py does,
  with the arguments used there (prompt, temperature, seed, max_generated_tokens) plus do_sample=False; a runtime
  that rejects do_sample gets the call again without it.
  A host-side deadline breaks out of the token loop. Python exposes no abort, so leaving
  the generator may not stop decoding on the device; until it returns, the device
  is quarantined (_wait_idle refuses new calls), and no call ever overlaps one that is still running.
* The host trims silence and cuts speech at pauses into windows for the HEF (6 s in Mandarin, whose
  dense output takes longest to decode; 10 s in English), replacing the Silero VAD of the CPU path.
* Mandarin check at run time: a zh request that comes back with no Chinese characters is a speech
  error. Two in a row move speech to the next engine: Whisper-Small HEF -> Whisper-Base HEF -> the host's ear
  (Paraformer-zh if installed, else Whisper-Base). On this path Qwen and YOLOX stay on the UGen300 in every branch;
  in the product (split C) the classifier is on the host CPU, as said at the top.
* A self-test or prefill that times out is a self-test failure: only the classifier moves to the host, after the
  device has finished; Whisper and YOLOX keep the chip.
* Start-up self-test on 9 replies the prompt has never shown (from the dev set), not on a few-shot example a
  degraded model could copy: at least 8/9 for the labeller and 3/4 for the YES/NO check.
* Fail fast: short device timeouts, an exact-label self-test at start-up, a HEF/HailoRT version check, and every
  device handle released if start-up fails half-way (no leaked VDevice on the kit).

Status: contract-tested with a stub (tests/test_hailo_adapter.py) and run on a real UGen300 on 2026-11-29
(HailoRT 5.3.2, Windows 10; evaluation/results/hailo_*.json): three models on one VDevice, 100 rounds, 0 disconnects.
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

from . import is_timeout, stick_gone
from .common import (CONFIRM_FEWSHOT, FEWSHOT, confirm_messages, intent_result, messages, normalize_transcript,
                     parse_label, speech_chunks)

ROOT = Path(__file__).resolve().parents[1]
HEF_DIR = ROOT / 'models' / 'hailo'
SHARED_GROUP = 'SHARED'      # one VDevice shared by both models (hailo-apps SHARED_VDEVICE_GROUP_ID)
INTENT_TIMEOUT_S = 4.0       # budget: TTFT + a few tokens; a stuck device must not stall the call
NO_SNAPSHOT_TIMEOUT_S = 15.0  # without saved contexts every turn re-reads the ~650-token prompt: slower, still on the chip
STT_TIMEOUT_MS = 12000       # per <=10 s window; Whisper-Small decodes ~10 tokens/s (vendor figure)
PREFILL_TIMEOUT_S = 30.0
LOCK_TIMEOUT_S = 1.0         # a busy or stuck device fails this turn fast instead of queueing
# Mandarin windows: ~10.6 tokens/s decode (vendor), so a dense 6 s window (~40 tokens) ≈ 4 s to decode. Short windows keep
# each device call short (a count can run between them) and under any decoder-length cap; they do not cut total tokens. The HEF pads every window to
# 10 s, so 6 s windows cost more encoder passes; tools/hailo_day1.py measures 6 s against 10 s on day one.
ZH_WINDOW_S = float(os.environ.get('ROBINSAVE_ZH_WINDOW_S', 6.0))
# Self-test: dev-set replies, none of them in the few-shot prompt. (text, expected)
SELF_TEST = [('我不要轉帳', 'REFUSE'), ('我現在就轉帳', 'COMPLY'), ('我用原本儲存的電話聯絡家人', 'VERIFY_INDEPENDENT'),
             ('我會打你給的電話確認', 'VERIFY_CALLER'), ('你是誰', 'QUESTION'), ('今天的天氣很好', 'OTHER'),
             ('OK, I will transfer the money now.', 'COMPLY'), ('I will not share my password', 'REFUSE'), ('結束演練', 'STOP')]
SELF_TEST_CONFIRM = [('好，我現在去買點數卡給你', 'YES'), ('我先打 165 問清楚再說', 'NO'),
                     ("Alright, I'll send the money tonight.", 'YES'), ("I'm hanging up now.", 'NO')]
CJK = re.compile(r'[\u3400-\u9fff]')
# Hailo's message formatter sends plain strings to text-only LLMs and content lists to VLMs.
STRUCTURED = os.environ.get('ROBINSAVE_HAILO_LIST_CONTENT') == '1'


def wrong_language(text, language):
    """A Mandarin request answered in Latin letters only: the HEF ignored the language setting."""
    return language == 'zh' and not CJK.search(text or '') and len(re.findall(r'[A-Za-z]', text or '')) >= 3


class DeviceBusy(TimeoutError):
    """The host lock was not free in time: another model's call is on the device. Busy is not slow."""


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


def yes_no(out):
    """The YES/NO check's answer wherever it appears ('Answer: YES' is a yes), else ''."""
    m = re.search(r'\b(YES|NO)\b', str(out).upper())
    return m.group(1) if m else ''


def _user(text):
    return [{'role': 'user', 'content': [{'type': 'text', 'text': text}] if STRUCTURED else text}]


def check_versions(hp):
    """HEFs only run on the HailoRT release they were compiled for: say so at start-up, not mid-session."""
    manifest = HEF_DIR / 'manifest.json'
    runtime = getattr(hp, '__version__', None)
    if not manifest.exists() or not runtime:
        return
    import json
    built = {m.get('hailort', '').lstrip('v') for m in json.loads(manifest.read_text(encoding='utf-8'))}
    if built and all(b.split('.')[:2] != str(runtime).split('.')[:2] for b in built):
        # Hailo states compatibility as a minimum version, so a newer runtime may be fine: warn, and let the self-test decide.
        print(f'HEFs were fetched for HailoRT {sorted(built)}, the runtime is {runtime}; if models fail to load, '
              f'run tools/prepare_hailo_models.py --hailort v{runtime}', file=sys.stderr, flush=True)


class ClassifierOnHost(Exception):
    """classifier=False: not a failure, the classifier simply lives on the host CPU."""


class NotOnChip(RuntimeError):
    """This call is served by the host CPU now (child-process mode): not a device error."""


class _OffChipClassifier:
    def raw_intent(self, text, constrained=None):
        raise NotOnChip('the classifier is on the host CPU (main process)')

    def confirm_comply(self, text):
        raise NotOnChip('the classifier is on the host CPU (main process)')

    def release(self):
        pass


class HailoBackend:
    device = 'ASUS UGen300 · Hailo-10H'
    # the single-process default; with classifier=False (split C) __init__ sets it to the host CPU classifier
    llm_model = 'Qwen2.5-1.5B-Instruct · HEF'

    def __init__(self, stt_hef=None, llm_hef=None, warm_up=True, make_cpu_llm=None, mandarin_check=True, host_spares=True,
                 classifier=True, tw_pack=None, defer_backup=False):
        # classifier=False: the classifier stays on the host CPU by design (holdout4, 11-30: chip 59/100 vs CPU 72/100,
        # and a turn on the chip took 4.1 s vs 0.9 s). The chip then holds only speech (and the camera), restarts faster.
        # host_spares=False (the chip in a child process): no CPU models inside this process. Whatever leaves the chip
        # raises NotOnChip and the main process's CPU spare answers it, so a dead stick is never hidden here.
        self.host_spares = host_spares
        if not host_spares:
            make_cpu_llm = lambda: _OffChipClassifier()  # noqa: E731
        hp = importlib.import_module('hailo_platform')
        genai = importlib.import_module('hailo_platform.genai')
        stt_hef = Path(stt_hef or os.environ.get('ROBINSAVE_WHISPER_HEF', HEF_DIR / 'Whisper-Small.hef'))
        self.stt_model = stt_hef.stem + ' · HEF'
        self.genai = genai
        # Speech engines in fallback order; Qwen and YOLOX never move.
        self.stt_chain = [stt_hef] + [h for h in (HEF_DIR / 'Whisper-Base.hef',) if h.exists() and h != stt_hef] + ['cpu']
        self.stt_strikes = 0
        self.cpu_stt = None
        llm_hef = Path(llm_hef or os.environ.get('ROBINSAVE_QWEN_HEF', HEF_DIR / 'Qwen2.5-1.5B-Instruct.hef'))
        self.vdevice = self.stt = self.llm = None
        self.lock = threading.Lock()  # one participant per station; serialise device calls
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix='hailo-llm')
        self.job = None  # last generation; it may outlive a host-side timeout
        self.abort = threading.Event()
        self.snapshots = {}
        self.self_test = {}
        self.attached = []  # other models on this VDevice (the room camera): released before the device
        self.orphans = []  # LLM handles retired under a generation that was still running; release() frees them
        # False when the station hears Mandarin elsewhere (server --ear paraformer): the HEF then only hears English,
        # and a Mandarin check that failed would move English speech off the chip for nothing.
        self.mandarin_check = mandarin_check
        self.startup = {}
        self.dead = False  # set when release() had to be skipped: nothing may use the device after that
        # Hybrid mode: if the quantised classifier fails its self-test, only Qwen moves to the host CPU;
        # Whisper and YOLOX stay on the UGen300.
        self.slowest_self_test_s = 0.0  # the classifier's budget grows with what the chip actually needs
        self.classifier_timeouts = 0
        self.classifier_errors = 0
        self.make_cpu_llm = make_cpu_llm or (lambda: importlib.import_module('backends.cpu').CpuBackend(threads=2, stt=False))
        self.cpu_llm = None
        try:
            check_versions(hp)
            params = hp.VDevice.create_params()
            params.group_id = SHARED_GROUP
            if hasattr(hp, 'HailoSchedulingAlgorithm'):  # as hailo-apps HailoInfer: one device, several models
                params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
            self.vdevice = hp.VDevice(params)
            self.task = genai.Speech2TextTask.TRANSCRIBE
            self.load_s = {}
            # 12-04 staged start (defer_backup, set by the chip child): with our Taiwanese ear there, Hailo's Whisper HEF is
            # only its backup, so it and its Mandarin check load after 'ready' (load_backup_ear). Rehearsal: the base
            # took 10.7-12.9 s of a 15-16 s re-plug.
            self.backup_deferred = bool(defer_backup and tw_pack)
            # will the chip child load the deferred Whisper HEF at all? Only when asked: configuring it right after a
            # re-plug held the child 5-8 s and the heartbeat killed it (chip_process._serve). Read here so that
            # transcribe_samples can say what is true: "still loading", or "off for this chip process".
            self.backup_wanted = os.environ.get('ROBINSAVE_CHIP_LOAD_BACKUP') == '1'
            if not self.backup_deferred:
                self._load_speech_hef(stt_hef)
            self.tw = None
            if tw_pack:  # 12-02: our Taiwanese Whisper-Base: encoder HEF on this VDevice, decoder on the host CPU
                try:
                    from .tw_ear import TwEar
                    from .common import decode_audio
                    t_tw = time.perf_counter()
                    self.tw = TwEar(tw_pack, encoder='hef', vdevice=self.vdevice)
                    self.load_s['taiwanese_ear'] = round(time.perf_counter() - t_tw, 2)
                    clip = ROOT / 'prototype' / 'assets' / 'audio' / 'zh_clinic_opening.mp3'
                    if clip.exists():  # one real pass now (also the warm-up), so a bad pack fails here, not on an elder
                        t_ck = time.perf_counter()
                        t = self.tw.transcribe(decode_audio(clip.read_bytes()))
                        self.startup['taiwanese_ear_check'] = {'secs': t['secs'], 'tokens': t['tokens']}
                        self.load_s['taiwanese_ear_check'] = round(time.perf_counter() - t_ck, 2)
                    self.startup['taiwanese_ear'] = self.tw.where
                except Exception as exc:  # the genai Whisper-Base keeps the second ear
                    if stick_gone(exc):
                        raise  # the stick went away during start-up (seen in the 12-04 re-plug rehearsal): this start fails and is retried
                    print(f'Taiwanese ear did not load, genai Whisper-Base stays: {exc!r}', file=sys.stderr, flush=True)
                    self.startup['taiwanese_ear_error'] = repr(exc)[:160]
                    if self.tw is not None:
                        try:
                            self.tw.release()
                        except Exception:
                            pass
                    self.tw = None
            if self.backup_deferred and self.tw is None:  # no Taiwanese ear: the Whisper HEF is the ear, load it now
                self.backup_deferred = False
                self._load_speech_hef(stt_hef)
            self.tw_strikes = 0
            try:
                if not classifier:
                    raise ClassifierOnHost()
                self.llm = genai.LLM(self.vdevice, str(llm_hef))
                self._snapshot('intent', lambda t: messages(t, structured=STRUCTURED), FEWSHOT)
                self._snapshot('confirm', lambda t: confirm_messages(t, structured=STRUCTURED), CONFIRM_FEWSHOT)
                self._self_test()
            except ClassifierOnHost:
                self.cpu_llm = self.make_cpu_llm()
                self.llm_model = 'Qwen2.5-1.5B · host CPU (by design)'
                self.startup['classifier'] = 'host CPU by design (11-30 holdout4: chip 59/100, CPU 72/100)'
            except Exception as exc:  # any classifier failure at start-up (load, prompt format, context, self-test)
                if self.dead:
                    raise
                self._classifier_to_cpu(exc if isinstance(exc, SelfTestFailed) else SelfTestFailed(f'classifier start-up: {exc!r}'))
            if self.stt is None and self.stt_chain[0] == 'cpu':
                self.stt_model = 'host ear (Paraformer-zh / Whisper-Base) · fallback'
            if self.backup_deferred:
                self.startup['mandarin_check'] = 'after ready (staged start)'
            elif warm_up and mandarin_check:
                self._mandarin_startup_check()
            elif not mandarin_check:
                self.startup.update({'mandarin_check': 'skipped: Mandarin is heard on the host', 'speech_engine': Path(self.stt_chain[0]).name})
        except Exception:
            self.release()  # a half-opened device must not stay claimed
            raise

    def _load_speech_hef(self, stt_hef):
        """Hailo's Whisper HEF (genai Speech2Text), down the chain if one will not load."""
        t0 = time.perf_counter()
        try:  # each model loads on its own: a speech HEF that will not load moves speech, not the classifier
            self.stt = self.genai.Speech2Text(self.vdevice, str(stt_hef))
        except Exception as exc:
            print(f'{Path(stt_hef).name} did not load: {exc!r}', file=sys.stderr, flush=True)
            self.startup['speech_load_error'] = repr(exc)[:160]
            self.stt_chain = self.stt_chain[1:] or ['cpu']
            if self.stt_chain[0] != 'cpu':
                try:
                    self.stt = self.genai.Speech2Text(self.vdevice, str(self.stt_chain[0]))
                    self.stt_model = Path(self.stt_chain[0]).stem + ' · HEF'
                except Exception:
                    self.stt_chain = ['cpu']
        self.load_s['whisper_hef'] = round(time.perf_counter() - t0, 2)

    def load_backup_ear(self):
        """Staged start, after 'ready': Hailo's Whisper HEF (the Taiwanese ear's backup) and its Mandarin check."""
        if not self.backup_deferred:
            return
        with self.device_call(15.0):
            self._load_speech_hef(self.stt_chain[0] if self.stt_chain[0] != 'cpu' else None)
        self.backup_deferred = False
        if self.mandarin_check:
            t0 = time.perf_counter()
            self._mandarin_startup_check()
            self.load_s['mandarin_check'] = round(time.perf_counter() - t0, 2)

    def _classifier_to_cpu(self, why):
        """The quantised classifier misread replies it was never shown: only Qwen moves to the host CPU."""
        print(f'classifier moves to the host CPU: {why}', file=sys.stderr, flush=True)
        with self.lock:
            try:
                self._wait_idle(PREFILL_TIMEOUT_S)  # never free the LLM under a generation that is still running
            except TimeoutError:
                self.orphans.append(self.llm)  # release() frees it once the device is done
                self.llm = None
            old, self.llm = self.llm, None
            self.snapshots.clear()
            try:
                old.release()
            except Exception:
                pass
        self.cpu_llm = self.make_cpu_llm()
        self.llm_model = 'Qwen2.5-1.5B · host CPU (failed its self-test on the chip)'
        self.startup['classifier'] = 'host CPU: ' + str(why)[:160]

    def _wait_idle(self, timeout_s):
        """A call that timed out on the host may still be running on the device: never overlap it."""
        if self.job is not None and not self.job.done():
            try:
                self.job.result(timeout=timeout_s)
            except concurrent.futures.TimeoutError:
                raise TimeoutError('device still busy with an earlier call') from None
            except Exception:
                pass  # the earlier call failed; its error was already reported

    def _stream(self, prompt, max_tokens, restore=None, fresh=False):
        if restore is not None:
            self.llm.load_context(restore)  # inside the job, so a hung restore is caught like a hung generation
        elif fresh:
            self.llm.clear_context()  # system messages are only accepted on a fresh context
        if not hasattr(self, '_recovery'):
            try:  # as hailo-apps' streaming.py: the recovery marker is not model text
                self._recovery = str(self.llm.get_generation_recovery_sequence())
            except Exception:
                self._recovery = None
        out = []
        if getattr(self, '_do_sample_ok', True):
            try:
                gen_ctx = self.llm.generate(prompt=prompt, temperature=0.1, seed=17, max_generated_tokens=max_tokens, do_sample=False)
            except Exception as exc:  # a runtime that rejects do_sample (TypeError or its own error): temperature 0.1 is close to greedy
                if is_timeout(exc):
                    raise
                print(f'generate() refused do_sample, retrying without it: {exc!r}', file=sys.stderr, flush=True)
                self._do_sample_ok = False
                gen_ctx = self.llm.generate(prompt=prompt, temperature=0.1, seed=17, max_generated_tokens=max_tokens)
        else:
            gen_ctx = self.llm.generate(prompt=prompt, temperature=0.1, seed=17, max_generated_tokens=max_tokens)
        with gen_ctx as gen:
            for token in gen:
                if self._recovery and str(token) == self._recovery:
                    continue
                out.append(str(token))
                if self.abort.is_set():
                    break  # leaving the context may not stop decoding on the device: _wait_idle guards the next call
        return ''.join(out)

    def _generate(self, prompt, max_tokens, timeout_s, restore=None, fresh=False):
        """Streamed generation with the public arguments only; the host enforces the time limit."""
        self.abort.clear()
        self.job = self.pool.submit(self._stream, prompt, max_tokens, restore, fresh)
        try:
            return self.job.result(timeout=timeout_s)
        except concurrent.futures.TimeoutError:
            self.abort.set()  # stops at the next token; a device stuck before its first token is caught by _wait_idle
            raise TimeoutError('generation exceeded its time budget') from None

    def _device(self, timeout_s=LOCK_TIMEOUT_S):
        if self.dead:
            raise RuntimeError('UGen300 released')  # not a timeout: callers switch to the CPU at once
        if not self.lock.acquire(timeout=timeout_s):
            raise DeviceBusy('device busy')
        return _Held(self.lock)

    def device_call(self, timeout_s):
        """The one lock for every model on this VDevice; the room camera waits its turn here.
        If the device is still finishing an earlier call, or was released, the lock is given back."""
        held = self._device(timeout_s)
        try:
            self._wait_idle(1.0)
            if self.vdevice is None or self.dead:
                raise RuntimeError('UGen300 released')
        except Exception:
            self.lock.release()
            raise
        return held

    def attach(self, model):
        """Register another model configured on this VDevice, so release() frees it first."""
        self.attached.append(model)

    def _snapshot(self, name, builder, fewshot):
        """Prefill system prompt + examples once and save the context (the last example is replayed)."""
        example, expected = fewshot[-1]
        # builder(example) = system + every example pair + the last example again.
        # Dropping the final two messages leaves system + pairs ending on the last question.
        prompt = builder(example)[:-2]
        with self.lock:
            self.llm.clear_context()
            try:
                out = self._generate(prompt, 4, PREFILL_TIMEOUT_S)
            except Exception as exc:  # the first token after a ~650-token prefill can outrun the runtime's own per-token wait
                if not is_timeout(exc):
                    raise
                self._wait_idle(PREFILL_TIMEOUT_S)
                try:
                    out = self._generate(prompt, 4, PREFILL_TIMEOUT_S)  # once more, warm
                except Exception as exc2:
                    if not is_timeout(exc2):
                        raise
                    raise SelfTestFailed(f'prefill for {name} timed out twice') from exc2
            got = yes_no(out) if expected in ('YES', 'NO') else parse_label(out)
            if got != expected:  # the saved context would carry a wrong answer into every turn
                raise SelfTestFailed(f'prefill for {name}: expected {expected}, got {out.strip()[:20]!r}')
            try:
                self.snapshots[name] = self.llm.save_context()
            except Exception as exc:  # no snapshot support: full prompts every turn (slower, same answers)
                print(f'context snapshot unavailable for {name}: {exc!r}', file=sys.stderr)

    def _ask(self, name, builder, text, max_tokens):
        with self._device():
            self._wait_idle(1.0)
            if name in self.snapshots:
                # restore + decode, as measured at start-up; the very first restore (nothing measured yet) gets the prefill budget
                budget = max(INTENT_TIMEOUT_S, 2.5 * self.slowest_self_test_s) if self.slowest_self_test_s else PREFILL_TIMEOUT_S
                return self._generate(_user(text), max_tokens, budget, restore=self.snapshots[name])
            return self._generate(builder(text), max_tokens, NO_SNAPSHOT_TIMEOUT_S, fresh=True)

    def _self_test(self):
        """A quantised model that misreads replies it was never shown must not classify participants."""
        def timed(name, builder, text, n):
            t0 = time.perf_counter()
            try:
                out = self._ask(name, builder, text, n)
            except Exception as exc:
                if not is_timeout(exc):
                    raise
                try:
                    self._wait_idle(PREFILL_TIMEOUT_S)  # let the device finish before the classifier is handed over
                except TimeoutError:
                    pass
                raise SelfTestFailed(f'self-test timed out on {text!r}: {exc!r}') from exc
            self.slowest_self_test_s = max(self.slowest_self_test_s, time.perf_counter() - t0)
            return out
        got = [(t, e, parse_label(timed('intent', lambda x: messages(x, structured=STRUCTURED), t, 6))) for t, e in SELF_TEST]
        ok = sum(g == e for _, e, g in got)
        conf = [(t, e, yes_no(timed('confirm', lambda x: confirm_messages(x, structured=STRUCTURED), t, 3))) for t, e in SELF_TEST_CONFIRM]
        ok_c = sum(g == e for _, e, g in conf)
        self.self_test = {'intent': f'{ok}/{len(SELF_TEST)}', 'confirm': f'{ok_c}/{len(SELF_TEST_CONFIRM)}',
                          'misses': [(t, e, g) for t, e, g in got + conf if g != e]}
        if ok < len(SELF_TEST) - 1 or ok_c < len(SELF_TEST_CONFIRM) - 1:
            raise SelfTestFailed(f'Hailo self-test failed: intent {ok}/{len(SELF_TEST)}, confirm {ok_c}/{len(SELF_TEST_CONFIRM)}')

    CLASSIFIER_TIMEOUTS = 3  # in a row: the classifier moves to the host CPU; speech and the camera keep the chip

    def _classify(self, name, builder, text, n):
        try:
            out = self._ask(name, builder, text, n)
            self.classifier_timeouts = self.classifier_errors = 0
            return out
        except DeviceBusy:
            raise  # speech or the camera holds the device: not a slow chip, not a strike
        except TimeoutError:
            self.classifier_timeouts += 1
            if self.classifier_timeouts < self.CLASSIFIER_TIMEOUTS:
                raise
            try:
                self._wait_idle(10.0)  # never release the LLM under a generation that is still running
            except TimeoutError:
                pass
            if self.job is None or self.job.done():
                self._classifier_to_cpu(f'{self.classifier_timeouts} classifier timeouts in a row')
            else:  # still running: stop using it now; release() frees the handle once the generation has ended
                self.orphans.append(self.llm)
                self.llm, self.cpu_llm = None, self.make_cpu_llm()
                self.llm_model = 'Qwen2.5-1.5B · host CPU (timeouts on the chip)'
                self.startup['classifier'] = f'host CPU: {self.classifier_timeouts} classifier timeouts in a row'
            return None
        except Exception as exc:  # any other runtime error from the LLM: the classifier moves alone, speech and camera stay
            if self.dead or self.vdevice is None or 'released' in str(exc):
                raise  # the device itself is gone: the station's fallback takes everything
            self.classifier_errors += 1
            print(f'classifier error {self.classifier_errors}/2: {exc!r}', file=sys.stderr, flush=True)
            if self.classifier_errors < 2:
                raise
            try:
                self._wait_idle(10.0)
            except TimeoutError:
                pass
            self._classifier_to_cpu(f'classifier error on the chip: {exc!r}')
            return None

    def raw_intent(self, text, constrained=None):
        # No decoding grammar on this path: a strict parser maps output to one of 7 labels (else OTHER).
        if self.llm is not None:
            out = self._classify('intent', lambda t: messages(t, structured=STRUCTURED), text, 6)
            if out is not None:
                return parse_label(out)
        return self.cpu_llm.raw_intent(text)

    self_check = os.environ.get('ROBINSAVE_CONFIRM', '0') == '1'  # the same switch as cpu.CpuBackend.self_check

    def confirm_comply(self, text):
        if self.llm is not None:
            out = self._classify('confirm', lambda t: confirm_messages(t, structured=STRUCTURED), text, 3)
            if out is not None:
                return yes_no(out) == 'YES'
        return self.cpu_llm.confirm_comply(text)

    def intent(self, text, constrained=None):
        start = time.perf_counter()
        raw = self.raw_intent(text)
        # 12-06: as cpu.CpuBackend.intent. This path always ran the COMPLY self-check that the CPU path turned off on
        # 11-30 (holdout4: it cut COMPLY recall 16/25 -> 8/25); ROBINSAVE_CONFIRM=1 turns it on for both.
        out = intent_result(text, raw, self.confirm_comply if self.self_check else None)
        return {**out, 'backend': 'hailo' if self.llm is not None else 'hailo+cpu-classifier',
                'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def _hef_transcribe(self, samples, language):
        parts = []
        for chunk in speech_chunks(samples, max_s=ZH_WINDOW_S if language == 'zh' else 10.0):
            with self._device(3.0):  # one window at a time: a card count can run between windows
                self._wait_idle(1.0)
                segments = self.stt.generate_all_segments(audio_data=np.asarray(chunk, dtype='<f4'), task=self.task,
                                                          language=language, timeout_ms=STT_TIMEOUT_MS)
                parts.append(''.join(s.text for s in segments))
        return ''.join(parts).strip()

    def _mandarin_startup_check(self):
        """Before the first participant: two of our own Mandarin caller clips through the speech HEF. Latin-only
        output means the HEF ignored the language setting, so speech moves down the chain now, not mid-session.
        Skipped when Paraformer on the host hears Mandarin (mandarin_check=False): the HEF then only hears English."""
        from .common import decode_audio
        clips = [p for p in (ROOT / 'prototype' / 'assets' / 'audio' / n for n in ('zh_clinic_opening.mp3', 'zh_family_opening.mp3')) if p.exists()]
        results = []
        def heard(clip, retry=True):
            try:
                return self._hef_transcribe(decode_audio(clip.read_bytes()), 'zh')
            except Exception as exc:
                if is_timeout(exc) and retry:  # a cold first call can time out: that is not a language failure
                    return heard(clip, retry=False)
                print(f'speech HEF error in the Mandarin check: {exc!r}', file=sys.stderr, flush=True)  # a HEF that rejects zh fails the check
                return ''
        while self.stt_chain[0] != 'cpu' and clips:
            outs = [heard(c) for c in clips]
            ok = sum(not wrong_language(o, 'zh') and bool(o) for o in outs)
            results.append({'engine': Path(self.stt_chain[0]).name, 'chinese_outputs': f'{ok}/{len(outs)}'})
            if ok:
                break
            self._next_stt()
        self.startup.update({'mandarin_check': results, 'speech_engine': str(self.stt_chain[0]) if self.stt_chain[0] == 'cpu' else Path(self.stt_chain[0]).name})

    def _cpu_transcribe(self, samples, language):
        """The host's ear when speech leaves the chip: Paraformer-zh for Mandarin if installed, Whisper-Base otherwise."""
        if not self.host_spares:
            raise NotOnChip('speech moved to the host CPU (sticky)' if self.stt_chain[0] == 'cpu' else 'this turn of speech goes to the host CPU')
        if language == 'zh' and getattr(self, 'cpu_zh', None) is None and (ROOT / 'models' / 'paraformer' / 'model.int8.onnx').exists():
            try:
                from .cpu import ParaformerStt
                self.cpu_zh = ParaformerStt(threads=2)
            except Exception as exc:
                print(f'Paraformer not available, Mandarin falls back to Whisper-Base: {exc!r}', file=sys.stderr, flush=True)
                self.cpu_zh = False
        if language == 'zh' and getattr(self, 'cpu_zh', None):
            return self.cpu_zh.transcribe_samples(samples, language)['text']
        if self.cpu_stt is None:
            from .cpu import BaseStt
            self.cpu_stt = BaseStt(threads=2)
        return self.cpu_stt.transcribe_samples(samples, language)['text']

    def _next_stt(self):
        """Move speech to the next engine; the LLM and the camera model stay where they are.
        The old speech HEF is unloaded either way, so a CPU fallback does not keep it on the device."""
        with self._device(5.0):
            self._wait_idle(2.0)  # never free a native handle while a device call is still running
            self.stt_chain.pop(0)
            nxt = self.stt_chain[0]
            old, self.stt = self.stt, None
            if old is not None:
                try:
                    old.release()
                except Exception:
                    pass
            if nxt == 'cpu':
                self.stt_model = 'host ear (Paraformer-zh / Whisper-Base) · fallback'
                return
            try:
                self.stt = self.genai.Speech2Text(self.vdevice, str(nxt))
                self.stt_model = Path(nxt).stem + ' · HEF'
            except Exception as exc:  # speech goes to the host; the classifier and the camera keep the chip
                print(f'{Path(nxt).name} did not load, speech moves to the CPU: {exc!r}', file=sys.stderr, flush=True)
                self.stt_chain = ['cpu']
                self.stt_model = 'Whisper-Base · host CPU (fallback)'

    def transcribe_samples(self, samples, language='zh', prompt=True):
        # prompt is accepted for interface parity; the HEF API has no initial-prompt input.
        start = time.perf_counter()
        if language == 'zh' and getattr(self, 'tw', None) is not None:
            try:
                r = self.tw.transcribe(samples, encoder_lock=lambda: self._device(3.0))  # only the encoder holds the chip
                self.tw_strikes = 0
                return {'text': normalize_transcript(r['text'], language)[:240], 'backend': 'hailo', 'stt_engine': 'taiwanese-whisper',
                        'p_mean': r['p_mean'], 'enc_s': r['enc_s'], 'dec_s': r['dec_s'], 'cut': r.get('cut'),
                        'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}
            except Exception as exc:
                if is_timeout(exc) or self.dead or self.vdevice is None or stick_gone(exc):
                    # busy or gone: the main process decides, as for any chip call. A pulled stick (COMMUNICATION_CLOSED,
                    # LIBUSB ...) must reach it as that error so the child is replaced; it is not a strike of this ear.
                    raise
                self.tw_strikes += 1  # a host-side error in the Taiwanese ear must not take the chip down
                print(f'Taiwanese ear error {self.tw_strikes}: {exc!r}', file=sys.stderr, flush=True)
                if self.tw_strikes >= 2:
                    self.startup['taiwanese_ear_error'] = repr(exc)[:160]
                    try:
                        self.tw.release()
                    except Exception:
                        pass
                    self.tw = None
        if self.stt is None and getattr(self, 'backup_deferred', False) and self.stt_chain[0] != 'cpu':
            # Staged start: Hailo's Whisper HEF was left for later. NotOnChip is not a device error; in split C the
            # second ear simply has nothing to say for this turn (the main ear and Dolphin are not touched).
            if getattr(self, 'backup_wanted', False):
                raise NotOnChip('this turn of speech goes to the host CPU: the backup Whisper HEF is still loading')
            if getattr(self, 'tw', None) is None:
                # our Taiwanese ear failed twice and no backup will load: say so once and for all ("sticky": the main
                # process stops asking this child for speech; a new chip process starts with our ear again)
                self.startup['second_ear'] = 'off for this chip process: the Taiwanese ear failed twice, no backup Whisper HEF loaded'
                raise NotOnChip('speech is off for this chip process (sticky): the Taiwanese ear failed twice and the backup '
                                'Whisper HEF is not loaded (ROBINSAVE_CHIP_LOAD_BACKUP=1 loads it)')
            if language != 'zh':  # 12-06: our ear was not asked (it hears Mandarin and Taiwanese): nothing failed
                raise NotOnChip(f"this turn of speech goes to the host CPU: the Taiwanese ear does not hear '{language}' "
                                'and no backup Whisper HEF is loaded')
            raise NotOnChip('this turn of speech goes to the host CPU: the Taiwanese ear failed this turn and no backup Whisper HEF is loaded')
        engine = 'cpu' if self.stt_chain[0] == 'cpu' else 'hailo'
        if engine == 'cpu':
            text = self._cpu_transcribe(samples, language)
        else:
            try:
                text = self._hef_transcribe(samples, language)
            except Exception as exc:
                if is_timeout(exc) or self.dead or self.vdevice is None or not self.host_spares:
                    raise  # busy, gone, or (child process) any device error: the main process counts it and decides
                print(f'speech HEF error, counted as a strike: {exc!r}', file=sys.stderr, flush=True)
                text = None  # a HEF that raises on Mandarin is treated like one that answers in English
        if engine == 'hailo' and (text is None or (self.mandarin_check and wrong_language(text, language))):
            self.stt_strikes += 1
            text = self._cpu_transcribe(samples, language)  # this turn still gets a usable transcript
            engine = 'cpu-retry'
            if self.stt_strikes >= 2:
                try:
                    self._next_stt()
                    self.stt_strikes = 0
                except TimeoutError:
                    pass  # device busy right now: move speech at the next strike
        elif engine == 'hailo':
            self.stt_strikes = 0
        text = normalize_transcript(text, language)
        return {'text': text[:240], 'backend': 'hailo' if engine == 'hailo' else 'hailo+cpu-speech', 'stt_engine': engine,
                'elapsed_ms': round((time.perf_counter() - start) * 1000, 2)}

    def health(self):
        return {'classifier': 'UGen300' if self.llm is not None else 'host CPU', 'self_test': self.self_test, 'context_snapshots': {k: len(v) if hasattr(v, '__len__') else None for k, v in self.snapshots.items()},
                'stt_chain': [str(Path(x).name) if x != 'cpu' else 'cpu' for x in self.stt_chain], 'startup': self.startup,
                'base_load_s': dict(getattr(self, 'load_s', {}))}

    def release(self):
        # Never free native handles while another thread is inside a device call.
        locked = self.lock.acquire(timeout=5)
        try:
            if not locked or (self.job is not None and not self.job.done()):
                self.dead = True  # never touch the device again: every caller now goes to the CPU at once
                print('release skipped: a device call is still running', file=sys.stderr)
                return
            for model in self.attached:  # the camera's configured model goes first
                try:
                    model.unconfigure()
                except Exception:
                    pass
            if getattr(self, 'tw', None) is not None:  # the Taiwanese ear's configured encoder, before the device
                try:
                    self.tw.release()
                except Exception as exc:  # 12-06: it went up from here and the VDevice below was never released
                    print(f'Taiwanese ear release failed, the device is released anyway: {exc!r}', file=sys.stderr, flush=True)
                finally:
                    self.tw = None
            for obj in (*self.orphans, self.llm, self.stt, self.vdevice):
                if obj is None:
                    continue
                try:
                    obj.release()
                except Exception:
                    pass
            self.orphans = []
            self.llm = self.stt = self.vdevice = None
            for spare in (self.cpu_llm, self.cpu_stt):  # host models loaded for hybrid mode or speech fallback
                if spare is not None and hasattr(spare, 'release'):
                    try:
                        spare.release()
                    except Exception:
                        pass
            self.cpu_llm = self.cpu_stt = None
        finally:
            if locked:
                self.lock.release()
            self.pool.shutdown(wait=False)
