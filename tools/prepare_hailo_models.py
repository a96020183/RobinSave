"""Stage II setup: fetch the Hailo-10H HEFs used by backends/hailo.py.

Run inside the separate HailoRT environment (Python >= 3.10, HailoRT 5.4.0) on the
UGen300 host. Downloads public precompiled models from Hailo's model zoo, records
SHA-256 hashes, and never uploads anything. Weights are excluded from the repository.
"""
import hashlib
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'models' / 'hailo'
HAILORT = 'v5.4.0'
MODELS = ['Whisper-Base.hef', 'Whisper-Small.hef', 'Qwen2.5-1.5B-Instruct.hef']


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name in MODELS:
        url = f'https://dev-public.hailo.ai/{HAILORT}/blob/{name}'
        path = DEST / name
        if not path.exists():
            print('downloading', url, flush=True)
            urllib.request.urlretrieve(url, path)
        sha = hashlib.sha256()
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                sha.update(block)
        manifest.append({'file': name, 'url': url, 'hailort': HAILORT, 'bytes': path.stat().st_size, 'sha256': sha.hexdigest()})
    (DEST / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
