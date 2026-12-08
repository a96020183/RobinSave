#!/bin/bash
# Plan B setup inside WSL Ubuntu-22.04 (run as root). Logs to /root/planb/setup.log
set -x
mkdir -p /root/planb && cd /root/planb
export DEBIAN_FRONTEND=noninteractive
apt-get update -q && apt-get install -yq ffmpeg libportaudio2 python3-venv python3-pip git git-lfs build-essential
python3 -m venv /root/planb/venv && . /root/planb/venv/bin/activate
pip install -q --upgrade pip
pip install -q torch torchaudio --index-url https://download.pytorch.org/whl/cu121
pip install -q "transformers>=4.44" datasets accelerate evaluate jiwer soundfile librosa huggingface_hub faster-whisper silero-vad opencc-python-reimplemented
python -c "import torch;print('cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0))"
[ -d hailo-whisper ] || git clone --recursive https://github.com/hailocs/hailo-whisper.git
python - <<'PY'
from huggingface_hub import snapshot_download
print(snapshot_download("TaigiSpeech/TaigiSpeech", repo_type="dataset", local_dir="/root/planb/data/taigispeech"))
print(snapshot_download("paulpengtw/faster-whisper-Breeze-ASR-26", local_dir="/root/planb/models/breeze26-ct2"))
PY
du -sh /root/planb/data/* /root/planb/models/* 2>/dev/null
echo SETUP_DONE
