# RobinSave kit: one box, any venue TV

> **The final station is a 2017 ASUS notebook (UX310UQ, i7-7500U) plus the UGen300, a webcam and a headset: NT$9,079 a site.** The N150 / NUC box below is the Stage I plan, never built (`docs/MEASUREMENTS.md`). The list is kept as the plan it was. Current figures are in [`docs/BUSINESS.md`](../docs/BUSINESS.md): NT$9,079 a site on a notebook the site has or a volunteer brings (UGen300 NT$6,890 at the ASUS Store), a 50-minute session, 25 to 50 care points per station (our assumption). Everything below, including the room-camera section, is the Stage I text; the prices, session length and venue counts are the old plan's.


Status: **Stage I plan, kept as history.** The files here were written for it and never run on kit hardware.
The station software itself now runs on Windows with the UGen300 (see the main README); `Start-Demo.ps1 -Group -Kiosk` already opens it full-screen in group mode.

## Why a kit

The Stage I plan assumed care points and district centres rarely have a PC we could install drivers on: admin laptops are locked down, and nobody on site maintains software.
So that plan did not use the venue's computer. A volunteer or outreach officer carries the kit in, plugs it into the TV, and takes it away again.
One kit is shared by 25–35 venues, each visited 3–4 times a year.

## What the venue provides

A TV with HDMI, a power socket and a 40-minute slot in an activity session. No PC, IT staff, Wi-Fi or installation needed.

## What is in the box (estimates, before quotes)

| Item | Purpose | Estimate (NT$) |
|---|---|---|
| ASUS NUC 14 Essential barebone (Intel N150, 10 Gbps USB-C) | runs the station; `kit/install_kit.sh` sets auto-login and the kiosk autostart, so it boots straight into group mode | ≈ 8,000 (US$240 retail) |
| RAM and SSD (not ASUS), Linux image | | ≈ 2,000 |
| ASUS UGen300 USB (Hailo-10H, 8 GB) | speech (Whisper-Small, Mandarin and English), the intent model and the room camera's person detector, off the host CPU; Paraformer on the host is the spare Mandarin ear | 6,890 (ASUS Taiwan store, 20 Oct; 6,380 at launch) |
| USB webcam, 1080p, wide angle, on the TV | counts raised vote cards and people; opened while counting, kept open through a live vote and closed 3 s after the last count | ≈ 1,000 |
| USB telephone handset + speaker | the person on stage holds a real handset; the room hears the caller | ≈ 2,000 |
| Printed vote cards (red / yellow / green, ×30, `vote_cards_A5.pdf`), call-back cards, case | room voting; take-home card | ≈ 3,000 |
| **Total** | | **≈ 22,900 (≈ 65% ASUS)** |

The UGen300 needs a USB 3.1 Gen 2 (10 Gbps) USB-C data port; the NUC 14 Essential has one on the front.

## Set-up for a volunteer (target: 5 minutes)

1. HDMI cable from the kit to the TV and switch the TV to that input.
2. Plug in power and the handset.
3. Press the power button. The station opens full-screen in group mode (`robinsave-station.service` + `kiosk.sh`).
4. Read the prompt in the dark "HOST" box aloud; it changes at every step of the call.
5. When the room votes, press **Count the cards** (in the pressure and money steps the station counts live every 1.5 s until the vote ends): the counts appear on the red, yellow and green buttons, and you press the majority card to use it.
6. At the end, type the head count into the facilitator console. It stores a number only.

## Files

- `robinsave-station.service`: systemd unit that waits up to 30 s for the UGen300 (it enumerates as a USB loader after every power cycle; ASUS's `hailort-usb-driver` package uploads its runtime), then starts the local server with Whisper-Small on the chip as the ear (Paraformer on the host as the spare; `--ear paraformer` after the trial if real voices favour it), `--camera-lock auto` (at start-up the chip decides whether the live count may run next to speech) and `--backend auto`: UGen300, with the CPU as spare after two consecutive device errors).
- `kiosk.sh`: turns off screen blanking, waits for the server (which answers within seconds; models load in the background), opens the browser full-screen at `/?group=1` and reopens it if it ever closes.
- `chromium-policy.json`: copy to `/etc/chromium-browser/policies/managed/robinsave.json` (Ubuntu's snap Chromium) or `/etc/chromium/policies/managed/` (Debian package). Pre-allows the microphone for the local station (no permission pop-up), allows autoplay and blocks every other site.
- `../requirements-hailo.txt`: Python packages for the kit environment (HailoRT and its USB driver come from ASUS's UGen300 packages, github.com/Asus-UGen-Series; the matching PyHailoRT wheel from ASUS or Hailo's Developer Zone).
- `recovery_card_zh.txt`: one-page card for volunteers (Traditional Chinese).

## Stage II acceptance for the kit

- Cold boot to the station in ≤ 2 minutes, with no keyboard needed.
- Measure CPU-only against CPU + UGen300 on the same mini PC: p95 turn time, CPU load, fan noise and power. See `docs/NPU_PORT.md`.
- Pull the UGen300 mid-session: the call continues (browser rules for that turn, then the CPU spare).

## Room camera: counting the raised cards

- **Why**: the volunteer no longer has to count 20 cards while running the call, and the sponsor report gets a number nobody had before: how many cards in the room were red (hang up) when the caller asked for money, first call against latest.
- **Where**: on top of the TV, facing the room, 1080p, wide angle. Rooms up to about 8 m deep: an A5 card is then still ≥ 30 px tall.
- **How**: YOLOX-Tiny finds people (CPU today; `yolox_tiny.hef` from Hailo's Hailo-10H model zoo in Stage II, on the same shared VDevice as Whisper and Qwen); a card counts when its colour patch is held above someone's shoulders. About two seconds after a call is answered (cards down) the station notes where coloured things already are, so posters and red jackets are ignored.
- **Privacy**: the camera is open while a vote is open (it counts again every 1.5 s and closes 3 s after the last count) and for the baseline after a call is answered; the volunteer can also press Count. Frames stay in memory and are dropped after counting; nothing is saved, sent or shown on the TV; no faces are detected or recognised. Only counts reach the console.
- **Cards**: print `vote_cards_A5.pdf` double-sided on matte 200 g/m² card. The fronts are plain colour with a white symbol (x, ?, tick) so colour-blind participants can tell them apart and the camera sees a solid rectangle. Keep stickers and text off the fronts.
- **Checked so far** (`tools/room_bench.py`, `evaluation/results/room_composite.json`): our cards pasted into 13 real group photos (504 cards, 130 scenes). With the baseline, 80% of cards counted right, every card right in 47% of scenes, and the room's majority right in 84% of the 86 scenes with a clear majority (ties left out); same-colour shirts added 0.31 cards per scene. Not yet checked with printed cards, real hands and room light: that is the first webcam session.
- The volunteer always confirms: the camera never votes on its own, and Start-Demo without `-Camera` works exactly as before.
