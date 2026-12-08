"""Check a RobinSave folder before the first start: our three compiled packs, their SHA-256, and the UGen300 runtime.

  python tools/check_setup.py              # planb_hef/ of this repository
  python tools/check_setup.py --packs D:/packs

For each pack (docs/RELEASE_ASSETS.md) it says: missing, incomplete, or every model file with the hash of the file that
ran in the measurements (the hashes are those of tools/pack_release_assets.py, from docs/MODELS.md and
docs/TW_EAR_BUILD.md). A file split into <name>.part00, .part01, ... is hashed as the joined file. Then it says whether
hailo_platform (HailoRT) can be imported in this Python and, if it can, whether a device is found.

Nothing is changed or downloaded. Exit code: 0 if every pack that is there matches, 1 if a file differs or is missing
from a pack that is there. A pack that is not there at all is not an error: the station runs without it and says what
it uses instead (README, "What runs with what").
"""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from pack_release_assets import MEASURED, NEEDS  # noqa: E402  (one list of hashes for packing and checking)


def parts_of(folder, name):
    """The file, or its .part00, .part01, ... in order; [] if neither is there."""
    whole = folder / name
    if whole.is_file():
        return [whole]
    return sorted(folder.glob(name + '.part[0-9][0-9]'))


def sha256(paths):
    h = hashlib.sha256()
    for p in paths:
        with open(p, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
    return h.hexdigest()


def check_pack(base, pack):
    """Returns (state, lines); state is 'absent', 'ok' or 'bad'."""
    folder = base / pack
    if not folder.is_dir():
        return 'absent', [f'{pack}: not there (the station uses its fallback for this part)']
    lines, bad = [], False
    for name in NEEDS[pack]:
        paths = parts_of(folder, name)
        if not paths:
            lines.append(f'  {name}: MISSING')
            bad = True
            continue
        want = MEASURED.get(pack, {}).get(name)
        if want is None:
            lines.append(f'  {name}: present (no recorded hash)')
            continue
        got = sha256(paths)
        if got == want:
            lines.append(f'  {name}: SHA-256 matches the measured file')
        else:
            lines.append(f'  {name}: SHA-256 DIFFERS: {got} (measured {want})')
            bad = True
    return ('bad' if bad else 'ok'), [f'{pack}: ' + ('PROBLEM' if bad else 'ok')] + lines


def check_runtime():
    try:
        import hailo_platform as hp
    except Exception as exc:  # HailoRT lives in its own Python 3.10 environment (docs/SETUP_UGEN300_WINDOWS.md)
        return [f'HailoRT: hailo_platform not importable in this Python ({type(exc).__name__}); '
                'fine for the CPU station, needed for the UGen300']
    out = [f'HailoRT: hailo_platform {getattr(hp, "__version__", "(version not exposed)")}']
    try:
        ids = hp.Device.scan()
        out.append(f'UGen300: {len(ids)} device(s) found' + (f': {", ".join(map(str, ids))}' if ids else
                   ' (plug the stick in; Windows needs a few seconds to see it)'))
    except Exception as exc:
        out.append(f'UGen300: scan failed: {type(exc).__name__}: {exc}'[:200])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--packs', default=str(ROOT / 'planb_hef'), help='folder holding the unpacked packs')
    ap.add_argument('--no-runtime', action='store_true', help='skip the HailoRT and device check')
    a = ap.parse_args(argv)
    base = Path(a.packs)
    bad = False
    for pack in NEEDS:
        state, lines = check_pack(base, pack)
        bad |= state == 'bad'
        print('\n'.join(lines))
    if not a.no_runtime:
        print('\n'.join(check_runtime()))
    print('Result: ' + ('a pack differs from the measured files or is incomplete' if bad else 'ok'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
