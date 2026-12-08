#!/bin/bash
# Compile OUR fine-tuned Whisper-Base for Hailo-10H. Usage: export_tw.sh <run> <WIN 5|10>   (24-token decoder)
# HF -> openai .pt; a separate copy of hailo-whisper whose own third_party/whisper is imported (PYTHONPATH), so the
# window's scaling patch hits the code that runs; torch 2.5 for the ONNX export; token assets; calibration from our
# Taiwanese audio; torch 2.9.1 back for the DFC; encoder + decoder; pack.
set -x
RUN=${1:-w10_v1}; WIN=${2:-10}
# P: the folder with the Python scripts of this build. Default: the folder this script is in. Override: TW_BUILD_SCRIPTS=/path
P="${TW_BUILD_SCRIPTS:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
CK=/root/planb/ckpt/$RUN/final
HW=/root/planb/hailo-whisper
T=/root/planb/hw_$RUN
. /root/planb/venv/bin/activate
python "$P"/hf_to_openai.py $CK $CK/openai_base.pt || exit 1
deactivate
rm -rf $T && mkdir -p $T
(cd $HW && tar --exclude=./whisper_env --exclude=./conversion/converted --exclude='./export/*.onnx' --exclude='./conversion/optimization/base/*.np*' \
    --exclude=./audio -cf - .) | (cd $T && tar xf -)
ln -s $HW/whisper_env $T/whisper_env
cd $T && . whisper_env/bin/activate
export PYTHONPATH=$T/third_party/whisper:$T
pip install -q --force-reinstall --no-deps "torch==2.5.1" "torchaudio==2.5.1" --index-url https://download.pytorch.org/whl/cpu
sed -i 's/model = whisper.load_model(variant)/model = whisper.load_model(os.environ.get("WHISPER_PT") or variant)/' export/export_whisper_model.py
WHISPER_PT=$CK/openai_base.pt python3 -m export.export_whisper_model --variant base --input-length $WIN || exit 2
python3 -c "import whisper; print('whisper from', whisper.__file__)"
grep -n 'n_audio_ctx //' third_party/whisper/whisper/model.py
ENC=export/base-whisper-encoder-${WIN}s.onnx; DEC=export/base-whisper-decoder-${WIN}s-seq-24.onnx
ls -la $ENC $DEC || exit 3
python3 -m conversion.tokenization $DEC --variant base || exit 4
WIN=$WIN python3 "$P"/tw_calib.py 2048 || exit 5
# the decoder calibration starts from our prefix (SOT zh transcribe notimestamps), as the chip will
sed -i 's/decoder_input_ids = np.array(\[\[start_token_id\[0\]\]\], dtype=np.int64)  # Shape (1,1)/decoder_input_ids = np.array([[50258, 50260, 50359, 50363]], dtype=np.int64)/' conversion/create_decoder_calib_set.py
sed -i 's/np.zeros((1, self.decoding_sequence_length - 1), dtype=np.int64)\], axis=1)/np.zeros((1, self.decoding_sequence_length - 4), dtype=np.int64)], axis=1)/' conversion/create_decoder_calib_set.py
sed -i 's/for i in range(self.decoding_sequence_length - 1):/for i in range(3, self.decoding_sequence_length - 1):/' conversion/create_decoder_calib_set.py
grep -n '50363\|range(3' conversion/create_decoder_calib_set.py
pip install -q --force-reinstall --no-deps "torch==2.9.1+cpu" "torchvision==0.24.1+cpu" "torchaudio==2.9.1+cpu" --index-url https://download.pytorch.org/whl/cpu
if [ "${GPU:-0}" = 1 ]; then  # 12-02: TF on the GPU needs ptxas (nvidia-cuda-nvcc-cu12); post-quantization fine-tuning is much faster there
  SP=$(python3 -c "import site;print(site.getsitepackages()[0])")
  export TF_FORCE_GPU_ALLOW_GROWTH=true PATH=$SP/nvidia/cuda_nvcc/bin:$PATH XLA_FLAGS=--xla_gpu_cuda_data_dir=$SP/nvidia/cuda_nvcc
  export LD_LIBRARY_PATH=$SP/nvidia/cublas/lib:$SP/nvidia/cudnn/lib:$LD_LIBRARY_PATH
else
  export CUDA_VISIBLE_DEVICES=-1
fi
python3 -m conversion.create_decoder_calib_set --variant base --encoder $ENC --decoder $DEC || exit 6
time python3 -m conversion.convert_whisper_encoder $ENC --variant base --hw-arch hailo10h --load-calib-set || exit 7
time python3 -m conversion.convert_whisper_decoder $DEC --variant base --hw-arch hailo10h || exit 8
E=$(ls conversion/converted/base_whisper_encoder_${WIN}s_hailo10h/*.hef | head -1)
D=$(ls conversion/converted/base_whisper_decoder_${WIN}s_seq_24_hailo10h/*.hef | head -1)
H=$(ls conversion/converted/base_whisper_decoder_${WIN}s_seq_24_hailo10h/*compiled.har | head -1)
WIN=$WIN python "$P"/make_pack.py "$E" "$D" "$H" conversion/optimization/base/token_embedding_weight_base_seq_24.npy \
  conversion/optimization/base/onnx_add_input_base_seq_24.npy /root/planb/packs/tw_base_${WIN}s_$RUN \
  "Taiwanese->Mandarin fine-tune $RUN, ${WIN} s window (teacher Breeze-ASR-26; TaigiSpeech train + CV15 nan-tw); calib: public TaigiSpeech + Common Voice; desktop" || exit 9
echo EXPORT_TW_DONE
