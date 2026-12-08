# Setting up the UGen300 station on Windows

Back to the [README](../README.md). This is the path we used on both notebooks (ASUS UX310UQ with Windows 10, ASUS TUF A16 with Windows 11). All commands are PowerShell, run from the repository folder. Linux was not tested.

## What you get at each step

| You have | What runs | Where |
|---|---|---|
| Python only | The whole drill in rules mode: calls, votes by button, rewind, call-back, debrief. The stage screen replay (`?judge=1&mock=1`). | browser + `server.py` |
| + CPU models (step 3; no UGen300 needed: [CPU only](#cpu-only-no-ugen300)) | Speech and the classifier on the CPU. Card counting from a webcam or from still images, on the CPU, with colour rules: the card detector's file for the CPU is in our card pack (`planb_hef\card_v2\`, step 5), and our CPU figures were measured with it. | host CPU |
| + UGen300, HailoRT, Hailo's public HEFs (steps 1, 2, 4) | Split C with public files only: the person detector (`yolox_tiny.hef`) and a second ear (Hailo's `Whisper-Base.hef`) run on the stick. Cards are read with colour rules on the CPU. The Taiwanese fallback ear is Dolphin-small on the CPU. | UGen300 + host CPU |
| + our three compiled packs (step 5) | Split C as measured and as shown at the final: Taiwanese Whisper encoder, Dolphin-base, person detector and card detector on the stick. | UGen300 + host CPU |

The three packs are compiled binaries, downloaded from the repository's GitHub release v1.0: [RELEASE_ASSETS.md](RELEASE_ASSETS.md). How each was built: [TW_EAR_BUILD.md](TW_EAR_BUILD.md), [MODELS.md](MODELS.md).

## 1. HailoRT 5.3.2 and the stick

1. Download `HailoRT_5.3.2_windows_installer.msi` from ASUS's support page for the UGen300 (UGen300-USB-8G, Driver & Tools, Windows 11 64-bit): <https://www.asus.com/motherboards-components/ai-accelerator/ugen/ugen300-usb-8g/helpdesk_download?model2Name=UGen300-USB-8G> (the address in our setup notes of November 2026; it still answered on 2026-12-05). The same installer worked on Windows 10.
2. In the installer choose Custom Setup and install all 7 components.
3. Plug the UGen300 straight into a USB-C port with its own cable. No hub. Keep the notebook on its charger.
4. Open "Hailo USB FW Update" from the Start menu. If it offers a firmware update, apply it, then restart.
5. In an administrator prompt:

```powershell
hailortcli scan                    # expect: [-] Device: usb/...
hailortcli fw-control identify     # expect: Firmware Version: 5.3.2 (release,app), Device Architecture: HAILO10H
hailortcli --version               # expect: HailoRT-CLI version 5.3.2
```

If `identify` prints "USB-C source electrical current advertised: 1.5A. The module may run in reduced-performance mode", the port gives 1.5 A. Both of our notebooks do; every number we publish was measured that way.

## 2. Python environment

Python 3.10, 64-bit, is required (the HailoRT wheel is built for it). `py -3.10` below is the Python launcher that python.org's Windows installer adds; `py -0p` lists what it finds. Without the launcher, call that Python by its full path, for example `& "$env:LocalAppData\Programs\Python\Python310\python.exe" -m venv .venv-hailo`.

```powershell
py -3.10 -m venv .venv-hailo
# the HailoRT wheel comes with the installer (usually under C:\Program Files\HailoRT), not from PyPI;
# its version must match `hailortcli --version`
$whl = Get-ChildItem "C:\Program Files\HailoRT" -Recurse -Filter "hailort-*-cp310-*.whl" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($whl) { .\.venv-hailo\Scripts\python.exe -m pip install $whl.FullName } else { Write-Host "No hailort-*-cp310-*.whl under C:\Program Files\HailoRT. Install HailoRT 5.3.2 from ASUS's UGen300 page (step 1), or find the .whl it installed and run: .\.venv-hailo\Scripts\python.exe -m pip install <path to the .whl>" }
.\.venv-hailo\Scripts\python.exe -m pip install -r requirements-hailo.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
```

The extra index gives a prebuilt CPU wheel of `llama-cpp-python`. Without it pip builds that package from source and fails on a PC with no C++ compiler.

## 3. CPU models (about 2.5 GB to download, about 1.8 GB on disk)

```powershell
.\.venv-hailo\Scripts\python.exe tools\prepare_models.py     # Whisper-Base, Qwen2.5-1.5B GGUF, YOLOX-Tiny ONNX, Paraformer-zh, Dolphin-small
```

The script pins every download (a Hugging Face revision, or a SHA-256 it checks) and writes each file's hash to `models\manifest.json`. The two speech archives are unpacked and only two files of each are kept, which is why less stays on disk than is downloaded (sizes from the servers' file sizes and our own `models\` folder, 2026-12-05). If Dolphin-small (the CPU fallback ear for Taiwanese, in `models\asr_tw\`) is missing, the station still starts and the log says which ear is missing.

## 4. Hailo's HEFs (about 139 MB; 3.0 GB with `--all`)

```powershell
.\.venv-hailo\Scripts\python.exe tools\prepare_hailo_models.py --hailort 5.3.0
```

This fetches the two HEFs split C uses, `yolox_tiny.hef` (8,880,128 bytes) and `Whisper-Base.hef` (130,206,034 bytes), from Hailo's servers into `models\hailo\` and writes their SHA-256 hashes to `models\hailo\manifest.json`. `--all` also fetches `Whisper-Small.hef` (405,920,082 bytes) and `Qwen2.5-1.5B-Instruct.hef` (2,464,582,493 bytes); the station does not use them. Sizes are the servers' file sizes for v5.3.0 on 2026-12-05. The 5.3.0 files are the ones we measured; they load under HailoRT 5.3.2. `--hailort 5.3.0` is also the script's default, whatever HailoRT wheel is installed: Hailo's servers have no files under 5.3.2 (they answered 404 and 403 on 2026-12-05). If you ask for a release that lacks a file, the script takes that file from 5.3.0 and says so; a failed download ends with a message, not a traceback. The two that `--all` adds are for `tools/hailo_day1.py` and the classifier comparison.

## 5. Our compiled packs (optional)

Download the three zips from the repository's Releases page (release v1.0) and unzip each into `planb_hef\`, for example `Expand-Archive .\robinsave_card_v2.zip -DestinationPath planb_hef` (all three, with hashes and licences: [RELEASE_ASSETS.md](RELEASE_ASSETS.md)):

| Folder | What it is | Without it |
|---|---|---|
| `planb_hef\tw_v5_hybrid\` | our Taiwanese Whisper-Base v5: encoder HEF for the stick, decoder ONNX for the CPU | the second ear is Hailo's `Whisper-Base.hef` |
| `planb_hef\dolphin_base_q2\` | Dolphin-base compiled for the stick | Dolphin-small on the CPU |
| `planb_hef\card_v2\` | our card detector: HEF for the stick, ONNX for the CPU | cards are read with colour rules, and the station says so |

## 6. Check, then start

```powershell
.\.venv-hailo\Scripts\python.exe -m unittest discover -s tests     # no hardware needed; the last line must say OK
powershell -ExecutionPolicy Bypass -File .\Start-Demo.ps1 -Chip -Judge -Camera -Kiosk     # split C, stage screen full-screen, webcam 0
```

A skipped test is not a failure: the run skips, with the reason, what this PC cannot run. That is one test on our PCs (it compares with a backup folder that is not in the repository), one more in the CPU-only environment (it needs `kaldi-native-fbank`, which only `requirements-hailo.txt` installs), every test that runs the page's scenario engine (`prototype/engine.js`) on a PC without Node.js, and one more where Git for Windows is not installed (it parses the kit's shell scripts with its `sh`). Windows refuses to run a downloaded `.ps1` file by default ("running scripts is disabled on this system"), so start the script through `powershell -ExecutionPolicy Bypass -File` as above. That setting holds for that one run only.

`Start-Demo.ps1` switches:

| Switch | What it does |
|---|---|
| (none) | Finds a Python with HailoRT (`.venv-hailo`, then the PATH) and starts split C. If there is none, starts the product's CPU side (`--backend cpu-kit`) with the first Python that has the CPU packages (`.venv`, `.venv-hailo`, then the PATH). If the CPU model files (`models\qwen`, `models\whisper-base`) or the CPU packages are missing, starts rules mode and says what is missing, also when HailoRT is installed. |
| `-Chip` | Insists on split C. Stops with an error if HailoRT or a CPU model file (`models\qwen`, `models\whisper-base`) is missing. Cannot be combined with `-VoiceCheck`. |
| `-Cpu` | The product's CPU side only (`--backend cpu-kit`), even when HailoRT is installed. The stick is not touched. |
| `-Judge` | Uses the stage screen (`?judge=1`): one TV, the stick's state at the top right. The script prints the address; with `-Kiosk` it opens full-screen in Edge. |
| `-Group` | Uses group mode (`?group=1`), the format for a care point. |
| `-Camera`, `-CameraIndex n` | Counts raised cards with webcam `n` (default 0). Ignored in rules mode (the script says so). |
| `-VoiceCheck` | Opens the voice check page used in our recording sessions, on the Stage I backend (`--backend cpu`). |

The same without the script:

```powershell
.\.venv-hailo\Scripts\python.exe server.py --backend auto --camera 0
```

What each `--backend` runs:

| `--backend` | What runs |
|---|---|
| (none), `rules` | Rules mode: the whole drill, no models. |
| `auto` | The product, split C. If the stick is not there, the CPU answers, and the stick is used as soon as it is plugged in. On a PC with no HailoRT installed it prints `Running on the CPU backend (no HailoRT installed)` at once and runs the same CPU side as `cpu-kit`. With HailoRT installed and no stick found it looks for the stick for about 30 s (`ROBINSAVE_HAILO_WAIT_S`), then runs on the CPU and keeps looking. |
| `hailo` | As `auto`, but start-up fails when the stick is not there. |
| `cpu-kit` | The product's CPU side alone: Paraformer as the main ear, Dolphin-small as the fallback ear, Qwen2.5-1.5B as the classifier, cards counted on the CPU. No Taiwanese second ear: that ear belongs to the stick. Never looks for the stick. If `models\paraformer` is missing, Whisper-Base hears instead. |
| `cpu` | The Stage I station: Whisper-Base and Qwen2.5-1.5B. Kept so the Stage I results can be run again. |

To see where the work runs, open `http://127.0.0.1:8873/?hud=1`, or read the `chip` block of `http://127.0.0.1:8873/api/health`.

<a id="cpu-only-no-ugen300"></a>
## CPU only, no UGen300

Steps 1, 4 and 5 are not needed. No HailoRT wheel is installed.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
.\.venv\Scripts\python.exe tools\prepare_models.py
.\.venv\Scripts\python.exe server.py --backend cpu-kit --camera 0
```

The last line with the script: `powershell -ExecutionPolicy Bypass -File .\Start-Demo.ps1 -Cpu -Camera`. Leave `--camera 0` out on a PC with no webcam. Before the models are fetched, the station stays in rules mode and prints the folder that is missing and the command to run.

Versions. `requirements-ai.txt` pins numpy 1.26.4, onnxruntime 1.23.2, PyAV 17.1.0 and CTranslate2 4.9.1, next to faster-whisper 1.2.1, llama-cpp-python 0.3.19, sherpa-onnx 1.13.8 and OpenCV 4.10.0.84. Those four are what the version ranges of `requirements-hailo.txt` gave on Python 3.10 (read on 2026-12-05 from the development PC's environment of 2026-11-23). The notebook's `.venv-hailo`, where the CPU arms were measured, was built from the same ranges on 2026-11-29; its package list was not saved, and our notes of that week name onnxruntime 1.23.2. Left unpinned, a new Python 3.10 environment took numpy 2.0.2 and CTranslate2 4.9.2, a set no measurement ran on: the notebook has numpy 1.x, and CTranslate2 4.9.2 came out on 2026-12-04, after every measurement. The results marked "desktop" ran on the development PC in a Python 3.9.12 environment, which on 2026-12-05 holds numpy 2.0.2, onnxruntime 1.19.2, PyAV 15.1.0 and CTranslate2 4.8.2.

We ran these four lines once, without `--camera`, on 2026-12-05 on the development PC (Windows 10, Python 3.10.7, no UGen300): no compiler was needed, the station was ready 14 s after it started, it labelled three typed replies (REFUSE, COMPLY, QUESTION) and heard one of the synthetic test clips through Paraformer. The unit tests passed in that environment (327 tests on that day, 2 of them skipped; the suite has grown since, so today's run prints a larger number). That shows the route works. It is not a measurement: every CPU number we publish comes from the notebook's `.venv-hailo` or from the development PC's Python 3.9 environment.

## Settings

Set these in PowerShell before starting, for example `$env:ROBINSAVE_CARD_MODEL = 'v1'`.

| Variable | Default | What it does |
|---|---|---|
| `ROBINSAVE_CHIP_PROCESS` | `1` | `0` runs the older single-process backend, without the child process and its watchdog. |
| `ROBINSAVE_CARD_MODEL` | `v2` | `v1` reads the cards with colour rules on the CPU. |
| `ROBINSAVE_DOLPHIN_ON_CHIP` | unset | Unset: Dolphin-base on the stick when its pack is there. `0`: Dolphin-small on the CPU. `1`: ask for the stick even without a local pack. |
| `ROBINSAVE_CARD_CHUNK` | `1` | How many of a frame's 9 tiles go to the stick in one call. |
| `ROBINSAVE_CAMERA_ON_CHIP` | `1` | `0` keeps the person detector on the CPU. |
| `ROBINSAVE_TW_PACK`, `ROBINSAVE_DOLPHIN_PACK`, `ROBINSAVE_CARD_DIR` | folders under `planb_hef\` | Other locations for the three packs (Taiwanese ear, Dolphin-base, card detector). |
| `ROBINSAVE_HAILO_WAIT_S` | `30` | How long start-up looks for the stick before the CPU takes the work. |
| `ROBINSAVE_CHIP_LOAD_BACKUP` | unset | `1` also loads Hailo's `Whisper-Base.hef` after start-up, as a backup for our Taiwanese ear. Without it, if that ear fails twice in a row the second ear is off until the next chip process starts. Off by default: loading it right after a re-plug held the chip process for 5 to 8 s in the 12-04 rehearsal. |
| `ROBINSAVE_CHIP_RELEASE_WAIT_S` | `40` | When the chip process is restarted without a pull, how long the restart waits for the old process to let go of the stick. Tested with a stand-in chip only (`tests/test_backend_robustness.py`); `tools/hailo_restart_alive.py` measures it on the stick. |

## Things that went wrong for us

* Started with the wrong Python. Every command on this page names the environment's own `python.exe`; nothing here activates an environment. A plain `python server.py --backend auto` from a Python without the packages does not fail: with no HailoRT in that Python it prints `Running on the CPU backend (no HailoRT installed)` at once, then, as the CPU packages are missing too, a block that starts with `RULES MODE` and gives the reason, and runs in rules mode (the 30 s search for the stick, with several `UGen300 not ready` lines, happens only when HailoRT is installed); `/api/health` then says `"engine": "rules"` and a `load_error`.
* Only one process may hold the stick. Close `hailortcli` and any other station before starting.
* Always stop the station normally (close its window or Ctrl+C). We tested 10 forced kills and the next start worked every time ([`hailo_exit_modes.json`](../evaluation/results/hailo_exit_modes.json)), but a normal stop is the tested path on stage.
* After the stick is plugged back in, the station takes 7–15 s to use it again (median 8.6 s over 17 pulls on 12-06; [MEASUREMENTS.md](MEASUREMENTS.md)).
* OpenVINO 2026.4 does not compile for the Intel HD 620 with its 2020 driver. The product does not use the built-in graphics.
