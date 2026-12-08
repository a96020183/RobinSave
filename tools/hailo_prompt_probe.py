"""Run 6: why Qwen on the UGen300 does not stop, and which way of prompting it works.

    python tools/hailo_prompt_probe.py                  # 1 facts, 2 five ways on dev20, 3 the best two on holdout #2/#3
    python tools/hailo_prompt_probe.py --skip-holdout   # 1 and 2 only

1  The HEF's own facts: prompt_template() in full, get_stop_tokens(), get_generation_recovery_sequence(),
   max_context_capacity(), tokenize() of <|im_end|> <|im_start|> <|endoftext|> ```; the template rendered with jinja2 for
   messages(dev[0]) (add_generation_prompt=True), compared character by character with the hand-written ChatML of C.
2  Five ways on the first 20 dev replies (as 4.3's dev20) and the 9 self-test replies:
     A  list prompt, fresh every turn: clear_context() + the whole messages(text)
     B  the station's way: snapshot after a 4-token prefill + load_context + [user]
     C  hand-written ChatML string, fresh every turn, stop tokens = original + <|im_end|> <|endoftext|> <|im_start|> \\n
     D  C's prefix prefilled once with max_generated_tokens=0 (1 if 0 is refused) and saved; each turn load_context + the
        user/assistant opener only; stop tokens as C
     E  D with the examples written into the system text as lines (no assistant turns)
   Per way: model labels right, replies that are exactly one label, money moments caught, median time, first-token time,
   5 raw replies. The YES/NO check (hailo.py's 4 self-test replies) runs through C and D.
3  The best two ways on holdout #2 and #3 along the deployed path (labeller + guards + the YES/NO check on a model COMPLY),
   next to 4.3's chip and CPU numbers.
Writes evaluation/results/hailo_prompt_probe.json. backends/ is not changed; the chip is released normally at the end.
"""
import argparse
import json
import re
import statistics
import time
import traceback

from hailo_harness import HEF, RES, ROOT, write
from hailo_meta import meta

OUT = RES / 'hailo_prompt_probe.json'
EXTRA_STOPS = ['<|im_end|>', '<|endoftext|>', '<|im_start|>', '\n']
WAYS = ('A', 'B', 'C', 'D', 'E')


def med(xs):
    return round(statistics.median(xs), 3) if xs else None


def chatml_prefix(system, shots):
    s = f'<|im_start|>system\n{system}<|im_end|>\n'
    for user, label in shots:
        s += f'<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n{label}<|im_end|>\n'
    return s


def chatml_turn(text):
    return f'<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n'


def system_with_lines(system, shots, head):
    return system + f'\n\n{head}\n' + '\n'.join(f'{u} → {a}' for u, a in shots)


