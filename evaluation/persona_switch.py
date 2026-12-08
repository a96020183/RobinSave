"""What a classifier-persona switch costs on a small CPU budget, and what keeping each persona's context saves.

The station asks the intent labeller every turn and the YES/NO money-moment check when a reply looks like
agreement; the two prompts differ, each ~650 tokens. The Hailo path keeps both as context snapshots
(save_context / load_context). This measures the CPU twin on two pinned physical cores, same calls in the
same order, three ways:
  one context            switching prompts re-prefills the prefix
  one context + RAM cache both prefixes cached as llama.cpp states (ROBINSAVE_ONE_CONTEXT=1)
  two contexts            one llama context per persona (the station's default)
Run: python evaluation/persona_switch.py   (writes evaluation/results/persona_switch.json)
"""
import json
import statistics
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'evaluation' / 'results' / 'persona_switch.json'
# a session's worth of calls: i = intent labeller, c = YES/NO check (dev-set style replies, none in the prompt)
SEQ = [('i', '我不要轉帳'), ('i', '你是哪個單位？'), ('c', '好，我現在去匯款'), ('i', '我打 165 問'), ('i', '好啊帳號給我'),
       ('c', '好啊帳號給我'), ('i', '我要掛了'), ('i', "I'll call my bank myself."), ('c', 'OK, where do I send it?'),
       ('i', '你是誰'), ('i', '我先問我兒子'), ('c', '好，我加入'), ('i', '我沒興趣'), ('i', '再見')]


def main():
    from backends.cpu import CpuBackend  # faster-whisper before llama.cpp: the import order matters on Windows
    be = CpuBackend(threads=2)
    from llama_cpp import LlamaRAMCache
    from backends.common import confirm_messages, messages
    me = psutil.Process()
    logical, physical = psutil.cpu_count(), psutil.cpu_count(logical=False)
    me.cpu_affinity([0, logical // physical])
    psutil.cpu_percent(None)
    time.sleep(2)
    background = psutil.cpu_percent(None)

    def run(intent_llm, confirm_llm):
        ts = []
        for kind, text in SEQ:
            t = time.perf_counter()
            if kind == 'i':
                intent_llm.create_chat_completion(messages=messages(text), max_tokens=6, temperature=0)
            else:
                confirm_llm.create_chat_completion(messages=confirm_messages(text), max_tokens=3, temperature=0)
            ts.append(time.perf_counter() - t)
        return {'median_s': round(statistics.median(ts), 2), 'max_s': round(max(ts), 2),
                'after_a_switch_s': round(statistics.median([t for t, (k, _), (pk, _) in zip(ts[1:], SEQ[1:], SEQ) if k != pk]), 2)}

    out = {'two_contexts': run(be.llm, be.llm_confirm)}
    one = be.llm
    out['one_context'] = run(one, one)
    one.set_cache(LlamaRAMCache(capacity_bytes=1 << 30))
    one.create_chat_completion(messages=messages('暖機'), max_tokens=6, temperature=0)
    one.create_chat_completion(messages=confirm_messages('暖機'), max_tokens=3, temperature=0)
    out['one_context_ram_cache'] = run(one, one)
    summary = {'what': 'Intent labeller and YES/NO check, Qwen2.5-1.5B Q4_K_M, 2 threads, two pinned physical cores',
               'calls': len(SEQ), 'switches': sum(k != pk for (k, _), (pk, _) in zip(SEQ[1:], SEQ)),
               'background_cpu_percent_before': background, **out, 'date': time.strftime('%Y-%m-%d %H:%M'),
               'note': 'Desktop i5 cores, not a kit; the Hailo path keeps the same two prefixes as on-device context snapshots.'}
    OUT.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
