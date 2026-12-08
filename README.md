# RobinSave 知更守護

Scam-call practice for older adults at community care points, on the **ASUS UGen300** (Hailo-10H) and a notebook. ASUS UGen AI League 2026, onsite final.

One person answers a fake scam call on a handset, in Mandarin or Taiwanese. The room votes with red, yellow and green cards. If the person agrees to pay, the call rewinds to that moment. No network, nothing stored.

![The UGen300 on a notebook running the station, "UGen300 ✓" at the top right](docs/photo_ugen300_station.jpg)

*The station on the UGen300, ASUS UX310UQ notebook, 2026-12-06. Background replaced with plain grey; the device and screen are the original photo.*

**On the UGen300:** our Taiwanese Whisper encoder, Dolphin-base, a person detector and our card detector. **On the host CPU:** Paraformer (the main ear) and the Qwen2.5-1.5B classifier. Pull the stick and the CPU answers; plug it back and the stick takes over, 7.1–15.3 s after the station sees it (17 hand pulls, 12-06).

**Measured on the stick:** device `UGen300 USB AI Accelerator (Hailo-10H)`, firmware `5.3.2 (release,app)`. A 3-hour station run on synthetic replies and still photos: 981 turns, none unanswered, none over 4 s ([result file](evaluation/results/burnin_1204_dolphin_chip.json)).

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · 2026-12-03 · one run per arm`

| 10-minute arms | Product, stick not used | Same work, all on the CPU | With the UGen300 |
|---|---|---|---|
| One card count, median | 2.74 s | 2.71 s | **1.29 s** |
| Machine CPU, mean | 49.1% | 50.1% | **17.3%** |
| End of speech → label, median | 1.69 s | 2.27 s | **1.42 s** |

Synthetic replies, photos as camera frames, stick plugged in throughout. Without the stick the product drops its Taiwanese second ear (first column). [Result file](evaluation/results/tw_second_ear_arms_cardv2_ux310uq.json) · [threads, Dolphin](#take-the-stick-away-what-is-lost)

```
python server.py                                                       # no hardware, no downloads: http://127.0.0.1:8873/?group=1
.\.venv-hailo\Scripts\python.exe server.py --backend auto --camera 0   # with the UGen300
```

[Setup](docs/SETUP_UGEN300_WINDOWS.md) · [Every number](docs/FACTS.md) · [Measurements](docs/MEASUREMENTS.md) · [Models](docs/MODELS.md) · [Proof, photos](#proof-that-it-runs-on-the-stick) · [Tests](#tests)

## What runs with what

| You have | What runs | Needs |
|---|---|---|
| Python only | The whole drill in rules mode: seven calls, votes by button, rewind, call-back, debrief. The stage screen as a replay (`?judge=1&mock=1`). | nothing else (checked in an empty Python 3.9 environment). The unit tests run there too. The ones that need the AI packages are skipped, and without Node.js so are the ones that run the page's scenario engine |
| + CPU models | The product's CPU side (`--backend cpu-kit`): speech in and the classifier on the CPU. Card counting from a webcam (`--camera 0`) or still images (`--room-image a.jpg,b.jpg`), with colour rules: the card detector's CPU file is in our card pack (last row), and the CPU figures on this page were measured with it. | Python 3.10, 64-bit, with the `py` launcher of python.org's installer. A new environment (`py -3.10 -m venv .venv`), then `.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu` and `.\.venv\Scripts\python.exe tools\prepare_models.py` (about 2.5 GB to download, about 1.8 GB kept on disk); step by step: [CPU only](docs/SETUP_UGEN300_WINDOWS.md#cpu-only-no-ugen300) |
| + UGen300, public files only | Split C with Hailo's own HEFs: the person detector and a second ear run on the stick. Cards are read with colour rules. | HailoRT 5.3.2 from ASUS, `.\.venv-hailo\Scripts\python.exe tools\prepare_hailo_models.py --hailort 5.3.0` (about 139 MB, the two HEFs split C uses; `--all` adds two more, 3.0 GB in all; the 5.3.0 files are the ones we measured, they load under HailoRT 5.3.2, and they are the script's default) |
| + our three compiled packs | Split C as measured: Taiwanese Whisper encoder, Dolphin-base, person detector and card detector on the stick. | `planb_hef/tw_v5_hybrid/`, `dolphin_base_q2/`, `card_v2/` |

The three packs are compiled binaries, so they are not in the repository tree. Download `robinsave_tw_v5_hybrid.zip`, `robinsave_dolphin_base_q2.zip` and `robinsave_card_v2.zip` from the repository's Releases page, release v1.0 (`https://github.com/a96020183/RobinSave/releases`), and unzip each into `planb_hef\`: that gives `planb_hef\tw_v5_hybrid\`, `planb_hef\dolphin_base_q2\` and `planb_hef\card_v2\`. Commands, the SHA-256 of every file and the licence of each pack: [docs/RELEASE_ASSETS.md](docs/RELEASE_ASSETS.md). How each was built: [docs/TW_EAR_BUILD.md](docs/TW_EAR_BUILD.md) and [docs/MODELS.md](docs/MODELS.md). Without a pack the station uses the row above for that part and says so at start-up.

