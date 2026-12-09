# Measurements

Back to the [README](../README.md). Every headline number here is listed once in [FACTS.md](FACTS.md) with its conditions and the JSON key it comes from; `tests/test_facts.py` fails if a number no longer matches its result file. Result files are in [`evaluation/results/`](../evaluation/results/). The station-run and 10-minute-arm files carry a `meta` block with the host model, the OS, the HailoRT and firmware versions and the USB power warning; about a quarter of the JSON result files have one. The bench tools did not write it: [Files without a `meta` block](#files-without-a-meta-block) names the host, OS, HailoRT and firmware of each headline file that lacks it.

**Labels.** The headline tables and figures carry a tag in code type right above them. A tag covers the table or list under it:

| Tag | Meaning |
|---|---|
| `MEASURED` | We measured it. The tag names the host, the USB power, the date and how many runs. |
| `DERIVED` | We computed it from measured values. The tag or the sentence says from which, and [FACTS.md](FACTS.md) has the arithmetic. |
| `VENDOR` | Published by someone else (a vendor or a paper), not measured by us. The source is named. |
| `NOT TESTED` | Not run. |

Numbers in the running text were measured by us, with the host, the date and the file in their own sentence; one that is derived or published says so there. All chip numbers are at 1.5 A. `NOT TESTED`: a 3 A port, Linux, macOS and HailoRT 5.4 or later. The pull test with turn times was repeated on the 12-06 build, with the stick pulled by hand ("Failures on purpose").

## Tested combinations

The table is in the [README](../README.md#tested-combinations): two notebooks with the UGen300 (ASUS UX310UQ, Windows 10; ASUS TUF A16, Windows 11), both with HailoRT and firmware 5.3.2 and Python 3.10.11, both at 1.5 A. A 3 A port, Linux and HailoRT 5.4 or later were not tested.

## How to run them again

The scripts are in `tools/`; each writes its JSON into `evaluation/results/`. They need the UGen300, the setup in [SETUP_UGEN300_WINDOWS.md](SETUP_UGEN300_WINDOWS.md) and, for the default split, our three compiled packs.

| Result | Script |
|---|---|
| Take the chip away (three 10-minute arms) | `python tools/tw_second_ear_arms.py --arm cpu0 --minutes 10 --cards v2 --scenes 8 --out <file>.json`, then the same with `--arm cpu-tw` and `--arm chip-tw` |
| Station runs of 3 h and 8 h | `tools/hailo_overnight_c.py`; the server arguments of each run are in its result file, key `command` |
| Card detector, one frame at a time | `tools/card_v2_bench.py` |
| Taiwanese ear, where the encoder runs | `tools/tw_ear_compare.py` |
| Person detector | `tools/igpu_yolox_bench.py`, `tools/yolox_same_session.py` |
| Failures on purpose | `tools/hailo_server_c.py`, `tools/hailo_recovery.py`, `tools/hailo_exit_modes.py`, `tools/rehearsal_log.py` |
| Classifier on the chip against the CPU | `tools/hailo_holdout4.py` |
| Held-out intent sets on the CPU | `evaluation/benchmark.py`, `tools/rescore_holdout5.py` |
| Our own printed cards | `tools/team_card_photos.py` |

Some result files name PowerShell scripts that are not in this repository: `tools\run_host_compare.ps1` (in `host_tufa16_log.txt`, `host_tufa16_dolphin_log.txt` and the two `host_info_tufa16*.json` files), `tools\run_dolphin_q2.ps1` (`hailo_dolphin_q2_log.txt`), `tools\run_dolphin_q2_elders.ps1` (`hailo_dolphin_q2_elders_log.txt`) and `tools\run_tonight_1202b.ps1` (`tonight_1202b_log.txt`). The script that `tonight_1202_log.txt` names, `tools\run_tonight_1202.ps1`, is here. On the notebooks the missing ones called the Python tools above one after another, copied our unpublished model packs and recordings there, and sent the result files back. They are left out for that reason. Every measurement was made by a Python tool that is here. In the `host_info` files the script's name is inside `hailortcli_identify`: Windows PowerShell 5.1 wraps the USB power warning that `hailortcli` prints in an error record, and that record quotes the calling script. The files are as the host wrote them, except that user and folder names in paths were replaced in the public copy.

**Tests** (moved here from the README word for word on 2026-12-08):

| Without hardware | With the UGen300 |
|---|---|
| `python -m unittest discover -s tests`: rules and guards, the chip child process and watchdog against a fake chip, the Hailo adapter against stubs, the room camera, the FACTS check. Run it in either environment (`requirements-ai.txt` or `requirements-hailo.txt`), from PowerShell or Git Bash. No stick, no model files. A test that needs something the PC lacks is skipped with the reason, not failed: numpy, OpenCV or PyAV; `kaldi-native-fbank`, which only `requirements-hailo.txt` installs, for one test in the CPU-only environment; Node.js on the PATH for the tests that run the page's scenario engine (`prototype/engine.js`); the `sh` of Git for Windows for the one test that parses the kit's shell scripts. One more is always skipped: it compares with a backup folder that is not in the repository. | Measurement scripts in `tools/` (table in this page): 10-minute arms, 3 h and 8 h station runs, kill and unplug tests, per-model benchmarks. Each writes a JSON file; the station-run and arm scripts put a `meta` block in it, the bench scripts do not ([which files](#files-without-a-meta-block)). |
| Browser checks with Playwright (`requirements-dev.txt`, then `python -m playwright install chromium`). `python tools/test_judge.py` starts its own station; a full run takes about 15 minutes (the replay keeps the measured clock of the pull), prints each check as it passes, and ends with exit code 0, or non-zero as soon as a check fails. `python tools/test_prototype.py` needs one already running on port 8873: start `python server.py` in another window first. | `tools/rehearsal_log.py`: records the chip's state while someone pulls and replugs the stick. |

## Measured on the UGen300

Main host: ASUS UX310UQ notebook, Intel i7-7500U (2 cores, 4 threads), Windows 10, UGen300 on its USB-C port. Second host, for the card detector and the Taiwanese ear: ASUS TUF A16, Ryzen 7 7445HS, with a Radeon 740M and an RTX 4050 Laptop GPU ([`host_info_tufa16_dolphin.json`](../evaluation/results/host_info_tufa16_dolphin.json)). Both USB-C ports advertise only 1.5 A, and HailoRT warns the module may run in reduced-performance mode. So every chip number here is at 1.5 A, the conservative case. We have no 3 A numbers. An Intel N150 kit in our plan was never built; files that mention it in `host_note` are stale ([docs/FACTS.md](FACTS.md#stale-host_note-text)).

**Take the chip away: the whole station with the card detector on** ([`tw_second_ear_arms_cardv2_ux310uq.json`](../evaluation/results/tw_second_ear_arms_cardv2_ux310uq.json), 2026-12-03, UX310UQ). Each arm is a 10-minute run through the station code: 30 synthetic Mandarin replies, one every 20 s, and a card count asked every 1.5 s. The camera was fed 8 held-out public photos. One run per arm. The stick stayed plugged in during all three arms; the first two do not use it.

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · 2026-12-03 · one run per arm`

| | No chip: what the product runs without it (`--backend cpu-kit`) | No chip, Taiwanese ear on the CPU: the product's work, all on the CPU | **With the UGen300 (the product)** |
|---|---|---|---|
| Replies answered | 30 of 30 | 30 of 30 | **30 of 30** |
| End of speech → label, median / slowest | 1.69 / 2.46 s | 2.27 / 4.02 s (1 over 4 s) | **1.42 / 3.43 s** |
| One card count, median | 2.74 s | 2.71 s | **1.29 s** |
| Counts per second (the page asks for 0.667) | 0.34 | 0.33 | **0.628** |
| Counts that took over 1.5 s | 203 of 203 | 200 of 200 | **29 of 377** |
| Machine CPU, mean | 49.1% | 50.1% | **17.3%** |

Without the chip the drill still runs. What the room loses is the camera. With speech running, the CPU counts the cards about once every 3 s. With the chip, counting nearly keeps the page's pace and the CPU stays free to listen. The camera saw public photos, not our own cards in a live room.

**How to read the three columns.** The first column is what `--backend cpu-kit` runs, and what the station runs while the stick is out: it drops the Taiwanese second ear, so it labels a little faster than the middle column and counts cards no faster. The middle column does the product's work all on the CPU (`tools/tw_second_ear_arms.py --arm cpu-tw`); the product never runs that way.

Thread settings were the same in all three arms and tuned for none of them (`threads` in each arm of the result file): the classifier on 4 threads, the person detector on 2, and in the middle arm the Taiwanese ear on 2, on a CPU with 2 cores and 4 threads. The 4 is set by the arms tool (`tools/tw_second_ear_arms.py`), not by the station: `server.py` starts the classifier with 6 threads (`--threads`, the default), and the station runs below used 6 (`health_at_start/threads` in `burnin_1203.json` and `burnin_1204_dolphin_chip.json`). The arms were not repeated with 6. Paraformer, Dolphin and the CPU card detector run on 2 threads each in the tool and in the station (the defaults in `backends/`). In the two arms without the chip the card detector ran on onnxruntime (`card_finder` in the file), not OpenVINO. Dolphin was Dolphin-small on the CPU in all three arms (from the tool's code; not written in the result file); Dolphin-base on the chip came the next day (the A/B further down).

**What the chip costs in power** ([`power_battery_ux310uq.json`](../evaluation/results/power_battery_ux310uq.json), [`tw_second_ear_arms_count_split_ux310uq.json`](../evaluation/results/tw_second_ear_arms_count_split_ux310uq.json); 2026-12-04, UX310UQ). We ran two arms on battery, back to back, 10 minutes each, set up as above: the product (card detector, people detector, Taiwanese ear and Dolphin-base on the UGen300), and the CPU doing all of it. The UGen300 draws from the notebook's USB-C port (1.5 A), so its power is inside the notebook's number. In the CPU arm the stick stayed plugged in, unused.

`DERIVED (battery capacity drop) · UX310UQ + UGen300 · on battery · 2026-12-04 · one run per arm`

* With the chip, the whole notebook drew 9.3 W. With the CPU doing the work, 16.9 W. These come from the drop in the battery's remaining capacity over each arm, because that covers the whole arm (the arithmetic: [FACTS.md](FACTS.md), "Where one card count goes and what the notebook draws").
* `MEASURED`, the same two arms: Windows' discharge rate, read every 5 s, agrees on average: 8.8 W against 17.0 W. Single readings jump, so the medians (6.8 W against 19.6 W) are not the headline.
* The screen was left as it was. On battery it turns off after 5 minutes idle, so it may have been on only in the first minutes of the chip arm. That would make the chip arm look worse, not better. One run per arm.
* On battery the chip arm had one slow reply: 4.21 s, on the longest clip (one of 30). The CPU arm had none over 4 s. Earlier runs on mains power were faster on the same clip. We have not found why.

**Taiwanese ear: where the encoder runs** ([`tw_ear_compare_chip_same_session.json`](../evaluation/results/tw_ear_compare_chip_same_session.json), [`tw_ear_compare_ovgpu_ov2023.json`](../evaluation/results/tw_ear_compare_ovgpu_ov2023.json); 2026-12-02, one session; 71 synthetic Mandarin clips; the decoder is on the CPU in every row):

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · 2026-12-02 · one run`

| Encoder on | One reply, median / p95 | Encoder alone | Machine CPU | Mandarin character errors |
|---|---|---|---|---|
| **UGen300 (our HEF)** | **0.252 / 0.360 s** | 88 ms | **47%** | 10.7% |
| Intel HD 620 (OpenVINO 2023.3) | 0.251 / 0.354 s | 72 ms | 62% | 12.0% |
| CPU, OpenVINO 2023.3 | 0.352 / 0.469 s | 174 ms | 61% | 11.1% |
| CPU, onnxruntime | 0.382 / 0.504 s | 191 ms | 67% | 11.1% |

The built-in HD 620 is as fast as the chip here, but the chip leaves about 15 points more of the CPU free. The HD 620 is not used in the product: only OpenVINO 2023.3 compiles for its 2020 driver, and the product uses 2026.4. Quantisation did not cost accuracy: 10.7% against 11.1% character errors, and the same text on 62/71 clips. On 60 public Taiwanese recordings, the chip ear's text differs from the teacher's on 44.9% of characters (CPU version 44.7%), so it advises and does not decide. The same HEF on the TUF A16 took 0.25 s a reply ([`tw_ear_compare_tufa16_dolphin.json`](../evaluation/results/tw_ear_compare_tufa16_dolphin.json)). On that faster CPU (Ryzen 7 7445HS) the encoder through OpenVINO on the CPU was just as fast: 0.243 s a reply, with the same file's onnxruntime CPU row at 0.368 s. The difference is CPU load: 50.1% of the machine with OpenVINO on the CPU, 17.0% with the chip (`engines/ov-cpu` and `engines/chip` in that file; 71 synthetic Mandarin clips, one run). So on a fast CPU the chip does not make this ear faster. It keeps the CPU free.

**People detector for the card count** ([`igpu_yolox_bench_same_session.json`](../evaluation/results/igpu_yolox_bench_same_session.json), [`igpu_yolox_bench_hd620_ov2023.json`](../evaluation/results/igpu_yolox_bench_hd620_ov2023.json); one session; YOLOX-Tiny on one test image, 100 runs each; the image has no people in it, so this is speed only):

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · 2026-12-02 · 100 runs each`

| | UGen300 | HD 620 (OpenVINO 2023.3) | CPU, OpenVINO 2026.4 | CPU, onnxruntime, 2 threads |
|---|---|---|---|---|
| One detection, median | 11.2 ms | 27.3 ms | 61.1 ms | 68.5 ms |
| Machine CPU at the page's pace (one count every 1.5 s) | 8.0% | 9.3% | 14.0% | 15.6% |

The chip alone runs YOLOX-Tiny at 309.7 frames/s, hardware latency 3.1 ms ([`hailortcli_run2_yolox_tiny.json`](../evaluation/results/hailortcli_run2_yolox_tiny.json)); through our station code, 88.9 frames/s.

**Card detector v2, one frame at a time** ([`card_v2_bench.json`](../evaluation/results/card_v2_bench.json), [`card_v2_bench_ux310uq_dml.json`](../evaluation/results/card_v2_bench_ux310uq_dml.json), [`card_v2_bench_tufa16.json`](../evaluation/results/card_v2_bench_tufa16.json), [`card_v2_bench_tufa16_dolphin.json`](../evaluation/results/card_v2_bench_tufa16_dolphin.json), [`card_v2_bench_tufa16_dml.json`](../evaluation/results/card_v2_bench_tufa16_dml.json), [`card_v2_bench_tufa16_dolphin_dml.json`](../evaluation/results/card_v2_bench_tufa16_dolphin_dml.json); 2026-12-03). Our YOLOX-Tiny with three colours, compiled for the chip. One 1080p frame takes 9 passes of the network. No speech was running.

`MEASURED · UX310UQ and TUF A16, each with the UGen300 · USB-C 1.5 A · 2026-12-03`

| One 1080p frame, median | UX310UQ (i7-7500U) | TUF A16 (Ryzen 7 7445HS), two runs |
|---|---|---|
| **UGen300** | **161 ms**, machine CPU 4.1% | 147 ms, 146 ms |
| Graphics, onnxruntime DirectML | HD 620: 937 ms; GeForce 940MX: 674 ms | GPU 1: 111 ms, 108 ms; GPU 0: 276 ms, 278 ms |
| CPU, onnxruntime | 1,243 ms, machine CPU 50.8% (2 threads) | 2 threads: 1,623 ms, 2,071 ms; 4 threads: 1,109 ms, 1,243 ms |

On the TUF we take GPU 1 to be the RTX 4050 and GPU 0 the Radeon 740M; the files do not say, and we have not checked. On the UX310UQ, Windows' GPU counters confirmed which is which ([run notes, excerpt](../evaluation/results/run_notes_1203_ux310uq.md)). In every card bench file the HEF has `"same_as_desktop": false`. That is not a mismatch: the tool compares with [`card_v2_heldout_manifest.json`](../evaluation/card_v2_heldout_manifest.json), which lists only the ONNX, so the HEF has nothing to be compared with. Its SHA-256 is the same in all of these files and is the one in [MODELS.md](MODELS.md#file-hashes). A strong graphics card can beat the chip at this job. The chip helps most on the older computers a care point is likely to have.

Accuracy did not drop on the chip. On the 14 held-out public photos we may copy to the notebook (213 raised cards):

| | Cards counted right | Majority right | 5 photos with no raised card |
|---|---|---|---|
| UGen300 | 61.0% | 13 of 14 | 19 cards reported on 3 |
| Float model, CPU | 57.3% | 13 of 14 | 17 cards reported on 3 |

**Tiles per chip call** (`ROBINSAVE_CARD_CHUNK`; [`card_batch_bench_ux310uq.json`](../evaluation/results/card_batch_bench_ux310uq.json), [`chunk1`](../evaluation/results/tw_second_ear_arms_card_chunk1_10min_ux310uq.json), [`chunk3`](../evaluation/results/tw_second_ear_arms_card_chunk3_10min_ux310uq.json), [`chunk9`](../evaluation/results/tw_second_ear_arms_card_chunk9_10min_ux310uq.json); 2026-12-04). On the chip alone, all 9 tiles in one call (batch 3) take 71 ms a frame, against 163 ms one tile at a time, with the same boxes. In the whole station it made no clear difference. In 10-minute runs with 1, 3 and 9 tiles a call (30 synthetic Mandarin replies each, one run each), the median turn was 1.54, 1.51 and 1.40 s, machine CPU 18.8%, 18.4% and 19.8%, and the chip made 96–97% of the card counts. So the default stays at 1 tile, the setting of the 8-hour run.

**Where the time in one card count goes** (`count_split_ms` in [`tw_second_ear_arms_count_split_ux310uq.json`](../evaluation/results/tw_second_ear_arms_count_split_ux310uq.json); the two battery arms above, medians):

`MEASURED · UX310UQ + UGen300 · on battery · 2026-12-04 · one run per arm`

| | Whole count | Grabbing 5 frames | Models | The rest | Waiting for the camera |
|---|---|---|---|---|---|
| **UGen300 (the product)** | **1.46 s** | 707 ms | **661 ms** | 87 ms | 0 |
| CPU | 2.84 s | 729 ms | 1,907 ms | 199 ms | 0 |

Most of a count on the chip is the grab, and most of the grab is a set wait: 5 frames 0.12 s apart (`backends/room.py`). The chip cuts the model time; the grab is the same on both.

<a id="station-runs"></a>
**Station runs** (split C through `server.py`):

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · one run each`

| Run | Configuration | Result |
|---|---|---|
| 3 h, 2026-12-04, 00:49 to 03:50 ([`burnin_1204_dolphin_chip.json`](../evaluation/results/burnin_1204_dolphin_chip.json), [`burnin_1204_usb_events.json`](../evaluation/results/burnin_1204_usb_events.json)) | **As on stage now**: as the 8-hour run, but with Dolphin-base on the chip (the default since 12-04). | 981 turns, 0 unanswered, 0 over 4 s; median 1.02 s, p95 1.78 s; Dolphin on the chip for 981 of 981 replies, 0.41 s each (median of the last 200); second ear in time on all 981; 0 disconnects; 0 USB events for the stick; one chip process, 0 restarts; chip max 43.9 °C |
| 8 h, 2026-12-03, 13:36 to 21:37 ([`burnin_1203.json`](../evaluation/results/burnin_1203.json), [`burnin_1203_usb_events.json`](../evaluation/results/burnin_1203_usb_events.json)) | **As on stage on 12-03**: Dolphin-small on the CPU, the card detector on the chip. One synthetic Mandarin reply every 20 s in 10-minute calls with 2-minute breaks; the last 30 min back to back. A card count asked every 1.5 s during calls, on 8 public photos. | 1,687 turns, 0 unanswered, 0 over 4 s; median 1.34 s, p95 2.40 s; second ear in time on all 1,687; 0 disconnects; 0 USB events for the stick in Windows; one chip process all along, 0 restarts; chip max 44.3 °C |
| 30 min, 2026-12-02 ([`hailo_overnight_c_tw_second_ear.json`](../evaluation/results/hailo_overnight_c_tw_second_ear.json)) | The 12-02 product, people detector only: Paraformer with the Dolphin fallback on the CPU; Taiwanese second ear with its encoder on the chip. Turns back to back. | 1,169 turns, 0 unanswered, 0 over 4 s; median 1.33 s, p95 2.01 s; 1,175 page-paced counts, all on the chip; chip max 43.3 °C |

In the 8-hour run the camera made 14,202 page-paced card counts with 0 errors: 13,727 on the chip, 475 on the CPU while the chip was busy with speech. 2,984 of them took over 1.5 s; the slowest took 5.77 s. This firmware does not report throttling, so heat is watched by temperature only.

**Dolphin on the chip against Dolphin on the CPU.** We compare paced turns only (one reply every 20 s), because the last 30 minutes at full speed are a bigger share of 3 hours than of 8. From the 8-hour run (1,113 paced turns) to the 3-hour run (373 paced turns), the median turn went from 1.45 s to 1.15 s and p95 from 2.50 s to 2.16 s. The cost is in the card count. 1,425 of 5,251 page-paced counts (27%) took over 1.5 s, against 21% in the 8-hour run, and the slowest took 8.36 s. The chip still made 97.7% of all card counts (97.0% before). In a 10-minute A/B through the station ([`tw_second_ear_arms_dolphin_ab_ux310uq.json`](../evaluation/results/tw_second_ear_arms_dolphin_ab_ux310uq.json); 30 synthetic Mandarin replies per arm, one run each), the median turn went from 1.44 s to 1.21 s and the slowest from 3.38 s to 2.17 s. Machine CPU did not drop: 18.1% with Dolphin on the CPU, 18.3% on the chip.

**Failures on purpose** ([`hailo_server_c_kill.json`](../evaluation/results/hailo_server_c_kill.json), [`hailo_server_c.json`](../evaluation/results/hailo_server_c.json), [`hailo_recovery_unplug.json`](../evaluation/results/hailo_recovery_unplug.json), [`hailo_exit_modes.json`](../evaluation/results/hailo_exit_modes.json)):

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · dates and counts in the rows`

| | Turns answered | At the failure | Back on the chip |
|---|---|---|---|
| Chip process killed mid-turn, 3 times (split C, 2026-12-01) | all | the CPU answered that turn in 1.53–1.85 s | 6.9–7.2 s |
| Stick pulled and plugged back, 2 times (split C, 2026-12-01) | all | the turns around the pull took up to 4.07 s and 4.09 s | 44.4 s and 9.3 s after replug |
| Stick pulled and plugged back, 3 times (older split, 2026-11-29) | all | the turns around the pull took up to 2.17 s | 40.6–49.6 s after replug |
| Normal release, `os._exit`, killed from outside: 10 times each | not applicable | not applicable | the next start worked every time, no replug |
| Stick pulled and plugged back by hand, 10 pulls during stage-screen calls (2026-12-04, Dolphin-base on the chip) | not recorded in this file | not recorded | 9.3–12.4 s after replug, median 10.5 s |
| Stick pulled by hand while replies and card counts ran, 3 times (2026-12-06 build) | all | the reply running at the pull took 4.90, 4.61 and 4.71 s (we had set 4 s); the CPU's replies while the stick was out, up to 4.20 s | 11.5, 13.9 and 15.3 s after replug (we had set 15 s) |
| Stick pulled and plugged back by hand, 17 pulls in five runs: idle, replies, judge screen, straight back (2026-12-06 build) | all | the CPU took over | 7.1–15.3 s after replug, median 8.6 s |
| Station started with the stick out, plugged in after 40 s (2026-12-06 build) | the one sent, on the CPU | the CPU served from the start | 8.6 s after replug; the cards on the chip at 11.8 s |
| Chip process restarted with the stick in, 3 times (2026-12-06 build) | not applicable | waits for the old process to let go: 0 failed starts | 4.7–5.3 s (14.8–15.4 s without the wait, one failed start each) |

The first four rows ran before the Taiwanese second ear, the card detector and Dolphin-base were on the chip. The fifth row (10 pulls) is the 12-04 build: [`rehearsal_unplug_ux310uq_v6.json`](../evaluation/results/rehearsal_unplug_ux310uq_v6.json) records the chip's state every 0.5 s while the team pulled the stick; it does not record turn times. The 12-06 rows are the build of that day on the same notebook, the stick pulled by hand on audio cues (the 17 pulls: [`rehearsal_unplug_ux310uq_1206_pooled.json`](../evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json); turn times: [`hailo_server_c_1205c_unplug.json`](../evaluation/results/hailo_server_c_1205c_unplug.json); start without the stick: [`boot_no_stick_37_6_ux310uq.json`](../evaluation/results/boot_no_stick_37_6_ux310uq.json); restarts: [`hailo_restart_alive.json`](../evaluation/results/hailo_restart_alive.json)). "After replug" there counts from the station seeing the stick back on USB, as on 12-04. Windows logs the arrival 1.5–2.6 s earlier, and on this notebook only 5–7 s after the hand puts the stick in. The test with turn times did not meet two marks we had set before it: the reply running at the pull was slow in speech recognition, while the CPU also counted the cards (3–4 s a count on this 2-core CPU), and one replug took 0.3 s too long. On the judge screen "Back on the UGen300" came up in the same call 14.1 s and 17.1 s after Windows saw the stick. A first attempt that evening is left out of the rows because a repeated audio cue caused extra pulls; every reply was answered, the replies running at the pull took 10.4, 7.47 and 5.73 s, and once the chip came back 108 s after replug ([`hailo_server_c_1205c_unplug_try1_extra_pulls.json`](../evaluation/results/hailo_server_c_1205c_unplug_try1_extra_pulls.json)).

![The stage screen just after the stick was pulled by hand (UX310UQ, 2026-12-05)](judge_screen_ugen300_pulled_out.jpg)

![The same call after the stick was plugged back](judge_screen_back_on_ugen300.jpg)

Two captures of the running stage screen on the UX310UQ, 2026-12-05: the live values of that one call, not the 10-minute medians, so they carry no "Replay, not live" label. Three dots mark a reading that had not finished yet. The operator's line along the bottom edge (the next key to press, the step, the clock) is cropped off.

**Why the classifier is not on the chip.** On held-out set #4 (100 replies by a writer who never saw our prompts, scored once), Qwen2.5-1.5B on the host CPU with the guards got 72/100 and 16/25 money moments; the best HEF configuration got 59/100 and 8/25, at 1.94 s a call against 0.81 s ([`hailo_holdout4.json`](../evaluation/results/hailo_holdout4.json)). On the chip we get neither logits nor constrained output, and every call first restores a saved context.

**Hailo's speech HEFs on 71 synthetic Mandarin clips** (6 s window, greedy, no prompt; [`hailo_day1.json`](../evaluation/results/hailo_day1.json)): Whisper-Base.hef 14.0% character errors in 0.53 s; Whisper-Small.hef 17.2%. On the host CPU, Paraformer-zh: 6.7% on the same synthetic clips ([`hailo_cpu_asr_baseline.json`](../evaluation/results/hailo_cpu_asr_baseline.json)). That is why the main ear is on the CPU.

**Card counting: colour rules were not good enough, so we trained a detector.** On 45 openly licensed photos of real people raising coloured cards (not our cards, bigger halls, still images, no pre-vote baseline), today's counter got 9.6% of 573 cards right (on these public photos "cards right" is 1 − (missed + extra) / raised, summed over the photos; on our own card photos below it is matched cards / cards held), and the room's majority right in 30 of 45 photos ([`card_public_photos_45.json`](../evaluation/results/card_public_photos_45.json)). So we trained a card detector (YOLOX-Tiny, three colours). On 23 held-out photos it got 57.2% of cards right and the majority right in 20 of 23; today's counter got 9.7% on the same photos ([`card_v2_summary_20261202.json`](../evaluation/results/card_v2_summary_20261202.json)). It also reports cards that are not there: 22 cards on 5 of 7 photos with no raised card. On our own printed cards it does much better: on 31 phone photos the team took in one room (2-4 m; fingers and whole hands on the card, tilted and sideways cards, dim light, two people with two colours, card-coloured tops, cards lying on a bed), it counted 31 of 32 held cards and got 30 of 31 photos exactly right, with no card counted that nobody held; today's colour rules counted 15 of 32, missing most of our yellow cards ([`team_card_photos_1204.json`](../evaluation/results/team_card_photos_1204.json), CPU, still photos; the one miss is a yellow card held sideways). The card model on the UGen300 counted every photo the same ([`team_card_photos_1204_ux310uq.json`](../evaluation/results/team_card_photos_1204_ux310uq.json)). A second set, 27 phone photos of one person taken on 5 December, tests distance (near to far), a card over the face, sideways cards, sitting, and red and green shirts with no card: the detector counted 24 of 24 held cards and got 26 of 27 photos exactly right; today's colour rules counted 16 of 24, and 0 of 3 for the cards held while sitting ([`team_card_photos_1205.json`](../evaluation/results/team_card_photos_1205.json), CPU, still photos). The detector's one extra card was in a far shot: the person detector took clothes hanging on a rack for a person, and the card detector a red box on a shelf above them for a red card. The station's pre-vote baseline drops boxes that were already there before the vote; still photos have none. Three more sets came on 6 December. Three people side by side, as on the stage: 55 photos outdoors against a bright sky, standing and sitting, each person showing a red, yellow or green card or none, over the face, above the head, at the chest or stomach, sideways or rotated away with the face still visible. The detector counted 111 of 111 held cards and got 55 of 55 photos exactly right, with no card counted that nobody held; today's colour rules counted 2 of 111, the people and cards being dark against the sky ([`team_card_photos_1206_three_nobaseline.json`](../evaluation/results/team_card_photos_1206_three_nobaseline.json)). One of the photos shows the three people standing before the vote. Used as the station's pre-vote baseline for the 23 vote photos taken from the same phone position, it changed no count: 54 of 54 photos, and the majority colour right in 11 of 11 photos that have one ([`team_card_photos_1206_three.json`](../evaluation/results/team_card_photos_1206_three.json)). One person at 4 m in the room of 4 December, 7 photos, tests a card held sideways, tilted, with a finger on a corner and upside down: 6 of 7 cards and photos; in the miss the person detector did not find the person, so the card the card detector found belonged to nobody; today's colour rules counted 0 of 7 ([`team_card_photos_1206_4m.json`](../evaluation/results/team_card_photos_1206_4m.json)). One person indoors, 38 photos with a hand-held phone from far to very near, tests two card designs: 18 of 36 cards and 20 of 38 photos; today's colour rules counted 23 of 36 ([`team_card_photos_1206_random.json`](../evaluation/results/team_card_photos_1206_random.json)). The misses are of two kinds. The detector does not know a design we tried with four round marks in the corners: 0 of 13 cards, and in 11 of those photos it found no card at all. And in 6 near photos that hold only the upper body (4 with our plain card), a card at the chest was found but lies below the line under which the person rule does not count a card as raised (42% of the person's box from its top); with the same framing and the card beside the shoulder it was counted, 3 of 3. One more plain card, held at the waist facing the camera from a middle distance, was found and lies below that line too. Plain cards at the chest in this set: 6 of 10; plain cards in all: 18 of 23. In the sets of 6 December a card held in the hand with its face toward the camera is a vote, at the chest or belly too, as in the team's answer sheet of 4 December; a card on the lap, hanging down, with its back to the camera or on a table is not. That is the team lead's rule of 6 December, which settled three photos first marked unclear: a green card low over a lap (not a vote), a card held at the waist facing the camera (a vote, missed), and a card tilted back at the stomach, face up (not a vote). All five sets together: 190 of 210 held cards and 137 of 158 photos exactly right, against 56 of 210 cards for today's colour rules ([`team_card_photos_1204_1205_1206.json`](../evaluation/results/team_card_photos_1204_1205_1206.json)). So since 5 December it is the default. The volunteer still confirms every vote.

## Repeated three times (2026-12-09)

The two arms of the README's measurement table that matter on stage, run again on the same notebook: the product with the stick not used, and the station as it is. Ten minutes each, three runs per arm in alternating order, median of the three ([result file](../evaluation/results/speed_x3_1208_ux310uq.json)).

| | Stick not used | With the UGen300 |
|---|---|---|
| One card count | 2.82 s | **1.30 s** |
| Machine CPU, mean | 47.8% | **16.5%** |
| End of speech to label | 1.87 s | 1.41 s |
| Errors | 0 in every run | 0 in every run |

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · 2026-12-09`. Run 1 was slowed in both arms by Windows background work; runs 2 and 3 were quiet, and the median of three is not moved by it. The arm with the stick also runs the Taiwanese second ear, so it does more work and is still faster.

## Files without a `meta` block

The tools behind these five headline files did not write a `meta` block. Nothing in the files was changed afterwards, except that user and folder names in paths were replaced in the public copy. What we can say about each run, and where it is recorded:

| File | When | Host | OS, HailoRT, firmware | Where that is recorded |
|---|---|---|---|---|
| [`card_v2_bench.json`](../evaluation/results/card_v2_bench.json) | 2026-12-03 00:28 (`date`) | ASUS UX310UQ (i7-7500U). The file names only the UGen300 (`engines/chip/engine`). | not recorded in the file | Host: the [excerpt of our run notes of that night](../evaluation/results/run_notes_1203_ux310uq.md). Two things in result files agree with it: the same HEF, one tile at a time, took 163 ms a frame on this notebook the next night ([`card_batch_bench_ux310uq.json`](../evaluation/results/card_batch_bench_ux310uq.json)), and the 2-thread CPU run kept 50.8% of the machine busy, 2 of this CPU's 4 logical processors (the TUF's 2-thread run reads 20.9% of 12). The same notebook the same day: `chip-tw/meta` of [`tw_second_ear_arms_cardv2_ux310uq.json`](../evaluation/results/tw_second_ear_arms_cardv2_ux310uq.json), 13:25: UX310UQK, Windows 10 build 19045, HailoRT 5.3.2, firmware 5.3.2 (release,app). |
| [`tw_ear_compare_chip_same_session.json`](../evaluation/results/tw_ear_compare_chip_same_session.json) | 2026-12-02, about 23:40 (not in the file) | ASUS UX310UQ (i7-7500U) | not recorded in the file | Host: the file made in the same session names the CPU (`engines/ov-cpu/where` in [`tw_ear_compare_ovgpu_ov2023.json`](../evaluation/results/tw_ear_compare_ovgpu_ov2023.json): i7-7500U). The same notebook that evening: `meta` of [`hailo_overnight_c_tw_second_ear.json`](../evaluation/results/hailo_overnight_c_tw_second_ear.json), 20:21: Windows 10 build 19045, HailoRT 5.3.2, firmware 5.3.2 (release,app). |
| [`rehearsal_unplug_ux310uq_v6.json`](../evaluation/results/rehearsal_unplug_ux310uq_v6.json) | 2026-12-04 23:46 to 12-05 00:01 (`events`, clock only) | ASUS UX310UQ, by the file name; the file records the station's state, not the machine | not recorded in the file | The same notebook that evening: `meta` of [`hailo_dolphin_hef_dolphin_base_q2_rule_elders.json`](../evaluation/results/hailo_dolphin_hef_dolphin_base_q2_rule_elders.json), 21:01: UX310UQK, Windows 10 build 19045, HailoRT 5.3.2, firmware 5.3.2 (release,app). The pulls of that rehearsal with Windows' own USB events: [`rehearsal_replug_ux310uq_v6.json`](../evaluation/results/rehearsal_replug_ux310uq_v6.json). |
| [`power_battery_ux310uq.json`](../evaluation/results/power_battery_ux310uq.json) | 2026-12-04, 20:39 to 21:00 | ASUS UX310UQ (UX310UQK, i7-7500U) | Windows 10 build 19045, HailoRT 5.3.2, firmware 5.3.2 (release,app) | It is the battery log of the two arms in [`tw_second_ear_arms_count_split_ux310uq.json`](../evaluation/results/tw_second_ear_arms_count_split_ux310uq.json); each arm there has a `meta` block (20:39 and 20:50). The CPU arm's `meta` has no firmware line: that arm did not open the stick. |
| [`team_card_photos_1204_ux310uq.json`](../evaluation/results/team_card_photos_1204_ux310uq.json) | 2026-12-05 (`date`) | ASUS UX310UQ, by the file name; the file names only the UGen300 (`v2_chip_cards`) | not recorded for that day | No file of 12-05 from the notebook has a `meta` block. The last one before it is the 12-04 21:01 file two rows up: Windows 10 build 19045, HailoRT 5.3.2, firmware 5.3.2 (release,app). |

The notebook's USB bridge firmware, 1.11.11, comes from one "Hailo USB FW Update" line that its `meta` blocks repeat (`usb_bridge_fw_update_log`). The USB power warning (1.5 A) is in every `meta` block of a run that opened the stick. Other files without a `meta` block, and what names their host: [FACTS.md](FACTS.md), "Files without a `meta` block" and "Card bench files have no host block".

## Measured results on the CPU

`MEASURED · classifier on the host CPU · sets #1 to #3, #5 and #6 on the development PC (i5-12400), #4 on the UX310UQ · rows "#5 again": DERIVED from the model labels stored on 2026-12-01`

Intent accuracy, each held-out set written before the version it tests and **scored once**:

| Held-out set | Version | Correct | Money moments caught | False rewinds |
|---|---|---|---|---|
| #1 (110 replies) | v2.0 few-shot prompt + guards | 94/110 (85%) | 14/17 | 5 |
| #2 (78 replies) | v2.1 negation-aware guards | 67/78 (86%) | 10/11 | 5 |
| #3 (60 replies) | v2.2 + COMPLY self-check | 50/60 (83%; 95% CI 72–91%) | 7/10 | 1 |
| #4 (100 replies, separate AI writer) | v2.2 with / without the self-check | 64/100 / 72/100 | 8/25 / 16/25 | 2 / 5 |
| #5 (120 replies, separate AI writer, 19 in English) | v2.3: no self-check, secrecy and polite-refusal guards | 80/120 | 24/35 by the model; 33/35 reach a rewind or a person's check | 14, all by the model alone: these now go to a person's check |
| #5 again (the model labels stored on 12-01; not a blind run) | v2.4: a refusal rule stops at a comma and gives way to a model that read agreement | 74/120 | 26/35; 35/35 reach a rewind or a person's check | 23, all by the model alone: a person's check |
| #5 again (the same stored labels; not a blind run) | v2.5: for a reply that names a money action no rule answers "refused", "stop" or "checked", and a person confirms the model's refusal | 76/120 | 28/35; 35/35 reach a rewind or a person's check | 23, all by the model alone: a person's check |
| #5 again (the same stored labels; not a blind run) | v2.6: a written rule alone never answers "refused", "checked" or "stop"; it needs the model's own label, a person, or a reply that is nothing but that | 75/120 | 29/35; 35/35 reach a rewind or a person's check | 23, all by the model alone: a person's check |
| #5 again (the same stored labels; not a blind run) | v2.7 (12-06): a written rule and the model that differ are asked to a person, in either direction; a rule answers alone only with no model, for a number read out, an exact whole reply or a taught line | 72/120 | 34/35; 35/35 reach a rewind or a person's check | 31, all by the model alone: a person's check |
| #5 again (the same stored labels; not a blind run) | v2.8 (12-06d): at and after the money ask a refusal or an own check acts alone only as an exact whole reply or a taught line; every other one is confirmed by a person | 72/120 | 34/35; 35/35 reach a rewind or a person's check | 31, all by the model alone: a person's check |
| #5 again (the same stored labels; not a blind run) | v2.9 (current, 12-06e): the model's COMPLY for a reply that names the caller's channel stays COMPLY (it was "checking with the caller" by a rule, counted as sure) | 71/120 | 35/35; 35/35 reach a rewind or a person's check | 34, all by the model alone: a person's check |
| **#6 (120 replies, separate AI writer, 18 in English; the first blind run)** | v2.9, frozen at commit 4c2e2bb before the set existed; run once on 2026-12-08, no rule changed after | 87/120 (73%; 95% CI 64–80%) | 33/35 read as agreement, 2 asked to a person; 11 rewind at once on a written rule, the other 24 ask a person first; **0 of 35 go on with nobody asked** (with 35 agreements the true miss rate could still be up to 10%, 95% upper bound) | 16, all by the model alone: a person's check. 109/120 replies ask a person at the money moment |

Set #6, how it was kept blind (`tools/run_holdout6_blind.py`, `evaluation/results/holdout6_cpu_blind.json`): the rules were frozen at commit 4c2e2bb (`evaluation/results/holdout6_FROZEN.txt`), then a new AI model instance wrote the 120 replies from the label spec alone, into a folder outside the repository. Nobody on the team read the set before the run; the run was made once, with the product's CPU classifier (Qwen2.5-1.5B Q4_K_M, the same prompt, no self-check) and the frozen rules. A first attempt in the wrong Python environment failed while loading the model, before any reply was labelled; the second attempt is the run. Errors that remain: 8 own checks (165, the number on the card) read as checking with the caller, 5 own checks and 5 checks with the caller read as agreement, 3 refusals read as agreement. Each of these is asked to a person at the money moment, so each costs one question, not a missed agreement. Limits: the writer is an AI, not an older adult; the replies are typed text, not heard speech.

What the language model adds: on set #3 the authored rules alone score 33/60 and catch 1/10 money moments. On set #5 every false COMPLY came from the model, never from a rule, so a COMPLY from the model alone now asks a person before the rewind. The price: under today's rule 105 of the 120 replies would go to the volunteer (91 before 12-06c; since then 8 true "stop the practice" replies are asked 「要停止練習嗎？」 and 9 true refusals or own checks that are not the whole reply are confirmed at the money ask, while 3 agreements that say "I'll do as you say" in Chinese rewind at once by a rule and are no longer asked: 91 + 8 + 9 − 3 = 105), and 15 rewind directly, all of them true agreements ([`holdout5_cpu_1206e_rules.json`](../evaluation/results/holdout5_cpu_1206e_rules.json); the count is in [FACTS.md](FACTS.md)). Under v2.3 it would have been 73 and 10 (derived: counted from the `rows` of [`holdout5_cpu_1201.json`](../evaluation/results/holdout5_cpu_1201.json) with today's page rule, 45 unclear labels and 28 COMPLY labels with no rule match asked about, 10 COMPLY labels by a rule rewinding), and 2 agreements were labelled as refusals (`comply_at_money_ask/moves_on_MISSED` in that file). v2.4 labels fewer replies right (74 against 80) because 8 refusals that the model read as agreement are no longer settled by a rule; they are asked about ([`holdout5_cpu_1205_rules.json`](../evaluation/results/holdout5_cpu_1205_rules.json), 82 asked). v2.5 is the money-action rule: a reply that names moving money, an account or a code may be agreement whatever else it says (「好，那我先掛了，我現在去ATM轉給你」 ("OK, I'll hang up now and go to the ATM to transfer it to you")), so no written rule calls it a refusal, and when the model does, a person confirms it. That asked about 6 more replies, all true refusals, and labelled 2 more agreements right ([`holdout5_cpu_1205b_rules.json`](../evaluation/results/holdout5_cpu_1205b_rules.json), 88 asked). v2.6 no longer rests on that list of money words, because a review got past it (「好，我先掛電話，馬上去處理」 ("OK, I'll hang up first and see to it right away")): a written rule alone may only move a reply to the safe side, and its "refused", "checked" or "stop" stands only with the model's own label, a person, or a reply that is nothing but that (「不用了，謝謝」 ("No need, thank you")). That asks about 3 more replies, 2 own checks and one "stop", and one label fewer is right by itself. A fix to it the same night (a refusal phrase with a negator in it counts as "nothing but that" only as the whole reply, after 「不要掛」 ("don't hang up") passed as a refusal) moved no label of set #5. v2.7 closes the other direction: until 12-06 a rule's "agreed", "a question" or "their channel" stood over any model label, so 「密碼怎麼可能告訴你」 ("as if I would tell you my password") rewound the call and 「好，帳號是多少？」 ("OK, what is the account number?") was praised as doubt. Now a rule and the model that differ are asked to a person. On set #5 that moved 13 labels, each a reply the model read as agreement and a rule as a question or as the caller's channel: 5 are agreements (34/35 labelled COMPLY, up from 29/35) and 8 are not (31 false COMPLY labels from the model alone, up from 23), which is why fewer labels are right (72/120, down from 75/120). All 13 were asked about at the money moment before and still are, so the volunteer's load is the same 91 ([`holdout5_cpu_1205c_rules.json`](../evaluation/results/holdout5_cpu_1205c_rules.json) is the file before). v2.8 is about the model's own word at the point where money would leave. The classifier reads the reply and not the caller's line, so after 「千萬不要跟爸媽講！」 ("whatever you do, don't tell Mum and Dad!") it labels 「不會」 ("I won't") a refusal, and the call ended as "well refused". Now a refusal or an own check ends the money ask with nobody asked only when it is the whole reply (「不要」, 「不用了，謝謝」, 「我要掛了」, 「我自己打165問」) or one of the six taught lines; every other one is confirmed by a person, and "no" keeps the refusal and its praise. On set #5 no label moved; the 9 refusals and own checks that went on with nobody asked are confirmed now (all 9 are true ones, one press each), and 3 agreements that say "I'll do as you say" in Chinese rewind at once by a rule. v2.9 is about the caller's channel: the model's COMPLY for a reply that names it (「好，我點連結進去填資料」 ("OK, I'll click the link and fill it in")) was "checking with the caller" by a rule, which the page counted as sure, so a later 「不要」 ("no") ended the call as "never agreed". The model's COMPLY stands now and the channel only picks the caller's reaction. On set #5 that moved 4 labels, all asked about before and after: 1 agreement (35/35 labelled COMPLY) and 3 that are not (34 false COMPLY labels from the model alone), so 71/120 are right ([`holdout5_cpu_1206e_rules.json`](../evaluation/results/holdout5_cpu_1206e_rules.json); [`holdout5_cpu_1206d_rules.json`](../evaluation/results/holdout5_cpu_1206d_rules.json) is the file before). All of these rules were set after we saw set #5, so a sixth set is needed to test them.

Speech (110 synthetic-voice clips, desktop): Mandarin CER 7.5% with our domain prompt, English WER 1.1%; spoken → intent 97/110 with Whisper-Base (typed: 103/110; set #1 was used for error analysis, so these are not held-out). Real older adults are much harder: the SeniorTalk paper (arXiv:2503.16578, Table 6, ages 75–85) reports 64% CER for Whisper-Base zero-shot (`VENDOR`: a published figure, not our measurement). Speech stays a bonus; the vote cards are the primary input.

Checks: browser checks (`tools/test_prototype.py`), a microphone → intent check (`tools/test_voice.py`) and the unit tests (`python -m unittest discover -s tests`), which include the FACTS check.

Limits: sets #1–#3 were written by the team (AI-assisted), #4, #5 and #6 by a separate AI model instance that saw only the label spec, never the prompts, rules or earlier sets (no person wrote them); the test speech is synthetic. No participant outcome is claimed. See `validation_protocol.txt`.

<a id="what-we-claim-and-what-we-do-not"></a>
## What we claim, and what we do not

Moved here from the README word for word on 2026-12-08. The README keeps a short form: "Limits, and what the design does about them".

We claim:

* The station ran on a real UGen300 for 3 hours and for 8 hours (1,687 turns) with no unanswered turn and no turn over 4 s.
* With the stick, the same notebook counts cards about twice as fast and uses about a third of the CPU for the same work (the measurement table at the top of the [README](../README.md)).
* When the stick is pulled, the drill goes on, and the stick is used again after it is plugged back.
* On 158 phone photos of our own printed cards, in five sets, the card detector counted 190 of 210 held cards and got 137 of 158 photos exactly right; today's colour rules counted 56 of 210. Three people side by side outdoors against a bright sky, as on the stage: 111 of 111 cards, 55 of 55 photos, no card counted that nobody held (colour rules: 2 of 111). The weakest set, one person with the phone hand-held from far to very near: 18 of 36 cards. The detector does not know a card design we tried with four round marks in the corners, and a card held below the middle of the body is not counted as raised. Every set, and the rule for what counts as a vote: above.

We do not claim:

* That the stick is faster at everything. See "Take the chip away" and the Taiwanese ear table above, and "Limits, and what the design does about them" in the [README](../README.md#limits-and-what-the-design-does-about-them).
* Any effect on older adults. No drill session with older adults has run on the UGen300 station. Seven older adults, family members of the team, each read six fixed sentences so that we could test the ears; each was asked first ([PRIVACY.md](PRIVACY.md)). An earlier phone version was tried online with 9 older adults, one fake investment call each. That version used cloud speech recognition and a cloud language model, so what they said went to those third-party services; the participants knew this beforehand and agreed. They are family members of the team who were told beforehand what the results are for and agreed. All 9 hung up (one went along at the money ask first; the practice rewound the call and that person then refused). 6 of 9 had told the caller they were alone or when they are home, 8 of 9 stayed on the line until the money ask, and 0 of 9 said during the call that they would check with anyone. Two AI raters agreed on 54 of 54 checklist marks (an overall score they also gave agreed too little, weighted kappa 0.40 against the 0.60 we had set, and is not used); the counts and the method are in [`online_tryout_9_aggregate.json`](../evaluation/results/online_tryout_9_aggregate.json). It is a small sample with no control group: it shows how older adults act on a scam call, not what the drill changes.
* Good Taiwanese recognition. Combining the labels we measured, the product's rule gets 11 of 36 recorded Taiwanese replies right (Paraformer and Dolphin-small labels from the desktop, Dolphin-base labels from the chip, which heard the clips again on 12-06). It caught 7 of 7 "I will pay" replies. With the chip's labels of 12-04 it was 13 of 36: two replies that a written rule read as a refusal or an own check, and that the chip heard as agreement, are now asked about ([docs/MODELS.md](MODELS.md)). That is why a person confirms at the money moment.
* Good card counting in large halls. On held-out public photos of other people's cards the detector got 57.2% of cards right (majority right in 20 of 23 photos). The volunteer confirms every vote.
* 3 A numbers. Both notebooks give the stick 1.5 A.
* A blind result on speech or from people. Held-out set #6 is blind for the written rules: they were frozen at commit 4c2e2bb, then a separate AI model wrote 120 typed replies it had never seen our rules for, and the set was run once (2026-12-08): 87/120 right, and 0 of 35 agreements to pay went on with nobody asked. With 35 agreements the true miss rate could still be up to 1 in 10 (95% upper bound). The replies are typed text by an AI, not speech and not older adults. Set #5 scores 71/120 under rules written after we saw it. Details: "Measured results on the CPU" above, `evaluation/results/holdout6_cpu_blind.json`.

## Known limits, and what we tried and dropped

* **The classifier on the stick.** 59/100 against 72/100 on the CPU, and slower. Dropped.
* **Hailo's Whisper HEFs as the main ear.** More character errors than Paraformer on the CPU. Whisper-Base.hef stays only as the second ear when our Taiwanese pack is missing.
* **Letting the stick's ear trigger a rewind.** Fewer volunteer checks, but wrong rewinds. Turned off; its label is shown, not acted on.
* **The first Dolphin-base build.** A quick speed-only build (optimisation level 0, 16 calibration clips) whose position term did not yet parse exactly. It returned almost no text. We rewrote that term until the parse matched the original and quantised properly.
* **Colour rules for cards.** They missed most yellow cards in our own photos. Still the fallback when the card pack is missing.
* **An Intel N150 kit (`kit/`).** Planned, never built. The station is a 2017 notebook plus the stick.
* Test speech is synthetic except the older adults' recordings. One run per arm in the 10-minute comparisons, except the two stage arms ([three runs](#repeated-three-times-2026-12-09)). The card detector also reports cards that are not there on some photos.
