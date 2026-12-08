"""Trial-kit saving (/api/trial/save): off unless --save-dir, strict file names, nothing written outside the folder.
Run: python tests/test_trial_save.py
"""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server  # noqa: E402


class TrialSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        server.Handler.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        server.Handler.save_dir = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        server.Handler.save_dir = self.root / '要傳回的資料'  # a folder name that is not ASCII, as the trial kit's is

    def tearDown(self):
        server.Handler.save_dir = None
        self.tmp.cleanup()

    def post(self, name, body):
        c = http.client.HTTPConnection('127.0.0.1', server.Handler.port, timeout=10)
        c.request('POST', '/api/trial/save', body=body, headers={'X-File-Name': name, 'Content-Type': 'application/octet-stream'})
        r = c.getresponse()
        out = (r.status, json.loads(r.read() or b'{}'))
        c.close()
        return out

    def test_off_by_default(self):
        server.Handler.save_dir = None
        status, _ = self.post('voice_A_p1_20261123_1930.webm', b'x')
        self.assertEqual(status, 503)

    def test_saves_recording_and_csv(self):
        for name, body in (('voice_A_p1_20261123_1930.webm', b'\x1aE\xdf\xa3audio'),
                           ('senior_voice_check_20261123_1930.csv', 'code,text_base\nA,"你是誰"\n'.encode('utf-8')),
                           ('room_check_20261123_1931.csv', b'check\n1\n')):
            status, out = self.post(name, body)
            self.assertEqual((status, out.get('saved')), (200, name))
            self.assertEqual((server.Handler.save_dir / name).read_bytes(), body)

    def test_rejects_bad_names(self):
        for name in ('../voice_A.webm', 'voice_A/../../x.webm', '..\\voice_A.webm', 'evil.exe', 'notes.txt',
                     'voice_A_p1.webm.exe', 'voice_A p1.webm', '', 'C:voice_A.webm', 'other_A.csv'):
            status, _ = self.post(name, b'x')
            self.assertEqual(status, 400, name)
        written = [p for p in self.root.rglob('*') if p.is_file()]
        self.assertEqual(written, [])

    def test_csv_size_cap(self):
        status, _ = self.post('senior_voice_check_big.csv', b'a' * (512 * 1024 + 1))
        self.assertEqual(status, 413)

    def test_health_reports_saving(self):
        c = http.client.HTTPConnection('127.0.0.1', server.Handler.port, timeout=10)
        c.request('GET', '/api/health')
        health = json.loads(c.getresponse().read())
        c.close()
        self.assertTrue(health['save_dir'])


if __name__ == '__main__':
    unittest.main()