## Run it

From the repository folder, after cloning it or unpacking its ZIP:

```
python server.py                                                           # rules mode, no AI dependencies, Python 3.9 or later
.\.venv\Scripts\python.exe server.py --backend cpu-kit --camera 0          # the product without the stick: speech, classifier and card count on the CPU
.\.venv-hailo\Scripts\python.exe server.py --backend auto --camera 0       # split C: the UGen300 child process, CPU spare, webcam 0
```

The last two lines name the Python of the environment each one needs (PowerShell; the setup page builds `.venv` for CPU only and `.venv-hailo` for the UGen300, and never activates them). A plain `python` that lacks the packages does not fail. With `--backend auto` and no HailoRT in that Python it prints `Running on the CPU backend (no HailoRT installed)` at once, then, as the CPU packages are missing too, a block that starts with `RULES MODE` and gives the reason, and stays in rules mode; `/api/health` says `engine: rules` with a `load_error`. The search for the stick, about 30 s, happens only when HailoRT is installed and no stick is found.

`--backend auto` is the product. It uses the stick when it is there and the CPU when it is not. `--backend cpu-kit` is the product's CPU side alone and never looks for a stick: Paraformer hears, Dolphin-small is the fallback ear, Qwen2.5-1.5B labels, the CPU counts the cards. It is what the station does while the stick is out. `--backend cpu` is the older Stage I station (Whisper-Base and Qwen), kept so the Stage I results can be run again.

On Windows, `Start-Demo.ps1` picks the backend by itself: `-Chip` insists on the UGen300, `-Cpu` starts `cpu-kit`, `-Judge` and `-Group` choose the page, `-Camera` turns the card count on, `-Kiosk` opens Edge full-screen. Windows blocks downloaded scripts by default, so start it like this:

```
powershell -ExecutionPolicy Bypass -File .\Start-Demo.ps1 -Judge -Camera
```

Settings and environment variables, in PowerShell syntax: [docs/SETUP_UGEN300_WINDOWS.md](docs/SETUP_UGEN300_WINDOWS.md).

| Page | What it is |
|---|---|
| `http://127.0.0.1:8873/` | one-to-one practice |
| `/?group=1` | group mode for a care point: the venue TV, vote cards, a HOST box for the volunteer |
| `/?judge=1` | stage screen for the final: one call, the stick's state at the top right, what changed when it was pulled |
| `/?judge=1&mock=1` | the stage screen replayed from `prototype/judge_mock.json`, with no station AI and no stick |
| `/?hud=1`, `/?group=1&hud=1` | adds a panel that shows which engine answered each turn (the stage screen has its own line for that and hides the panel) |

## What it does

