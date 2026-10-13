# RobinSave on ASUS UGen300 (Hailo-10H): Stage II port plan

Status (Stage I, 2026-10-07): the CPU backend runs and is measured. `backends/hailo.py` is written against the published HailoRT GenAI API and passes 15 contract tests against a strict stub that accepts only the arguments used in Hailo's public examples (`tests/test_hailo_adapter.py`). **It has not yet run on UGen300 hardware; no NPU number below is a measurement.**

## Workload split

| Runs on | Component | Why |
|---|---|---|
| UGen300 | Whisper-Base (`genai.Speech2Text`) | Heaviest per-turn compute |
| UGen300 | Qwen2.5-1.5B-Instruct (`genai.LLM`): intent labeller + YES/NO money-moment check | Same prompt and parser as the CPU build |
| Host | Browser UI, consent, stop/clear, scenario graph, authored guards, speech trimming, audio playback, anonymous tally | Safety must not depend on a model or a USB device |

The model never generates caller speech: it returns 1 of 7 labels; `backends/common.py::decide()` applies authored guards; `prototype/engine.js` picks the next reviewed line.

## NPU-specific design (in `backends/hailo.py`)

1. **Both models resident.** One `VDevice` (`group_id="SHARED"`) hosts Speech2Text and LLM; HEFs total ≈1.8 GB of the 8 GB on the accelerator (to confirm on hardware).
2. **Two classifier personas as context snapshots.** At start-up each prompt (system + few-shot examples) is prefilled once; answering its last example is a self-test that must return the exact label (first token), or start-up fails and `--backend auto` runs on the CPU. The prefix is kept with `LLM.save_context()`, the call Hailo's agent example uses (`agent_tools_example/state_manager.py`); the snapshot is bytes on the host. Each turn calls `load_context()` and sends only the participant's reply. Whether restoring is faster than re-prefilling ≈650 tokens is measured in week 2. Without snapshot support the adapter uses `clear_context()` + full prompt.
   Only the `generate_all()` arguments seen in Hailo's examples are passed (`prompt`, `temperature`, `seed`, `max_generated_tokens`); time limits are enforced by a host watchdog thread.
3. **Host-side speech front end.** The HEF has no VAD and consumes 10 s windows; `common.speech_chunks()` trims silence and cuts at pauses into ≤10 s float32 16 kHz windows, and silence never reaches the NPU.
4. **Script normalisation.** The HEF takes no initial prompt (the CPU path uses one to bias toward Traditional script and scam vocabulary), so both paths run OpenCC `s2twp` on Mandarin output. On CPU without the prompt, 17 of 71 Mandarin clips contained Simplified characters; the guards are written in Traditional.
5. **Short outputs.** Labels are ≤6 generated tokens and YES/NO ≤3, matching a decoder that is time-to-first-token dominated.
6. **Fail fast.** Time limits are short (4 s per intent, 8 s per speech window). If start-up fails half-way, every handle opened so far is released, and `release()` waits for the device lock so native handles are never freed under a running call. A call that timed out on the host may still be running on the device; the next turn waits briefly for it and otherwise fails fast without touching the context, so device calls never overlap.
7. **Hot-unplug.** `--backend auto` retries start-up for 30 s (the USB device may enumerate late) and logs why it fell back. A failed call starts warming the CPU backend and that turn is answered by the spare if it is ready, else by the browser's rules. Two consecutive device errors hand the station to the CPU; one slow turn does not (`/api/health` reports `fallback`).

Known port risks (measured in week 1–2): the HEF's quantisation differs from the CPU GGUF; Mandarin quality of the Whisper-Base HEF is unpublished; Speech2Text may already chunk internally (then host chunking is reduced to trimming).

## Platform: the kit, not the venue PC

Venue PCs are locked-down admin laptops, so the UGen300 never goes into one. It lives in a kit we carry in: a fanless mini PC with a 10 Gbps USB-C port, a USB handset and a speaker, connected to the venue TV by HDMI (see `kit/`).
Target OS: Ubuntu 22.04 with HailoRT 5.4 + PyHailoRT (Python ≥3.10, separate from the Stage I Python 3.9 env); the station is plain Python + a browser, so a Windows 11 mini PC with the HailoRT Windows package is the fallback. `python tools/prepare_hailo_models.py` fetches and hashes the HEFs.

