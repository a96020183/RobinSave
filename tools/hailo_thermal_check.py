"""Run 8.2: can the UGen300's temperature and throttling state be read over USB?

    python tools/hailo_thermal_check.py

1 direct: VDevice.get_physical_devices()[0].control, every temperature / throttling / power call pyHailoRT offers,
  each with its raw answer or its error.
2 the station's way: backends.chip_process.thermal() inside a ChipProcess child (the real HailoBackend), raw answer.
Writes evaluation/results/hailo_thermal_check.json. The device is released normally after each part.
"""
import time
import traceback

from hailo_harness import RES, write
from hailo_meta import meta

OUT = RES / 'hailo_thermal_check.json'


def raw(v):
    """A pyHailoRT answer as text, with its public fields."""
    fields = {k: repr(getattr(v, k))[:80] for k in dir(v) if not k.startswith('_') and not callable(getattr(v, k, None))}
    return {'type': type(v).__name__, 'repr': repr(v)[:300], 'fields': fields}


def direct():
    import hailo_platform as hp
    out = {}
    params = hp.VDevice.create_params()
    params.group_id = 'SHARED'
    vd = hp.VDevice(params)
    try:
        devs = vd.get_physical_devices()
        out['physical_devices'] = len(devs)
        ctl = devs[0].control
        out['control_methods'] = sorted(m for m in dir(ctl) if not m.startswith('_') and any(w in m.lower() for w in ('temp', 'thrott', 'power', 'health', 'identify')))
        for name in ('get_chip_temperature', 'get_throttling_state', 'get_health_information', 'identify'):
            if not hasattr(ctl, name):
                out[name] = 'not in this pyHailoRT'
                continue
            t = time.perf_counter()
            try:
                v = getattr(ctl, name)()
                out[name] = {**raw(v), 'seconds': round(time.perf_counter() - t, 3)}
            except Exception as exc:
                out[name] = {'error': repr(exc)[:300], 'seconds': round(time.perf_counter() - t, 3)}
    finally:
        vd.release()
    return out


def station_way():
    from backends.chip_process import ChipProcess
    t = time.perf_counter()
    chip = ChipProcess({})
    out = {'child_start_s': round(time.perf_counter() - t, 1), 'child_info': {k: chip.info.get(k) for k in ('pid', 'llm_model', 'stt_model', 'camera')}}
    try:
        out['readings'] = []
        for _ in range(3):
            out['readings'].append(chip.thermal())
            time.sleep(1)
    finally:
        chip.release()
    return out


def main():
    report = {'meta': meta()}
    for name, fn in (('direct', direct), ('chip_process_thermal', station_way)):
        try:
            report[name] = fn()
        except Exception as exc:
            report[name] = {'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1000:]}
        write(OUT, report)
        print(name, 'done', flush=True)
    print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    main()
