"""tools/team_card_photos.py without photos or models: the answer sheet's baseline photos, the static boxes passed to
room.assign as RoomCounter.baseline() would, and adding up result files. Finders, people and photos are fakes.
Run: python tests/test_team_card_photos.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import team_card_photos as T  # noqa: E402

PERSON = [100.0, 200.0, 300.0, 700.0, 0.9]


def blob(colour, cx, cy, w=60.0, h=85.0):
    return (colour, cx, cy, w, h, w * h)


HELD = blob('green', 200, 160)          # held up above the shoulder line
SHELF = blob('red', 700, 100)           # a red box on a shelf, nobody near it (the 12-05 IMG_7377 case)


class Fakes:
    """load(name) -> name; every photo has one person; each arm answers from its own table."""

    def __init__(self, tables):
        self.tables, self.loaded, self.static_seen = tables, [], []

    def load(self, name):
        self.loaded.append(name)
        return name

    def people(self, img):
        return [PERSON]

    def arms(self):
        return {arm: (lambda img, t=t: list(t[img])) for arm, t in self.tables.items()}

    def assign(self, people, blobs, static):
        self.static_seen.append(static)
        static = static or []
        counts = {c: 0 for c in T.COLOURS}
        for b in blobs:
            if not any(s[0] == b[0] and s[1:3] == b[1:3] for s in static):
                counts[b[0]] += 1
        return counts


class Baselines(unittest.TestCase):
    def test_marked_photo_and_baseline_of(self):
        of, base = T.baselines({'a': {'baseline': True}, 'b': {'green': 1, 'baseline_of': 'a'}, 'c': {'red': 1}})
        self.assertEqual((of, base), ({'b': 'a'}, {'a'}))

    def test_group_first_photo_is_the_baseline(self):
        photos = {'r1': {'group': 'room1'}, 'v1': {'group': 'room1', 'green': 1}, 'v2': {'group': 'room1', 'red': 1},
                  'r2': {'group': 'room2'}, 'v3': {'group': 'room2'}}
        of, base = T.baselines(photos)
        self.assertEqual(base, {'r1', 'r2'})
        self.assertEqual(of, {'v1': 'r1', 'v2': 'r1', 'v3': 'r2'})

    def test_no_baseline_info(self):
        self.assertEqual(T.baselines({'a': {'green': 1}, 'b': {}}), ({}, set()))

    def test_unknown_baseline_photo_is_an_error(self):
        with self.assertRaises(ValueError):
            T.baselines({'b': {'baseline_of': 'nope'}})


class Evaluate(unittest.TestCase):
    PHOTOS = {'empty.jpg': {'baseline': True, 'test': 'baseline'},
              'vote.jpg': {'green': 1, 'test': 'vote', 'baseline_of': 'empty.jpg'},
              'alone.jpg': {'green': 1, 'test': 'vote'}}
    # v1 and v2 see different things, and each arm's baseline comes from its own finder
    TABLES = {'v1': {'empty.jpg': [SHELF], 'vote.jpg': [HELD, SHELF], 'alone.jpg': [HELD, SHELF]},
              'v2': {'empty.jpg': [], 'vote.jpg': [HELD, SHELF], 'alone.jpg': [HELD]}}

    def run_it(self, use_baseline):
        f = Fakes(self.TABLES)
        rows = T.evaluate(self.PHOTOS, f.load, f.people, f.arms(), f.assign, use_baseline=use_baseline, say=lambda *x: None)
        return f, {r['photo']: r for r in rows}

    def test_without_the_flag_nothing_changes(self):
        f, rows = self.run_it(False)
        self.assertEqual(sorted(rows), ['alone.jpg', 'empty.jpg', 'vote.jpg'])   # the baseline photo is just a photo
        self.assertEqual(f.static_seen, [None] * 6)
        self.assertEqual(rows['vote.jpg']['v1'], {'red': 1, 'yellow': 0, 'green': 1})
        self.assertNotIn('baseline_photo', rows['vote.jpg'])

    def test_baseline_photo_gives_each_arm_its_static_boxes(self):
        f, rows = self.run_it(True)
        self.assertEqual(sorted(rows), ['alone.jpg', 'vote.jpg'])   # the baseline photo is not scored
        vote = rows['vote.jpg']
        self.assertEqual(vote['baseline_photo'], 'empty.jpg')
        self.assertEqual(vote['v1'], {'red': 0, 'yellow': 0, 'green': 1})          # the shelf box was there before
        self.assertTrue(vote['v1_ok'])
        self.assertEqual((vote['v1_static_patches'], vote['v2_static_patches']), (1, 0))
        self.assertEqual(vote['v2'], {'red': 1, 'yellow': 0, 'green': 1})          # v2 did not see it before: still extra
        self.assertEqual(vote['v1_seen_anywhere'], {'red': 1, 'yellow': 0, 'green': 1})
        alone = rows['alone.jpg']
        self.assertIsNone(alone['baseline_photo'])
        self.assertNotIn('v1_static_patches', alone)
        # vote.jpg got static lists from its baseline, alone.jpg got none
        self.assertEqual(f.static_seen, [[SHELF], [], None, None])
        self.assertEqual(f.loaded.count('empty.jpg'), 2)   # read once per arm, not once per vote photo

    @needs.installed('numpy')
    def test_with_the_product_rules(self):
        from backends import room
        f = Fakes(self.TABLES)
        rows = T.evaluate(self.PHOTOS, f.load, f.people, f.arms(), room.assign, use_baseline=True, say=lambda *x: None)
        vote = {r['photo']: r for r in rows}['vote.jpg']
        self.assertEqual(vote['v1'], {'red': 0, 'yellow': 0, 'green': 1})   # room.drop_static removed the shelf box
        self.assertEqual(vote['v2'], {'red': 1, 'yellow': 0, 'green': 1})   # with a baseline, a card off any body counts


class UnclearAndMajority(unittest.TestCase):
    def test_an_unclear_photo_is_not_counted_or_scored(self):
        photos = {'clear.jpg': {'green': 1, 'test': 'vote'},
                  'moving.jpg': {'unclear': True, 'reason': 'a card on its way up or down', 'test': 'vote'}}
        f = Fakes({'v2': {'clear.jpg': [HELD], 'moving.jpg': [HELD]}})
        rows = T.evaluate(photos, f.load, f.people, f.arms(), f.assign, say=lambda *x: None)
        self.assertEqual([r['photo'] for r in rows], ['clear.jpg'])
        self.assertEqual(f.loaded, ['clear.jpg'])                      # the unclear photo is not even read
        self.assertEqual(T.unclear(photos), {'moving.jpg': 'a card on its way up or down'})
        self.assertEqual(T.summarise(rows, ['v2'])['v2']['all']['photos'], 1)

    def test_majority_leaves_ties_out_and_a_tied_count_is_a_miss(self):
        def row(truth, got):
            full = lambda d: {c: d.get(c, 0) for c in T.COLOURS}
            return {'truth': full(truth), 'v2': full(got), 'v2_ok': full(truth) == full(got)}
        rows = [row({'red': 2, 'green': 1}, {'red': 2, 'green': 1}),    # clear majority, counted right
                row({'red': 2, 'green': 1}, {'red': 1, 'green': 1}),    # the count is a tie: a miss
                row({'yellow': 1}, {'yellow': 1}),                      # one card is a majority
                row({'red': 1, 'yellow': 1, 'green': 1}, {'red': 1}),   # a tie in the truth: left out
                row({}, {})]                                            # no card: left out
        got = T.score('v2', rows)
        self.assertEqual((got['photos_with_a_clear_majority'], got['majority_right']), (3, 2))
        self.assertEqual((got['photos'], got['exact'], got['cards_held'], got['cards_counted_right']), (5, 3, 10, 7))


class Marked(unittest.TestCase):
    @needs.installed('numpy', 'cv2')
    def test_a_marked_copy_is_written_into_a_folder_with_a_non_ascii_name(self):
        import tempfile
        import numpy as np
        row = {'v1': {c: 0 for c in T.COLOURS}, 'v2': {'red': 0, 'yellow': 0, 'green': 1}}
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / '照片' / 'IMG_1.JPG'
            T.mark(np.zeros((300, 400, 3), np.uint8), [PERSON], row, {'v1': [], 'v2': [HELD]}, dest)
            written = dest.with_suffix('.jpg')
            self.assertTrue(written.is_file())                         # cv2.imwrite alone writes nothing here on Windows
            self.assertEqual(written.read_bytes()[:2], bytes([0xFF, 0xD8]))    # a JPEG


class Combine(unittest.TestCase):
    def test_scores_add_up_for_shared_arms(self):
        def res(n, extra, chip=False):
            s = {'photos': n, 'exact': n - 1, 'cards_held': n, 'cards_counted_right': n - 1, 'extra_counted': extra}
            out = {'summary': {'v1': {'all': dict(s)}, 'v2': {'all': dict(s)}}}
            if chip:
                out['summary']['v2_chip'] = {'all': dict(s)}
            return out
        got = T.combine([('a', res(31, 0, chip=True)), ('b', res(27, 1))])
        self.assertEqual(sorted(got), ['v1', 'v2'])
        self.assertEqual(got['v2'], {'photos': 58, 'exact': 56, 'cards_held': 58, 'cards_counted_right': 56, 'extra_counted': 1})

    def test_files_made_before_the_majority_score_still_add_up(self):
        old = {'summary': {'v2': {'all': {'photos': 2, 'exact': 2, 'cards_held': 2, 'cards_counted_right': 2, 'extra_counted': 0}}}}
        new = {'summary': {'v2': {'all': dict(old['summary']['v2']['all'], photos_with_a_clear_majority=2, majority_right=2)}}}
        self.assertEqual(T.combine([('old', old), ('new', new)])['v2'],
                         {'photos': 4, 'exact': 4, 'cards_held': 4, 'cards_counted_right': 4, 'extra_counted': 0})


if __name__ == '__main__':
    unittest.main()
