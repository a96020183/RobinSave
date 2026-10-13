"""Render English speech with Piper (offline neural TTS). Run with work/piper_venv.

Input: JSON [{"text", "out", "voice", "length_scale"?}]. Voices used are trained on
public-domain LibriVox recordings (kristin, norman, john, bryce, cori; see their
MODEL_CARD files in work/piper_voices). Voice files are not redistributed.
espeak data is copied to an ASCII temp path: the bundled C library cannot open
non-ASCII Windows paths.
"""
import json
import shutil
import sys
import tempfile
import wave
from pathlib import Path

import piper
from piper import PiperVoice, SynthesisConfig

ROOT = Path(__file__).resolve().parents[1]
VOICES = ROOT / 'work' / 'piper_voices'


def main(jobs_path):
    data = Path(tempfile.gettempdir()) / 'robinsave_espeak'
    if not (data / 'phontab').exists():
        shutil.copytree(Path(piper.__file__).parent / 'espeak-ng-data', data, dirs_exist_ok=True)
    loaded = {}
    jobs = json.loads(Path(jobs_path).read_text(encoding='utf-8'))
    for job in jobs:
        name = job.get('voice', 'en_US-kristin-medium')
        if name not in loaded:
            loaded[name] = PiperVoice.load(str(VOICES / (name + '.onnx')), espeak_data_dir=str(data))
        cfg = SynthesisConfig(length_scale=job.get('length_scale', 1.0))
        with wave.open(job['out'], 'wb') as w:
            loaded[name].synthesize_wav(job['text'], w, syn_config=cfg)
    print('rendered', len(jobs))


if __name__ == '__main__':
    main(sys.argv[1])
