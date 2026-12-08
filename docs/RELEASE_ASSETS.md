# Release assets: our three compiled packs

Back to the [README](../README.md#what-runs-with-what). The three packs we compiled are not in the repository tree. They are files of the repository's GitHub release **v1.0**: download them from the repository's Releases page (`https://github.com/a96020183/RobinSave/releases`). Without them the station still runs; each part falls back as the README's "What runs with what" table says, and the start-up log names what is missing.

## What goes where

| Download | Unzip into | Gives | Used for |
|---|---|---|---|
| `robinsave_tw_v5_hybrid.zip` | `planb_hef\` | `planb_hef\tw_v5_hybrid\` | our Taiwanese Whisper-Base v5: encoder HEF for the stick, decoder ONNX for the CPU (the second ear) |
| `robinsave_dolphin_base_q2.zip` | `planb_hef\` | `planb_hef\dolphin_base_q2\` | Dolphin-base compiled for the stick (the fallback ear) |
| `robinsave_card_v2.zip` | `planb_hef\` | `planb_hef\card_v2\` | our card detector: HEF for the stick, ONNX for the CPU |

From the repository folder (PowerShell). A browser saves the zips in Downloads; the first line moves them into the repository folder:

```powershell
Move-Item -Path $HOME\Downloads\robinsave_*.zip -Destination .
Expand-Archive .\robinsave_tw_v5_hybrid.zip -DestinationPath planb_hef
Expand-Archive .\robinsave_dolphin_base_q2.zip -DestinationPath planb_hef
Expand-Archive .\robinsave_card_v2.zip -DestinationPath planb_hef
```

Each zip holds one folder named like the pack, so `planb_hef\` must not already contain a folder of that name. Each also holds `ATTRIBUTION.txt` with the licences below, and the card pack holds `card_v2_training_sources.csv`. The `planb_hef\` pack folders are git-ignored.

## Hashes

The SHA-256 of each zip is in the release description; [`tools/pack_release_assets.py`](../tools/pack_release_assets.py) prints it when it makes the zips. The files inside are the ones that ran in the measurements. Check them after unpacking with `Get-FileHash <file> -Algorithm SHA256`. A file over 100 MB may be split as `<name>.part00`, `.part01`, ...; the station joins the parts on first load, and the hashes below are of the joined file.

| Pack | File | Bytes | SHA-256 | Recorded in |
|---|---|---|---|---|
| `tw_v5_hybrid` | `encoder.hef` | 38,567,936 | `7a78d7e3288575f79ba838ec3a4a3b8788d433c29d5470252a88138e161c2805` | [TW_EAR_BUILD.md](TW_EAR_BUILD.md#hashes) |
| `tw_v5_hybrid` | `decoder_model.onnx` | 314,435,114 | `fbffc103b84fd7bb214d7a754467be65d7746c42e75edd796947f79e83417f94` | same |
| `tw_v5_hybrid` | `decoder_with_past_model.onnx` | 301,821,069 | `590a038c6f3dcc248c8b418b5777a996553de4ff7741222d2b8de839c7197f08` | same |
| `tw_v5_hybrid` | `encoder_model.onnx` (the encoder for the CPU or built-in graphics; the station on the stick does not load it) | 80,395,502 | `06d15bc1b831eda4900640fb840b4878f3ec26a5f32ddd910bf7cff384f6860e` | same |
| `tw_v5_hybrid` | `mel_80.npy` | 64,448 | `94b385f1d7568735fa40099550f5d71e8210bef150a3c9d4d86f0d5f2eb86db8` | same |
| `tw_v5_hybrid` | `multilingual.tiktoken` | 816,730 | `b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126` | same |
| `dolphin_base_q2` | `dolphin.hef` | 131,280,896 | `43815d4d51554477600424f888337d13e58a6699a6c176af70f695db3c9704fa` | [`hailo_dolphin_hef_dolphin_base_q2.json`](../evaluation/results/hailo_dolphin_hef_dolphin_base_q2.json), `pack` |
| `card_v2` | `card_yolox_tiny_640.hef` | 7,311,360 | `6ad6075b31f13a6f44aeaf2bf18950763df576790c51a3d784ba4e589861258b` | [`card_batch_bench_ux310uq.json`](../evaluation/results/card_batch_bench_ux310uq.json), `files` |
| `card_v2` | `card_yolox_tiny_640.onnx` (the CPU spare) | 20,169,487 | `be324cae92d4da44de078c5f03031519656389b3bfc27f3eb4dc90ca7291b184` | same |

The `pack.json` files of the two ear packs (the card pack has none) and Dolphin's `tokens.txt` are small text files; their hashes were not recorded.

## Licences

Each pack is our work built on other people's models and data. Those keep their own licences, listed below; `ATTRIBUTION.txt` in each zip repeats this section. Where a licence question is open, we chose the more careful answer and say why.

| Pack | Our licence | Why |
|---|---|---|
| `card_v2` | **CC BY-SA 4.0** | 21 of its 65 training photos are CC BY-SA |
| `tw_v5_hybrid` | Apache-2.0 | no ShareAlike or NonCommercial data in its training |
| `dolphin_base_q2` | Apache-2.0 | no new training; Dolphin-base is Apache-2.0 |

**`card_v2`, our card detector: CC BY-SA 4.0.**
* Trained on 21 photos of people raising cards (13 CC BY-SA 4.0, 4 CC BY-SA 2.0, 2 CC BY-SA 3.0, 2 CC BY 2.0) and on synthetic scenes pasted on 44 background photos (25 public domain, 17 CC BY 2.0, 1 CC BY-SA 4.0, 1 CC BY-SA 3.0). No photo under an NC or ND licence was used for this model.
* 21 of the 65 training images are CC BY-SA. Whether trained weights count as an adaptation of their training photos is an open question. We release the weights (HEF and ONNX) under CC BY-SA 4.0 so that the ShareAlike terms are met either way. If you pass the weights on, keep CC BY-SA 4.0 and the attribution list.
* Attribution list: every photo with author, licence and link is in [`card_v2_training_sources.csv`](../evaluation/card_v2_training_sources.csv), also in the zip. It also lists 11 background photos we held back and did not train on.
* Starts from Megvii's YOLOX-Tiny COCO weights (`yolox_tiny.pth`); the YOLOX code and base weights are Apache-2.0 ([YOLOX](https://github.com/Megvii-BaseDetection/YOLOX)).

**`tw_v5_hybrid`, our Taiwanese Whisper-Base v5: Apache-2.0.** Our own work (the fine-tuning and the conversion), on these:
* openai/whisper-base: MIT ([Whisper](https://github.com/openai/whisper)).
* Training audio: TaigiSpeech, train split, CC BY 4.0 (attribution required; [dataset](https://huggingface.co/datasets/TaigiSpeech/TaigiSpeech), arXiv:2603.21478), and Mozilla Common Voice 15.0 / 27.0 `nan-tw` and `zh-TW`, CC0.
* Training labels: written by Breeze-ASR-26 (MediaTek Research), Apache-2.0.
* Converted with hailo-whisper: MIT (two lines patched, [TW_EAR_BUILD.md](TW_EAR_BUILD.md)).

**`dolphin_base_q2`, Dolphin-base for the stick: Apache-2.0.** Our own work (one attention term rewritten, then compiled; no new training), on these:
* DataoceanAI Dolphin-base: Apache-2.0 for the code and the weights ([Dolphin](https://github.com/DataoceanAI/Dolphin)). `tokens.txt` is Dolphin's own token list.
* Calibration: 256 speech clips from public datasets. Which datasets they came from was not recorded.

**The Hailo Dataflow Compiler (all three HEFs).** The HEFs were compiled with Hailo's Dataflow Compiler (5.3.0 for the two ears; for the card detector 5.3.0 is the version recorded with the quantized emulation of the HEF in `evaluation/results/card_v2_bench.json`, and the compile step itself recorded none). Its licence terms are behind Hailo's developer login, and we have not reviewed them. Hailo itself publishes compiled HEFs of its Model Zoo as public downloads; [`tools/prepare_hailo_models.py`](../tools/prepare_hailo_models.py) fetches one of them, `yolox_tiny.hef`, from `https://hailo-model-zoo.s3.eu-west-2.amazonaws.com/ModelZoo/Compiled/<version>/hailo10h/yolox_tiny.hef`.
