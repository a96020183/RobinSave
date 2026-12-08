"""tools/rehearsal_log.py against a stand-in station (no server, no stick, a clock that only the test moves).

The recorder watches /api/health while a person pulls and replugs the UGen300. Since 12-05c it also checks every poll
for one answer contradicting another (the things the chip fallback changed that day and that only a stand-in chip has
run): serving / speech_on_chip / ears.on_chip while the chip is down, a dead chip process reported as 'up', a restart
flag that an old loop cleared, a health answer that waits for a loading child.
Run: python -m unittest tests.test_rehearsal_log
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import rehearsal_log as tool  # noqa: E402


def health(state='up', serving=None, restarting=None, gave_up=False, alive=True, loading=False, speech=None, ears=None,
           cards=None, recoveries=0, dead=0, pulled=0):
    """What split C answers on /api/health, cut down to what the recorder reads."""
    up = state == 'up'
    chip = {'serving': serving or ('UGen300' if up else 'host CPU'), 'speech_on_chip': up if speech is None else speech,
            'fallback': {'state': state, 'restarting': (not up) if restarting is None else restarting, 'gave_up': gave_up,
                         'recoveries': recoveries, 'last_recovery_s': None, 'primary_failed': not up,
                         'last_failure': None if up else ['21:44:13', 'ChipGone()']}}
    if up or alive is False:
        chip['process'] = {'alive': alive, 'loading': loading, 'why_dead': None if alive else 'killed'}
    return {'chip': chip, 'serving': chip['serving'], 'ears': {'on_chip': up if ears is None else ears},
            'room_cards': {'on_chip_now': (up and not loading) if cards is None else cards, 'counts_by': {}},
            'chip_watch': {'heartbeat_found_dead': dead, 'usb_scan_found_pulled': pulled},
            'dolphin': {'serving': 'UGen300' if up else 'host CPU'}, 'host_cpu_pct': 20.0, 'job_ms': {}, 'job_where': {}}


class Station:
    """A script of (seconds it lasts, health dict or an exception, seconds the answer takes); the last step stays."""

    def __init__(self, steps):
        self.steps, self.t = steps, 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def read(self):
        at, step = 0.0, self.steps[-1]
        for s in self.steps:
            at += s[0]
            if self.t < at:
                step = s
                break
        _, answer, *takes = step
        self.t += takes[0] if takes else 0.0
        if isinstance(answer, Exception):
            raise answer
        return answer


def run(steps, minutes):
    st = Station(steps)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'out.json'
        out = tool.watch(st.read, path, minutes, note='test', now=st.now, sleep=st.sleep, clock=lambda: '00:00:00', say=lambda *a: None)
        on_disk = json.loads(path.read_text(encoding='utf-8'))
    return out, on_disk


class RehearsalLog(unittest.TestCase):
    def test_a_clean_pull_is_timed_and_says_nothing_wrong(self):
        out, on_disk = run([(10, health()),
                            (20, health('unplugged', pulled=1)),
                            (10, health('restarting', pulled=1)),
                            (3, health('up', loading=True, recoveries=1, pulled=1)),
                            (5, health('up', recoveries=1, pulled=1))], minutes=1)
        self.assertEqual(out, on_disk)                                    # what it returns is what it wrote
        self.assertEqual((out['n_pulls'], out['contradictions'], out['pull_in_progress']), (1, [], None))
        p = out['pulls'][0]
        self.assertAlmostEqual(p['out_s'], 20, delta=0.6)
        self.assertAlmostEqual(p['after_replug_s'], 10, delta=0.6)         # 'up' after the replug
        self.assertAlmostEqual(p['all_models_after_replug_s'], 13, delta=0.6)   # ... and every model 3 s later
        self.assertTrue(p['cards_on_chip_now_then'])
        s = out['summary']
        self.assertEqual((s['states_seen'], s['recoveries_max'], s['usb_scan_found_pulled_max'], s['heartbeat_found_dead_max'], s['gave_up_seen']),
                         (['restarting', 'unplugged', 'up'], 1, 1, 0, False))
        self.assertEqual(s['health_answers_over_1_s'], [])
        self.assertEqual(out['note'], 'test')

    def test_ten_idle_minutes_with_no_restart(self):
        out, _ = run([(600, health())], minutes=10)
        s = out['summary']
        self.assertEqual((out['n_pulls'], out['contradictions'], s['states_seen'], s['recoveries_max'], s['heartbeat_found_dead_max']),
                         (0, [], ['up'], 0, 0))
        self.assertEqual(len(out['events']), 1)                           # one event: nothing changed in ten minutes
        self.assertGreater(s['polls'], 1000)

    def test_the_chip_is_down_and_health_still_says_ugen300(self):
        """C2: serving, speech_on_chip and ears.on_chip follow chip_state()."""
        wrong = health('restarting', serving='UGen300', speech=True, ears=True)
        out, _ = run([(5, health()), (5, wrong), (5, health())], minutes=0.3)
        kinds = sorted(c['kind'] for c in out['contradictions'])
        self.assertEqual(kinds, ['ears_on_chip', 'serving', 'speech_on_chip'])   # each said once, not once a poll
        self.assertTrue(all(c['open'] is False and 'ended_t' in c for c in out['contradictions']))
        self.assertIn('serving says UGen300 while the chip is restarting', [c['what'] for c in out['contradictions']])

    def test_a_dead_chip_process_reported_as_up(self):
        """C1: a child killed while it loads must not stay 'up'."""
        out, _ = run([(5, health()), (5, health('up', alive=False))], minutes=0.2)
        self.assertEqual([c['kind'] for c in out['contradictions']], ['process dead'])
        self.assertTrue(out['contradictions'][0]['open'])                 # still so when the run ended

    def test_a_restart_flag_that_stays_false_is_reported_a_moment_of_it_is_not(self):
        """C3: an old restart loop cleared the flag of the new one. The flag is set a moment after the failure, so a
        single poll with it false is not a finding; more than 2 s of it is. After giving up it is false by right."""
        brief, _ = run([(5, health()), (1, health('restarting', restarting=False)), (5, health('restarting'))], minutes=0.2)
        self.assertEqual(brief['contradictions'], [])
        stuck, _ = run([(5, health()), (6, health('restarting', restarting=False)), (5, health('restarting'))], minutes=0.3)
        self.assertEqual([c['kind'] for c in stuck['contradictions']], ['not restarting'])
        gave_up, _ = run([(5, health()), (8, health('unplugged', restarting=False, gave_up=True))], minutes=0.2)
        self.assertEqual(gave_up['contradictions'], [])
        self.assertTrue(gave_up['summary']['gave_up_seen'])

    def test_a_chip_that_was_given_up_on_says_gave_up_and_that_is_not_a_contradiction(self):
        """12-06: chip_state() says 'gave_up' (it said 'restarting' next to restarting: false, gave_up: true)."""
        out, _ = run([(5, health()), (8, health('gave_up', restarting=False, gave_up=True))], minutes=0.2)
        self.assertEqual(out['contradictions'], [])
        self.assertEqual((out['summary']['states_seen'], out['summary']['gave_up_seen']), (['gave_up', 'up'], True))
        # the word and the flags must agree: 'gave_up' with a restart loop running, or with gave_up false, is a finding
        for wrong in (health('gave_up', restarting=True, gave_up=True), health('gave_up', restarting=True, gave_up=False)):
            bad, _ = run([(5, health()), (5, wrong)], minutes=0.15)
            self.assertEqual([c['kind'] for c in bad['contradictions']], ['gave up'])

    def test_a_pull_after_giving_up_is_timed_from_the_replug(self):
        """Giving up ends when the stick is pulled and plugged back: 'unplugged', then 'gave_up' for a moment (the stick
        is on USB again, the retry has not started), then 'restarting', then 'up'."""
        g = dict(restarting=False, gave_up=True)
        out, _ = run([(5, health()), (5, health('gave_up', **g)), (10, health('unplugged', **g)), (2, health('gave_up', **g)),
                      (8, health('restarting')), (5, health('up', recoveries=1))], minutes=0.6)
        self.assertEqual((out['n_pulls'], out['contradictions']), (1, []))
        self.assertAlmostEqual(out['pulls'][0]['out_s'], 10, delta=0.6)
        self.assertAlmostEqual(out['pulls'][0]['after_replug_s'], 10, delta=0.6)

    def test_a_health_answer_that_waits_is_listed(self):
        """C1: until 12-05c a health poll could wait 15 s for the 'loaded' ask of a child that was still loading."""
        out, _ = run([(5, health()), (2, health('up', loading=True), 1.6), (5, health())], minutes=0.3)
        slow = out['summary']['health_answers_over_1_s']
        self.assertGreaterEqual(len(slow), 1)
        self.assertEqual(slow[0]['secs'], 1.6)
        self.assertEqual(out['summary']['health_s_max'], 1.6)
        self.assertEqual(out['contradictions'], [])

    def test_a_station_that_does_not_answer_is_counted_not_fatal(self):
        out, _ = run([(3, OSError('refused')), (5, health())], minutes=0.2)
        self.assertGreaterEqual(out['poll_errors'], 5)
        self.assertEqual(out['summary']['states_seen'], ['up'])

    def test_the_health_answers_recorded_on_the_notebook_still_read(self):
        """Files written before 12-05c have no speech_on_chip / ears.on_chip: the new fields are None, nothing is 'wrong'."""
        res = ROOT / 'evaluation' / 'results'
        want = {'judge_stage_health_1_plugged_ux310uq.json': 'up', 'judge_stage_health_2_unplugged_ux310uq.json': 'unplugged'}
        if not all((res / name).exists() for name in want):
            self.skipTest('the two recorded health files are not in this copy')
        for name, state in want.items():
            s = tool.snap(json.loads((res / name).read_text(encoding='utf-8-sig')))
            self.assertEqual(s['state'], state, name)
            self.assertEqual(tool.contradictions(s), [], name)
            self.assertIsNone(s['speech_on_chip'], name)
        self.assertEqual(s['serving'], 'host CPU')
        self.assertTrue(s['restarting'])

    def test_median_is_the_mean_of_the_two_middle_values_for_an_even_count(self):
        self.assertIsNone(tool.median([]))
        self.assertEqual(tool.median([3.0]), 3.0)
        self.assertEqual(tool.median([9.0, 1.0, 5.0]), 5.0)
        self.assertEqual(tool.median([1.0, 2.0, 4.0, 3.0]), 2.5)
        # the ten pulls of 12-04 (rehearsal_unplug_ux310uq_v6.json): the old rule took the upper middle, 10.6
        self.assertEqual(tool.median([10.6, 11.1, 12.4, 9.3, 10.0, 10.4, 9.4, 9.3, 10.9, 11.4]), 10.5)

    def test_median_of_a_stored_file_matches_its_pulls(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'rehearsal_unplug_x.json'
            src.write_text(json.dumps({'pulls': [{'after_replug_s': s} for s in (4.0, 2.0, None, 1.0, 3.0)],
                                       'after_replug_s_median': 3.0}), encoding='utf-8')
            dest, out = tool.median_of(src)
            self.assertEqual(dest.name, 'rehearsal_unplug_x_median.json')
            self.assertEqual((out['n'], out['after_replug_s_median'], out['stored_after_replug_s_median']), (4, 2.5, 3.0))
            self.assertEqual(json.loads(dest.read_text(encoding='utf-8'))['after_replug_s_median'], 2.5)

    def test_pooled_median_of_several_stored_files(self):
        with tempfile.TemporaryDirectory() as d:
            srcs = []
            for name, secs in (('a', (8.0, 2.0)), ('b', (None, 4.0, 6.0))):
                srcs.append(Path(d) / f'rehearsal_unplug_{name}.json')
                srcs[-1].write_text(json.dumps({'note': name, 'contradictions': [], 'summary': {'gave_up_seen': False},
                                               'pulls': [{'after_replug_s': s, 'all_models_after_replug_s': s and s + 3}
                                                         for s in secs]}), encoding='utf-8')
            dest, out = tool.pooled_median(srcs, Path(d) / 'pooled.json')
            self.assertEqual((out['n'], out['after_replug_s_median'], out['after_replug_s_min'], out['after_replug_s_max']),
                             (4, 5.0, 2.0, 8.0))
            self.assertEqual([f['after_replug_s'] for f in out['files']], [[8.0, 2.0], [4.0, 6.0]])
            self.assertEqual((out['all_models_after_replug_s_median'], out['contradictions'], out['gave_up_seen']), (8.0, 0, False))
            self.assertEqual(json.loads(dest.read_text(encoding='utf-8'))['n'], 4)


if __name__ == '__main__':
    unittest.main()
