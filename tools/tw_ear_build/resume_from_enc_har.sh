#!/bin/bash
# resume_from_enc_har.sh <run> <WIN>: the encoder is already optimized (HAR saved); compile it on the CPU in its own
# process, then the decoder (CPU), then the pack. 12-02: a GPU-mode run hung WSL during the encoder compile.
set -x
RUN=$1; WIN=$2
# P: the folder with the Python scripts of this build. Default: the folder this script is in. Override: TW_BUILD_SCRIPTS=/path
P="${TW_BUILD_SCRIPTS:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
T=/root/planb/hw_$RUN
cd $T && . whisper_env/bin/activate
export PYTHONPATH=$T/third_party/whisper:$T CUDA_VISIBLE_DEVICES=-1
ED=conversion/converted/base_whisper_encoder_${WIN}s_hailo10h
time python3 - <<PY || exit 7
from hailo_sdk_client import ClientRunner
r = ClientRunner(har='$ED/base-whisper-encoder-${WIN}s_optimized.har')
open('$ED/base-whisper-encoder-${WIN}s.hef', 'wb').write(r.compile())
r.save_har('$ED/base-whisper-encoder-${WIN}s_compiled.har'); print('ENCODER_HEF_OK')
PY
DEC=export/base-whisper-decoder-${WIN}s-seq-24.onnx
time python3 -m conversion.convert_whisper_decoder $DEC --variant base --hw-arch hailo10h || exit 8
E=$(ls $ED/*.hef | head -1)
D=$(ls conversion/converted/base_whisper_decoder_${WIN}s_seq_24_hailo10h/*.hef | head -1)
H=$(ls conversion/converted/base_whisper_decoder_${WIN}s_seq_24_hailo10h/*compiled.har | head -1)
WIN=$WIN python "$P"/make_pack.py "$E" "$D" "$H" conversion/optimization/base/token_embedding_weight_base_seq_24.npy \
  conversion/optimization/base/onnx_add_input_base_seq_24.npy /root/planb/packs/tw_base_${WIN}s_$RUN \
  "Taiwanese->Mandarin fine-tune $RUN, ${WIN} s window (teacher Breeze-ASR-26; TaigiSpeech train + CV15/CV27 nan-tw + CV zh-TW); calib: public TaigiSpeech + Common Voice; encoder optimized on GPU (QFT), compiled on CPU; desktop" || exit 9
echo EXPORT_TW_DONE
