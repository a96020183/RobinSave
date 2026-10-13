"""Generate README.md from the measured results so the numbers never drift from the data."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = json.loads((ROOT / 'evaluation' / 'results' / 'benchmark_v2.json').read_text(encoding='utf-8'))
A = json.loads((ROOT / 'evaluation' / 'results' / 'prototype_acceptance.json').read_text(encoding='utf-8'))
ASR_RUNS = json.loads((ROOT / 'evaluation' / 'results' / 'asr_model_size.json').read_text(encoding='utf-8'))['runs']
AS = {(r['model'], r['threads']): r for r in ASR_RUNS[0]['results']}
HL = {r['model']: r for r in ASR_RUNS[1]['results'] if r['setting'].startswith('no prompt')}
SPS = {(r['condition'], r['model'], r['setting']): r for r in json.loads((ROOT / 'evaluation' / 'results' / 'elder_speech_stress.json').read_text(encoding='utf-8'))['results']}
SIMB, SIMA = (json.loads((ROOT / 'evaluation' / 'results' / f'elder_style_sim_{k}.json').read_text(encoding='utf-8')) for k in ('before', 'after'))
BUSY = {(r['model'], r['threads']): r for r in ASR_RUNS[1]['results'] if r['setting'].startswith('domain')}
H3 = B['intent']['holdout3']['selfcheck']
H2, H1, ASR = B['holdout2_frozen_v2_1'], B['holdout1_frozen_v2_0'], B['asr']
RO = B['rules_only_baseline']['holdout3']
SC = {s['threads']: s for s in B['scaling']}
CLIPS = len(list((ROOT / 'prototype' / 'assets' / 'audio').glob('*.mp3')))
HAILO_TESTS = (ROOT / 'tests' / 'test_hailo_adapter.py').read_text(encoding='utf-8').count('    def test_')
pct = lambda x: f'{x * 100:.0f}%'

scaling_rows = '\n'.join(
    f"| {t} | {SC[t]['machine_turn']['median_ms'] / 1000:.2f} s | {SC[t]['machine_turn']['p95_ms'] / 1000:.2f} s | "
    f"{SC[t]['asr']['median_ms'] / 1000:.2f} s | {SC[t]['intent']['median_ms'] / 1000:.2f} s | {SC[t]['process_cores_busy']:.1f} | "
    f"{SC[t]['host_ram_for_models_mb'] / 1024:.1f} GB | {SC[t]['system_cpu_percent_mean']:.0f}% |" for t in (6, 4, 2) if t in SC)

readme = f"""# RobinSave 知更守護 — a flight simulator for scam calls

**ASUS UGen AI League 2026 · Everyday AI · Battlefield Lightning (ASUS UGen300)**

Older adults rehearse the call they will one day receive, together, on the TV at their community care point: one person takes the call on a handset and talks back in their own words, the room votes on each move, the pressure rises, and everyone practises hanging up and calling back on a number they already trust. Speech AI runs in a kit we bring; nothing is uploaded or stored.

![architecture](docs/architecture.svg)

## What it does

* **Group session on the venue TV** (main format): one older adult holds the handset, the room votes with red / yellow / green cards, and a HOST box gives the volunteer the next question at every step. One-to-one mode for events.
* **Seven realistic calls** (fake investment club arriving as a LINE voice call after an online ad, fake shopping refund / ATM, fake health-insurance refund at an ATM, fake bank fraud alert asking for a one-time code, "guess who" family emergency, fake police & prosecutor, and one *real* clinic reminder to measure over-suspicion), Mandarin and English.
* **Adaptive pressure.** The caller escalates over three levels depending on what the participant says.
* **Red-flag X-ray.** Every caller line is tagged with its tactics (urgency, impersonation, threats, secrecy, money/codes, their own channel, too good to be true); live in Guided mode, after the call in Challenge mode.
* **Rewind at the money moment.** Agreeing to pay freezes the call before anything happens; an unclear reply to the money ask triggers an explicit check instead of a guess. A bare "OK" before any money or code is requested is coached, not treated as paying.
* **Call-back verification.** Calling the number the caller supplied reaches the same scammer; calling 165 or a saved number gets the truth.
* **Debrief** scored from actions (Listen · Hang up · Verify), printable call-back card, anonymous facilitator console with a typed head count for sponsor reports.
* **For older adults:** speak, vote with a card, tap a quick reply or type; larger text; slower caller voice; speech auto-sends after 4 s unless edited; polite 您 throughout; content note before the police call.