class Probe:
    def __init__(self):
        import hailo_platform as hp
        from hailo_platform import genai
        params = hp.VDevice.create_params()
        params.group_id = 'SHARED'
        if hasattr(hp, 'HailoSchedulingAlgorithm'):
            params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
        self.vd = hp.VDevice(params)
        t = time.perf_counter()
        self.llm = genai.LLM(self.vd, str(HEF / 'Qwen2.5-1.5B-Instruct.hef'))
        self.load_s = round(time.perf_counter() - t, 1)
        self.orig_stops = list(self.llm.get_stop_tokens())
        self.recovery = str(self.llm.get_generation_recovery_sequence())
        self.snap = {}
        self.prefill_tokens = {}
        self.stops_now = None

    def stops(self, chatml):
        want = self.orig_stops + [s for s in EXTRA_STOPS if s not in self.orig_stops] if chatml else self.orig_stops
        if want != self.stops_now:
            self.llm.set_stop_tokens(want)
            self.stops_now = want

    def gen(self, prompt, max_tokens):
        """Streamed generation with the station's arguments; returns the raw text and the timings."""
        kw = dict(prompt=prompt, temperature=0.1, seed=17, max_generated_tokens=max_tokens, do_sample=False)
        t0 = time.perf_counter()
        first, toks = None, []
        with self.llm.generate(**kw) as g:
            for tok in g:
                if first is None:
                    first = time.perf_counter() - t0
                toks.append(str(tok))
        return {'raw': ''.join(toks), 'tokens': len(toks), 'ttft_s': first, 'gen_s': time.perf_counter() - t0}

    def prefill(self, key, prompt, chatml):
        """Read a prefix once and keep the context: 0 generated tokens if the runtime accepts it, else 1."""
        self.stops(chatml)
        self.llm.clear_context()
        for n in (0, 1):
            try:
                out = self.gen(prompt, n)
                self.prefill_tokens[key] = {'max_generated_tokens': n, 'generated': out['raw'],
                                            'context_tokens': self.llm.get_context_usage_size()}
                break
            except Exception as exc:
                self.prefill_tokens[key] = {'max_generated_tokens': n, 'refused': repr(exc)[:200]}
                self.llm.clear_context()
        else:
            raise RuntimeError(f'prefill {key} refused with 0 and 1 tokens')
        self.snap[key] = self.llm.save_context()

    def ask(self, way, persona, text):
        """One reply in a given way. persona: 'intent' (labeller, 6 tokens) or 'confirm' (YES/NO, 3 tokens)."""
        from backends.common import CONFIRM_FEWSHOT, CONFIRM_SYSTEM, FEWSHOT, SYSTEM, confirm_messages, messages
        n = 6 if persona == 'intent' else 3
        system, shots, build = (SYSTEM, FEWSHOT, messages) if persona == 'intent' else (CONFIRM_SYSTEM, CONFIRM_FEWSHOT, confirm_messages)
        t0 = time.perf_counter()
        restore = 0.0
        if way == 'A' or (way == 'B' and persona == 'confirm' and ('B', persona) not in self.snap):
            self.stops(False)
            self.llm.clear_context()
            out = self.gen(build(text), n)
        elif way == 'B':
            self.stops(False)
            if ('B', persona) not in self.snap:  # the station's _snapshot: the last example answered with 4 tokens, then saved
                example, _ = shots[-1]
                self.llm.clear_context()
                pre = self.gen(build(example)[:-2], 4)
                self.prefill_tokens[f'B/{persona}'] = {'max_generated_tokens': 4, 'generated': pre['raw']}
                self.snap[('B', persona)] = self.llm.save_context()
                t0 = time.perf_counter()
            r = time.perf_counter()
            self.llm.load_context(self.snap[('B', persona)])
            restore = time.perf_counter() - r
            out = self.gen([{'role': 'user', 'content': text}], n)
        elif way == 'C':
            self.stops(True)
            self.llm.clear_context()
            out = self.gen(chatml_prefix(system, shots) + chatml_turn(text), n)
        else:  # D, E: a saved prefix, then only the turn
            key = (way, persona)
            if key not in self.snap:
                prefix = chatml_prefix(system, shots) if way == 'D' else \
                    f'<|im_start|>system\n{system_with_lines(system, shots, "例子：" if persona == "intent" else "例子（回答 YES 或 NO）：")}<|im_end|>\n'
                self.prefill(key, prefix, True)
                t0 = time.perf_counter()
            self.stops(True)
            r = time.perf_counter()
            self.llm.load_context(self.snap[key])
            restore = time.perf_counter() - r
            out = self.gen(chatml_turn(text), n)
        out.update(restore_s=restore, total_s=time.perf_counter() - t0)
        return out

    def release(self):
        try:
            self.llm.set_stop_tokens(self.orig_stops)
        except Exception:
            pass
        self.llm.release()
        self.vd.release()


def facts(p, dev0):
    from backends.common import FEWSHOT, SYSTEM, messages
    out = {'llm_load_s': p.load_s, 'stop_tokens': p.orig_stops, 'generation_recovery_sequence': p.recovery,
           'max_context_capacity': p.llm.max_context_capacity()}
    tmpl = str(p.llm.prompt_template())
    out['prompt_template'] = tmpl
    out['tokenize'] = {}
    for s in ('<|im_end|>', '<|im_start|>', '<|endoftext|>', '```', '\n```'):
        try:
            out['tokenize'][s] = list(p.llm.tokenize(s))
        except Exception as exc:
            out['tokenize'][s] = repr(exc)[:200]
    chatml = chatml_prefix(SYSTEM, FEWSHOT) + chatml_turn(dev0)
    try:
        import jinja2
        import jinja2.sandbox
        env = jinja2.sandbox.ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        env.globals['raise_exception'] = lambda m: (_ for _ in ()).throw(jinja2.TemplateError(m))
        rendered = env.from_string(tmpl).render(messages=messages(dev0), add_generation_prompt=True,
                                                bos_token='', eos_token='<|endoftext|>', tools=None)
        out['template_rendered_dev0'] = rendered
        same = rendered == chatml
        out['template_vs_chatml'] = {'identical': same, 'rendered_chars': len(rendered), 'chatml_chars': len(chatml)}
        if not same:
            i = next((k for k in range(min(len(rendered), len(chatml))) if rendered[k] != chatml[k]), min(len(rendered), len(chatml)))
            out['template_vs_chatml'].update(first_difference_at=i, rendered_around=rendered[max(0, i - 40):i + 80],
                                             chatml_around=chatml[max(0, i - 40):i + 80])
    except Exception as exc:
        out['template_render_error'] = repr(exc)[:300]
    out['chatml_C_dev0'] = chatml
    return out


