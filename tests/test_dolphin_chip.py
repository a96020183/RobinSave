"""Dolphin on the UGen300 behind its switch (ROBINSAVE_DOLPHIN_ON_CHIP, 12-04) with the stand-in chip
(tests/fake_chip.py): no hardware.

Checked here: off (the default) = nothing changes (no Dolphin on the chip, the CPU Dolphin hears, health says so); on =
the child loads Dolphin next to the other models and the FallbackEar's Taiwanese ear is heard there (cpu.ChipDolphinEar);
the CPU Dolphin hears instead while the chip is not up, busy past the short wait, restarting, or did not load Dolphin
(the reason is in /api/health); a hung child or a pulled stick restarts the child and Dolphin comes back on the new one;
two Dolphin errors leave Dolphin on the CPU for that chip process; /api/health reports which Dolphin served and counts;
the whole wiring through load_backend (split C) with the switch on and off.
Run: python -m unittest tests.test_dolphin_chip
"""
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
needs.packages('numpy')   # skipped, with the reason, in a Python that has no AI packages
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ['ROBINSAVE_CHIP_FAKE'] = 'fake_chip:make'
os.environ['ROBINSAVE_CHIP_STAGED'] = '0'  # these tests load every model before 'ready'; tests/test_chip_staged.py covers the staged start
MODE = Path(tempfile.gettempdir()) / f'robinsave_fake_dolphin_mode_{os.getpid()}.txt'
os.environ['FAKE_CHIP_DOLPHIN_FILE'] = str(MODE)

import backends  # noqa: E402
from backends import FallbackBackend, _dolphin_pack_on_chip  # noqa: E402
from backends import chip_process  # noqa: E402
from backends.chip_process import ChipProcess  # noqa: E402
from backends.cpu import ChipDolphinEar, EarSwitch, FallbackEar  # noqa: E402

BUDGETS = {'intent': 2.0, 'transcribe_samples': 3.0, 'detect': 2.0, 'dolphin': 2.0}
SAMPLES = np.zeros(16000, np.float32)


def mode(m):
    MODE.write_text(m)


def chip(dolphin_pack='fake_dolphin_pack'):
    return ChipProcess(camera=False, budgets=BUDGETS, dolphin_pack=dolphin_pack)


class Spare:
    def intent(self, text, *a, **kw):
        return {'intent': 'REFUSE', 'pid': 'cpu'}

    def transcribe_samples(self, *a, **kw):
        return {'text': None}

    def health(self):
        return {}

    def release(self):
        pass


class CpuDolphin:
    stt_model = 'Dolphin-small · int8 (host, Mandarin + Taiwanese)'

    def __init__(self):
        self.calls = 0

    def transcribe_samples(self, samples, language='zh'):
        self.calls += 1
        return {'text': '我無愛', 'stt_engine': 'dolphin'}


class Hears:
    def __init__(self, text, engine='paraformer'):
        self.text, self.engine = text, engine
        self.stt_model = 'Paraformer-zh (stub)'

    def transcribe_samples(self, samples, language='zh'):
        return {'text': self.text, 'stt_engine': self.engine}


