# RobinSave kit: one box, any venue TV

Status: **planned for Stage II.** The files here are written but have not yet been run on kit hardware.
The station software itself is built and tested on Windows (CPU backend); `Start-Demo.ps1 -Group -Kiosk` already opens it full-screen in group mode.

## Why a kit

Care points and district centres rarely have a PC we could install drivers on: admin laptops are locked down, and nobody on site maintains software.
So RobinSave does not use the venue's computer. A volunteer or outreach officer carries the kit in, plugs it into the TV, and takes it away again.
One kit is shared by 25–35 venues, each visited 3–4 times a year.

## What the venue provides

A TV with HDMI, a power socket and a 40-minute slot in an activity session. No PC, IT staff, Wi-Fi or installation needed.

## What is in the box (estimates, before quotes)

| Item | Purpose | Estimate (NT$) |
|---|---|---|
| ASUS NUC 14 Essential (Intel N250, 10 Gbps USB-C), Linux image | runs the station, boots straight into group mode | ≈ 9,000 (≈ US$270 in Europe) |
| ASUS UGen300 (Hailo-10H, 8 GB) | speech recognition and intent model, off the host CPU | ≈ 9,600 (US$299.99 list) |
| USB telephone handset + speaker | the person on stage holds a real handset; the room hears the caller | ≈ 2,000 |
| Printed vote cards (red / yellow / green, ×30), call-back cards, case | room voting; take-home card | ≈ 3,000 |
| **Total** | | **≈ 24,000** |

The UGen300 needs a USB 3.1 Gen 2 (10 Gbps) USB-C data port; the NUC 14 Essential has one on the front. A fanless N150 box with the same port (e.g. MINIX Z150-0dB, ≈ US$280) is the quiet alternative.

## Set-up for a volunteer (target: 5 minutes)

1. HDMI cable from the kit to the TV and switch the TV to that input.
2. Plug in power and the handset.
3. Press the power button. The station opens full-screen in group mode (`robinsave-station.service` + `kiosk.sh`).
4. Read the prompt in the dark "HOST" box aloud; it changes at every step of the call.
5. At the end, type the head count into the facilitator console. It stores a number only.

## Files

- `robinsave-station.service`: systemd unit that waits up to 30 s for HailoRT to see the UGen300, then starts the local server (`--backend auto`: UGen300, with the CPU as spare after two consecutive device errors).
- `kiosk.sh`: turns off screen blanking, waits for the server (which answers within seconds; models load in the background), opens the browser full-screen at `/?group=1` and reopens it if it ever closes.
- `chromium-policy.json`: copy to `/etc/chromium-browser/policies/managed/robinsave.json` (Ubuntu's snap Chromium) or `/etc/chromium/policies/managed/` (Debian package). Pre-allows the microphone for the local station (no permission pop-up), allows autoplay and blocks every other site.
- `../requirements-hailo.txt`: Python packages for the kit environment (HailoRT itself comes from Hailo's Developer Zone).
- `recovery_card_zh.txt`: one-page card for volunteers (Traditional Chinese).

## Stage II acceptance for the kit

- Cold boot to the station in ≤ 2 minutes, with no keyboard needed.
- Measure CPU-only against CPU + UGen300 on the same mini PC: p95 turn time, CPU load, fan noise and power. See `docs/NPU_PORT.md`.
- Pull the UGen300 mid-session: the call continues (browser rules for that turn, then the CPU spare).
