"""tools/pack_release_assets.py on stand-in pack folders (no real model files).
Run: python -m unittest tests.test_pack_release_assets
"""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import pack_release_assets as tool  # noqa: E402


class PackReleaseAssets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src, self.out = Path(self.tmp.name) / 'planb_hef', Path(self.tmp.name) / 'release_assets'
        self.said = []

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, pack, files):
        d = self.src / pack
        d.mkdir(parents=True)
        for name, data in files.items():
            (d / name).write_bytes(data)

    def test_a_pack_unzips_into_planb_hef_with_its_attribution(self):
        self.make('card_v2', {'card_yolox_tiny_640.hef': b'hef', 'card_yolox_tiny_640.onnx': b'onnx'})
        dest, digest = tool.pack_one('card_v2', self.src, self.out, say=self.said.append)
        self.assertEqual(dest.name, 'robinsave_card_v2.zip')
        self.assertEqual(digest, tool.sha256(dest))
        with zipfile.ZipFile(dest) as z:
            self.assertEqual(sorted(z.namelist()), ['card_v2/ATTRIBUTION.txt', 'card_v2/card_v2_training_sources.csv',
                                                    'card_v2/card_yolox_tiny_640.hef', 'card_v2/card_yolox_tiny_640.onnx'])
        self.assertTrue(any('DIFFERS from the measured file' in s for s in self.said))   # stand-in bytes are not the measured HEF

    def test_a_missing_folder_or_file_is_skipped_with_a_message(self):
        self.assertIsNone(tool.pack_one('dolphin_base_q2', self.src, self.out, say=self.said.append))
        self.make('dolphin_base_q2', {'pack.json': b'{}', 'tokens.txt': b'a 0'})
        self.assertIsNone(tool.pack_one('dolphin_base_q2', self.src, self.out, say=self.said.append))
        self.assertIn('missing dolphin.hef', self.said[-1])
        self.assertFalse(self.out.exists())

    def test_parts_count_as_the_file_and_are_not_zipped_twice(self):
        self.make('dolphin_base_q2', {'pack.json': b'{}', 'tokens.txt': b'a 0', 'dolphin.hef.part00': b'ab', 'dolphin.hef.part01': b'cd'})
        dest, _ = tool.pack_one('dolphin_base_q2', self.src, self.out, say=self.said.append)
        import hashlib
        self.assertIn('  dolphin.hef: ' + hashlib.sha256(b'abcd').hexdigest(), '\n'.join(self.said))   # parts hashed joined
        (self.src / 'dolphin_base_q2' / 'dolphin.hef').write_bytes(b'abcd')   # joined on first load, parts kept
        dest, _ = tool.pack_one('dolphin_base_q2', self.src, self.out, say=self.said.append)
        with zipfile.ZipFile(dest) as z:
            self.assertNotIn('dolphin_base_q2/dolphin.hef.part00', z.namelist())
            self.assertIn('dolphin_base_q2/dolphin.hef', z.namelist())


if __name__ == '__main__':
    unittest.main()
