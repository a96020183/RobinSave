"""Stage II setup: fetch the Hailo-10H HEFs used by backends/hailo.py.

Run inside the separate HailoRT environment (Python >= 3.10, the HailoRT that ASUS ships for the UGen300) on the
UGen300 host. Downloads public precompiled models from Hailo's model zoo, records
SHA-256 hashes, and never uploads anything. Weights are excluded from the repository.

Which release: Hailo publishes these files per HailoRT release, and not for every release. The ones we measured are
the v5.3.0 files; they load under HailoRT 5.3.2, the version ASUS ships for the UGen300. For v5.3.2 Hailo's servers
answer 404 / 403 (checked 2026-12-05). So the default is v5.3.0, whatever HailoRT is installed. `--hailort X` asks
for another release; a file that release does not have is fetched from v5.3.0 instead, and the script says so.

Which files (12-05): by default only the two that split C loads, yolox_tiny.hef (8,880,128 bytes) and Whisper-Base.hef
(130,206,034 bytes), about 139 MB. `--all` adds Whisper-Small.hef (405,920,082 bytes) and Qwen2.5-1.5B-Instruct.hef
(2,464,582,493 bytes), about 2.87 GB more, which only tools/hailo_day1.py and the classifier comparison use; until 12-05
the script always fetched all four. Sizes: Content-Length of the v5.3.0 files, 2026-12-05. manifest.json lists the files
this run fetched or checked.
"""
import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'models' / 'hailo'
MEASURED = 'v5.3.0'  # the HEF release every number in docs/ was measured with


def installed():
    """The installed HailoRT wheel's version ('v5.3.2'), or None. Shown for information; it does not pick the release."""
    try:
        import hailo_platform
        return 'v' + hailo_platform.__version__.split('+')[0]
    except Exception:
        return None


STATION = ['Whisper-Base.hef', 'yolox_tiny.hef']               # what split C loads: the backup second ear, the person detector
EXTRA = ['Whisper-Small.hef', 'Qwen2.5-1.5B-Instruct.hef']     # measured, not used by the station (--all)
# Room camera: YOLOX-Tiny from the Hailo-10H model zoo (vendor figure: 399 FPS at batch 1 over PCIe Gen3 x4)
VISION = 'https://hailo-model-zoo.s3.eu-west-2.amazonaws.com/ModelZoo/Compiled/{v}/hailo10h/yolox_tiny.hef'


def url_of(name, v):
    return VISION.format(v=v) if name == 'yolox_tiny.hef' else f'https://dev-public.hailo.ai/{v}/blob/{name}'


# 12-06b: dev-public.hailo.ai (Cloudflare) answers HTTP 403 to urllib's own User-Agent ("Python-urllib/3.x") and 200 to
# any other, so the script could not fetch Whisper-Base.hef at all (checked 2026-12-06 with curl and with urllib).
# Every request, the size check and the download, names this script instead.
HEADERS = {'User-Agent': 'robinsave-prepare-hailo-models/1.0 (urllib)'}


def size_of(url, net):
    with net.urlopen(net.Request(url, method='HEAD', headers=HEADERS)) as r:
        return int(r.headers.get('Content-Length') or 0)


def fetch(url, path, net):
    """Download url to path with the same headers (urlretrieve cannot send any)."""
    with net.urlopen(net.Request(url, headers=HEADERS)) as r, open(path, 'wb') as f:
        for block in iter(lambda: r.read(1 << 20), b''):
            f.write(block)


def locate(name, v, net):
    """(url, release, bytes) of the file to fetch: release v, or MEASURED when Hailo has no such file for v."""
    url = url_of(name, v)
    try:
        return url, v, size_of(url, net)
    except urllib.error.HTTPError as exc:
        if v == MEASURED:
            raise
        print(f'{name}: Hailo has no file for {v} (HTTP {exc.code}: {url}).', flush=True)
        print(f'  Using the {MEASURED} file instead: the release we measured; it loads under HailoRT 5.3.2.', flush=True)
        url = url_of(name, MEASURED)
        return url, MEASURED, size_of(url, net)


def main(argv=None, dest=DEST, net=urllib.request):
    ap = argparse.ArgumentParser()
    ap.add_argument('--hailort', default=MEASURED,
                    help=f'HEF release to fetch (default {MEASURED}: the files we measured, which load under HailoRT 5.3.2; '
                         f'a file missing from another release is taken from {MEASURED})')
    ap.add_argument('--all', action='store_true',
                    help='also fetch Whisper-Small.hef and Qwen2.5-1.5B-Instruct.hef (about 2.87 GB; the station does not use them)')
    args = ap.parse_args(argv)
    v = args.hailort
    v = v if v.startswith('v') else 'v' + v
    have = installed()
    print(f'HEF release {v}; installed HailoRT wheel: {have or "none found in this Python"}', flush=True)
    dest.mkdir(parents=True, exist_ok=True)
    manifest = []
    names = STATION + (EXTRA if args.all else [])
    if not args.all:
        print('Fetching the two HEFs split C uses (about 139 MB). --all adds Whisper-Small and Qwen2.5-1.5B (about 2.87 GB).', flush=True)
    for name in names:
        path = dest / name
        try:
            url, release, size = locate(name, v, net)
            if not path.exists() or (size and path.stat().st_size != size):  # an interrupted download is fetched again
                print('downloading', url, flush=True)
                part = path.with_suffix(path.suffix + '.part')
                fetch(url, part, net)
                if size and part.stat().st_size != size:
                    raise RuntimeError(f'{name}: got {part.stat().st_size} bytes, expected {size}')
                part.replace(path)
        except urllib.error.HTTPError as exc:
            where = getattr(exc, 'filename', None) or url_of(name, v)
            # 12-06b: the hint said "pass --hailort 5.3.0" also when 5.3.0 was the release that had just failed
            hint = (f'Check the address in a browser, or pass --hailort {MEASURED[1:]}.' if v != MEASURED else
                    f'{MEASURED} is the release this script asks for by default, so another --hailort will not help: '
                    'check the address in a browser and the network (a proxy or a firewall may refuse the request).')
            print(f'{name}: cannot fetch it (HTTP {exc.code}: {where}). Nothing was written for this file. {hint}',
                  file=sys.stderr, flush=True)
            return 1
        except (urllib.error.URLError, OSError, RuntimeError) as exc:
            print(f'{name}: download failed ({exc!r}). Check the network and run the script again; '
                  'files already complete are kept.', file=sys.stderr, flush=True)
            return 1
        sha = hashlib.sha256()
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                sha.update(block)
        manifest.append({'file': name, 'url': url, 'hailort': release, 'bytes': path.stat().st_size, 'sha256': sha.hexdigest()})
    (dest / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
