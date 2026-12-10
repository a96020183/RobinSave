# RobinSave 知更守護

An offline scam-call drill for older adults at Taiwan's community care points.

**Final video (7 min):** https://youtu.be/R7-3QOWVhZM <!-- DECK --> <!-- TEAM -->

**The problem.** In 2025, 12.07% of Taiwan's fraud victims aged 65 and over fell to a caller posing as an official body; across all ages, 2.62% (`PUBLISHED`: [police figures](docs/BUSINESS.md#sources)). A talk tells people to hang up. It does not let them try.

**The drill.** One older adult answers a fake scam call in Mandarin and may reply in Taiwanese. The room votes with red, yellow and green cards. Agree to pay, and the call rewinds to that moment. No network, nothing stored.

**The claim.** An old notebook falls behind hearing a reply and counting the room's cards at once: every count comes late. One **ASUS UGen300** (Hailo-10H) runs the card counting and both Taiwanese-trained ears. [Three of its four models are HEFs we compiled ourselves](#three-hefs-we-compiled-ourselves).

| Group mode on the room's TV (screenshot; counts from a UI test) | Pulled and plugged back by hand |
|---|---|
| ![Group mode](docs/group_tv_room_count.jpg) | ![Pull and replug](docs/pull_replug.gif) |

`MEASURED · UX310UQ (2017, 2 cores) + UGen300 · USB-C 1.5 A · 2026-12-03 · one run per arm`

| Hearing replies and counting cards, 10 minutes | Product, stick not used | Same work, all on the CPU | With the UGen300 |
|---|---|---|---|
| One card count, median | 2.74 s | 2.71 s | **1.29 s** |
| Counts over the page's 1.5 s | 203 of 203 | 200 of 200 | **29 of 377** |
| Machine CPU, mean | 49.1% | 50.1% | **17.3%** |

Three runs on 12-09, today's build: 1.30 s against 2.82 s ([three runs](docs/MEASUREMENTS.md#repeated-three-times-2026-12-09)). Synthetic replies, photos as camera frames, stick plugged in throughout ([result file](evaluation/results/tw_second_ear_arms_cardv2_ux310uq.json)). On battery it drew 9.3 W with the stick, 16.9 W all on the CPU (`DERIVED`, 12-04). On a fast CPU it frees the CPU instead: [limits](#limits-and-what-the-design-does-about-them).

```
python server.py     # no hardware, no downloads; then http://127.0.0.1:8873/?judge=1&mock=1
```

[Business](docs/BUSINESS.md) · [Setup](docs/SETUP_UGEN300_WINDOWS.md) · [Every number](docs/FACTS.md)

## For judges: a 10-minute tour

