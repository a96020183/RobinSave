"""Run 7: bring the chip labeller closer to the CPU, money moments first.

    python tools/hailo_prompt_probe2.py

All ways use section 6's D (hand-written ChatML, the prefix read once with max_generated_tokens=0 and saved, stop tokens
plus <|im_start|> and a newline). Examples and Chinese labels come from tools/hailo_extra_shots.json.
  D0  section 6's D again (the baseline)
  F   Chinese labels: system_zh, the examples' labels mapped with zh_labels, replies mapped back before decide()
  K   D plus the 17 extra examples (the original last example stays last); prefix tokens recorded against the 1024 margin
  FK  F and K together
  G   Qwen2-1.5B-Instruct.hef (downloaded beside the others) with D0 and with the best of the four above
Ways are chosen on intent_dev.json only (all 40): most right after the rules, then most money moments caught, then
fewest false agreements, then most right by the model alone. The chip asks no YES/NO question; a second path asks the
host's llama.cpp Qwen (backends.cpu) when the chip labels a reply COMPLY. holdout #2 and #3 run once, at the end, with
the best way, along both paths, next to section 6's D and the CPU. Writes evaluation/results/hailo_prompt_probe2.json.
backends/ is not changed; the chip is released normally at the end.
"""
import hashlib
import json
import re
import time
import traceback

from hailo_harness import HEF, RES, ROOT, write
from hailo_meta import meta
from hailo_prompt_probe import Probe, chatml_prefix, chatml_turn, exact_label, facts, med

OUT = RES / 'hailo_prompt_probe2.json'
EXTRA = json.loads((ROOT / 'tools' / 'hailo_extra_shots.json').read_text(encoding='utf-8'))
ZH = EXTRA['zh_labels']
ZH_BACK = {v: k for k, v in ZH.items()}
ZH_RE = re.compile('|'.join(map(re.escape, sorted(ZH.values(), key=len, reverse=True))))
MODELS = {'qwen2.5': HEF / 'Qwen2.5-1.5B-Instruct.hef', 'qwen2': HEF / 'Qwen2-1.5B-Instruct.hef'}
PREFIX_LIMIT = 1024  # half of the 2048-token context: the test plan's margin, recorded per way
HARD_LIMIT = 1900    # a prefix past this leaves too little room for a turn and its reply
PREFILL_WAIT_MS = 180000


def styles():
    from backends.common import FEWSHOT, SYSTEM
    k_shots = list(FEWSHOT[:-1]) + [tuple(s) for s in EXTRA['shots']] + [FEWSHOT[-1]]
    zh = lambda shots: [(u, ZH[a]) for u, a in shots]  # noqa: E731
    return {'D0': {'system': SYSTEM, 'shots': list(FEWSHOT), 'zh': False},
            'F': {'system': EXTRA['system_zh'], 'shots': zh(FEWSHOT), 'zh': True},
            'K': {'system': SYSTEM, 'shots': k_shots, 'zh': False},
            'FK': {'system': EXTRA['system_zh'], 'shots': zh(k_shots), 'zh': True}}


def to_label(raw, zh):
    """A reply to one of the seven English labels: the first Chinese label when the prompt used them, else parse_label."""
    from backends.common import parse_label
    if zh:
        m = ZH_RE.search(raw or '')
        if m:
            return ZH_BACK[m.group(0)]
    return parse_label(raw)


