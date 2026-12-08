"""Download public model weights during SETUP only. Inference is local-only.

Run with the project AI virtual environment after installing dependencies.
Model weights are excluded from the repository and submission source archive.
"""
import hashlib
import json
from pathlib import Path
from huggingface_hub import hf_hub_download, snapshot_download

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "models"
DEST.mkdir(exist_ok=True)
MODELS = [
    ("Qwen/Qwen2.5-1.5B-Instruct-GGUF", "qwen2.5-1.5b-instruct-q4_k_m.gguf", "apache-2.0", "91cad51170dc346986eccefdc2dd33a9da36ead9"),
    ("Systran/faster-whisper-base", None, "MIT", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"),
]
manifest = []
for repo, filename, license_name, revision in MODELS:
    folder = DEST / ("qwen" if filename else "whisper-base")
    if filename:
        hf_hub_download(repo, filename, revision=revision, local_dir=folder)
        for name in ("LICENSE", "LICENSE.txt", "README.md"):
            try:
                hf_hub_download(repo, name, revision=revision, local_dir=folder)
            except Exception:
                pass
    else:
        snapshot_download(repo, revision=revision, local_dir=folder,
                          allow_patterns=["*.bin", "*.json", "*.txt", "README.md", "LICENSE*"])
    files = []
    for path in folder.glob("*"):
        if path.is_file():
            sha = hashlib.sha256()
            with path.open("rb") as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    sha.update(block)
            files.append({"file": path.name, "bytes": path.stat().st_size, "sha256": sha.hexdigest()})
    manifest.append({"repo": repo, "revision": revision, "license": license_name,
                     "url": "https://huggingface.co/" + repo, "files": files})
    print(repo + " downloaded at revision " + revision, flush=True)
# Room camera: YOLOX-Tiny (Apache-2.0) as exported in Hailo's model zoo, the weights its Hailo-10H HEF is built from.
import io  # noqa: E402
import urllib.request  # noqa: E402
import zipfile  # noqa: E402
YOLOX_URL = "https://hailo-model-zoo.s3.eu-west-2.amazonaws.com/ObjectDetection/Detection-COCO/yolo/yolox/yolox_tiny/pretrained/2023-05-31/yolox_tiny.zip"
YOLOX_SHA = "4379cb2e41bc45214f5563eb1892357a8f47908293072d1e82d814711a2066da"
vision = DEST / "vision" / "yolox_tiny_hailo.onnx"
vision.parent.mkdir(exist_ok=True)
if not vision.exists():
    data = urllib.request.urlopen(YOLOX_URL).read()
    vision.write_bytes(zipfile.ZipFile(io.BytesIO(data)).read("yolox_tiny.onnx"))
digest = hashlib.sha256(vision.read_bytes()).hexdigest()
assert digest == YOLOX_SHA, "yolox_tiny_hailo.onnx hash mismatch"
manifest.append({"repo": "hailo-ai/hailo_model_zoo (YOLOX by Megvii)", "revision": "2023-05-31", "license": "apache-2.0", "url": YOLOX_URL,
                 "files": [{"file": "vision/yolox_tiny_hailo.onnx", "bytes": vision.stat().st_size, "sha256": digest}]})
print("YOLOX-Tiny downloaded (room camera)", flush=True)
# Mandarin ear for older voices: Paraformer-zh, sherpa-onnx int8 export (Apache-2.0); only two files are kept.
import tarfile  # noqa: E402
PF_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-paraformer-zh-2024-03-09.tar.bz2"
PF_SHA = {"model.int8.onnx": "90bc03034ae1bef9575f8cc798cd1519c8be8aa9e8b458a033e32017ff4d584c",
          "tokens.txt": "6c0e3b35cece259829e6cb5b8d90d13db88f61ea3a2953d11898e4b2bfd7a2e2"}
pf = DEST / "paraformer"
pf.mkdir(exist_ok=True)
if not all((pf / n).exists() for n in PF_SHA):
    archive = pf / "paraformer.tar.bz2.part"
    urllib.request.urlretrieve(PF_URL, archive)
    with tarfile.open(archive, "r:bz2") as tf:
        for m in tf.getmembers():
            if Path(m.name).name in PF_SHA:
                (pf / Path(m.name).name).write_bytes(tf.extractfile(m).read())
    archive.unlink()
for n, want in PF_SHA.items():
    assert hashlib.sha256((pf / n).read_bytes()).hexdigest() == want, n + " hash mismatch"
manifest.append({"repo": "k2-fsa/sherpa-onnx (Paraformer-zh by Alibaba DAMO / FunASR)", "revision": "2024-03-09", "license": "apache-2.0",
                 "url": PF_URL, "files": [{"file": "paraformer/" + n, "bytes": (pf / n).stat().st_size, "sha256": PF_SHA[n]} for n in PF_SHA]})
print("Paraformer-zh downloaded (host Mandarin ear)", flush=True)
# Fallback ear for Taiwanese on the CPU: Dolphin-small CTC, sherpa-onnx int8 export (Apache-2.0); two files are kept.
# The archive goes to a .part file and is deleted: backends/cpu.py looks for a folder named *dolphin-small*.
DS_NAME = "sherpa-onnx-dolphin-small-ctc-multi-lang-int8-2025-04-02"
DS_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/" + DS_NAME + ".tar.bz2"
DS_SHA = {"model.int8.onnx": "c1afcb9265de0ebd853eb8f570b371f399a6f9b2b9af9a3cb17c2e509171e697",
          "tokens.txt": "c3788261a51df1899ea4b210b552cd42139204de72c0ad60f6cebb199078872e"}
ds = DEST / "asr_tw" / DS_NAME
ds.mkdir(parents=True, exist_ok=True)
if not all((ds / n).exists() for n in DS_SHA):
    archive = DEST / "asr_tw" / "download.tar.bz2.part"
    urllib.request.urlretrieve(DS_URL, archive)
    with tarfile.open(archive, "r:bz2") as tf:
        for m in tf.getmembers():
            if m.isfile() and Path(m.name).name in DS_SHA:
                (ds / Path(m.name).name).write_bytes(tf.extractfile(m).read())
    archive.unlink()
for n, want in DS_SHA.items():
    assert hashlib.sha256((ds / n).read_bytes()).hexdigest() == want, n + " hash mismatch"
manifest.append({"repo": "k2-fsa/sherpa-onnx (Dolphin-small by DataoceanAI)", "revision": "2025-04-02", "license": "apache-2.0",
                 "url": DS_URL, "files": [{"file": "asr_tw/" + DS_NAME + "/" + n, "bytes": (ds / n).stat().st_size, "sha256": DS_SHA[n]} for n in DS_SHA]})
print("Dolphin-small downloaded (host fallback ear for Taiwanese)", flush=True)
(DEST / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