**Generative understanding, authored speech:** the language model only labels the participant's reply with one of seven intents; reviewed lines and authored guards decide what the caller says next. The model never writes scam scripts.

## Run it

```
python server.py                      # rules mode, no AI dependencies
python server.py --backend cpu        # Stage I: Whisper-Base + Qwen2.5-1.5B on CPU (alias --ai)
python server.py --backend hailo      # Stage II: same models on ASUS UGen300 / Hailo-10H
python server.py --backend auto       # UGen300 if present, else CPU; switches to CPU if the stick is pulled
```
Open http://127.0.0.1:8873 (add `?group=1` for group mode, `?hud=1` for the on-device engine panel). On Windows, `Start-Demo.ps1 -Group -Kiosk` opens group mode full-screen. Kit plan (Linux service, kiosk launcher, volunteer recovery card): [kit/](kit/README.md). Model setup for CPU: `requirements-ai.txt`, then `python tools/prepare_models.py`. Hailo setup: [docs/NPU_PORT.md](docs/NPU_PORT.md).

## Models

| Stage | Speech | Intent | Runtime |
|---|---|---|---|
| I (measured) | Whisper-Base, CTranslate2 INT8 | Qwen2.5-1.5B-Instruct GGUF Q4_K_M | faster-whisper / llama.cpp, CPU only |
| II (adapter written, not yet on hardware) | Whisper-Base.hef | Qwen2.5-1.5B-Instruct.hef | HailoRT GenAI `Speech2Text` / `LLM` on UGen300; both prompts kept as on-device context snapshots |

Both stages share one prompt, one strict label parser, the authored guards and a YES/NO self-check before any rewind (`backends/common.py`). Revisions and hashes: `evaluation/results/model_manifest.json`.

## Measured results (CPU, this repository)

Intent accuracy, each held-out set written before the version it tests and **scored once**:

| Held-out set | Version | Correct | Money moments caught | False rewinds |
|---|---|---|---|---|
| #1 (110 replies) | v2.0 few-shot prompt + guards | {H1['final_correct']}/{H1['n']} ({pct(H1['accuracy'])}) | {H1['money_moment_recall']} | {H1['false_rewinds']} |
| #2 (78 replies) | v2.1 negation-aware guards | {H2['final_correct']}/{H2['n']} ({pct(H2['accuracy'])}) | {H2['money_moment_recall']} | {H2['false_rewinds']} |
| #3 (60 replies) | v2.2 + COMPLY self-check (current) | {H3['final_correct']}/{H3['n']} ({pct(H3['final_accuracy'])}; 95% CI {RO['pipeline_accuracy_wilson95'][0] * 100:.0f}–{RO['pipeline_accuracy_wilson95'][1] * 100:.0f}%) | {H3['money_moment_recall']} | {H3['false_rewinds']} |

What the language model adds: on set #3 the authored rules alone score {RO['rules_only_correct']}/{RO['n']} and catch {RO['rules_only_money_moments']} money moments. Without the YES/NO self-check, the same version had {B['intent']['holdout3']['unconstrained']['false_rewinds']} false rewinds and caught {B['intent']['holdout3']['unconstrained']['money_moment_recall']} money moments; an unclear reply to the money ask now triggers an explicit checkpoint in the app.

