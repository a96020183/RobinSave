#!/bin/bash
# run_w_env.sh <run> <WIN> <EPOCHS> [VAR=value ...]: train with extra env, then G2 transcripts and the Mandarin check.
# The two eval_*.py scripts are not in this folder (they read recordings that are not published); the training line is
# the part to reuse.
RUN=$1; W=$2; EP=$3; shift 3
for kv in "$@"; do export "$kv"; done
# P: the folder with the Python scripts of this build. Default: the folder this script is in. Override: TW_BUILD_SCRIPTS=/path
P="${TW_BUILD_SCRIPTS:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
cd /root/planb && . venv/bin/activate
WIN=$W SEQ=24 EPOCHS=$EP WORKERS=${WORKERS:-2} python "$P"/train_tw_whisper_w.py $RUN && \
python "$P"/eval_elders_w.py /root/planb/ckpt/$RUN/final $RUN $W && \
python "$P"/eval_zh71_w.py /root/planb/ckpt/$RUN/final $RUN $W
echo RUN_DONE
