"""Hold-out set #6: the first blind run.

The rules were frozen first (the commit is recorded below, `frozen_commit`), then a separate AI model instance wrote
120 replies from the label spec alone (evaluation/intent_holdout6.json; it never saw the prompts, rules, examples or
earlier sets). This script runs the classifier once over the set, scores it, and writes the result. Nobody read the
set before this run, and no rule is changed because of it: whatever comes out is the number.

Engine: the product's CPU classifier path, as in the run of set #5 on 12-01: llama.cpp Qwen2.5-1.5B Q4_K_M, the same
prompt (backends/common.messages), max 8 tokens, temperature 0, seed 17, no YES/NO self-check, then the written rules
(backends/common.judge). Desktop i5-12400, 6 threads. Scored with the same summary() as set #5.

  .venv/Scripts/python.exe tools/run_holdout6_blind.py <path to models/qwen>
      -> evaluation/results/holdout6_cpu_blind.json   (refuses to overwrite: the blind run happens once)
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
from backends.common import RULES_DATE, judge, messages, parse_label, person_at_ask, stop_step, whole  # noqa: E402
from rescore_holdout5 import asked, summary  # noqa: E402

OUT = ROOT / 'evaluation' / 'results' / 'holdout6_cpu_blind.json'
SET = ROOT / 'evaluation' / 'intent_holdout6.json'


def main():
    if OUT.exists():
        sys.exit(f'{OUT} exists: the blind run is done once and not repeated.')
    qwen = Path(sys.argv[1])
    from llama_cpp import Llama
    gguf = qwen / 'qwen2.5-1.5b-instruct-q4_k_m.gguf'
    llm = Llama(model_path=str(gguf), n_gpu_layers=0, n_ctx=1536, n_threads=6, verbose=False, seed=17, chat_format='chatml')
    llm.create_chat_completion(messages=messages('我要掛電話了'), max_tokens=8, temperature=0)   # warm-up, as the product
    data = json.loads(SET.read_text(encoding='utf-8'))
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', 'status', '--porcelain', 'backends', 'prototype'], cwd=ROOT, capture_output=True,
                           text=True).stdout.strip()
    rows, ms = [], []
    for it in data['items']:
        t0 = time.perf_counter()
        r = llm.create_chat_completion(messages=messages(it['text']), max_tokens=8, temperature=0)
        raw = parse_label(r['choices'][0]['message']['content'])
        ms.append((time.perf_counter() - t0) * 1000)
        j = judge(it['text'], raw)
        got = j['intent']
        ok_labels = {it['expected'], it.get('also_ok')} - {None}
        rows.append({'id': it['id'], 'lang': it['lang'], 'call': it['call'], 'text': it['text'], 'expected': it['expected'],
                     'also_ok': it.get('also_ok'), 'raw': raw, 'got': got, 'rule': j['guard_applied'],
                     'rule_label': j.get('rule_label'), 'ask': bool(j.get('ask')), 'whole': whole(it['text']),
                     'stop': stop_step(it['text'], j), 'at_ask': person_at_ask(it['text'], j), 'ok': got == it['expected'],
                     'ok_with_also': got in ok_labels})
    ms.sort()
    out = {'set': 'holdout6, ' + str(len(rows)) + ' items; author: ' + data.get('author', '?') + '; written ' + data.get('written', '?'),
           'blind': 'rules frozen at frozen_commit before the set existed; set not read by the team before this run; run once',
           'frozen_commit': '4c2e2bbcba8720d81c605fbecab00ec606404d57', 'run_commit': head,
           'rule_code_changed_since_freeze': bool(dirty) or head != '4c2e2bbcba8720d81c605fbecab00ec606404d57',
           'rules_date': RULES_DATE,
           'engine': 'CPU llama.cpp Qwen2.5-1.5B Q4_K_M + rules (' + RULES_DATE + '), no YES/NO check',
           'host': 'desktop i5-12400, 6 threads', 'run_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
           'median_ms': round(ms[len(ms) // 2]), **summary(rows),
           'correct_counting_also_ok': sum(r['ok_with_also'] for r in rows),
           'rows': rows}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    s = {k: out[k] for k in ('correct', 'n', 'comply_caught_by_model', 'comply_at_money_ask', 'asked_a_person', 'median_ms')}
    print(json.dumps(s, ensure_ascii=False))
    print('goes on with nobody asked:', out['refusal_or_own_check']['goes_on_with_nobody_asked'],
          'of those agreements:', out['refusal_or_own_check']['of_those_agreements'])


if __name__ == '__main__':
    main()