Speech (110 synthetic-voice clips; 3 zh-TW Windows voices + 1 en voice): Mandarin CER {ASR['zh_cer_domain_prompt'] * 100:.1f}% with our domain prompt ({ASR['zh_cer_no_prompt'] * 100:.1f}% without), English WER {ASR['en_wer_domain_prompt'] * 100:.1f}%; spoken → intent {ASR['spoken_intent_correct']} (same replies typed: {ASR['text_intent_correct_same_items']}/110; set #1 was used for error analysis, so these two figures are not held-out). Mandarin output is normalised to Traditional script (OpenCC s2twp) on both backends.

Bigger speech model (`evaluation/asr_model_size.py`, same {AS[('whisper-small', 4)]['clips']} Mandarin clips): without a prompt and with greedy decoding (as on the HEF), Whisper-Small {HL['whisper-small']['cer'] * 100:.1f}% CER vs Whisper-Base {HL['whisper-base']['cer'] * 100:.1f}%; with our prompt {AS[('whisper-small', 4)]['cer'] * 100:.1f}% vs {AS[('whisper-base', 4)]['cer'] * 100:.1f}%. Time per reply at 4 threads: {AS[('whisper-small', 4)]['median_ms'] / 1000:.2f} s vs {AS[('whisper-base', 4)]['median_ms'] / 1000:.2f} s (lighter load); with 86–97% background CPU, Small's slowest 5% took {BUSY[('whisper-small', 4)]['p95_ms'] / 1000:.1f} s. Real older adults are much harder than these synthetic voices (SeniorTalk, ages 75–85: Whisper-Base 64% CER zero-shot); this is why Stage II targets Whisper-Small on the UGen300.

Simulated older adults (design QA, **not participants**; `evaluation/elder_sim.py`, `evaluation/elder_speech_stress.py`): 36 AI-written elder-style replies (Hokkien words, "huh?", very short or rambling answers) went from {SIMB["acceptable"]}/36 to {SIMA["acceptable"]}/36 right station actions after adding a replay for "huh?" and Hokkien refusal guards (a development set, so not an accuracy claim). Spoken by slowed, lower synthetic voices with a TV talking in the background, Whisper-Base made {SPS[('room_mic', 'base', 'station')]['cer'] * 100:.0f}% character errors through a room microphone and {SPS[('handset', 'base', 'station')]['cer'] * 100:.0f}% at handset distance; Whisper-Small {SPS[('handset', 'small', 'hef_like')]['cer'] * 100:.0f}% at handset distance. Speech stays a bonus; the vote cards are the primary input.

Per-turn machine time on an Intel i5-12400 **while other applications were running** (a busy shared PC):

| Threads | Median turn | p95 turn | ASR median | Intent median | Cores busy | Host RAM (models) | System CPU |
|---|---|---|---|---|---|---|---|
{scaling_rows}

Product acceptance: {len(A['checks'])} automated browser checks pass (`tools/test_prototype.py`), plus a microphone → Whisper → intent check (`tools/test_voice.py`) and a clean-archive run (`tools/verify_delivery.py`). Hailo adapter: {HAILO_TESTS} contract tests pass against an API stub (`tests/test_hailo_adapter.py`), including an exact-label self-test, device release on a failed start-up and a fail-fast switch to the CPU spare.

Limits: replies were written by the team (AI-assisted), speech is synthetic, one host. No UGen300 measurement and no participant outcome exist yet; see the Stage II plan and `validation_protocol.txt`.

## Repository

```
prototype/        station UI (index.html, app.js), scenario engine (engine.js), {CLIPS} synthetic voice clips; voice-check.html (older-adult speech check, numbers only)
backends/         common.py (prompt, guards, self-check), cpu.py, hailo.py
server.py         loopback-only station server, anonymous tally
evaluation/       dev + 3 held-out intent sets, benchmark.py, results/
tests/            Hailo adapter contract tests
kit/              portable kit plan: Linux service, kiosk launcher, recovery card (not yet run on kit hardware)
tools/            audio rendering, acceptance tests, deck/video builders
docs/             architecture, NPU port plan
```

## Privacy and safety

Loopback only; no accounts, analytics, cloud calls, recordings or browser storage. Audio is decoded in memory. Identifiers (phone, ID, email patterns) are refused before inference. Stop clears the session at any time. A deploying venue completes its own privacy notice; studies with people start only after the applicable ethics determination.

## Credits and licences

Original code and scripts © Team RobinSave, all rights reserved (competition terms apply). Third-party: Qwen2.5 (Apache-2.0), Whisper (MIT), faster-whisper / CTranslate2 / llama-cpp-python (MIT), PyAV (BSD-3). Voices: Windows OneCore/SAPI (generated locally), Piper voices trained on public-domain LibriVox recordings. See `NOTICE.txt` and `AI_Assistance_Disclosure_EN.txt`.
"""
(ROOT / 'README.md').write_text(readme, encoding='utf-8')
print('README.md written')
