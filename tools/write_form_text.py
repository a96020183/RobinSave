"""Write the English registration-form text from measured results (no hand-typed numbers)."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'submission'
B = json.loads((ROOT / 'evaluation' / 'results' / 'benchmark_v2.json').read_text(encoding='utf-8'))
H3 = B['intent']['holdout3']['selfcheck']
acc = f"{H3['final_accuracy'] * 100:.0f}%"
cer = f"{B['asr']['zh_cer_domain_prompt'] * 100:.1f}%"
cfg = json.loads(((OUT / 'config.json') if (OUT / 'config.json').exists() else (OUT / 'config.example.json')).read_text(encoding='utf-8'))
ALL = json.loads(subprocess.run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').allLines()))"],
                                    cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout)
lines = len(ALL)
calls = len({x['key'].split('_')[0] for x in ALL})
members = '\n'.join(m.get('display_name_en', m['name']) for m in cfg.get('members', []))

title = 'RobinSave — A Flight Simulator for Scam Calls (On-Device Voice AI on ASUS UGen300)'
intro = f"""Taiwan lost NT$89.3 billion to fraud in 2025, and investment fraud is the most common scam among victims aged 60+. Everyone knows the official rule (listen, hang up, verify), but scams win in the moment.

RobinSave is a flight simulator for scam calls, run as a group session on the TV of a community care point. One older adult takes a realistic call on a handset and answers in their own words; the room votes with red, yellow and green cards; the caller escalates like a real scammer. Agreeing to pay freezes the call for a rewind; calling back the number the caller supplied reaches the same scammer, while 165 or a saved number gets the truth. A debrief scores Listen · Hang up · Verify from actions and X-rays every tactic.

Speech AI runs on the device: Whisper-Base transcribes, Qwen2.5-1.5B-Instruct labels the reply, and authored guards choose the next reviewed line, so the model never writes scam scripts. The prototype runs on CPU today ({acc} intent accuracy on unseen replies). Stage II moves the models onto the UGen300 inside a kit we carry in (ASUS mini PC, handset, speaker), so a small box can run a bigger speech model for older voices and venues need only a TV. Police volunteers, banks and NGOs already run anti-fraud outreach at care points; we license them the simulator."""

copy = f"""TEAM
{cfg.get('team_name', 'RobinSave')}
{members}

ENTRY FORMAT
Battlefield Lightning — {cfg.get('entry_format', 'Onsite')} Track

PROJECT TITLE
{title}

PROJECT INTRODUCTION
{intro}

PROPOSED HARDWARE CHOICE
UGen300 USB AI Accelerator, inside a portable kit (ASUS NUC mini PC + UGen300 + handset + speaker) that plugs into the venue TV. The form fixes this choice after submission.

PROPOSAL PDF
RobinSave_StageI_EN.pdf — 20 body slides + appendix; upload the PDF (not the PPTX or ZIP).

SOURCE / VIDEO URLS
Paste the real GitHub repository URL and the unlisted YouTube URL. Never paste a local path.
"""
(OUT / 'Form_CopyPaste_EN.txt').write_text(copy, encoding='utf-8')

long = f"""{copy}
ONE-LINE SUMMARY
A group scam-call rehearsal on the venue TV: one older adult takes the call, the room votes as helpers, and regulars take turns on the handset, with on-device voice AI.

TECHNICAL ARCHITECTURE
Host (the kit's mini PC, shown on the venue TV): browser station in group or one-to-one mode, consent, stop/clear, authored scenario graph ({calls} calls, {lines} reviewed lines, 3 pressure levels), guards, room vote cards, playback, debrief, anonymous tally with head count.
Models: Whisper-Base (speech to text, zh/en) and Qwen2.5-1.5B-Instruct (1 of 7 intent labels, few-shot, plus a YES/NO self-check before any rewind).
Stage I: CPU (faster-whisper INT8, llama.cpp Q4_K_M). Stage II: Hailo GenAI Speech2Text + LLM on UGen300, one shared VDevice, context snapshots with an exact-label self-test, fail-fast CPU fallback; adapter contract-tested with a stub, not yet run on hardware.

MEASURED IN THE REPOSITORY (CPU)
Intent accuracy on held-out replies, each set scored once: {B['holdout1_frozen_v2_0']['accuracy'] * 100:.0f}% (v2.0), {B['holdout2_frozen_v2_1']['accuracy'] * 100:.0f}% (v2.1), {acc} (v2.2).
Mandarin character error rate {cer} on synthetic zh-TW speech. Busy-PC turn latency, RAM and cores in README.
Synthetic, team-written test data; no participant outcome or accelerator result is claimed.

DEPLOYMENT
We do not use the venue's PC. A kit (≈ NT$25,000, estimate: ASUS NUC 14 Essential with RAM/SSD + UGen300 + handset + speaker; ≈ 78% ASUS by cost) is carried in, plugged into the TV and boots into group mode; one kit serves 25–35 venues, each 3–4 times a year. The venue gives a TV, a socket and a 40-minute slot in an activity it already runs.

BUSINESS MODEL (assumptions to validate; no customer or letter of intent yet)
Kit licence NT$36,000 per kit per year plus the kit at cost, for police, bank, telecom and NGO outreach teams (a new script every month, 1-hour volunteer briefing, support, sponsor report), paid from CSR or outreach budgets; below the NT$150,000 small-purchase threshold. Pilot package ≈ NT$500,000 including evaluation, funded by a CSR sponsor or foundation. A venue that books our team directly gets a 50-minute session inside the public speaker-fee rule (NT$2,000 per 50 minutes, plus travel). Sponsor report: sessions, head count, calls practised, hang-up and verify rates; no individual profiles.
12-month path: one county, one volunteer outreach team, one sponsor, three kits; 30 care points visited three times each (90 sessions, ≈ 2,000 attendances, ≈ 450 calls), with a 3-month check against talk-only venues.
"""
(OUT / 'Form_Text_EN.txt').write_text(long, encoding='utf-8')
print('form text written;', len(intro.split()), 'words in introduction')
