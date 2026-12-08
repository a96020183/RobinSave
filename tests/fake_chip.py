"""Stand-in for HailoBackend inside the chip child process (tests/test_chip_process.py and the other chip tests).
Special texts: HANG (no answer), CRASH (the process dies), BUSY (a HailoRT-style timeout), BOOM (an ordinary error)."""
import os
import time


def _freeze(seconds=120):
    """The whole child stops answering, as when native code hangs with the GIL held (a pyHailoRT call on HailoRT 5.3.2 /
    Windows): ctypes.PyDLL keeps the GIL for the length of the call, so the child's main loop cannot answer the pipe."""
    import ctypes
    if os.name == 'nt':
        ctypes.PyDLL('kernel32.dll').Sleep(int(seconds * 1000))
    else:
        ctypes.PyDLL(None).sleep(int(seconds))


class FakeChip:
    stt_model = 'Fake-Whisper · HEF'
    llm_model = 'Fake-Qwen · HEF'

    def __init__(self, **kw):
        self.kw = kw
        if os.environ.get('FAKE_CHIP_START_FAIL') == '1':
            raise RuntimeError('no UGen300 found')
        if os.environ.get('FAKE_CHIP_START_HANG'):   # seconds: the device open that does not come back
            time.sleep(float(os.environ['FAKE_CHIP_START_HANG']))

    def _act(self, text):
        if text == 'HANG':
            time.sleep(120)
        if text == 'SLOW':
            time.sleep(1.5)
        if text == 'CRASH':
            os._exit(3)
        if text == 'BUSY':
            raise TimeoutError('HAILO_TIMEOUT')
        if text == 'BOOM':
            raise ValueError('bad input')
        if text == 'OFFCHIP':
            from backends.hailo import NotOnChip
            raise NotOnChip('the classifier is on the host CPU (main process)')

    def intent(self, text, *a, **kw):
        self._act(text)
        return {'intent': 'REFUSE', 'pid': os.getpid()}

    def transcribe_samples(self, samples, language='zh'):
        self._act(samples if isinstance(samples, str) else '')
        # FAKE_CHIP_EAR_FILE holds what this chip hears, read at every call (the known-answer check: a chip that starts
        # to return wrong text); OFFCHIP in it = the ear is not on the chip
        path = os.environ.get('FAKE_CHIP_EAR_FILE')
        text = open(path, encoding='utf-8').read().strip() if path and os.path.exists(path) else '我不要'
        self._act(text)
        return {'text': '' if text == 'NOTHING' else text, 'pid': os.getpid(), 'stt_engine': os.environ.get('FAKE_CHIP_ENGINE', 'hailo')}

    def _load_delay(self):
        time.sleep(float(os.environ.get('FAKE_CHIP_LOAD_DELAY', '0')))  # staged start tests: a model takes this long to load
        if os.environ.get('FAKE_CHIP_LOAD_FREEZE') == '1':  # 12-05c: a model that hangs while it is configured
            _freeze()

    def make_detector(self):
        self._load_delay()

        def det(bgr):
            self._act(bgr if isinstance(bgr, str) else '')
            return [[0, 0, 10, 10]]
        return det

    def make_card_detector(self, hef):
        """v2 cards (tests/test_card_v2.py ChipChild): one red card box per tile, in tile pixels. FAKE_CHIP_CARD_FILE holds
        the mode, read at every call: ok, BUSY, HANG, CRASH, BOOM, GONE (the stick pulled). FAKE_CHIP_CARD_LOAD=fail: no HEF."""
        self._load_delay()
        if os.environ.get('FAKE_CHIP_CARD_LOAD') == 'fail':
            raise RuntimeError('HEF not loadable: ' + str(hef))
        chip = self

        class Cards:
            live = True

            def tiles(self, tiles):
                path = os.environ.get('FAKE_CHIP_CARD_FILE')
                mode = open(path).read().strip() if path and os.path.exists(path) else 'ok'
                if mode == 'GONE':
                    raise RuntimeError('HAILO_COMMUNICATION_CLOSED')
                chip._act(mode)
                import numpy as np
                return [np.array([[100, 100, 160, 185, 0.9, 0]], np.float32) for t in tiles if t.shape == (640, 640, 3)]
        return Cards()

    def make_dolphin(self, pack):
        """Dolphin-base on the chip (12-04, tests/test_dolphin_chip.py). FAKE_CHIP_DOLPHIN_FILE holds the mode, read at every
        call: ok, SLOW, BUSY, HANG, CRASH, BOOM, GONE (the stick pulled). FAKE_CHIP_DOLPHIN_LOAD=fail: the HEF does not fit."""
        self._load_delay()
        if os.environ.get('FAKE_CHIP_DOLPHIN_LOAD') == 'fail':
            raise RuntimeError('HAILO_OUT_OF_HOST_CMA_MEMORY: ' + str(pack))
        chip = self

        class Dolphin:
            def transcribe(self, samples):
                path = os.environ.get('FAKE_CHIP_DOLPHIN_FILE')
                mode = open(path).read().strip() if path and os.path.exists(path) else 'ok'
                if mode == 'GONE':
                    raise RuntimeError('HAILO_COMMUNICATION_CLOSED')
                chip._act(mode)
                return {'text': '我毋免', 'masked': False, 'chip_s': 0.38, 'secs': 0.4, 'pid': os.getpid()}
        return Dolphin()

    def thermal(self):
        path = os.environ.get('FAKE_CHIP_TEMP_FILE')  # a test changes the temperature while the child runs
        raw = open(path).read() if path and os.path.exists(path) else '41.5'
        if raw == 'GONE':
            raise RuntimeError('HAILO_COMMUNICATION_CLOSED')
        c = float(raw)
        return {'max_c': c, 'throttling_on': False}

    def health(self):
        path = os.environ.get('FAKE_CHIP_HEALTH_FILE')  # 12-05c: HANG in it = the health call gets no answer
        if path and os.path.exists(path):
            self._act(open(path).read().strip())
        return {'device': 'fake UGen300'}

    def release(self):
        pass


def make(**kw):
    return FakeChip(**kw)