* **Group session on the venue TV** (main format): one older adult holds the handset, the room votes with red / yellow / green cards, and a HOST box gives the volunteer the next question at every step. One-to-one mode for events.
* **Seven calls**: six scam calls (a fake investment club arriving as a LINE voice call after an online ad, a fake shopping refund at an ATM, a fake health-insurance refund at an ATM, a fake bank fraud alert asking for a one-time code, a "guess who" family emergency, fake police and prosecutor) and one real clinic reminder, which shows whether the room has become suspicious of everything. Every call is written in Mandarin and English (the page switches); spoken replies are heard in Mandarin, Taiwanese or English.
* **Adaptive pressure.** The caller escalates over three levels depending on what the participant says.
* **Red-flag X-ray.** Every caller line is tagged with its tactics (urgency, impersonation, threats, secrecy, money/codes, their own channel, too good to be true).
* **Rewind at the money moment.** Agreeing to pay freezes the call before anything happens. A rewind needs an authored rule match or a raised card. If only the language model hears agreement, the volunteer confirms first. An unclear reply to the money ask also goes to the volunteer, and so does every refusal there that is not the whole reply: a short "No thanks", "I'm hanging up" or "I'll call 165 myself", or word for word one of the six lines the station teaches at the end of a call, ends the money ask with no question; anything longer is confirmed first ("Did that mean yes?"), and "no" keeps the refusal and its praise. A bare "OK" before any money or code is requested is coached, not treated as paying.
* **Call-back verification.** After the call the room chooses whom to call back. The number the caller supplied reaches the same scammer; the one independent choice of each call gets the truth: the 165 hotline in the investment, police and health-insurance calls, the number on your own card in the shopping and card-code calls, the grandson's saved number, and the clinic's appointment card.
* **Room camera (optional).** While a vote is open, the page asks for one count every 1.5 s. YOLOX-Tiny finds people; a card counts when it is held up, above about the middle of that person's body (its centre in the top 42% of the person's box); a baseline taken after the call is answered ignores posters and red jackets. Our trained card detector reads the cards (the default since 5 December; `ROBINSAVE_CARD_MODEL=v1` goes back to colour rules). The majority is ringed and the volunteer presses it: the camera never votes alone. No image is kept and no face is detected or recognised.
* **Debrief** scored from actions (Listen · Hang up · Verify), printable call-back card, anonymous facilitator console. Printable vote cards: `kit/vote_cards_A5.pdf`.
* **For older adults:** speak, vote with a card, tap a quick reply or type; larger text; slower caller voice; polite 您 throughout; content note before the police call.

**Generative understanding, authored speech:** the language model only labels the participant's reply with one of seven intents; reviewed lines and authored guards decide what the caller says next. The model never writes scam scripts.

## Who runs what

![architecture](docs/architecture.svg)

