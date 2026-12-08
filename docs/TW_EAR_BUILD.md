# How we built the Taiwanese second ear's encoder HEF

The product's second ear is our own Taiwanese Whisper-Base, version 5 (`w10_v5`). Its encoder runs on the UGen300 as `encoder.hef`. Its decoder runs on the host CPU (ONNX, with a key/value cache). This page records how the HEF was built, from which data, with which settings, and the hash of every part, so a reviewer can check a copy or rebuild it.

Everything here comes from the build machine's own files: the training and compile logs, the DFC logs, the model script and the scripts in [`tools/tw_ear_build/`](../tools/tw_ear_build/). Where a value is inferred rather than logged, this page says so.

## Where the files are

* The HEF and the ONNX parts are **not in this repository**. They are one of the three compiled packs, a download of the repository's release v1.0 ([RELEASE_ASSETS.md](RELEASE_ASSETS.md)). In the pack, files over 100 MB are split as `*.partNN`; `backends/tw_ear.py` joins them on first load.
* The station looks for them in `planb_hef/tw_v5_hybrid/` (git-ignored). Override with `ROBINSAVE_TW_PACK`.
* If the folder is missing, or the ear fails its start-up pass, the second ear is Hailo's own `Whisper-Base.hef`. If the ear fails two calls in a row while the station runs, the second ear is off until the next chip process starts; the main ear and Dolphin go on. `Whisper-Base.hef` takes over in that case only when the station was started with `ROBINSAVE_CHIP_LOAD_BACKUP=1`, which loads it after start-up as a backup (`backends/hailo.py`, `backends/chip_process.py`).

## Hashes

| File | Bytes | SHA-256 |
|---|---|---|
| `encoder.hef` (UGen300, Hailo-10H) | 38,567,936 | `7a78d7e3288575f79ba838ec3a4a3b8788d433c29d5470252a88138e161c2805` |
| `base-whisper-encoder-10s.onnx` (what the DFC compiled; build machine only) | 80,356,683 | `46d164570f2f85031cac069cf54bc127ced9e30ff476ac919d35a21c6f65ebbb` |
| `encoder_model.onnx` (the same encoder for CPU / iGPU, Optimum export) | 80,395,502 | `06d15bc1b831eda4900640fb840b4878f3ec26a5f32ddd910bf7cff384f6860e` |
| `decoder_model.onnx` (host CPU, first token) | 314,435,114 | `fbffc103b84fd7bb214d7a754467be65d7746c42e75edd796947f79e83417f94` |
| `decoder_with_past_model.onnx` (host CPU, with KV cache) | 301,821,069 | `590a038c6f3dcc248c8b418b5777a996553de4ff7741222d2b8de839c7197f08` |
| `mel_80.npy` | 64,448 | `94b385f1d7568735fa40099550f5d71e8210bef150a3c9d4d86f0d5f2eb86db8` |
| `multilingual.tiktoken` | 816,730 | `b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126` |
| `encoder_model_script_base.alls` (model script) | 1,757 | `ff4f73e27091cb67098e384bfb3eb0de86f35bf7b9442d03e351653158db1a3e` |

The decoder hashes are of the joined files. The `encoder.hef` in the pack has git blob id `99f21076e7ff0224f49c0ac5e082e3a172445289`, the same as the HEF the compiler wrote. Check a copy with `Get-FileHash encoder.hef -Algorithm SHA256` or `sha256sum encoder.hef`.

## Toolchain