class ChipDolphin(unittest.TestCase):
    def setUp(self):
        mode('ok')
        self.saved_wait = chip_process.WAIT_S['dolphin']
        self.fb = FallbackBackend(chip(), Spare, prewarm=True, remake_primary=chip, retry_s=0.5)
        self.cpu = CpuDolphin()
        self.ear = ChipDolphinEar(spare=self.cpu)
        self.ear.bind(self.fb)

    def tearDown(self):
        chip_process.WAIT_S['dolphin'] = self.saved_wait
        self.fb.release()
        MODE.unlink(missing_ok=True)

    def wait_back(self):
        deadline = time.time() + 60
        while self.fb.primary_failed and time.time() < deadline:
            time.sleep(0.2)
        self.assertFalse(self.fb.primary_failed, 'a new chip child came up')

    def test_dolphin_is_heard_on_the_child(self):
        self.assertTrue(self.fb.primary.dolphin_on_chip)
        self.assertIsNone(self.fb.primary.info['dolphin_error'])
        self.assertIsNotNone(self.fb.primary.info['dolphin_check'], 'one pass at load time')
        out = self.ear.transcribe_samples(SAMPLES, 'zh')
        self.assertEqual((out['text'], out['stt_engine'], out['chip_s']), ('我毋免', 'dolphin-chip', 0.38))
        self.assertEqual(self.cpu.calls, 0)
        h = self.ear.health()['dolphin']
        self.assertEqual((h['serving'], h['served'], h['why_not_chip']), ('UGen300', {'chip': 1, 'cpu': 0}, None))
        self.assertEqual(h['chip_s_median'], 0.38)
        self.assertTrue(self.fb.health()['process']['dolphin_on_chip'])

    def test_not_bound_yet_means_the_cpu_dolphin(self):
        ear = ChipDolphinEar(spare=self.cpu)
        out = ear.transcribe_samples(SAMPLES, 'zh')
        self.assertEqual((out['text'], out['dolphin_cpu_why']), ('我無愛', 'chip not up'))
        self.assertEqual(ear.health()['dolphin']['serving'], 'host CPU')

    def test_busy_past_the_short_wait_goes_to_the_cpu_without_a_restart(self):
        chip_process.WAIT_S['dolphin'] = 0.2
        t = threading.Thread(target=lambda: self.fb.primary.transcribe_samples('SLOW'))  # the Taiwanese ear holds the slot 1.5 s
        t.start()
        time.sleep(0.3)
        t0 = time.monotonic()
        out = self.ear.transcribe_samples(SAMPLES, 'zh')
        self.assertLess(time.monotonic() - t0, 1.0, 'did not wait for the slot')
        self.assertEqual((out['text'], out['dolphin_cpu_why']), ('我無愛', 'chip busy'))
        t.join()
        self.assertFalse(self.fb.primary_failed)
        self.assertEqual(self.ear.transcribe_samples(SAMPLES, 'zh')['stt_engine'], 'dolphin-chip', 'asked again next turn')
        self.assertEqual(self.ear.health()['dolphin']['cpu_why'], {'chip busy': 1})

    def test_a_waiting_dolphin_call_goes_before_the_camera(self):
        chip_process.WAIT_S['dolphin'] = 5.0
        t = threading.Thread(target=lambda: self.fb.primary.transcribe_samples('SLOW'))
        t.start()
        time.sleep(0.3)
        box = {}
        d = threading.Thread(target=lambda: box.setdefault('o', self.ear.transcribe_samples(SAMPLES, 'zh')))
        d.start()
        time.sleep(0.2)
        with self.assertRaises(chip_process.ChipBusy):
            self.fb.primary.card_tiles([])  # a camera call yields while a speech call waits
        t.join()
        d.join()
        self.assertEqual(box['o']['stt_engine'], 'dolphin-chip')

    def test_two_dolphin_errors_leave_dolphin_on_the_cpu_for_that_child(self):
        mode('BOOM')
        self.assertEqual(self.ear.transcribe_samples(SAMPLES, 'zh')['dolphin_cpu_why'], 'chip error')
        self.assertEqual(self.ear.transcribe_samples(SAMPLES, 'zh')['dolphin_cpu_why'], 'chip error')
        mode('ok')
        out = self.ear.transcribe_samples(SAMPLES, 'zh')
        self.assertEqual(out['dolphin_cpu_why'], 'chip Dolphin failed twice')
        self.assertFalse(self.fb.primary_failed, 'the rest of the chip keeps working')
        self.assertEqual(self.fb.intent('我不要')['intent'], 'REFUSE')
        self.assertIn('bad input', self.ear.health()['dolphin']['last_error'][1])

    def test_a_hung_child_is_replaced_and_dolphin_comes_back(self):
        mode('HANG')
        first = self.fb.primary
        t0 = time.monotonic()
        out = self.ear.transcribe_samples(SAMPLES, 'zh')
        self.assertLess(time.monotonic() - t0, 6.0)
        self.assertEqual((out['text'], out['dolphin_cpu_why']), ('我無愛', 'chip restarting'))
        self.assertTrue(first.dead)
        mode('ok')
        self.wait_back()
        self.assertIsNot(self.fb.primary, first)
        self.assertEqual(self.ear.transcribe_samples(SAMPLES, 'zh')['stt_engine'], 'dolphin-chip')

    def test_a_pulled_stick_restarts_the_child(self):
        mode('GONE')
        self.assertEqual(self.ear.transcribe_samples(SAMPLES, 'zh')['dolphin_cpu_why'], 'chip restarting')
        self.assertTrue(self.fb.primary_failed)
        mode('ok')
        self.wait_back()
        self.assertEqual(self.ear.transcribe_samples(SAMPLES, 'zh')['stt_engine'], 'dolphin-chip')

    def test_through_the_fallback_ear_and_health(self):
        be = type('Be', (), {'calls': []})()
        be.intent = lambda text: {'intent': 'REFUSE' if text == '我毋免' else 'OTHER'}
        be.health = lambda: {'threads': 2}
        st = EarSwitch(be, FallbackEar(Hears('利史線'), self.ear, be.intent))
        out = st.transcribe_samples(SAMPLES, 'zh')
        self.assertEqual((out['text'], out['ear_used'], out['stt_engine']), ('我毋免', 'second', 'dolphin-chip'))
        h = st.health()
        self.assertEqual(h['threads'], 2)
        self.assertEqual(h['fallback_ear']['second_used'], 1)
        self.assertEqual(h['dolphin']['served']['chip'], 1)
        self.assertIn('UGen300', st.stt_model)