| Model | Runs on | When | Why there |
|---|---|---|---|
| Taiwanese Whisper-Base v5, encoder (our HEF) | UGen300 | every reply | Second opinion on Taiwanese. 0.252 s a reply with the encoder on the stick, 0.352 s on the CPU through OpenVINO (0.382 s with onnxruntime); it leaves more of the CPU free. Its decoder runs on the host CPU. |
| Dolphin-base (our HEF) | UGen300 | every reply, at the same time as Paraformer | The Taiwanese fallback ear. Its text is used only when Paraformer's is empty or gets the label OTHER: 95 of 981 replies in the 3-hour run. 0.41 s a reply on the stick (median of the last 200 replies of that run; 0.381 s in the bench, with nothing else running). Dolphin-small on the CPU is its spare. |
| YOLOX-Tiny person detector (Hailo's HEF) | UGen300 | each card count while a vote is open | Finds people so a card counts only when it is held up, above about the middle of someone's body. |
| Card detector v2 (our HEF) | UGen300 | each card count | 161 ms a frame on the stick against 1,243 ms on the notebook's CPU (i7-7500U, onnxruntime, 2 threads); bench, no speech running. |
| Paraformer-zh int8 | host CPU | every reply | The main ear. 6.7% character errors on our synthetic Mandarin clips; Hailo's Whisper-Base HEF made 14.0%. |
| Qwen2.5-1.5B-Instruct, GGUF Q4_K_M | host CPU | every reply | The classifier scored 72/100 on the CPU and 59/100 as a HEF on the stick, so it stays on the CPU. |
| Rules, scenario graph, vote rule, page | host CPU | always | Safety must not depend on a model or a USB device. |

Nothing runs in the cloud. The station listens on 127.0.0.1 only.

## Take the stick away: what is lost

The notebook alone can run the whole drill: it hears, labels and counts cards. With the UGen300 the room gets a card count that keeps up with the vote, and the CPU stays free to listen. The classifier is not better on the stick, so it stays on the CPU.

The three 10-minute arms are the table at the top, run with the stick plugged in throughout. The first column is what `--backend cpu-kit` runs, and what the station runs while the stick is out: it drops the Taiwanese second ear, so it labels a little faster than the middle column and counts cards no faster. The middle column does the product's work all on the CPU (`tools/tw_second_ear_arms.py --arm cpu-tw`); the product never runs that way. Threads were the same in all three arms and tuned for none of them, and Dolphin was Dolphin-small on the CPU in all three ([MEASUREMENTS.md](docs/MEASUREMENTS.md) has both). Dolphin-base moved onto the stick the next day (the default since 12-04). In a 10-minute A/B with Dolphin-base on the stick the median turn went from 1.44 s to 1.21 s; machine CPU did not drop (18.1% before, 18.3% after).

Power comes from a separate run on battery, 2026-12-04, with Dolphin-base also on the stick: the product against the CPU doing the same work, 10 minutes each, the stick plugged in but unused in the CPU arm. The whole notebook drew 9.3 W with the stick working and 16.9 W with the CPU doing it all (`DERIVED (battery capacity drop) · UX310UQ + UGen300 · on battery · 2026-12-04 · one run per arm`). The arithmetic is in [docs/FACTS.md](docs/FACTS.md) ([`power_battery_ux310uq.json`](evaluation/results/power_battery_ux310uq.json)).

Where the stick does not win, we say so. A strong graphics card beats it at the card detector. The built-in Intel HD 620 matches it on the Taiwanese encoder. On the faster notebook (TUF A16) the CPU alone, through OpenVINO, ran the Taiwanese ear as fast as the stick: 0.243 s a reply against 0.25 s. It used 50.1% of that machine's CPU to do it, against 17.0% with the stick. So on a fast CPU the stick does not shorten the wait; what it gives is CPU left free for the rest of the station. Details and every table: [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md).

## Proof that it runs on the stick

1. **Device string.** The station-run and 10-minute-arm files carry a `meta` block written at run time: host model, OS, `hailortcli` version, firmware, and the USB power warning word for word. Example: [`burnin_1204_dolphin_chip.json`](evaluation/results/burnin_1204_dolphin_chip.json), `meta` and `device_end`. About a quarter of the JSON result files in `evaluation/results/` have one; the bench tools did not write it. For each headline file without it, [MEASUREMENTS.md](docs/MEASUREMENTS.md#files-without-a-meta-block) names the host, OS, HailoRT and firmware and says where that is recorded, or "not recorded".

   | The stick | `hailortcli fw-control identify` on it |
   |---|---|
   | ![The ASUS UGen300 with its USB-C cable](docs/photo_ugen300_closeup.jpg) | ![PowerShell on the notebook: Firmware Version 5.3.2 (release,app), Device Architecture HAILO10H, the 1.5 A USB-C warning; the stick beside it](docs/photo_hailortcli_identify.jpg) |

   Photos of 2026-12-06, ASUS UX310UQ, HailoRT 5.3.2. Right: the stick's own answer, firmware `5.3.2 (release,app)`, architecture `HAILO10H`, and the warning that the port advertises 1.5 A, not 3 A; the original photo, cropped. Left: background replaced with plain grey; the stick is the original photo.
2. **Who answered this turn.** The stage screen and `/api/health` show, from live data, whether the UGen300 or the CPU ran the last ear, fallback ear and card count. In the 3-hour run the stick made 97.7% of the card counts; the rest ran on the CPU while the stick was busy with speech.
3. **Raw result files.** Over 150 JSON files, with run logs, in [`evaluation/results/`](evaluation/results/). [docs/FACTS.md](docs/FACTS.md) lists each headline number with its file and JSON key, and `tests/test_facts.py` checks them.
4. **Pull it out.** On 12-06, with today's build, the team pulled the stick by hand 17 times: while idle, while replies and card counts ran, on the judge screen, and plugged straight back. Each time the chip served again, 7.1–15.3 s after the station saw the stick back, median 8.6 s ([`rehearsal_unplug_ux310uq_1206_pooled.json`](evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json)). Every reply around a pull was answered, but not always as fast as we had set ourselves: the reply running at the moment of the pull took 4.6–4.9 s against our 4 s (3 pulls), and one replug took 15.3 s against 15 s ([`hailo_server_c_1205c_unplug.json`](evaluation/results/hailo_server_c_1205c_unplug.json)). Every pull test, with Windows' own USB times and the earlier builds: [MEASUREMENTS.md](docs/MEASUREMENTS.md).

   ![A hand pulls the UGen300's cable; the stage screen reads "UGen300 pulled out. The CPU took over" and "UGen300 ✗ · CPU 25%" at the top right](docs/photo_pull_cpu_took_over.jpg)

   A frame of the team lead's phone video of a hand pull, 2026-12-06, ASUS UX310UQ, HailoRT 5.3.2: the cable is in the hand, and the stage screen has already switched to the CPU.
5. **No silent CPU run.** If a pack is missing or the stick is out, `/api/health` and the start-up log name the engine that took over (`chip.speech_on_chip`, `ears.on_chip`, `room_cards.fallback`).

| Just after the UGen300 was pulled out by hand | The same call, after it was plugged back |
|---|---|
| ![The stage screen just after the pull: a red cross next to UGen300, the CPU took over](docs/judge_screen_ugen300_pulled_out.jpg) | ![The stage screen of the same call after the replug: one card count on the CPU against one back on the UGen300](docs/judge_screen_back_on_ugen300.jpg) |

Two captures of the running stage screen on the UX310UQ, 2026-12-05: the live values of that one call, not the 10-minute medians, so they carry no "Replay, not live" label. Three dots mark a reading that had not finished yet. The operator's line at the bottom is cropped off.

## Tested combinations

| Host | OS | Python | HailoRT / firmware | USB power | What ran | Status |
|---|---|---|---|---|---|---|
| ASUS UX310UQ (i7-7500U, 2 cores) | Windows 10, build 19045 | 3.10.11 | HailoRT 5.3.2, firmware 5.3.2 (release,app), USB bridge firmware 1.11.11 | USB-C, 1.5 A advertised | everything in [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md) that is not marked TUF or desktop: the station runs, the 10-minute arms, power, the pulls, the per-model benches | measured |
| ASUS TUF A16 FA607NUG (Ryzen 7 7445HS) | Windows 11 Home, build 26300 | 3.10.11 | HailoRT 5.3.2, firmware 5.3.2 (release,app); USB bridge firmware not recorded | USB-C, 1.5 A advertised | card detector, Taiwanese ear, person detector, 10-minute arms | measured |
| Development PC (i5-12400), no UGen300 | Windows 10, build 19045 | 3.9.12 | none installed | none | rules mode, unit tests, browser checks (2026-12-05); the CPU results marked "desktop" (the Stage I benchmark records Python 3.9.12; the later desktop files record the host only) | measured |
| The same PC, new environment from `requirements-ai.txt` | Windows 10, build 19045 | 3.10.7 | none installed | none | the CPU-only route once, end to end (2026-12-05): install, `tools/prepare_models.py`, `server.py --backend cpu-kit`, three typed replies labelled, one synthetic clip heard; no camera | ran; nothing timed |
| Any host with a 3 A USB-C port | | | | 3 A | | NOT TESTED |
| Linux (the `kit/` plan, Intel N150), macOS | | | | | | NOT TESTED; the kit was never built |
| HailoRT 5.4 or later | | | | | | NOT TESTED |

The Windows driver for the stick is the one the HailoRT 5.3.2 installer from ASUS puts in; its own version number was not recorded. Graphics drivers matter only for the two comparisons that used the built-in graphics: Intel HD 620 driver 27.20.100.8682 on the UX310UQ ([`igpu_yolox_bench_hd620_ov2023.json`](evaluation/results/igpu_yolox_bench_hd620_ov2023.json), [`run_notes_1203_ux310uq.md`](evaluation/results/run_notes_1203_ux310uq.md)); Radeon 740M driver 32.0.13058.2 and RTX 4050 driver 32.0.15.7305 on the TUF ([`host_info_tufa16.json`](evaluation/results/host_info_tufa16.json)).

## Models

| Model | Source and licence | How it is quantised | In this repository |
|---|---|---|---|
| Taiwanese Whisper-Base v5 | our fine-tune of openai/whisper-base (MIT) on TaigiSpeech (CC BY 4.0) and Common Voice (CC0), labels by Breeze-ASR-26 (Apache-2.0) | encoder: Hailo Dataflow Compiler 5.3.0; decoder: ONNX on the CPU | build steps and hashes: [docs/TW_EAR_BUILD.md](docs/TW_EAR_BUILD.md); binaries: [release download](docs/RELEASE_ASSETS.md) |
| Dolphin-base | DataoceanAI (Apache-2.0); relative-position attention rewritten for Hailo's parser | Dataflow Compiler 5.3.0, 31 contexts | binaries: [release download](docs/RELEASE_ASSETS.md) |
| Card detector v2 | YOLOX-Tiny (Megvii, Apache-2.0), trained by us on openly licensed photos; our weights are CC BY-SA 4.0 (21 of 65 training photos are CC BY-SA) | Hailo Dataflow Compiler (5.3.0 is the version recorded with the quantized emulation of this HEF in [`card_v2_bench.json`](evaluation/results/card_v2_bench.json); the compile step itself recorded none) | training photo list: [`card_v2_training_sources.csv`](evaluation/card_v2_training_sources.csv); binaries: [release download](docs/RELEASE_ASSETS.md) |
| YOLOX-Tiny person detector | Megvii (Apache-2.0), HEF and ONNX from Hailo's model zoo | by Hailo | downloaded at setup |
| Paraformer-zh | Alibaba DAMO / FunASR (Apache-2.0), sherpa-onnx export | int8 ONNX | downloaded at setup |
| Dolphin-small | DataoceanAI (Apache-2.0), sherpa-onnx export | int8 ONNX | downloaded at setup |
| Qwen2.5-1.5B-Instruct | Alibaba Cloud (Apache-2.0) | GGUF Q4_K_M | downloaded at setup |
| Whisper-Base (English replies; the Stage I station) | OpenAI (MIT), CTranslate2 conversion by SYSTRAN | INT8 | downloaded at setup |

SHA-256: Qwen and Whisper-Base in [`model_manifest.json`](evaluation/results/model_manifest.json); Paraformer-zh, Dolphin-small and YOLOX-Tiny are checked by `tools/prepare_models.py`; our three packs in [docs/MODELS.md](docs/MODELS.md#file-hashes). Why each model sits where it does, and what the Taiwanese ear and Dolphin-base cost to build: [docs/MODELS.md](docs/MODELS.md).

## What we claim, and what we do not

We claim:

* The station ran on a real UGen300 for 3 hours and for 8 hours (1,687 turns) with no unanswered turn and no turn over 4 s.
* With the stick, the same notebook counts cards about twice as fast and uses about a third of the CPU for the same work (table at the top).
* When the stick is pulled, the drill goes on, and the stick is used again after it is plugged back.
* On 158 phone photos of our own printed cards, in five sets, the card detector counted 190 of 210 held cards and got 137 of 158 photos exactly right; today's colour rules counted 56 of 210. Three people side by side outdoors against a bright sky, as on the stage: 111 of 111 cards, 55 of 55 photos, no card counted that nobody held (colour rules: 2 of 111). The weakest set, one person with the phone hand-held from far to very near: 18 of 36 cards. The detector does not know a card design we tried with four round marks in the corners, and a card held below the middle of the body is not counted as raised. Every set, and the rule for what counts as a vote: [MEASUREMENTS.md](docs/MEASUREMENTS.md).

We do not claim:

* That the stick is faster at everything. See "Take the stick away".
* Any effect on older adults. No drill session with older adults has run on the UGen300 station. Seven older adults, family members of the team, each read six fixed sentences so that we could test the ears; each was asked first (see Privacy and safety). An earlier phone version was tried online with 9 older adults, one fake investment call each. That version used cloud speech recognition and a cloud language model, so what they said went to those third-party services; the participants knew this beforehand and agreed. They are family members of the team who were told beforehand what the results are for and agreed. All 9 hung up (one went along at the money ask first; the practice rewound the call and that person then refused). 6 of 9 had told the caller they were alone or when they are home, 8 of 9 stayed on the line until the money ask, and 0 of 9 said during the call that they would check with anyone. Two AI raters agreed on 54 of 54 checklist marks (an overall score they also gave agreed too little, weighted kappa 0.40 against the 0.60 we had set, and is not used); the counts and the method are in [`online_tryout_9_aggregate.json`](evaluation/results/online_tryout_9_aggregate.json). It is a small sample with no control group: it shows how older adults act on a scam call, not what the drill changes.
* Good Taiwanese recognition. Combining the labels we measured, the product's rule gets 11 of 36 recorded Taiwanese replies right (Paraformer and Dolphin-small labels from the desktop, Dolphin-base labels from the chip, which heard the clips again on 12-06). It caught 7 of 7 "I will pay" replies. With the chip's labels of 12-04 it was 13 of 36: two replies that a written rule read as a refusal or an own check, and that the chip heard as agreement, are now asked about ([docs/MODELS.md](docs/MODELS.md)). That is why a person confirms at the money moment.
* Good card counting in large halls. On held-out public photos of other people's cards the detector got 57.2% of cards right (majority right in 20 of 23 photos). The volunteer confirms every vote.
* 3 A numbers. Both notebooks give the stick 1.5 A.
* A blind result on speech or from people. Held-out set #6 is blind for the written rules: they were frozen at commit 4c2e2bb, then a separate AI model wrote 120 typed replies it had never seen our rules for, and the set was run once (2026-12-08): 87/120 right, and 0 of 35 agreements to pay went on with nobody asked. With 35 agreements the true miss rate could still be up to 1 in 10 (95% upper bound). The replies are typed text by an AI, not speech and not older adults. Set #5 scores 71/120 under rules written after we saw it. Details: [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md), `evaluation/results/holdout6_cpu_blind.json`.

## Known limits, and what we tried and dropped

* **The classifier on the stick.** 59/100 against 72/100 on the CPU, and slower. Dropped.
* **Hailo's Whisper HEFs as the main ear.** More character errors than Paraformer on the CPU. Whisper-Base.hef stays only as the second ear when our Taiwanese pack is missing.
* **Letting the stick's ear trigger a rewind.** Fewer volunteer checks, but wrong rewinds. Turned off; its label is shown, not acted on.
* **The first Dolphin-base build.** It returned almost no text because Hailo's parser mistranslated one attention term. We rewrote that term and rebuilt.
* **Colour rules for cards.** They missed most yellow cards in our own photos. Still the fallback when the card pack is missing.
* **An Intel N150 kit (`kit/`).** Planned, never built. The station is a 2017 notebook plus the stick.
* Test speech is synthetic except the older adults' recordings. One run per arm in the 10-minute comparisons. The card detector also reports cards that are not there on some photos.

## Tests

| Without hardware | With the UGen300 |
|---|---|
| `python -m unittest discover -s tests`: rules and guards, the chip child process and watchdog against a fake chip, the Hailo adapter against stubs, the room camera, the FACTS check. Run it in either environment (`requirements-ai.txt` or `requirements-hailo.txt`), from PowerShell or Git Bash. No stick, no model files. A test that needs something the PC lacks is skipped with the reason, not failed: numpy, OpenCV or PyAV; `kaldi-native-fbank`, which only `requirements-hailo.txt` installs, for one test in the CPU-only environment; Node.js on the PATH for the tests that run the page's scenario engine (`prototype/engine.js`); the `sh` of Git for Windows for the one test that parses the kit's shell scripts. One more is always skipped: it compares with a backup folder that is not in the repository. | Measurement scripts in `tools/` (table in [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md)): 10-minute arms, 3 h and 8 h station runs, kill and unplug tests, per-model benchmarks. Each writes a JSON file; the station-run and arm scripts put a `meta` block in it, the bench scripts do not ([which files](docs/MEASUREMENTS.md#files-without-a-meta-block)). |
| Browser checks with Playwright (`requirements-dev.txt`, then `python -m playwright install chromium`). `python tools/test_judge.py` starts its own station; a full run takes about 15 minutes (the replay keeps the measured clock of the pull), prints each check as it passes, and ends with exit code 0, or non-zero as soon as a check fails. `python tools/test_prototype.py` needs one already running on port 8873: start `python server.py` in another window first. | `tools/rehearsal_log.py`: records the chip's state while someone pulls and replugs the stick. |

## Repository

```
prototype/     station page (index.html, app.js), scenario engine (engine.js), caller clips, judge_mock.json
backends/      common.py (prompt, guards), cpu.py, hailo.py, chip_process.py (child process, watchdog),
               tw_ear.py (Taiwanese ear), dolphin_hef.py, room.py and card_v2.py (camera)
server.py      loopback-only station server
evaluation/    intent sets (dev + 5 held-out), benchmark.py, results/ (every number), photo source lists
tests/         unit tests, including the FACTS check
tools/         measurement scripts, model downloads, audio rendering, tw_ear_build/ (how the Taiwanese HEF was built)
docs/          FACTS.md, MEASUREMENTS.md, MODELS.md, RELEASE_ASSETS.md, SETUP_UGEN300_WINDOWS.md, TW_EAR_BUILD.md,
               architecture.svg, NPU_PORT.md (the Stage I plan, superseded)
kit/           printable vote cards; the Linux kit plan (never built)
planb_hef/     60 public Taiwanese check clips (TaigiSpeech), and the pack.json of three earlier packs the product no
               longer loads (first Dolphin-base build, Hailo's Whisper-Base, our Taiwanese Whisper v3); no model binaries
```

## Privacy and safety

Loopback only; no accounts, analytics, cloud calls or browser storage. The drill records nothing. Saving to disk happens only when the station is started with `server.py --save-dir <folder>`, which is off by default and which no start script in this repository turns on. Then two pages write into that folder: the voice check page (`/voice-check.html`, which we used to collect the older adults' recordings) saves a speaker's clips if the second consent box is ticked, and its result table (CSV); and the facilitator console's room-camera check saves `room_check_*.csv` when the volunteer presses its CSV button: per check, the camera's red, yellow and green counts and people count, the counts the volunteer typed, and the farthest distance, no image (`prototype/app.js`, `rcCsv()`). Without `--save-dir` that button downloads the same CSV through the browser. Audio is decoded in memory; the optional camera is open only while a vote is counted (closed 3 s after the last count) and only counts leave memory. Identifiers (phone, ID, email patterns) are refused before inference. Stop clears the session at any time. The recordings we made of older adults never enter this repository; result files hold only clip ids, labels and scores. The 60 Taiwanese clips in `planb_hef/taigi_check/` are not ours: they come from the public TaigiSpeech dataset and are passed on under its licence, CC BY 4.0 ([NOTICE.txt](NOTICE.txt)).

Those recordings were made to test speech recognition: seven older adults each read six fixed sentences. All seven are family members of the team. Each was told beforehand what the recordings are for and agreed. The voice check page (in Chinese) opens with a script read aloud to the speaker. It does not start until the first box is ticked (the speaker agrees to try), and it records only when the second one is ticked too (the speaker also agrees that the six sentences are recorded). The script also offers the speaker one practice call after the reading; the station records nothing from such a call. The script tells the speaker that the recordings carry no name, are kept only on the recording computer and by our team lead, and are deleted when the competition ends in December. Copies went only to the team lead's own measuring machines, for the runs that scored the ears, and were deleted there after each run, and to a private, access-limited backup under the team lead's account; no teammate's computer ever held them. All copies are deleted after the December competition. The recordings are used only to measure the speech recognisers. We did not ask an ethics committee to review this and claim no review or exemption. No study of the drill's effect on people has been run: the online trial named under "What we do not claim" was a tryout of an earlier version with 9 older adults, not such a study. That version sent their speech to cloud speech recognition and a cloud language model; the participants knew this beforehand and agreed. Only its counts are in this repository; its call records stay with the team. The tryout page told them the call would not be recorded, but a few of the calls were; the team told those older adults afterwards and they agreed, and those recordings, like the seven older adults' recordings, stay private and are deleted after the December competition. No ethics committee was asked to review the tryout either. A deploying venue completes its own privacy notice, and a venue that studies the effect on people completes its own ethics process first. `validation_protocol.txt` is our plan for such a study; it has not started, and the tryout was not part of it.

## Licence and credits

Code, scripts and documents: Apache-2.0, see [LICENSE](LICENSE). Third-party models, data and libraries keep their own licences, listed in [NOTICE.txt](NOTICE.txt). Our three release packs ([docs/RELEASE_ASSETS.md](docs/RELEASE_ASSETS.md#licences)): the card detector v2 weights are CC BY-SA 4.0, because 21 of their 65 training photos are CC BY-SA (attribution list: [`card_v2_training_sources.csv`](evaluation/card_v2_training_sources.csv)); the Taiwanese ear and Dolphin-base packs are Apache-2.0. The HEFs were compiled with Hailo's Dataflow Compiler, whose licence terms are behind Hailo's developer login and were not reviewed by us; Hailo itself publishes compiled HEFs of its Model Zoo for download. The Mandarin caller clips in `prototype/assets/audio/` are the ones the station plays at the final: ElevenLabs text-to-speech from our own scripts, generated before 24 November 2026 and not since. One voice is a team member's consented clone. In the caller clips it is used only for the 165 anti-fraud hotline lines; the Stage I demo video narration also used it. She agreed to its use and to publishing the clips. All scam roles are ElevenLabs stock voices (per the team's casting; the voice of each line was not recorded). `tools/make_audio.py` renders every line again with offline Windows and Piper voices if you prefer no cloud-made audio ([NOTICE.txt](NOTICE.txt), section 5). Development was substantially AI-assisted: [AI_Assistance_Disclosure_EN.txt](AI_Assistance_Disclosure_EN.txt). We are a small team, mostly students.