What the UGen300 is for: a bigger speech model on a small box. Older adults' Mandarin is far harder than our synthetic voices (SeniorTalk, speakers aged 75–85: Whisper-Base 64% CER zero-shot, 38% fine-tuned; Whisper-Small 56% / 29%). On our CPU, without a prompt and with greedy decoding (as on the HEF), Whisper-Small makes half the errors of Base on our clips (4.4% vs 9.2% CER; 4.8% vs 7.5% with our prompt), but takes 1.63 s vs 0.54 s per reply at 4 threads and 2.32 s vs 0.72 s at 2 threads under lighter load, and its slowest 5% reached 8.5 s with 86–97% background CPU (`evaluation/results/asr_model_size.json`), on cores faster than an N-series kit CPU that also runs the browser and audio. Hailo ships Whisper-Small for Hailo-10H (10.61 tokens/s). The go / no-go below is measured on the kit mini PC, with and without the UGen300.

Estimate from vendor figures (not a measurement): Whisper-Small decodes ≈ 15–25 tokens at 10.6 tokens/s (≈ 1.4–2.4 s plus the encoder), Qwen adds 0.37 s to first token + ≤ 6 tokens at 7.35 tokens/s (≈ 0.4–1.2 s), and the YES/NO check adds ≈ 0.5 s when a reply looks like agreement: ≈ 2–4 s per turn. So the NPU is not expected to beat a desktop; the question is whether it lets a small kit run Whisper-Small at all.

## Performance budget and go / no-go

| Metric (same 110-reply corpus + synthetic speech) | CPU today (busy PC) | UGen300 target |
|---|---|---|
| Machine time per turn, median (Whisper-Small + Qwen) | Small alone: 1.6 s (4 thr) / 2.3 s (2 thr) on a desktop | ≤ 3 s on the kit |
| Machine time per turn, p95 | Small alone: 8.5 s on a busy desktop | ≤ 4 s on the kit |
| Host CPU during a turn | 2.4–3.7 cores | ≤ 0.5 core |
| Host RAM held by models | 1.1–1.7 GB | ≤ 0.3 GB |
| Intent accuracy, held-out | 83 % (set #3) | McNemar test, no significant drop on all 248 held-out replies |
| Money moments caught | 7/10 (set #3) | not lower |
| Energy per turn | measure | report J/turn (USB-C inline meter + host package power) |

Go: on the kit mini PC, Whisper-Small + Qwen on the UGen300 meet the p95 and host targets with accuracy parity, and beat CPU-only Whisper-Small on the same kit and on a same-price CPU-only ASUS NUC. No-go: ship the CPU-only kit (Whisper-Base, or Small on a stronger NUC); the station code is unchanged.

## Measurement protocol (week 2)

```
python tools/cpu_load.py 0|50|90 900          # controlled background load
ROBINSAVE_BACKEND=cpu   python evaluation/benchmark.py intent holdout,holdout2,holdout3
ROBINSAVE_BACKEND=hailo python evaluation/benchmark.py intent holdout,holdout2,holdout3
ROBINSAVE_BACKEND=hailo python evaluation/benchmark.py scaling
```
≥100 turns per condition; report median, p95, failures and cold-load time. Also run the product checks against the NPU backend: `python tools/test_prototype.py` and `python tools/test_voice.py`, plus a USB-pull test (station must keep working on CPU).

## Week-by-week (6 Nov – 4 Dec 2026)

* **W1 bring-up:** HailoRT on the kit mini PC, HEFs, self-test passes, `server.py --backend hailo` end to end, kiosk boots into group mode, acceptance tests.
* **W2 measure:** the protocol above on the kit mini PC, CPU-only vs + UGen300; context-snapshot on/off; fan noise and power at the wall.
* **W3 people:** one observed group session and a usability round with 6–8 older adults at a care point (after the ethics determination); accented-Mandarin speech checks; volunteer briefing test.
* **W4 ship:** onsite demo kit, repository results, final video and deck.

Vendor figures (Hailo model zoo: 0.37 s time-to-first-token, 7.35 tokens/s for Qwen2.5-1.5B on Hailo-10H; 2.5 W typical for the UGen300 device) are references, not our measurements.