class LoadFails(unittest.TestCase):
    def tearDown(self):
        os.environ.pop('FAKE_CHIP_DOLPHIN_LOAD', None)

    def test_a_dolphin_that_does_not_fit_leaves_it_on_the_cpu(self):
        os.environ['FAKE_CHIP_DOLPHIN_LOAD'] = 'fail'
        fb = FallbackBackend(chip(), Spare, prewarm=True)
        try:
            self.assertFalse(fb.primary.dolphin_on_chip)
            self.assertIn('OUT_OF_HOST_CMA_MEMORY', fb.primary.info['dolphin_error'])
            self.assertEqual(fb.intent('我不要')['intent'], 'REFUSE', 'the chip child itself is up')
            cpu = CpuDolphin()
            ear = ChipDolphinEar(spare=cpu)
            ear.bind(fb)
            out = ear.transcribe_samples(SAMPLES, 'zh')
            self.assertEqual((out['text'], out['dolphin_cpu_why']), ('我無愛', 'not loaded on the chip'))
            h = ear.health()['dolphin']
            self.assertEqual(h['serving'], 'host CPU')
            self.assertIn('OUT_OF_HOST_CMA_MEMORY', h['chip_load_error'])
        finally:
            fb.release()

    def test_switch_off_loads_no_dolphin_on_the_chip(self):
        os.environ['ROBINSAVE_DOLPHIN_ON_CHIP'] = '0'  # off explicitly: a machine with the pack has it on by default
        try:
            self.assertIsNone(_dolphin_pack_on_chip())
        finally:
            del os.environ['ROBINSAVE_DOLPHIN_ON_CHIP']
        p = chip(dolphin_pack=None)
        try:
            self.assertFalse(p.dolphin_on_chip)
            self.assertEqual(p.info['dolphin_error'], 'off')
        finally:
            p.release()
        os.environ['ROBINSAVE_DOLPHIN_ON_CHIP'] = '1'
        try:
            self.assertTrue(_dolphin_pack_on_chip().endswith('dolphin_base_q2'))
        finally:
            del os.environ['ROBINSAVE_DOLPHIN_ON_CHIP']