class Chip(Probe):
    """Section 6's Probe on any LLM HEF; the LLM can be swapped on the same VDevice (one LLM on the device at a time)."""

    def __init__(self, model):
        import hailo_platform as hp
        params = hp.VDevice.create_params()
        params.group_id = 'SHARED'
        if hasattr(hp, 'HailoSchedulingAlgorithm'):
            params.scheduling_algorithm = hp.HailoSchedulingAlgorithm.ROUND_ROBIN
        self.vd = hp.VDevice(params)
        self.llm = None
        self.load(model)

    def load(self, model):
        from hailo_platform import genai
        if self.llm is not None:
            self.llm.set_stop_tokens(self.orig_stops)
            self.llm.release()
        t = time.perf_counter()
        self.llm = genai.LLM(self.vd, str(MODELS[model]))
        self.model, self.load_s = model, round(time.perf_counter() - t, 1)
        self.orig_stops = list(self.llm.get_stop_tokens())
        self.recovery = str(self.llm.get_generation_recovery_sequence())
        self.snap, self.prefill_tokens, self.stops_now, self.prefix_tokens = {}, {}, None, {}

    def prefill(self, key, prompt, chatml):
        """Section 6's prefill, but read in one go with a long wait: the streamed read gives up after 10 s per token,
        and Qwen2's HEF needs longer than that to read a 680-token prefix."""
        self.stops(chatml)
        tries = []
        for n in (0, 1):
            self.llm.clear_context()
            t = time.perf_counter()
            try:
                with self.llm.generate(prompt=prompt, temperature=0.1, seed=17, max_generated_tokens=n, do_sample=False) as g:
                    text = g.read_all(PREFILL_WAIT_MS)
                tries.append({'max_generated_tokens': n, 'generated': text, 'seconds': round(time.perf_counter() - t, 1),
                              'context_tokens': self.llm.get_context_usage_size()})
                break
            except Exception as exc:
                tries.append({'max_generated_tokens': n, 'refused': repr(exc)[:200], 'seconds': round(time.perf_counter() - t, 1)})
        self.prefill_tokens[key] = tries
        if 'refused' in tries[-1]:
            raise RuntimeError(f'prefill {key} refused with 0 and 1 tokens: {tries}')
        self.snap[key] = self.llm.save_context()

    def ask_style(self, name, style, text):
        if name not in self.snap:
            prefix = chatml_prefix(style['system'], style['shots'])
            n = len(self.llm.tokenize(prefix))
            self.prefix_tokens[name] = {'tokens': n, 'over_half_of_2048': n > PREFIX_LIMIT}
            if n > HARD_LIMIT:  # half of the context is the test plan's margin; only a prefix that leaves no room for a turn stops the way
                raise RuntimeError(f'{name}: prefix is {n} tokens, over {HARD_LIMIT}')
            self.prefill(name, prefix, True)
        self.stops(True)
        t0 = time.perf_counter()
        self.llm.load_context(self.snap[name])
        restore = time.perf_counter() - t0
        out = self.gen(chatml_turn(text), 6)
        out.update(restore_s=restore, total_s=time.perf_counter() - t0)
        return out


def run_dev(chip, name, style, items, cpu):
    from backends.common import INTENTS, decide
    from benchmark import acceptable
    labels = list(ZH.values()) if style['zh'] else INTENTS
    rows, times, ttft = [], [], []
    for it in items:
        ok = acceptable(it)
        o = chip.ask_style(name, style, it['text'])
        label = to_label(o['raw'], style['zh'])
        final, _ = decide(it['text'], label, None)
        t = time.perf_counter()
        final_cpu, _ = decide(it['text'], label, cpu.confirm_comply)
        rows.append({'id': it['id'], 'text': it['text'], 'expected': ok, 'raw': o['raw'], 'label': label, 'final': final,
                     'final_cpu_confirm': final_cpu, 'cpu_confirm_s': time.perf_counter() - t,
                     'one_label_then_stop': exact_label(o['raw'], labels)[1]})
        times.append(o['total_s'])
        if o['ttft_s'] is not None:
            ttft.append(o['ttft_s'])
    money = [r for r in rows if r['expected'] == ['COMPLY']]
    not_comply = [r for r in rows if 'COMPLY' not in r['expected']]
    return {'n': len(rows), 'model_right': sum(r['label'] in r['expected'] for r in rows),
            'with_rules_right': sum(r['final'] in r['expected'] for r in rows),
            'money_caught_model': sum(r['label'] == 'COMPLY' for r in money),
            'money_caught_with_rules': sum(r['final'] == 'COMPLY' for r in money), 'money_items': len(money),
            'false_agree_model': sum(r['label'] == 'COMPLY' for r in not_comply),
            'false_agree_with_rules': sum(r['final'] == 'COMPLY' for r in not_comply),
            'with_cpu_confirm_right': sum(r['final_cpu_confirm'] in r['expected'] for r in rows),
            'money_caught_with_cpu_confirm': sum(r['final_cpu_confirm'] == 'COMPLY' for r in money),
            'false_agree_with_cpu_confirm': sum(r['final_cpu_confirm'] == 'COMPLY' for r in not_comply),
            'one_label_then_stop': sum(r['one_label_then_stop'] for r in rows),
            'median_s': med(times), 'ttft_median_s': med(ttft), 'raw_examples': [r['raw'] for r in rows[:5]],
            'misses_with_rules': [{'id': r['id'], 'text': r['text'][:24], 'expected': r['expected'], 'got': r['final'], 'raw': r['raw'][:30]}
                                  for r in rows if r['final'] not in r['expected']]}