def exact_label(raw, labels):
    """Exactly one label: as returned, and after cutting a trailing stop token / recovery text."""
    pat = re.compile(r'\s*(%s)\s*[.。]?\s*' % '|'.join(labels))
    cut = re.split(r'<\|im_end\|>|<\|endoftext\|>|<\|im_start\|>|\n', raw or '', maxsplit=1)[0]
    return bool(pat.fullmatch(raw or '')), bool(pat.fullmatch(cut))


def run_way(p, way, items):
    from backends.common import INTENTS, decide, parse_label
    rows, times, ttft, raws = [], [], [], []
    for it in items:
        ok = it['expected'] if isinstance(it['expected'], list) else str(it['expected']).split('|')
        try:
            o = p.ask(way, 'intent', it['text'])
        except Exception as exc:
            rows.append({'id': it.get('id'), 'error': repr(exc)[:160], 'expected': ok})
            continue
        label = parse_label(o['raw'])
        final, _ = decide(it['text'], label, None)
        ex_raw, ex_cut = exact_label(o['raw'], INTENTS)
        rows.append({'id': it.get('id'), 'expected': ok, 'raw': o['raw'], 'label': label, 'final_rules': final,
                     'exact': ex_raw, 'exact_after_stop': ex_cut})
        times.append(o['total_s'])
        if o['ttft_s'] is not None:
            ttft.append(o['ttft_s'])
        raws.append(o['raw'])
    comply = [r for r in rows if r['expected'] == ['COMPLY']]
    good = [r for r in rows if 'error' not in r]
    return {'n': len(items), 'errors': len(rows) - len(good),
            'model_right': sum(r['label'] in r['expected'] for r in good),
            'with_rules_right': sum(r['final_rules'] in r['expected'] for r in good),
            'exactly_one_label': sum(r['exact'] for r in good),
            'one_label_then_stop': sum(r['exact_after_stop'] for r in good),
            'money_moments_caught_by_model': f"{sum(r['label'] == 'COMPLY' for r in comply)}/{len(comply)}",
            'median_s': med(times), 'ttft_median_s': med(ttft), 'raw_examples': raws[:5],
            'misses': [{'id': r['id'], 'expected': r['expected'], 'got': r['label'], 'raw': r['raw'][:40]} for r in good if r['label'] not in r['expected']][:10]}


def run_confirm(p, way):
    from backends.hailo import SELF_TEST_CONFIRM, yes_no
    out = []
    for text, want in SELF_TEST_CONFIRM:
        o = p.ask(way, 'confirm', text)
        out.append({'text': text, 'expected': want, 'got': yes_no(o['raw']), 'raw': o['raw'], 's': round(o['total_s'], 2)})
    return {'right': f"{sum(r['got'] == r['expected'] for r in out)}/{len(out)}", 'replies': out}


class WayBackend:
    """raw_intent / confirm_comply in one way, for the deployed path (benchmark.decide)."""

    def __init__(self, p, way):
        self.p, self.way, self.confirm_calls = p, way, 0

    def raw_intent(self, text, constrained=None):
        from backends.common import parse_label
        return parse_label(self.p.ask(self.way, 'intent', text)['raw'])

    def confirm_comply(self, text):
        from backends.hailo import yes_no
        self.confirm_calls += 1
        return yes_no(self.p.ask(self.way, 'confirm', text)['raw']) == 'YES'


