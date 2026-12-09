"""docs/FACTS.md must match the result files, and the public pages must quote it, so headline numbers cannot drift.

The public pages are README.md, docs/MEASUREMENTS.md and docs/MODELS.md (the README links to the other two).

The table between <!-- facts:begin --> and <!-- facts:end --> has the columns
id | value | shown | what | conditions | file | key | date
* value: JSON (a number, a "string" or a list), compared exactly with the result file at key.
* key: JSON keys and list indexes, split by '/'.
* shown: optional; the text the public pages use. It must appear in at least one of them, and its first number must round to value
  read as-is, as a percentage (x100) or as milliseconds (x1000).
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACTS = ROOT / 'docs' / 'FACTS.md'
README = ROOT / 'README.md'
# the pages a reader is sent to for numbers; paths in them are relative to their own folder
PAGES = [README, ROOT / 'docs' / 'MEASUREMENTS.md', ROOT / 'docs' / 'MODELS.md']
LINKED = PAGES + [ROOT / 'docs' / 'SETUP_UGEN300_WINDOWS.md']
# files and folders that stay out of the public copy: no public page may point at them
NOT_PUBLIC = ['judge_d_', 'judge_stage_check', 'online_trial/', 'submission/']
# our working notes have Chinese file names and stay out too: no public page may name a file like that
CJK_FILE = re.compile(r'[^\s`()\[\]|"\']*[一-鿿][^\s`()\[\]|"\']*\.(?:md|json|txt|csv|docx|pdf|jpg|png)\b')
COLUMNS = ['id', 'value', 'shown', 'what', 'conditions', 'file', 'key', 'date']
# Sentences from older READMEs that are no longer true (docs/FACTS.md): they must not come back.
STALE = ['still to be repeated', 'detector (opt-in)', 'all rights reserved', 'counts cards nonstop', 'without losing a turn', 'Turns lost', 'no turn is lost', 'no turn was lost',
         '0.66 counts', '11 counts a second', "kit's Intel N150 box", '12.7 hours, 2,961 turns with speech',
         # outdated after 2026-12-03 (card detector and Dolphin-base on the chip, second host, 8-hour run)
         'compile is in progress', 'no chip numbers', 'output is almost empty', 'So Dolphin stays on the CPU',
         'No other host was measured', 'has run 30 minutes, not a night', 'overnight run of the stage']


def _cell(text):
    text = text.strip()
    if len(text) >= 2 and text.startswith('`') and text.endswith('`'):
        text = text[1:-1]
    return text


def _split_row(line):
    # cells never contain '|' inside the facts block
    return [c for c in line.strip().strip('|').split('|')]


def load_facts():
    text = FACTS.read_text(encoding='utf-8')
    m = re.search(r'<!-- facts:begin -->(.*?)<!-- facts:end -->', text, re.S)
    if not m:
        raise AssertionError('docs/FACTS.md has no facts:begin / facts:end block')
    rows = [ln for ln in m.group(1).splitlines() if ln.strip().startswith('|')]
    header = [_cell(c) for c in _split_row(rows[0])]
    if header != COLUMNS:
        raise AssertionError(f'unexpected FACTS columns: {header}')
    facts = []
    for ln in rows[2:]:  # skip the header and the |---| line
        cells = _split_row(ln)
        if len(cells) != len(COLUMNS):
            raise AssertionError(f'row has {len(cells)} cells, want {len(COLUMNS)}: {ln[:80]}')
        facts.append(dict(zip(COLUMNS, (_cell(c) for c in cells))))
    return facts


def lookup(data, key):
    for part in key.split('/'):
        if isinstance(data, list):
            data = data[int(part)]
        else:
            data = data[part]
    return data


def _first_number(text):
    m = re.search(r'-?\d[\d,]*(?:\.\d+)?', text)
    if not m:
        return None, 0
    s = m.group(0).replace(',', '')
    return float(s), (len(s.split('.')[1]) if '.' in s else 0)


def shown_matches(shown, value):
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:  # "20/23" may be written "20 of 23"
            return shown in (value, re.sub(r'(\d)/(\d)', r'\1 of \2', value))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    num, decimals = _first_number(shown)
    if num is None:
        return False
    tol = 0.5 * 10 ** -decimals + 1e-9
    return any(abs(num - value * scale) <= tol for scale in (1, 100, 1000))


class FactsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = load_facts()
        cls.readme = README.read_text(encoding='utf-8')
        cls.pages = {p: p.read_text(encoding='utf-8') for p in LINKED}
        cls.public_text = '\n'.join(cls.pages[p] for p in PAGES)

    def test_table_is_there(self):
        self.assertGreater(len(self.facts), 50)
        ids = [f['id'] for f in self.facts]
        self.assertEqual(len(ids), len(set(ids)), 'duplicate ids in docs/FACTS.md')

    def test_values_match_result_files(self):
        cache = {}
        for f in self.facts:
            with self.subTest(fact=f['id']):
                path = ROOT / f['file']
                self.assertTrue(path.exists(), f"{f['file']} is missing")
                if path not in cache:
                    cache[path] = json.loads(path.read_text(encoding='utf-8-sig'))  # some tools write a BOM
                try:
                    got = lookup(cache[path], f['key'])
                except (KeyError, IndexError, ValueError, TypeError) as exc:
                    self.fail(f"{f['file']} has no key {f['key']!r} ({exc!r})")
                want = json.loads(f['value'])
                self.assertEqual(got, want, f"{f['id']}: FACTS says {want!r}, {f['file']} says {got!r}")

    def test_readme_quotes_the_facts(self):
        for f in self.facts:
            if not f['shown']:
                continue
            with self.subTest(fact=f['id']):
                self.assertIn(f['shown'], self.public_text, f"no public page shows {f['shown']!r} ({f['id']})")
                self.assertTrue(shown_matches(f['shown'], json.loads(f['value'])),
                                f"{f['id']}: shown {f['shown']!r} does not round to {f['value']}")

    def test_readme_has_no_stale_claims(self):
        for phrase in STALE:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, self.public_text)

    def test_public_page_links_exist(self):
        for page, text in self.pages.items():
            for rel in sorted(set(re.findall(r'\]\(([^)\s#]+)', text))):
                if re.match(r'[a-z]+://', rel):
                    continue
                with self.subTest(page=page.name, link=rel):
                    self.assertTrue((page.parent / rel).exists(), f'{page.name} links to a missing file: {rel}')

    def test_public_pages_do_not_point_at_private_files(self):
        for page, text in self.pages.items():
            for name in NOT_PUBLIC:
                with self.subTest(page=page.name, name=name):
                    self.assertNotIn(name, text)
            with self.subTest(page=page.name, name='a file with a Chinese name'):
                self.assertEqual(CJK_FILE.findall(text), [])

    def test_readme_first_screen_is_short(self):
        # a judge reads the top in half a minute: what it is, what runs on the stick, the proof, how to run it.
        # 330 since 12-05 (it was 300): the table got the column of what the product runs without the stick, a
        # MEASURED tag, and a line under the screenshot saying its figures are one call's, not the table's.
        # 340 since 12-10: a one-line description under the title, so the first line says what it is and for whom
        top = self.readme.split('\n## ')[0]
        self.assertLessEqual(len(top.split()), 340, 'the README first screen grew past about 340 words (markup included)')
        self.assertIn('MEASURED', top)
        self.assertIn('UGen300', top)
        self.assertIn('python server.py', top)

    def test_host_note_template_is_current(self):
        meta = (ROOT / 'tools' / 'hailo_meta.py').read_text(encoding='utf-8')
        self.assertNotIn('weaker than', meta)
        for script in ('hailo_overnight.py', 'hailo_overnight_c.py'):
            with self.subTest(script=script):
                self.assertNotIn('N150 box', (ROOT / 'tools' / script).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