def rank_key(r):
    return (-r['with_rules_right'], -r['money_caught_with_rules'], r['false_agree_with_rules'], -r['model_right'])


def holdout(chip, name, style, items, cpu):
    from backends.common import decide
    from benchmark import acceptable, score
    rows = {'labeller_rules': [], 'labeller_rules_cpu_confirm': []}
    calls = []

    def cpu_confirm(text):
        calls.append(text)
        return cpu.confirm_comply(text)
    for it in items:
        ok = acceptable(it)
        t0 = time.perf_counter()
        label = to_label(chip.ask_style(name, style, it['text'])['raw'], style['zh'])
        t_label = time.perf_counter() - t0
        for path, confirm in (('labeller_rules', None), ('labeller_rules_cpu_confirm', cpu_confirm)):
            t1 = time.perf_counter()
            final, guarded = decide(it['text'], label, confirm)
            rows[path].append({'variant': path, 'id': it['id'], 'lang': it['lang'], 'text': it['text'], 'expected': '|'.join(ok),
                               'raw_model': label, 'guard': final if guarded else '', 'final': final, 'raw_correct': label in ok,
                               'final_correct': final in ok, 'latency_ms': round((t_label + time.perf_counter() - t1) * 1000, 1)})
    out = {}
    for path, rs in rows.items():
        s = score(rs)
        missed = [r['id'] for r in rs if 'COMPLY' in r['expected'].split('|') and r['final'] != 'COMPLY']
        out[path] = {k: s[k] for k in ('n', 'final_correct', 'raw_model_correct', 'money_moment_recall', 'false_rewinds',
                                       'false_rewind_ids', 'per_class', 'latency', 'errors')}
        out[path]['money_moment_misses_incl_mixed'] = len(missed)
    out['cpu_confirm_calls'] = len(calls)
    return out