class StationWiring(unittest.TestCase):
    """load_backend('auto') with the chip in a child (split C), the CPU models stubbed: the switch decides the ear."""

    class Cpu:
        stt_model = 'Whisper-Base (stub)'

        def __init__(self, **kw):
            pass

        def intent(self, text, *a, **k):
            return {'intent': 'REFUSE' if text in ('我毋免', '我無愛') else 'OTHER'}

        def transcribe_samples(self, *a, **k):
            return {'text': ''}

        def health(self):
            return {'threads': 2}

        def release(self):
            pass

    def build(self, on):
        import backends.cpu as cpu
        saved = (cpu.CpuBackend, cpu.ParaformerStt, cpu.SherpaEar, pathlib.Path.exists,
                 {k: os.environ.get(k) for k in ('ROBINSAVE_CHIP_PROCESS', 'ROBINSAVE_DOLPHIN_ON_CHIP', 'ROBINSAVE_EAR', 'ROBINSAVE_TW_PACK')})
        orig_exists = pathlib.Path.exists
        cpu.CpuBackend = self.Cpu
        cpu.ParaformerStt = lambda threads=2: Hears('利史線')
        cpu.SherpaEar = lambda kind, threads=2: CpuDolphin()
        pathlib.Path.exists = lambda p, *a, **k: True if str(p).endswith('model.int8.onnx') else orig_exists(p, *a, **k)
        os.environ['ROBINSAVE_CHIP_PROCESS'] = '1'
        os.environ['ROBINSAVE_TW_PACK'] = ''
        os.environ.pop('ROBINSAVE_EAR', None)
        if on:
            os.environ['ROBINSAVE_DOLPHIN_ON_CHIP'] = '1'
            os.environ['ROBINSAVE_DOLPHIN_PACK'] = 'fake_dolphin_pack'
        else:
            os.environ['ROBINSAVE_DOLPHIN_ON_CHIP'] = '0'  # off explicitly: since 678d7e1 a machine with the pack has it on
        try:
            return backends.load_backend('auto', threads=2)
        finally:
            cpu.CpuBackend, cpu.ParaformerStt, cpu.SherpaEar, pathlib.Path.exists = saved[:4]
            os.environ.pop('ROBINSAVE_DOLPHIN_PACK', None)
            for k, v in saved[4].items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def setUp(self):
        mode('ok')

    def tearDown(self):
        MODE.unlink(missing_ok=True)

    def test_switch_on_hears_dolphin_on_the_chip(self):
        be = self.build(on=True)
        try:
            self.assertIsInstance(be, backends.SplitBackend)
            self.assertTrue(be.chip.primary.dolphin_on_chip)
            out = be.transcribe_samples(SAMPLES, 'zh')
            self.assertEqual((out['text'], out['ear_used'], out['stt_engine']), ('我毋免', 'second', 'dolphin-chip'))
            h = be.health()
            self.assertEqual(h['dolphin']['serving'], 'UGen300')
            self.assertEqual(h['dolphin']['served'], {'chip': 1, 'cpu': 0})
            self.assertTrue(h['chip']['process']['dolphin_on_chip'])
        finally:
            be.release()

    def test_switch_off_is_unchanged(self):
        be = self.build(on=False)
        try:
            self.assertIsInstance(be, backends.SplitBackend)
            self.assertFalse(be.chip.primary.dolphin_on_chip)
            self.assertEqual(be.chip.primary.info['dolphin_error'], 'off')
            out = be.transcribe_samples(SAMPLES, 'zh')
            self.assertEqual((out['text'], out['ear_used'], out['stt_engine']), ('我無愛', 'second', 'dolphin'))
            h = be.health()
            self.assertEqual((h['dolphin']['switch'], h['dolphin']['serving'], h['dolphin']['served']), ('off', 'host CPU', {'cpu': 1}))
        finally:
            be.release()


if __name__ == '__main__':
    unittest.main(verbosity=2)
