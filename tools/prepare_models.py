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
(DEST / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
