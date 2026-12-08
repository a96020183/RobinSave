#!/bin/bash
. /root/planb/venv/bin/activate
python - <<'PY'
from huggingface_hub import snapshot_download
p = snapshot_download('fsicoli/common_voice_15_0', repo_type='dataset', local_dir='/root/planb/data/cv15_nan_tw',
                      allow_patterns=['audio/nan-tw/train/*', 'audio/nan-tw/dev/*', 'audio/nan-tw/test/*', 'audio/nan-tw/validated/*',
                                      'transcript/nan-tw/*', 'README.md'])
print(p)
PY
du -sh /root/planb/data/cv15_nan_tw; wc -l /root/planb/data/cv15_nan_tw/transcript/nan-tw/*.tsv
