"""Inference backends. Every backend exposes the two calls the station needs:
intent(text) -> {'intent', 'raw_model_intent', 'guard_applied', 'elapsed_ms'} and
transcribe_samples(float32 16 kHz mono, language) -> {'text', 'elapsed_ms'}.
"""
import os
import sys
import threading
import time


class BackendSwitching(RuntimeError):
    """The accelerator failed and the spare is still loading; the browser answers this turn with its rules."""


class FallbackBackend:
    """Run on the UGen300. A failed call starts warming the spare (CPU) in the background and
    answers that turn with the spare if it is ready, else fails fast so the browser's rules
    answer it. After max_errors consecutive device errors (e.g. the USB stick was pulled) the
    station stops using the accelerator. One transient error does not abandon it.
    prewarm=True loads the spare at start-up, for kits with RAM to spare.
    """

    def __init__(self, primary, make_spare, prewarm=False, max_errors=2):
        self.primary = self.active = primary
        self.make_spare = make_spare
        self.spare = None
        self.spare_error = None
        self.primary_failed = False
        self.fell_back = False
        self.errors = {}  # consecutive device errors per call type (intent, transcribe_samples)
        self.max_errors = max_errors
        self._lock = threading.Lock()
        self._loader = None
        if prewarm:
            self._load_spare_async()

    def __getattr__(self, name):  # device, stt_model, llm_model, ...
        if name in ('primary', 'active'):
            raise AttributeError(name)
        return getattr(self.active, name)

    def _load_spare_async(self):
        with self._lock:
            if self._loader is None:
                self._loader = threading.Thread(target=self._load_spare, name='spare-backend', daemon=True)
                self._loader.start()
            return self._loader

    def _load_spare(self):
        try:
            self.spare = self.make_spare()
        except Exception as exc:  # reported in /api/health; the browser keeps using rules
            self.spare_error = repr(exc)

    def _call(self, method, *args, **kwargs):
        if not self.primary_failed:
            try:
                result = getattr(self.primary, method)(*args, **kwargs)
                self.errors[method] = 0
                return result
            except Exception as exc:
                self.errors[method] = self.errors.get(method, 0) + 1
                print(f'accelerator error in {method} {self.errors[method]}/{self.max_errors}: {exc!r}', file=sys.stderr)
                self._load_spare_async()
                if self.errors[method] >= self.max_errors:
                    self.primary_failed = True
                    try:
                        self.primary.release()
                    except Exception:
                        pass
        if self.spare is None:
            raise BackendSwitching('accelerator unavailable; CPU backend loading')
        if self.primary_failed:
            self.active, self.fell_back = self.spare, True
        return getattr(self.spare, method)(*args, **kwargs)

    def intent(self, text, *args, **kwargs):
        return self._call('intent', text, *args, **kwargs)

    def transcribe_samples(self, *args, **kwargs):
        return self._call('transcribe_samples', *args, **kwargs)

    def health(self):
        inner = {}
        try:
            inner = self.active.health()
        except Exception:
            pass
        return {**inner, 'fallback': {'primary_failed': self.primary_failed, 'consecutive_errors': self.errors,
                                      'spare_ready': self.spare is not None, 'spare_error': self.spare_error}}

    def release(self):
        for be in {id(b): b for b in (self.primary, self.spare) if b is not None}.values():
            try:
                be.release()
            except Exception:
                pass


def load_backend(name, **kwargs):
    if name == 'cpu':
        from .cpu import CpuBackend
        return CpuBackend(**kwargs)
    if name == 'hailo':
        from .hailo import HailoBackend
        return HailoBackend()
    if name == 'auto':
        # The USB accelerator may enumerate after the service starts: retry for a while, and say why.
        deadline = time.time() + float(os.environ.get('ROBINSAVE_HAILO_WAIT_S', '30'))
        while True:
            try:
                from .hailo import HailoBackend
                primary = HailoBackend()
                break
            except Exception as exc:
                print(f'UGen300 not ready: {exc!r}', file=sys.stderr, flush=True)
                if type(exc).__name__ == 'SelfTestFailed' or time.time() >= deadline:  # only a missing device is worth retrying
                    print('Running on the CPU backend (fallback).', file=sys.stderr, flush=True)
                    return load_backend('cpu', **kwargs)
                time.sleep(3)
        return FallbackBackend(primary, lambda: load_backend('cpu', **kwargs))
    raise ValueError('Unknown backend: ' + name)
