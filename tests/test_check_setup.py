"""tools/check_setup.py: a pack that is there is checked file by file; split files are hashed joined."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import check_setup  # noqa: E402


class CheckSetupTest(unittest.TestCase):
    def test_absent_pack_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(check_setup.main(['--packs', d, '--no-runtime']), 0)

    def test_split_file_is_hashed_joined_and_a_wrong_file_fails(self):
        with tempfile.TemporaryDirectory() as d:
            card = Path(d) / 'card_v2'
            card.mkdir()
            (card / 'card_yolox_tiny_640.hef.part00').write_bytes(b'abc')
            (card / 'card_yolox_tiny_640.hef.part01').write_bytes(b'def')
            (card / 'card_yolox_tiny_640.onnx').write_bytes(b'xyz')
            want = {'card_yolox_tiny_640.hef': hashlib.sha256(b'abcdef').hexdigest(),
                    'card_yolox_tiny_640.onnx': hashlib.sha256(b'xyz').hexdigest()}
            with mock.patch.dict(check_setup.MEASURED, {'card_v2': want}):
                self.assertEqual(check_setup.check_pack(Path(d), 'card_v2')[0], 'ok')
                (card / 'card_yolox_tiny_640.onnx').write_bytes(b'changed')
                state, lines = check_setup.check_pack(Path(d), 'card_v2')
            self.assertEqual(state, 'bad')
            self.assertTrue(any('DIFFERS' in x for x in lines))

    def test_missing_file_in_a_present_pack_fails(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dolphin_base_q2').mkdir()
            self.assertEqual(check_setup.main(['--packs', d, '--no-runtime']), 1)


if __name__ == '__main__':
    unittest.main()