1. **What it is.** An offline scam-call drill for a room of older adults: one person answers a fake scam call, the room votes with coloured cards, and one ASUS UGen300 on a 2017 notebook counts the cards and hears Taiwanese replies.
2. **What runs where**, as measured ([why](#what-runs-where-and-why)):

   | On the UGen300 (Hailo-10H) | On the host CPU |
   |---|---|
   | Taiwanese Whisper-Base v5 encoder, Dolphin-base and card detector v2 (three HEFs we compiled); YOLOX-Tiny person detector (Hailo's HEF) | Paraformer-zh (the main ear), Qwen2.5-1.5B (the classifier), the Taiwanese Whisper decoder, the written rules |

   Limits: the classifier stays on the CPU (as a HEF it scored 59/100 against 72/100), and so does the main ear (Hailo's Whisper HEFs made more character errors than Paraformer on the CPU). Our three HEFs are release downloads, not files in the tree: without a pack the station runs that part as in step 3 of [Run it](#run-it) and says so at start-up. Every chip number is at 1.5 A.
3. **CPU against UGen300, the same work.** The same notebook, the same 10 minutes: 30 synthetic Mandarin replies, one every 20 s, and a card count asked every 1.5 s. Three runs per arm on 2026-12-09, median of the three. Each number links to its raw result file; the ids are rows of [docs/FACTS.md](docs/FACTS.md).

   | | Stick plugged in but not used: the CPU does the work | With the UGen300 | FACTS ids |
   |---|---|---|---|
   | One card count | [2.82 s](evaluation/results/speed_x3_1208_ux310uq.json) | [**1.30 s**](evaluation/results/speed_x3_1208_ux310uq.json) | `x3.cpu0.count`, `x3.chiptw.count` |
   | End of speech to label | [1.87 s](evaluation/results/speed_x3_1208_ux310uq.json) | [**1.41 s**](evaluation/results/speed_x3_1208_ux310uq.json) | `x3.cpu0.label`, `x3.chiptw.label` |
   | Machine CPU, mean | [47.8%](evaluation/results/speed_x3_1208_ux310uq.json) | [**16.5%**](evaluation/results/speed_x3_1208_ux310uq.json) | `x3.cpu0.cpu`, `x3.chiptw.cpu` |

   The arm with the stick also runs the Taiwanese second ear; the other arm does not. Pulled out and plugged back by hand, 17 times: the chip served again [7.1–15.3 s](evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json) after the stick was back, median [8.6 s](evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json) (`replug6.min`, `replug6.max`, `replug6.median`). Dolphin-base on the stick: [0.381 s](evaluation/results/hailo_dolphin_hef_dolphin_base_q2.json) a reply (`dq2.chip_s`).
4. **No hardware.** `python server.py`, then open `http://127.0.0.1:8873/?judge=1&mock=1` (Python 3.9 or later, nothing to install). The tests: `python -m unittest discover -s tests`.
5. **With a UGen300, from plugging it in to a running station.** Windows, PowerShell, from the repository folder. Each step in full, with what went wrong for us: [docs/SETUP_UGEN300_WINDOWS.md](docs/SETUP_UGEN300_WINDOWS.md).

   ```powershell
   # 1. Install HailoRT 5.3.2 from ASUS's UGen300 support page, plug the stick straight into a USB-C port, then:
   hailortcli fw-control identify     # expect: Firmware Version: 5.3.2 (release,app), Device Architecture: HAILO10H
   # 2. Python 3.10 environment; the HailoRT wheel comes with the installer, not from PyPI
   py -3.10 -m venv .venv-hailo
   $whl = Get-ChildItem "C:\Program Files\HailoRT" -Recurse -Filter "hailort-*-cp310-*.whl" | Select-Object -First 1
   .\.venv-hailo\Scripts\python.exe -m pip install $whl.FullName
   .\.venv-hailo\Scripts\python.exe -m pip install -r requirements-hailo.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
   # 3. CPU models (about 2.5 GB to download)
   .\.venv-hailo\Scripts\python.exe tools\prepare_models.py
   # 4. Hailo's own HEFs (about 139 MB)
   .\.venv-hailo\Scripts\python.exe tools\prepare_hailo_models.py --hailort 5.3.0
   # 5. Our three compiled packs: download the zips of release v1.0 and unzip each into planb_hef\ (docs/RELEASE_ASSETS.md)
   # 6. Check the packs' SHA-256 and that HailoRT finds the stick
   .\.venv-hailo\Scripts\python.exe tools\check_setup.py
   # 7. Start, then open http://127.0.0.1:8873/?judge=1
   .\.venv-hailo\Scripts\python.exe server.py --backend auto --camera 0
   ```
6. **Raw records from the chip**, written by the measurement tools on the notebook, in [`evaluation/results/`](evaluation/results/): [`speed_x3_1208_ux310uq.json`](evaluation/results/speed_x3_1208_ux310uq.json) with its log [`speed_x3_1208_log_ux310uq.txt`](evaluation/results/speed_x3_1208_log_ux310uq.txt), [`rehearsal_unplug_ux310uq_1206_pooled.json`](evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json), [`hailo_dolphin_hef_dolphin_base_q2.json`](evaluation/results/hailo_dolphin_hef_dolphin_base_q2.json), and [`burnin_1204_dolphin_chip.json`](evaluation/results/burnin_1204_dolphin_chip.json), whose `meta` block holds the device string, the firmware and the USB power warning.

## What you see in 30 seconds

1. Run `python server.py` and open `http://127.0.0.1:8873/?judge=1&mock=1`. Python 3.9 or later, nothing to install, no stick.
2. Press Space: the phone rings on the stage screen. Press `N` to step on: the UGen300 is pulled out, the CPU takes over, the stick comes back. The screen says "Replay, not live". Its seconds come from the runs named in [`prototype/judge_mock.json`](prototype/judge_mock.json).
3. `/?group=1` is the page a care point uses (in Chinese; `/?group=1&lang=en` for English). With a UGen300, follow [the six steps](#run-it) and drop `&mock=1`: the same screen shows live values.

Every number on this page has a tag. `MEASURED`: we measured it, and [docs/FACTS.md](docs/FACTS.md) names its result file. `DERIVED`: computed from measured values. `VENDOR` or `PUBLISHED`: someone else's figure, with its source. `NOT TESTED`: not run. A number in running text with no tag is `MEASURED`.

## Why a drill

Nine older adults each took one fake investment call on an earlier phone version. All 9 hung up. But 8 of 9 stayed on the line until the money ask, 6 of 9 told the caller they were alone or when they are home, and 0 of 9 said they would check with anyone. That gap is why the room practises a call-back and the debrief scores Verify. They are family members of the team, with no control group ([counts](evaluation/results/online_tryout_9_aggregate.json)).

Against a talk, a poster and the bank counter: [table](docs/BUSINESS.md#against-what-is-done-today).

## What it does

* **Group session on the room's TV** (the main format), and a one-to-one mode.
* **Seven calls:** six scam calls and one real clinic reminder, which shows whether the room now suspects everything. The caller escalates over three levels, and every caller line is tagged with its tactics.
* **Rewind at the money moment.** A rewind needs a written rule match or a raised card. If only the language model hears agreement, the volunteer confirms first.
* **Call-back and debrief.** After the call the room chooses whom to call back; the caller's own number reaches the same scammer. The debrief is scored from actions (Listen · Hang up · Verify). The volunteer gets an anonymous tally.
* **Room camera (optional).** It counts raised cards while a vote is open. Two seconds after the call is answered, with the cards still down, it notes where card-coloured patches already are (positions only, no image) and uses them for up to 15 minutes, so a shirt or poster the colour of a card is not counted ([`room.py`](backends/room.py) `baseline`; it cost no correct count in 55 outdoor photos of three people: 54 of 54 scored photos exact with it, 55 of 55 without, `teamcards1206x`). The volunteer presses the majority: the camera never votes alone. No image is kept. No face is detected.

The language model only labels the reply with one of seven intents. Reviewed lines decide what the caller says next. The model never writes scam scripts. Every step in full: [docs/DRILL.md](docs/DRILL.md).

## Can it be built, and does it reach its results?

`MEASURED · UX310UQ (2017, 2 cores) + UGen300 · USB-C 1.5 A · result files in docs/FACTS.md`

| Question | Evidence |
|---|---|
| Do the hardware and software run together? | Yes, on a 2017 2-core notebook with one UGen300: three HEFs we compiled and Hailo's person detector on the stick, the rest on the CPU ([what runs where](#what-runs-where-and-why)). Six setup steps; `tools/check_setup.py` checks each pack's SHA-256 ([run it](#run-it)). |
| Does it stay up through a day of sessions? | 8 hours on the 12-03 build: 1,687 turns, none unanswered, none over 4 s, one chip process, 0 restarts. Then 3 hours as on stage, Dolphin on the chip too: 981 turns, the same ([proof](#proof-that-it-runs-on-the-stick)). |
| What if the stick is knocked out? | 17 hand pulls: every reply around a pull was answered, on the CPU while the stick was out, and the chip served again 7.1–15.3 s after it was back, median 8.6 s. |
| Does the chip give what we claim? | Yes, and it repeats. Three runs per arm on 12-09: with the stick one card count took 1.30 s in every run; with the stick not used, 2.82 s (median of three). Machine CPU 16.5% against 47.8%, and the arm with the stick also runs the Taiwanese second ear ([three runs](docs/MEASUREMENTS.md#repeated-three-times-2026-12-09)). |
| What does a site pay, and is there a budget? | NT$9,079 at list prices, on a notebook the site has or a volunteer brings. Public anti-fraud publicity contracts came to NT$331.2 million from January 2025 to October 2026, and a care point's grants list lecture fees and computers ([who pays](#who-would-use-it-who-pays-what-it-costs)). |
| Can someone else check it? | 441 unit tests on Ubuntu and Windows, no stick needed ([tests](#tests)). Over 150 result files; [docs/FACTS.md](docs/FACTS.md) ties each headline number to its file and JSON key, and a test checks them. |
| What comes next? | One care point session, timed with its volunteer, then a bank's anti-fraud class ([next steps](docs/BUSINESS.md#next-steps)). The study plan is written: 6 to 8 users, then about 30 adults aged 60 and over, then 30 care points ([validation_protocol.txt](validation_protocol.txt)). |

## Who would use it, who pays, what it costs

`PUBLISHED` and `DERIVED` · sources and sums in [docs/BUSINESS.md](docs/BUSINESS.md#sources)

* **Who.** Taiwan has 5,291 community care points (September 2026). One volunteer hosts; the page gives the next line at every step. Nobody in the room needs a smartphone.
* **One site.** A notebook the site has or a volunteer brings, plus NT$9,079 (6,890 at the ASUS Store + 1,290 + 899): one UGen300, a webcam and a headset. The vote cards print from [`kit/vote_cards_A5.pdf`](kit/vote_cards_A5.pdf).
* **Anti-fraud publicity already has a budget.** From January 2025 to October 2026, 73 anti-fraud publicity contracts on the government e-procurement system came to NT$331.2 million, 78% of it in contracts whose titles name TV, media, video, broadcast or advertising. A care point's operating grant lists lecture fees (public ceiling NT$2,000 for a 50-minute session), and from 2027 banks earn credit in the regulator's review for anti-fraud work.
* **Practice is already bought.** In April 2026 the police awarded NT$9.4 million to build one immersive VR anti-fraud hall. At NT$9,079 a site, that sum would buy the stick, webcam and headset for about 1,035 sites (`DERIVED`: 9,400,000 ÷ 9,079).
* **The channel is already there.** One bank reports 150 anti-fraud classes for nearly 5,000 older adults at 63 care points since September 2025, taught by 47 of its staff. The station's anonymous tally adds what people did on the practice call: held firm, hung up, checked on their own.
* **Monthly updates (plan).** Each month the police's 165 dashboard publishes the month's cases and losses by scam method; each month we ship one new drill call, paid by a bank or a county, free for the care point. The drill stays offline.
* **What ASUS gets.** A worked example for old Windows notebooks: the headline numbers come from a 2017, 2-core ASUS notebook. The ASUS Foundation refurbishes donated PCs for digital education. Our ask: RobinSave as one 2027 domestic volunteer topic, and one UGen300 beside the refurbished PCs ([more](docs/BUSINESS.md#what-asus-gets)).

A session plan, the routes to a payer, the monthly plan and the drill against a talk or a poster: [docs/BUSINESS.md](docs/BUSINESS.md).

## What runs where, and why

The work is split on purpose. Each model sits where it measured better.

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · result files in docs/FACTS.md`

| Model | Runs on | Why there | What the room gets |
|---|---|---|---|
| Taiwanese Whisper-Base v5, encoder (our HEF) | **UGen300** | The encoder is the heavy part: 88 ms on the stick, 191 ms on the CPU. | A second opinion on Taiwanese replies, and the CPU stays free for the main ear. |
| Its decoder | host CPU | It writes token by token. Version 3 decoded on the stick: 1.22 s a reply. Version 5 decodes on the CPU: 0.252 s a reply (other clips). | The second opinion takes about a quarter of a second. |
| Dolphin-base, the Taiwanese fallback ear (our HEF) | **UGen300** | A CTC model: one pass, no token-by-token decoding. 0.381 s a reply on the stick. | Replies come back sooner: median turn 1.21 s, against 1.44 s with Dolphin-small on the CPU. Machine CPU stayed the same (18.3%, 18.1%). |
| Card detector v2 (our HEF) | **UGen300** | One frame: 161 ms on the stick, 1,243 ms on the CPU. | A count while the cards are still up: 1.29 s against 2.74 s. |
| YOLOX-Tiny person detector (Hailo's HEF) | **UGen300** | One detection: 11.2 ms on the stick, 61.1 ms on the CPU. | A card on a lap or below the chest does not count; a card held up by a person does. |
| Paraformer-zh, the main ear | host CPU | 6.7% character errors on 71 synthetic Mandarin clips. Hailo's Whisper-Base HEF made 14.0% on the same clips. | Fewer misheard Mandarin replies. |
| Qwen2.5-1.5B, the classifier | host CPU | As a HEF on the stick: 59/100, 1.94 s a call. On the CPU: 72/100, 0.81 s. | More replies labelled right, and sooner. |
| Rules, scenario graph, vote rule, page | host CPU | Safety must not depend on a model or a USB device. | The drill goes on when the stick is pulled. |

Together: machine CPU 17.3% with the stick, 50.1% with the same work on the CPU. Nothing runs in the cloud. The station listens on 127.0.0.1 only.

`VENDOR` · Hailo's answer to a UGen300 user on its community forum (a Hailo staff reply, 2026-05-27, [thread](https://community.hailo.ai/t/yolov8m-fps-lower-than-model-zoo-on-ugen300-hailo-10h/19320)): "The accelerator is strongest in workloads that are compute-heavy up front, not workloads dominated by token-by-token (TBT) generation." The reply lists fast encoders and multi-stage pipelines, for when "you need the CPU available and responsive". It was written about generative AI. Our split follows the same line: two speech encoders and two detectors on the stick, the token-by-token decoder and the classifier on the CPU.

| The station on the UGen300 | The stick's own answer: `hailortcli fw-control identify` |
|---|---|
| ![The UGen300 on a notebook running the station, "UGen300 ✓" at the top right](docs/photo_ugen300_station.jpg) | ![PowerShell on the notebook: Firmware Version 5.3.2 (release,app), Device Architecture HAILO10H, the 1.5 A USB-C warning; the stick beside it](docs/photo_hailortcli_identify.jpg) |

Photos of 2026-12-06, ASUS UX310UQ, HailoRT 5.3.2. Right: firmware `5.3.2 (release,app)`, architecture `HAILO10H`, and the warning that the port advertises 1.5 A, not 3 A; the original photo, cropped. So every chip number here is at 1.5 A, the conservative case. Left: background replaced with plain grey; the device and screen are the original photo.

![architecture](docs/architecture.svg)

## Three HEFs we compiled ourselves

Hailo ships only Whisper for speech, and we found no ready detector for vote cards. So we built what the drill needs.

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · 2026-12-02 and 12-03 · build facts from the build logs`

| HEF on the UGen300 | What it took | Compiled with | Measured on the stick |
|---|---|---|---|
| **Taiwanese Whisper-Base v5, encoder** | We distilled Breeze-ASR-26 into Whisper-Base on public recordings only, with the chip's 10 s window. We calibrated on 2,048 Taiwanese clips, not the default English set. Version 3 decoded on the chip and took 1.22 s a reply, so the decoder moved to the CPU. | DFC 5.3.0, 11 contexts ([build log](docs/TW_EAR_BUILD.md)) | Encoder alone 88 ms, against 191 ms on the CPU. Quantising cost no accuracy: on 71 synthetic Mandarin clips, 10.7% character errors against 11.1% on the CPU. |
| **Dolphin-base** | Hailo's tools do not take its relative-position attention as written. Our first rewrite parsed 14.5% off the original (layer by layer); rewritten again as block-diagonal 1×1 convolutions, 0.1% off (desktop check, build notes). A first quick build, 16 calibration clips, returned almost no text; quantised properly, it works. | DFC 5.3.0, 31 contexts ([how](docs/MODELS.md)) | 0.381 s a reply. On 71 synthetic Mandarin clips: 19.2% character errors, against 18.0% for the float model. |
| **Card detector v2** (YOLOX-Tiny; red, yellow, green) | Colour rules missed most yellow cards in our own photos. We trained a detector on 65 openly licensed photos: 21 of people raising voting cards, 44 backgrounds with our own card pasted next to people. | Hailo DFC ([data](docs/MODELS.md#card-detector-v2-where-its-training-data-came-from)) | One 1080p frame in 161 ms, against 1,243 ms on the notebook's CPU. 61.0% of cards right on 14 held-out photos, against 57.3% for the float model. |

The fourth model on the stick is Hailo's own YOLOX-Tiny person detector. The packs are release downloads with a SHA-256 for every file: [docs/RELEASE_ASSETS.md](docs/RELEASE_ASSETS.md).

## Proof that it runs on the stick

`MEASURED · UX310UQ + UGen300 · USB-C 1.5 A · one run each`

1. **Device string.** `UGen300 USB AI Accelerator (Hailo-10H)`, firmware `5.3.2 (release,app)`. The station-run and 10-minute-arm files carry it in a `meta` block written at run time, with the host model, the OS and the USB power warning word for word. Example: [`burnin_1204_dolphin_chip.json`](evaluation/results/burnin_1204_dolphin_chip.json), `meta` and `device_end`. The bench tools did not write one: [which files, and what names their host](docs/MEASUREMENTS.md#files-without-a-meta-block).
2. **Long runs.** 3 hours: 981 turns, none unanswered, none over 4 s. 8 hours: 1,687 turns, the same, with one chip process and 0 restarts. So the station can stay on through a day of sessions. Both ran on synthetic replies and still photos. Counts over the page's 1.5 s: 27% in the 3-hour run, 21% in the 8-hour run, against 7.7% in the 10-minute arm with the stick. In the 3-hour run the stick made 97.7% of the card counts; the rest ran on the CPU while the stick was busy with speech.
3. **17 hand pulls** (the 12-06 build): while idle, while replies and card counts ran, on the stage screen, and plugged straight back. Each time the chip served again, 7.1–15.3 s after the station saw the stick back, median 8.6 s ([result file](evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json)). So a knocked cable does not end a session. Every reply around a pull was answered, but not always as fast as we had set ourselves. The reply running at the moment of the pull took 4.6–4.9 s against our 4 s (3 pulls), and the CPU's replies while the stick was out took up to 4.2 s. One replug took 15.3 s against 15 s ([pooled file](evaluation/results/rehearsal_unplug_ux310uq_1206_pooled.json)); turn times are in [`hailo_server_c_1205c_unplug.json`](evaluation/results/hailo_server_c_1205c_unplug.json). A first attempt that day, left out because a repeated audio cue caused extra pulls, had replies of 5.7–10.4 s at the pull; all were answered ([its file](evaluation/results/hailo_server_c_1205c_unplug_try1_extra_pulls.json)).
4. **No silent CPU run.** The stage screen and `/api/health` show, from live data, whether the UGen300 or the CPU ran the last ear, fallback ear and card count. If a pack is missing or the stick is out, `/api/health` and the start-up log name the engine that took over (`chip.speech_on_chip`, `ears.on_chip`, `room_cards.fallback`).
5. **Raw result files.** Over 150 JSON files, with run logs, in [`evaluation/results/`](evaluation/results/). [docs/FACTS.md](docs/FACTS.md) lists each headline number with its file and JSON key, and `tests/test_facts.py` checks them.

| The stick | A hand pull |
|---|---|
| ![The ASUS UGen300 with its USB-C cable](docs/photo_ugen300_closeup.jpg) | ![A hand pulls the UGen300's cable; the stage screen reads "UGen300 pulled out. The CPU took over" and "UGen300 ✗ · CPU 25%" at the top right](docs/photo_pull_cpu_took_over.jpg) |

Photos of 2026-12-06, ASUS UX310UQ, HailoRT 5.3.2. Right: a frame of the team lead's phone video of a hand pull: the cable is in the hand, and the stage screen has already switched to the CPU. Left: background replaced with plain grey; the stick is the original photo. Every pull test, with Windows' own USB times and the earlier builds: [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md).

## Limits, and what the design does about them

| What we found | What the design does about it |
|---|---|
| **A pulled cable did not end a session in 17 hand pulls.** The notebook alone can run the whole drill: it hears, labels and counts cards. Without the stick it drops the Taiwanese second ear and counts cards late (2.74 s). | That fallback is on purpose. The stick adds a card count in 1.29 s and a CPU left free to listen. |
| **On a fast CPU the stick frees the CPU.** On the TUF A16 the Taiwanese ear used 17.0% of the machine's CPU with the stick, 50.1% without. It was not faster there: the CPU alone, through OpenVINO, took 0.243 s a reply against 0.25 s. A strong graphics card beats the stick at the card detector. The built-in Intel HD 620 matches it on the Taiwanese encoder. | On our 2017 notebook the stick is faster too: one card count in 1.29 s against 2.74 s. |
| **The classifier and the main ear stay on the CPU.** As a HEF the classifier scored 59/100 against 72/100 on the CPU, and was slower. Hailo's Whisper HEFs made more character errors than Paraformer on the CPU. | We measured both ways and put each model where it did better ([table](#what-runs-where-and-why)). |
| **Every recorded "I will pay" was caught: 7 of 7. Other Taiwanese replies are often mislabelled.** Combining the labels we measured, the product's rule gets 11 of 36 recorded Taiwanese replies right. | The cards are the main input, and a person confirms at the money moment. |
| **Station runs can be repeated**: they use synthetic replies and still photos. | Real voices test the ears: 42 clips, seven older adults (family members of the team) each reading six fixed sentences. |
| **Nine older adults tried an earlier version**: a phone page with cloud speech recognition and a cloud language model, one fake investment call each; they knew this beforehand and agreed. All 9 hung up (one went along at the money ask first; the practice rewound the call and that person then refused). 0 of 9 said during the call that they would check with anyone. They are family members of the team, with no control group: it shows how older adults act on a scam call, not what the drill changes. | So the debrief scores Verify and the room practises a call-back. |
| **Blind test: 0 of 35 agreements to pay went on unasked.** It is typed text: held-out set #6 is 120 replies typed by a separate AI model. The rules were frozen before the set existed and it was run once: 87/120 right, and 0 of 35 agreements to pay went on with nobody asked. With 35 agreements the true miss rate could still be up to 1 in 10 (95% upper bound). Set #5 scores 71/120 under rules written after we saw it. | The rewind does not rest on the model alone: it needs a written rule match or a raised card, and if only the model hears agreement the volunteer confirms first. |
| **Card counting: 190 of 210 of our own printed cards, on 158 photos.** The weakest of those five sets: 18 of 36. On held-out public photos of other people's cards in bigger halls the detector got 57.2% of cards right (majority right in 20 of 23 photos). | The volunteer confirms every vote; the camera never votes alone. |
| **Not tested:** a 3 A port (both notebooks give the stick 1.5 A), Linux, macOS, HailoRT 5.4 or later. One run per arm in the 10-minute comparisons, except the two arms that matter on stage, run three times on 12-09 ([three runs](docs/MEASUREMENTS.md#repeated-three-times-2026-12-09)). | Every chip number is at 1.5 A, the conservative case. |

The full lists: [what we claim and what we do not](docs/MEASUREMENTS.md#what-we-claim-and-what-we-do-not), with the known limits and what we tried and dropped. Hosts and versions: [tested combinations](#tested-combinations).

## Stage I plan against what we measured

The Stage I plan of 21 October ([docs/NPU_PORT.md](docs/NPU_PORT.md)) was written before we had a stick. With the stick in hand we measured each model on it and on the CPU, and put each where it did better. What we kept and what we moved:

| Stage I plan | What we measured | Now |
|---|---|---|
| No number from the stick: "Nothing has run on UGen300 hardware yet" | Two notebooks with the stick, both at 1.5 A | Every chip number is ours, with its result file. |
| Whisper-Small on the stick is the ear | On our 71 synthetic Mandarin clips Hailo's Whisper-Small HEF made 17.2% character errors, its Whisper-Base HEF 14.0%, Paraformer on the CPU 6.7% | The main ear is Paraformer on the CPU. The stick runs our Taiwanese encoder and Dolphin-base. |
| Qwen2.5-1.5B on the stick labels the reply | 59/100 as a HEF against 72/100 on the CPU; 1.94 s a call against 0.81 s | The classifier is on the CPU. |
| YOLOX-Tiny on the stick finds people | 11.2 ms a detection on the stick; 61.1 ms and 68.5 ms on the CPU | Kept. Our card detector joined it. |
| The host is an Intel N150 kit on Linux | Never built. Nothing was measured on an N150 or on Linux. | A 2017 notebook on Windows 10. |
| "The chip frees the host ... it is not faster" | True on a fast CPU. On the 2-core notebook it is also faster at the card count: 2.74 s against 1.29 s. | Both are said at the top. |
| Keep the stick only if it saves host CPU against OpenVINO on the same machine | The first split did not meet it (note at the top of the plan). Today's split uses 17.3% of the CPU against 50.1%; that CPU arm counted cards with onnxruntime, not OpenVINO. | Split C, as above. |

## What runs with what

<a id="run-it"></a>
From the repository folder, in PowerShell. Each step adds to the one before. Stop where you like.

1. **Python only.** `python server.py`, then open a page from the table below. You get the whole drill in rules mode: seven calls, votes by button, rewind, call-back, debrief. Also the stage screen as a replay, and the unit tests. Python 3.9 or later, nothing else (checked in an empty Python 3.9 environment).
2. **+ CPU models.** `py -3.10 -m venv .venv`, then `.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu` (the extra index gives a prebuilt `llama-cpp-python`; without it pip needs a C++ compiler), run `tools\prepare_models.py` (about 2.5 GB to download, about 1.8 GB kept on disk; [CPU only](docs/SETUP_UGEN300_WINDOWS.md#cpu-only-no-ugen300)). Start with `.\.venv\Scripts\python.exe server.py --backend cpu-kit --camera 0`. You get the product's CPU side: speech in and the classifier on the CPU, card counting from a webcam or from still images (`--room-image a.jpg,b.jpg`).
3. **+ UGen300, public files only.** Install HailoRT 5.3.2 from ASUS, build `.venv-hailo` (the HailoRT wheel comes with the ASUS installer, not from PyPI), run `tools\prepare_hailo_models.py --hailort 5.3.0` (Hailo publishes its HEFs under 5.3.0; they load under HailoRT 5.3.2) (about 139 MB; [setup](docs/SETUP_UGEN300_WINDOWS.md)). You get split C with Hailo's own HEFs: the person detector and a second ear run on the stick. Cards are read with colour rules.
4. **+ our three compiled packs.** Download `robinsave_tw_v5_hybrid.zip`, `robinsave_dolphin_base_q2.zip` and `robinsave_card_v2.zip` from release v1.0 (`https://github.com/a96020183/RobinSave/releases`) and unzip each into `planb_hef\` ([docs/RELEASE_ASSETS.md](docs/RELEASE_ASSETS.md)). You get split C as measured: Taiwanese Whisper encoder, Dolphin-base, person detector and card detector on the stick. Without a pack the station uses step 3 for that part and says so at start-up.
5. **Check.** `.\.venv-hailo\Scripts\python.exe tools\check_setup.py` compares each pack file's SHA-256 with the file that ran in the measurements, and says whether HailoRT finds the stick.
6. **Start.** `.\.venv-hailo\Scripts\python.exe server.py --backend auto --camera 0`, or `powershell -ExecutionPolicy Bypass -File .\Start-Demo.ps1 -Judge -Camera`.

`--backend auto` is the product. It uses the stick when it is there and the CPU when it is not. `--backend cpu-kit` is the product's CPU side alone, and what the station does while the stick is out. `--backend cpu` is the older Stage I station. A Python that lacks the packages does not fail: the station stays in rules mode and prints the reason. The switches of `Start-Demo.ps1`, the settings and what went wrong for us: [docs/SETUP_UGEN300_WINDOWS.md](docs/SETUP_UGEN300_WINDOWS.md).

| Page | What it is |
|---|---|
| `http://127.0.0.1:8873/` | one-to-one practice |
| `/?group=1` | group mode for a care point: the venue TV, vote cards, a HOST box for the volunteer |
| `/?judge=1` | stage screen for the final: one call, the stick's state at the top right, what changed when it was pulled |
| `/?judge=1&mock=1` | the stage screen replayed from `prototype/judge_mock.json`, with no station AI and no stick |
| `/?hud=1`, `/?group=1&hud=1` | adds a panel that shows which engine answered each turn (the stage screen has its own line for that and hides the panel) |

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

## Tests

[![tests](https://github.com/a96020183/RobinSave/actions/workflows/tests.yml/badge.svg)](https://github.com/a96020183/RobinSave/actions/workflows/tests.yml)

`python -m unittest discover -s tests` needs no stick and no model files. It covers the rules and guards, the chip child process and watchdog against a fake chip, the Hailo adapter against stubs, the room camera, and the FACTS check. A test that needs something the PC lacks is skipped with the reason, not failed: with Python alone, the test files that need numpy, OpenCV or PyAV are skipped, and so are the tests that run `prototype/engine.js` in Node.js. The full run is 441 tests; `.github/workflows/tests.yml` installs what it needs in one `pip install` line and runs the same command on Ubuntu and Windows. Browser checks: `python tools/test_judge.py` (Playwright, about 15 minutes). With the UGen300: the measurement scripts in `tools/`; each writes a JSON file. What is skipped and why, and every script: [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md#how-to-run-them-again).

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

## Repository

This repository is a cleaned copy of our private working repository (over 350 commits, 23 November to 10 December 2026), published here as a few snapshot commits. The working repository also holds team notes and work files, so it stays private. The compiled models are in release v1.0.

```
prototype/   station page (index.html, app.js), scenario engine (engine.js), caller clips, judge_mock.json
backends/    common.py (prompt, guards), cpu.py, hailo.py, chip_process.py (child process, watchdog),
             tw_ear.py (Taiwanese ear), dolphin_hef.py, room.py and card_v2.py (camera)
server.py    loopback-only station server
evaluation/  intent sets (dev + 6 held-out), benchmark.py, results/ (every number), photo source lists
tests/       unit tests, including the FACTS check
tools/       measurement scripts, model downloads, audio rendering, check_setup.py, tw_ear_build/ (how the Taiwanese HEF was built)
docs/        FACTS, MEASUREMENTS, MODELS, BUSINESS, DRILL, PRIVACY, RELEASE_ASSETS, SETUP_UGEN300_WINDOWS, TW_EAR_BUILD,
             NPU_PORT (the Stage I plan, superseded), architecture.svg
kit/         printable vote cards; the Linux kit plan (never built)
planb_hef/   60 public Taiwanese check clips (TaigiSpeech), and the pack.json of three earlier packs the product no
             longer loads (first Dolphin-base build, Hailo's Whisper-Base, our Taiwanese Whisper v3); no model binaries
```

Where to start reading the code:

| Question | Code | Its tests |
|---|---|---|
| How does a turn move between the UGen300 and the CPU? | [`backends/__init__.py`](backends/__init__.py): `FallbackBackend` (`_call`, `primary_down`) and `SplitBackend`; `load_backend` picks the backend | [`test_chip_fallback_races.py`](tests/test_chip_fallback_races.py), [`test_backend_robustness.py`](tests/test_backend_robustness.py) |
| What happens when the stick is pulled and plugged back? | [`backends/chip_process.py`](backends/chip_process.py): `ChipProcess._ask` kills a chip process that gives no answer in time, `ChipWatch` is the heartbeat and the USB scan; `FallbackBackend._remake` starts a new chip process | [`test_chip_process.py`](tests/test_chip_process.py), [`test_chip_restart_backoff.py`](tests/test_chip_restart_backoff.py), against the stand-in chip [`fake_chip.py`](tests/fake_chip.py) |
| How are raised cards counted? | [`backends/room.py`](backends/room.py): `RoomCounter.count`, `assign`, `median_counts`; [`backends/card_v2.py`](backends/card_v2.py): the trained card detector | [`test_room.py`](tests/test_room.py), [`test_card_v2.py`](tests/test_card_v2.py), [`test_chip_cards.py`](tests/test_chip_cards.py) |
| What do the written rules decide? | [`backends/common.py`](backends/common.py) and its copy in the page, [`prototype/engine.js`](prototype/engine.js) | [`test_rules_parity.py`](tests/test_rules_parity.py), [`test_money_action.py`](tests/test_money_action.py) |
| Where does a number on this page come from? | [`docs/FACTS.md`](docs/FACTS.md): value, result file, JSON key | [`test_facts.py`](tests/test_facts.py) |

## Privacy and safety

The station listens on 127.0.0.1 only. No accounts, no analytics, no cloud calls, no browser storage. The drill records nothing; saving to disk needs `--save-dir`, which is off by default. The camera keeps no image and detects no face.

We did record people twice, and the full account is in [docs/PRIVACY.md](docs/PRIVACY.md). Seven older adults read six sentences each, with consent, so that we could test the ears. The earlier online tryout sent nine older adults' speech to cloud services; they knew beforehand and agreed. Its page said the call would not be recorded, but a few of the calls were; the team told those older adults afterwards and they agreed. All of these recordings stay out of this repository and are deleted after the December competition. No ethics committee was asked to review either.

## Licence and credits

Code, scripts and documents: Apache-2.0, see [LICENSE](LICENSE). Third-party models, data and libraries keep their own licences, listed in [NOTICE.txt](NOTICE.txt). Our three release packs ([docs/RELEASE_ASSETS.md](docs/RELEASE_ASSETS.md#licences)): the card detector v2 weights are CC BY-SA 4.0, because 21 of their 65 training photos are CC BY-SA (attribution list: [`card_v2_training_sources.csv`](evaluation/card_v2_training_sources.csv)); the Taiwanese ear and Dolphin-base packs are Apache-2.0. The HEFs were compiled with Hailo's Dataflow Compiler, whose licence terms are behind Hailo's developer login and were not reviewed by us; Hailo itself publishes compiled HEFs of its Model Zoo for download.

The Mandarin caller clips in `prototype/assets/audio/` are the ones the station plays at the final: ElevenLabs text-to-speech from our own scripts, generated once. One voice is a team member's consented clone. In the caller clips it is used only for the 165 anti-fraud hotline lines; the Stage I demo video narration also used it. She agreed to its use and to publishing the clips. All scam roles are ElevenLabs stock voices. `tools/make_audio.py` renders every line again with offline Windows and Piper voices if you prefer no cloud-made audio ([NOTICE.txt](NOTICE.txt), section 5). Development was substantially AI-assisted: [AI_Assistance_Disclosure_EN.txt](AI_Assistance_Disclosure_EN.txt). We are a small team, mostly students. Built for the ASUS UGen AI League 2026, onsite final.
