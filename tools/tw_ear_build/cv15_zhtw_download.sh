#!/bin/bash
# Common Voice 15 zh-TW (CC0) from the HF mirror: train split only (Mandarin replay data against forgetting)
. /root/planb/venv/bin/activate
python - <<'PY'
from huggingface_hub import snapshot_download, list_repo_files
fs = [f for f in list_repo_files('fsicoli/common_voice_15_0', repo_type='dataset') if '/zh-TW/' in f]
print(len(fs), fs[:20])
p = snapshot_download('fsicoli/common_voice_15_0', repo_type='dataset', local_dir='/root/planb/data/cv15_zh_tw',
                      allow_patterns=['audio/zh-TW/train/*', 'transcript/zh-TW/train.tsv', 'transcript/zh-TW/validated.tsv'])
print(p)
PY
du -sh /root/planb/data/cv15_zh_tw; ls /root/planb/data/cv15_zh_tw/audio/zh-TW/train | head; wc -l /root/planb/data/cv15_zh_tw/transcript/zh-TW/*.tsv