| | Version |
|---|---|
| Build machine | desktop PC, WSL2 Ubuntu 22.04, NVIDIA GeForce RTX 3070 (training and quantisation-aware fine-tuning) |
| Hailo Dataflow Compiler | `hailo-dataflow-compiler` **5.3.0**, target `hailo10h` |
| Inside the DFC environment | TensorFlow 2.19.1, torch 2.9.1+cpu, onnx 1.17.0 |
| Conversion scripts | [hailo-whisper](https://github.com/hailocs/hailo-whisper) (MIT), commit `ebe7a853c59e83336da4da81a890dc79c92a50b1`, with its own `third_party/whisper` patch |
| ONNX export for the DFC | torch 2.5.1 (CPU), hailo-whisper's `export/export_whisper_model.py`, 10 s input |
| Training | torch 2.5.1+cu121, transformers 4.46.3, accelerate 1.1.1, librosa 0.11.0 |
| Teacher labels | faster-whisper 1.2.1 (CTranslate2 4.9.1) running Breeze-ASR-26 |
| Host ONNX parts | Optimum 1.23.3, transformers 4.46.3, torch 2.5.1 |
| Runtime on the notebook | HailoRT 5.3.2, firmware 5.3.2; decoder on onnxruntime |

Two local edits to hailo-whisper, both made by `export_tw.sh` with `sed`: the export loads our checkpoint (`WHISPER_PT`) instead of the stock one, and the decoder calibration starts from our 4-token prefix (`<|startoftranscript|> <|zh|> <|transcribe|> <|notimestamps|>`).

## Data (public only)

No recording of our older adults was used for training or calibration. Every training and calibration row points to a public dataset under `/root/planb/data/`.

| Set | Licence | Used for | Rows |
|---|---|---|---|
| TaigiSpeech, `train` split (older adults speaking Taiwanese) | CC BY 4.0 | training, calibration | 1,600 clips; 1,476 fit the 10 s window and 24 tokens |
| TaigiSpeech, `val` split | CC BY 4.0 | training dev set | 150 |
| TaigiSpeech, `test` speakers | CC BY 4.0 | held out; 60 of their clips are the public Taiwanese check (`planb_hef/taigi_check/`) | none |
| Common Voice 15.0, `nan-tw` validated | CC0 | training, calibration | 7,176 labelled; 7,145 used |
| Common Voice 27.0, `nan-tw` validated (clips not in 15.0) | CC0 | training | 22,447 labelled; about 22,259 used (inferred: 40,825 − 4,428 − 7,145 − 6,993) |
| Common Voice 15.0, `zh-TW` train, human transcripts | CC0 | training (keeps Mandarin from being forgotten) | 7,047 rows; 7,000 sampled; 6,993 used |

Taiwanese clips are labelled in Mandarin characters by **Breeze-ASR-26** (Apache-2.0, run through faster-whisper), the teacher: [`label_teacher.py`](../tools/tw_ear_build/label_teacher.py). Downloads: [`setup_wsl.sh`](../tools/tw_ear_build/setup_wsl.sh) (TaigiSpeech, the teacher), [`cv15_download.sh`](../tools/tw_ear_build/cv15_download.sh), [`cv15_zhtw_download.sh`](../tools/tw_ear_build/cv15_zhtw_download.sh) with [`prep_zhtw.sh`](../tools/tw_ear_build/prep_zhtw.sh). Common Voice 27.0 came from Mozilla Data Collective, which needs your own account; it was unpacked to `/root/planb/data/cv27/`.

## Training (2026-12-02, about 38 minutes)

[`train_tw_whisper_w.py`](../tools/tw_ear_build/train_tw_whisper_w.py) fine-tunes `openai/whisper-base` with the window the chip runs:

* 10 s window: audio silence-trimmed, then padded or cut to 10 s. The encoder keeps its first 500 positions, frozen.
* Labels: the 4-token prefix, the teacher's text, end of text; at most 24 tokens.
* Augmentation: loudness, light noise, slower speech.
* Batch 32, fp16, 200 warm-up steps, peak learning rate 3e-5, 6 epochs (7,656 steps, `train_runtime` 2,314 s).
* Log line: `WIN 10 SEQ 24 train 40825 taigi(xN) 4428 cv 7145 zh 6993 dev 150`.

The exact command line was not saved. From that log line it was equivalent to:

```
WIN=10 SEQ=24 EPOCHS=6 TAIGI_X=3 EXTRA=/root/planb/data/zh_rows.jsonl \
  python tools/tw_ear_build/train_tw_whisper_w.py w10_v5
```

(`TAIGI_X=3` because 4,428 = 3 × 1,476; the learning rate matches the script's default.) [`run_w_env.sh`](../tools/tw_ear_build/run_w_env.sh) wraps it and then runs two evaluation scripts that are not included here: they read our older adults' recordings, which stay on the desktop.

## Export, calibration and optimisation

`GPU=1 bash tools/tw_ear_build/export_tw.sh w10_v5 10` ([`export_tw.sh`](../tools/tw_ear_build/export_tw.sh)):

1. [`hf_to_openai.py`](../tools/tw_ear_build/hf_to_openai.py) turns the checkpoint into an openai-whisper `.pt`.
2. hailo-whisper exports `base-whisper-encoder-10s.onnx` (input 1 × 1000 × 80 log-mel, output 500 × 512).
3. **Calibration set** ([`tw_calib.py`](../tools/tw_ear_build/tw_calib.py), seed 5): **2,048 clips of 10 s**: 1,024 from TaigiSpeech `train` and 1,024 from Common Voice 15.0 `nan-tw`. Silence-trimmed, then turned into log-mel the way the chip receives it. Array shape (2048, 1, 1000, 80). It replaces hailo-whisper's default English LibriSpeech set.
4. **Model script**: hailo-whisper's own `encoder_model_script_base.alls` for `hailo10h`, unchanged ([copy](../tools/tw_ear_build/encoder_model_script_base.alls)):
   * `optimization_level=2`, `compression_level=0`;
   * 512 clips for statistics; quantisation-aware fine-tuning on all 2,048 (4 epochs, batch 4, learning rate 1e-5);
   * 16-bit activations and weights (`a16_w16`) on 18 named convolution layers and on the element-wise adds except `ew_add1`; 8-bit elsewhere;
   * layer-norm decomposition, matmul correction and equalisation, `optimize_for_batch=1`.
5. Optimisation ran 12:36–13:23 on 2026-12-02 (fine-tuning 38 min on the GPU; model 20.11 M parameters). The DFC's quantisation check reported an output SNR of **14.82 dB**.

## Compile

The first compile, in the same process as the GPU optimisation, hung WSL. [`resume_from_enc_har.sh w10_v5 10`](../tools/tw_ear_build/resume_from_enc_har.sh) then compiled the saved optimised HAR on the CPU:

* 13:43:43 → 14:39:05, **55 min 12 s**.
* One context did not fit (`lcus=(208/80)`). The partitioner ran 761 iterations (49 min 41 s) and chose **11 contexts**.
* HEF: 38,567,936 bytes. The same script then compiled the decoder; the product does not use that decoder HEF.

The host ONNX parts (`encoder_model.onnx`, `decoder_model.onnx`, `decoder_with_past_model.onnx`) were exported from the same checkpoint with Optimum's speech-recognition-with-past export. That command was not saved. The decoder stays in fp32 (an int8 decoder lost 2 of 36 Taiwanese replies on the desktop). [`make_pack.py`](../tools/tw_ear_build/make_pack.py) bundles a compiled pair for `tools/hailo_whisper_hef.py`.

## How it was checked

* Desktop, before the chip: the HEF's encoder in the Hailo emulator against the CPU encoder, cosine similarity 0.97–0.99 on 6 of our own older adults' clips (a check only; the audio stays private). ONNX decoding gave the same text as PyTorch `generate` on all 42 clips our 7 older adults recorded.
* On the UGen300 (`evaluation/results/tw_ear_compare_chip_same_session.json`): Mandarin character errors 10.7% with the encoder on the chip, 11.1% with it on the CPU. Same text on 62 of 71 Mandarin clips.
* The station runs the ear once at start-up (`taiwanese_ear_check`) and records where it ran (`taiwanese_ear`) in `/api/health`.

## Rebuilding

1. Run `setup_wsl.sh` in a fresh Ubuntu 22.04 (WSL2) with an NVIDIA GPU. Install the Hailo DFC 5.3.0 wheel (from Hailo's developer zone) into hailo-whisper's `whisper_env`, as its README says.
2. Download the data (scripts above), then `label_teacher.sh`.
3. Train with the command above.
4. `GPU=1 bash export_tw.sh w10_v5 10`. If the compile hangs, run `resume_from_enc_har.sh w10_v5 10`.

The scripts use our working folder in WSL, `/root/planb/...`. `P` is the folder holding the Python scripts; it defaults to the folder the shell script is in (`tools/tw_ear_build`), and `TW_BUILD_SCRIPTS=/path` overrides it. Expect a working HEF, not the same bytes: training and fine-tuning ran on a GPU with random augmentation. Compare a rebuild by behaviour (character error rate on the 71 Mandarin clips, same-text rate against the CPU version), then by hash for the copy you deploy.