def main():
    import benchmark
    from backends.cpu import CpuBackend
    dev = benchmark.DEV  # all 40
    report = {'meta': meta(), 'dev_items': len(dev), 'rule': 'ways chosen on intent_dev.json only; holdout #2/#3 run once at the end',
              'rank_order': 'with_rules_right, then money_caught_with_rules, then fewest false_agree_with_rules, then model_right',
              'dev': {}, 'errors': []}
    write(OUT, report)
    qwen2 = MODELS['qwen2']
    if qwen2.exists():
        sha = hashlib.sha256()
        with qwen2.open('rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                sha.update(block)
        report['qwen2_hef'] = {'url': 'https://dev-public.hailo.ai/v5.3.0/blob/Qwen2-1.5B-Instruct.hef', 'bytes': qwen2.stat().st_size,
                               'sha256': sha.hexdigest()}
    t = time.perf_counter()
    cpu = CpuBackend(threads=2, stt=False)
    report['cpu_confirm'] = {'load_s': round(time.perf_counter() - t, 1), 'what': 'backends.cpu CpuBackend(threads=2).confirm_comply (llama.cpp Q4_K_M)'}
    st = styles()
    chip = None
    try:
        chip = Chip('qwen2.5')
        report['models'] = {'qwen2.5': {'load_s': chip.load_s, 'stop_tokens': chip.orig_stops}}
        for name in ('D0', 'F', 'K', 'FK'):
            try:
                report['dev'][f'qwen2.5/{name}'] = run_dev(chip, name, st[name], dev, cpu)
            except Exception as exc:
                report['dev'][f'qwen2.5/{name}'] = {'error': repr(exc)[:300], 'trace': traceback.format_exc()[-800:]}
            r = report['dev'][f'qwen2.5/{name}']
            print(f'qwen2.5/{name}', 'model', r.get('model_right'), 'rules', r.get('with_rules_right'), 'money', r.get('money_caught_with_rules'),
                  '/', r.get('money_items'), 'false agree', r.get('false_agree_with_rules'), flush=True)
            write(OUT, report)
        report['models']['qwen2.5'].update(prefix_tokens=chip.prefix_tokens, prefills=chip.prefill_tokens)
        ok25 = [n for n in ('D0', 'F', 'K', 'FK') if 'model_right' in report['dev'][f'qwen2.5/{n}']]
        best25 = min(ok25, key=lambda n: rank_key(report['dev'][f'qwen2.5/{n}']))
        report['best_on_qwen2.5'] = best25
        if qwen2.exists():
            chip.load('qwen2')
            f = facts(chip, dev[0]['text'])  # Qwen2's own template: is it the same ChatML?
            report['models']['qwen2'] = {'load_s': chip.load_s, 'stop_tokens': chip.orig_stops, 'recovery': chip.recovery,
                                         'max_context_capacity': f.get('max_context_capacity'),
                                         'template_vs_chatml': f.get('template_vs_chatml'), 'template_render_error': f.get('template_render_error'),
                                         'prompt_template': f.get('prompt_template')}
            write(OUT, report)
            if not (f.get('template_vs_chatml') or {}).get('identical'):
                report['errors'].append({'where': 'qwen2', 'error': 'template differs from the hand-written ChatML: G not run, write it by its template'})
            else:
                for name in dict.fromkeys(('D0', best25)):
                    try:
                        report['dev'][f'qwen2/{name}'] = run_dev(chip, name, st[name], dev, cpu)
                    except Exception as exc:
                        report['dev'][f'qwen2/{name}'] = {'error': repr(exc)[:300], 'trace': traceback.format_exc()[-800:]}
                    r = report['dev'][f'qwen2/{name}']
                    print(f'qwen2/{name}', 'model', r.get('model_right'), 'rules', r.get('with_rules_right'), 'money', r.get('money_caught_with_rules'),
                          '/', r.get('money_items'), 'false agree', r.get('false_agree_with_rules'), flush=True)
                    write(OUT, report)
                report['models']['qwen2'].update(prefix_tokens=chip.prefix_tokens, prefills=chip.prefill_tokens)
        else:
            report['errors'].append({'where': 'qwen2', 'error': 'Qwen2-1.5B-Instruct.hef missing: G not run'})
        done = {k: v for k, v in report['dev'].items() if 'model_right' in v}
        best = min(done, key=lambda k: rank_key(done[k]))
        report['best_on_dev'] = best
        report['dev_ranking'] = sorted(done, key=lambda k: rank_key(done[k]))
        write(OUT, report)
        model, name = best.split('/')
        if chip.model != model:
            chip.load(model)
        report['holdout'] = {'way': best}
        for set_name, items in (('holdout2', benchmark.HOLD2), ('holdout3', benchmark.HOLD3)):
            report['holdout'][set_name] = holdout(chip, name, st[name], items, cpu)
            for path in ('labeller_rules', 'labeller_rules_cpu_confirm'):
                h = report['holdout'][set_name][path]
                print('holdout', best, set_name, path, h['final_correct'], '/', h['n'], 'money', h['money_moment_recall'],
                      'false', h['false_rewinds'], flush=True)
            write(OUT, report)
    except Exception as exc:
        report['errors'].append({'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1200:]})
    finally:
        if chip is not None:
            t = time.perf_counter()
            chip.release()
            report['release_s'] = round(time.perf_counter() - t, 1)
        try:  # section 6's D and the CPU on the same items, for the table
            p6 = json.loads((RES / 'hailo_prompt_probe.json').read_text(encoding='utf-8'))
            keep = ('final_correct', 'n', 'raw_model_correct', 'money_moment_recall', 'false_rewinds')
            report['compare'] = {
                'section6_D_labeller_rules': {s: {k: p6['holdout']['D'][s]['unconstrained'][k] for k in keep} for s in ('holdout2', 'holdout3')},
                'cpu_same_host_labeller_rules': {s: {k: p6['compare_4_3']['cpu_same_host'][s]['unconstrained'][k] for k in keep} for s in ('holdout2', 'holdout3')},
                'cpu_same_host_deployed_cpu_confirm': {s: {k: p6['compare_4_3']['cpu_same_host'][s]['selfcheck'][k] for k in keep} for s in ('holdout2', 'holdout3')}}
        except Exception as exc:
            report['errors'].append({'where': 'compare', 'error': repr(exc)[:200]})
        write(OUT, report)
        print('Wrote', OUT, flush=True)


def main_only_g():
    """G again after its prefill timed out in the first run: Qwen2 only, dev only. holdout stays as it was (run once)."""
    import benchmark
    from backends.cpu import CpuBackend
    report = json.loads(OUT.read_text(encoding='utf-8'))
    best25 = report['best_on_qwen2.5']
    g = report['g_rerun'] = {'meta': meta(), 'why': 'first run: the prefill hit the streamed read\'s 10 s per-token wait (HailoRTTimeout) with 0 and 1 tokens',
                             'change': f'prefill read in one go, waiting up to {PREFILL_WAIT_MS // 1000} s; everything else as the first run',
                             'holdout': 'not run again: holdout #2/#3 run once, with the best way of the first run'}
    write(OUT, report)
    cpu = CpuBackend(threads=2, stt=False)
    st = styles()
    chip = None
    try:
        chip = Chip('qwen2')
        g['load_s'] = chip.load_s
        for name in dict.fromkeys(('D0', best25)):
            try:
                report['dev'][f'qwen2/{name}'] = run_dev(chip, name, st[name], benchmark.DEV, cpu)
            except Exception as exc:
                report['dev'][f'qwen2/{name}'] = {'error': repr(exc)[:400], 'trace': traceback.format_exc()[-800:]}
            r = report['dev'][f'qwen2/{name}']
            print(f'qwen2/{name}', 'model', r.get('model_right'), 'rules', r.get('with_rules_right'), 'money', r.get('money_caught_with_rules'),
                  '/', r.get('money_items'), 'false agree', r.get('false_agree_with_rules'), 'median', r.get('median_s'), flush=True)
            write(OUT, report)
        report['models']['qwen2'].update(prefix_tokens=chip.prefix_tokens, prefills_rerun=chip.prefill_tokens)
        done = {k: v for k, v in report['dev'].items() if 'model_right' in v}
        g['dev_ranking_with_g'] = sorted(done, key=lambda k: rank_key(done[k]))
    except Exception as exc:
        g['error'] = {'error': repr(exc)[:300], 'trace': traceback.format_exc()[-1200:]}
    finally:
        if chip is not None:
            t = time.perf_counter()
            chip.release()
            g['release_s'] = round(time.perf_counter() - t, 1)
        write(OUT, report)
        print('Wrote', OUT, flush=True)


if __name__ == '__main__':
    import sys
    main_only_g() if '--only-g' in sys.argv else main()
