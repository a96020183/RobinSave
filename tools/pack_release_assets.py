"""Zip our three compiled packs for the GitHub Release (docs/RELEASE_ASSETS.md says what goes where).

Reads planb_hef/<pack>/ (or --src <folder>), writes release_assets/robinsave_<pack>.zip (git-ignored) and prints the
SHA-256 of each zip and of each file in it. Each zip holds one top-level folder named like the pack, so it unpacks
into planb_hef/ as is. Files that ran in the measurements are checked against the hashes in docs/MODELS.md and
docs/TW_EAR_BUILD.md; a file that differs is reported, not left out. Each zip also gets ATTRIBUTION.txt (the licences
of what the pack was built from), and the card pack a copy of evaluation/card_v2_training_sources.csv.

  python tools/pack_release_assets.py                       # all three packs from planb_hef/
  python tools/pack_release_assets.py --src D:/packs --only card_v2
Nothing is uploaded. A pack folder that is missing is skipped with a message; the exit code is 1 if any was.
"""
import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# the files the station needs from each pack (a file over 100 MB may instead be there as <name>.part00, .part01, ...)
NEEDS = {
    'tw_v5_hybrid': ['pack.json', 'encoder.hef', 'decoder_model.onnx', 'decoder_with_past_model.onnx', 'mel_80.npy',
                     'multilingual.tiktoken'],
    'dolphin_base_q2': ['pack.json', 'dolphin.hef', 'tokens.txt'],
    'card_v2': ['card_yolox_tiny_640.hef', 'card_yolox_tiny_640.onnx'],
}
# SHA-256 of the files that ran in the measurements (docs/MODELS.md, "File hashes"; docs/TW_EAR_BUILD.md, "Hashes")
MEASURED = {
    'tw_v5_hybrid': {
        'encoder.hef': '7a78d7e3288575f79ba838ec3a4a3b8788d433c29d5470252a88138e161c2805',
        'encoder_model.onnx': '06d15bc1b831eda4900640fb840b4878f3ec26a5f32ddd910bf7cff384f6860e',
        'decoder_model.onnx': 'fbffc103b84fd7bb214d7a754467be65d7746c42e75edd796947f79e83417f94',
        'decoder_with_past_model.onnx': '590a038c6f3dcc248c8b418b5777a996553de4ff7741222d2b8de839c7197f08',
        'mel_80.npy': '94b385f1d7568735fa40099550f5d71e8210bef150a3c9d4d86f0d5f2eb86db8',
        'multilingual.tiktoken': 'b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126',
    },
    'dolphin_base_q2': {'dolphin.hef': '43815d4d51554477600424f888337d13e58a6699a6c176af70f695db3c9704fa'},
    'card_v2': {
        'card_yolox_tiny_640.hef': '6ad6075b31f13a6f44aeaf2bf18950763df576790c51a3d784ba4e589861258b',
        'card_yolox_tiny_640.onnx': 'be324cae92d4da44de078c5f03031519656389b3bfc27f3eb4dc90ca7291b184',
    },
}
# what each zip's ATTRIBUTION.txt says (docs/RELEASE_ASSETS.md, "Licences")
_DFC = """HEF compiled with the Hailo Dataflow Compiler{ver}. Its licence terms are behind Hailo's developer login and were
not reviewed by us. Hailo itself publishes compiled HEFs of its Model Zoo as public downloads (for example
yolox_tiny.hef, which the repository's tools/prepare_hailo_models.py fetches from hailo-model-zoo.s3.eu-west-2.amazonaws.com).
"""
ATTRIBUTION = {
    'tw_v5_hybrid': """RobinSave Taiwanese Whisper-Base v5 (encoder HEF for the Hailo-10H, ONNX parts for the CPU)
Built by Team RobinSave. How: docs/TW_EAR_BUILD.md in the repository.
Licence of this pack: Apache-2.0 (our own work: the fine-tuning and the conversion).
Built on, under their own licences:
  openai/whisper-base, MIT (https://github.com/openai/whisper).
  TaigiSpeech, train split, CC BY 4.0 (https://huggingface.co/datasets/TaigiSpeech/TaigiSpeech, arXiv:2603.21478).
  Mozilla Common Voice 15.0 / 27.0 nan-tw and zh-TW, CC0.
  Training labels written by Breeze-ASR-26 (MediaTek Research), Apache-2.0.
  hailo-whisper conversion scripts, MIT (two lines patched).
""" + _DFC.format(ver=' 5.3.0'),
    'dolphin_base_q2': """RobinSave Dolphin-base for the Hailo-10H (dolphin.hef, tokens.txt, pack.json)
Built by Team RobinSave: relative-position attention rewritten for the Hailo parser, then compiled; no new training.
Licence of this pack: Apache-2.0.
Built on: DataoceanAI Dolphin-base, Apache-2.0 (https://github.com/DataoceanAI/Dolphin). tokens.txt is Dolphin's own
token list. Calibration: 256 speech clips from public datasets; which datasets was not recorded.
""" + _DFC.format(ver=' 5.3.0'),
    'card_v2': """RobinSave card detector v2 (YOLOX-Tiny, three classes: red, yellow, green card; HEF and CPU ONNX)
Built by Team RobinSave.
Licence of these weights: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).
Why: 21 of the 65 training photos are CC BY-SA. Whether trained weights are an adaptation of their training photos
is an open question; we release them under CC BY-SA 4.0 so the ShareAlike terms are met either way. If you pass the
weights on, keep this licence and the attribution list.
Trained on 21 photos of people raising cards (13 CC BY-SA 4.0, 4 CC BY-SA 2.0, 2 CC BY-SA 3.0, 2 CC BY 2.0) and on
synthetic scenes pasted on 44 background photos (25 public domain, 17 CC BY 2.0, 1 CC BY-SA 4.0, 1 CC BY-SA 3.0).
No photo under an NC or ND licence was used. Attribution list (author, licence and link of every photo):
card_v2_training_sources.csv in this folder; it also lists 11 backgrounds that were held back and not trained on.
The photos themselves are not included.
Starts from Megvii's YOLOX-Tiny COCO weights yolox_tiny.pth; YOLOX code and base weights Apache-2.0
(https://github.com/Megvii-BaseDetection/YOLOX).
""" + _DFC.format(ver=''),
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def joined_sha256(parts):
    h = hashlib.sha256()
    for p in parts:
        with open(p, 'rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
    return h.hexdigest()


def members(folder):
    """The files to zip: everything in the pack folder, except caches and the parts of a file that is also there whole."""
    files = sorted(p for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    whole = {p.name for p in files if '.part' not in p.name}
    return [p for p in files if not ('.part' in p.name and p.name.split('.part')[0] in whole)]


def check(pack, folder, say=print):
    """(missing names, hash lines). A file may be whole or in parts; parts are hashed joined."""
    missing, lines = [], []
    for name in NEEDS[pack]:
        if not (folder / name).exists() and not list(folder.glob(name + '.part*')):
            missing.append(name)
    for name, want in MEASURED[pack].items():
        parts = sorted(folder.glob(name + '.part*'))
        if (folder / name).exists():
            got = sha256(folder / name)
        elif parts:
            got = joined_sha256(parts)
        else:
            continue
        lines.append(f'  {name}: {got} ' + ('(as measured)' if got == want else f'DIFFERS from the measured file {want}'))
    return missing, lines


def pack_one(pack, src, out, say=print):
    folder = src / pack
    if not folder.is_dir():
        say(f'{pack}: no folder {folder}; skipped.')
        return None
    missing, lines = check(pack, folder)
    if missing:
        say(f'{pack}: missing {", ".join(missing)} in {folder}; skipped.')
        return None
    out.mkdir(parents=True, exist_ok=True)
    dest = out / f'robinsave_{pack}.zip'
    files = members(folder)
    with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for p in files:
            z.write(p, f'{pack}/{p.relative_to(folder).as_posix()}')
        z.writestr(f'{pack}/ATTRIBUTION.txt', ATTRIBUTION[pack])
        if pack == 'card_v2':
            z.write(ROOT / 'evaluation' / 'card_v2_training_sources.csv', f'{pack}/card_v2_training_sources.csv')
    digest = sha256(dest)
    say(f'{dest.name}: {dest.stat().st_size:,} bytes, SHA-256 {digest}')
    for p in files:
        say(f'  {p.relative_to(folder).as_posix()}: {p.stat().st_size:,} bytes')
    for line in lines:
        say(line)
    return dest, digest


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=str(ROOT / 'planb_hef'), help='folder that holds the pack folders (default planb_hef/)')
    ap.add_argument('--out', default=str(ROOT / 'release_assets'))
    ap.add_argument('--only', default=None, help='comma-separated pack names: ' + ', '.join(NEEDS))
    a = ap.parse_args(argv)
    packs = a.only.split(',') if a.only else list(NEEDS)
    unknown = [p for p in packs if p not in NEEDS]
    if unknown:
        print('unknown pack:', ', '.join(unknown), file=sys.stderr)
        return 2
    done = [pack_one(p, Path(a.src), Path(a.out)) for p in packs]
    return 0 if all(done) else 1


if __name__ == '__main__':
    sys.exit(main())