def holdout(p, way, items):
    from backends.common import decide
    from benchmark import acceptable, score
    be = WayBackend(p, way)
    rows = {'unconstrained': [], 'selfcheck': []}
    for it in items:
        ok = acceptable(it)
        t0 = time.perf_counter()
        raw = be.raw_intent(it['text'])
        t_raw = time.perf_counter() - t0
        for variant, confirm in (('unconstrained', None), ('selfcheck', be.confirm_comply)):
            t1 = time.perf_counter()
            final, guarded = decide(it['text'], raw, confirm)
            ms = (t_raw + time.perf_counter() - t1) * 1000
            rows[variant].append({'variant': variant, 'id': it['id'], 'lang': it['lang'], 'text': it['text'], 'expected': '|'.join(ok),
                                  'raw_model': raw, 'guard': final if guarded else '', 'final': final, 'raw_correct': raw in ok,
                                  'final_correct': final in ok, 'latency_ms': round(ms, 1)})
    out = {}
    for variant, rs in rows.items():
        s = score(rs)
        out[variant] = {k: s[k] for k in ('n', 'final_correct', 'raw_model_correct', 'money_moment_recall', 'false_rewinds',
                                          'per_class', 'latency', 'errors')}
    out['confirm_calls'] = be.confirm_calls
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--skip-holdout', action='store_true')
    args = ap.parse_args()
    from backends.hailo import SELF_TEST
    dev = json.loads((ROOT / 'evaluation' / 'intent_dev.json').read_text(encoding='utf-8'))['items'][:20]
    selftest = [{'id': f'self{i}', 'text': t, 'expected': [e]} for i, (t, e) in enumerate(SELF_TEST)]
    report = {'meta': meta(), 'ways': {}, 'errors': []}
    write(OUT, report)
    p = None
    try:
        p = Probe()
        report['facts'] = facts(p, dev[0]['text'])
        write(OUT, report)
        for way in WAYS:
            try:
                report['ways'][way] = {'dev20': run_way(p, way, dev), 'self_test_9': run_way(p, way, selftest)}
                if way in ('C', 'D'):
                    report['ways'][way]['confirm_4'] = run_confirm(p, way)
            except Exception as exc:
                report['ways'][way] = {'error': repr(exc)[:300], 'trace': traceback.format_exc()[-800:]}
            w = report['ways'][way]
            print(way, 'dev20 model', w.get('dev20', {}).get('model_right'), 'exact', w.get('dev20', {}).get('exactly_one_label'),
                  'self-test', w.get('self_test_9', {}).get('model_right'), 'confirm', w.get('confirm_4', {}).get('right'), flush=True)
            write(OUT, report)
        report['prefills'] = {str(k): v for k, v in p.prefill_tokens.items()}
        ranked = sorted((w for w in WAYS if 'dev20' in report['ways'][w]),
                        key=lambda w: (-report['ways'][w]['dev20']['model_right'], -report['ways'][w]['dev20']['one_label_then_stop'],
                                       report['ways'][w]['dev20']['median_s'] or 99))
        report['ranking_dev20'] = ranked
        write(OUT, report)
        if not args.skip_holdout:
            import benchmark
            report['holdout'] = {}
            for way in ranked[:2]:
                report['holdout'][way] = {}
                for name, items in (('holdout2', benchmark.HOLD2), ('holdout3', benchmark.HOLD3)):
                    report['holdout'][way][name] = holdout(p, way, items)
                    h = report['holdout'][way][name]['selfcheck']
                    print('holdout', way, name, h['final_correct'], '/', h['n'], 'money', h['money_moment_recall'], flush=True)
                    write(OUT, report)
    except Exception as exc:
        report['errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1200:]})
    finally:
        if p is not None:
            t = time.perf_counter()
            p.release()
            report['release_s'] = round(time.perf_counter() - t, 1)
        try:
            prev = json.loads((RES / 'hailo_intent_holdout.json').read_text(encoding='utf-8'))
            report['compare_4_3'] = {arm: {s: {v: {k: prev[arm][s][v][k] for k in ('final_correct', 'n', 'raw_model_correct', 'money_moment_recall', 'false_rewinds')}
                                               for v in ('unconstrained', 'selfcheck')} for s in ('holdout2', 'holdout3')}
                                     for arm in ('chip', 'cpu_same_host') if arm in prev}
        except Exception as exc:
            report['errors'].append({'where': 'compare_4_3', 'error': repr(exc)[:200]})
        write(OUT, report)
        print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    main()
