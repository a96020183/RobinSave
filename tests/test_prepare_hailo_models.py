"""tools/prepare_hailo_models.py against a stand-in for Hailo's servers (no network, no HailoRT).

Hailo publishes its HEFs per HailoRT release and not for every release: with the 5.3.2 wheel installed the script used
to ask for v5.3.2 files, got 404 / 403 and stopped with a traceback. Now the default is v5.3.0 (the files we
measured), another release falls back to it file by file, and a failed download ends with a message and exit code 1.
Run: python -m unittest tests.test_prepare_hailo_models
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import prepare_hailo_models as tool  # noqa: E402


class FakeNet:
    """urllib.request's two names, answering like Hailo's servers on 2026-12-05: v5.3.0 only.
    12-06b: and like Cloudflare in front of dev-public.hailo.ai: HTTP 403 for a request that carries urllib's own
    User-Agent or none (picky=True). `agents` keeps what each request sent."""

    def __init__(self, releases=('v5.3.0',), broken=(), picky=True):
        self.releases, self.broken, self.picky, self.asked, self.fetched, self.agents = releases, broken, picky, [], [], []

    class Request:
        def __init__(self, url, method=None, headers=None):
            self.full_url, self.method, self.headers = url, method, dict(headers or {})

    def _check(self, request):
        url = request.full_url
        self.asked.append(url)
        agent = {k.lower(): v for k, v in request.headers.items()}.get('user-agent')
        self.agents.append((request.method or 'GET', agent))
        if self.picky and (not agent or agent.lower().startswith('python-urllib')):
            raise urllib.error.HTTPError(url, 403, 'Forbidden', {}, None)
        if not any('/' + v + '/' in url for v in self.releases):
            raise urllib.error.HTTPError(url, 403 if 'amazonaws' in url else 404, 'no such file', {}, None)

    def urlopen(self, request):
        self._check(request)
        body = self.body(request.full_url)
        if request.method != 'HEAD':
            self.fetched.append(request.full_url)
            if any(name in request.full_url for name in self.broken):
                raise urllib.error.URLError('connection reset')
        stream = io.BytesIO(body)

        class Reply:
            headers = {'Content-Length': str(len(body))}
            read = stream.read

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return Reply()

    @staticmethod
    def body(url):
        return ('contents of ' + url).encode()


def run(argv, net, dest):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tool.main(argv, dest=dest, net=net)
    return code, out.getvalue(), err.getvalue()


class PrepareHailoModels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name) / 'hailo'

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_default_is_the_measured_release_whatever_wheel_is_installed(self):
        net = FakeNet()
        code, out, err = run([], net, self.dest)
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(all('/v5.3.0/' in u for u in net.asked), net.asked)
        manifest = json.loads((self.dest / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(m['file'] for m in manifest), ['Whisper-Base.hef', 'yolox_tiny.hef'])   # only what split C loads
        self.assertEqual({m['hailort'] for m in manifest}, {'v5.3.0'})
        self.assertTrue(all(len(m['sha256']) == 64 and m['bytes'] > 0 for m in manifest))
        self.assertFalse(any('Whisper-Small' in u or 'Qwen' in u for u in net.asked), net.asked)

    def test_all_fetches_the_two_hefs_the_station_does_not_use_too(self):
        net = FakeNet()
        code, out, err = run(['--all'], net, self.dest)
        self.assertEqual((code, err), (0, ''))
        manifest = json.loads((self.dest / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(m['file'] for m in manifest),
                         ['Qwen2.5-1.5B-Instruct.hef', 'Whisper-Base.hef', 'Whisper-Small.hef', 'yolox_tiny.hef'])

    def test_a_release_hailo_does_not_publish_falls_back_and_says_so(self):
        net = FakeNet()
        code, out, err = run(['--hailort', '5.3.2'], net, self.dest)
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Hailo has no file for v5.3.2 (HTTP 404', out)
        self.assertIn('HTTP 403', out)                                   # the model zoo answers 403 for a missing release
        self.assertIn('Using the v5.3.0 file instead', out)
        self.assertTrue(all('/v5.3.0/' in u for u in net.fetched), net.fetched)
        manifest = json.loads((self.dest / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual({m['hailort'] for m in manifest}, {'v5.3.0'})    # the manifest names the release that was fetched

    def test_no_file_anywhere_ends_with_a_message_not_a_traceback(self):
        code, out, err = run([], FakeNet(releases=()), self.dest)
        self.assertEqual(code, 1)
        self.assertIn('cannot fetch it (HTTP 404', err)
        self.assertFalse((self.dest / 'manifest.json').exists())

    def test_a_broken_download_ends_with_a_message_and_keeps_finished_files(self):
        net = FakeNet(broken=('Whisper-Small.hef',))
        code, out, err = run(['--all'], net, self.dest)
        self.assertEqual(code, 1)
        self.assertIn('Whisper-Small.hef: download failed', err)
        self.assertTrue((self.dest / 'Whisper-Base.hef').exists())
        self.assertFalse((self.dest / 'Whisper-Small.hef').exists())
        net.broken = ()
        code, out, err = run(['--all'], net, self.dest)                          # run again: the finished file is not fetched twice
        self.assertEqual(code, 0)
        self.assertEqual(sum('Whisper-Base.hef' in u for u in net.fetched), 1)

    def test_every_request_names_this_script_not_python_urllib(self):
        """12-06b. dev-public.hailo.ai answers HTTP 403 to urllib's default User-Agent: the size check and the download
        both failed, so the install stopped at the first HEF. The stand-in refuses such a request as Cloudflare does."""
        net = FakeNet()
        code, out, err = run([], net, self.dest)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual({method for method, _ in net.agents}, {'HEAD', 'GET'})
        for method, agent in net.agents:
            self.assertTrue(agent and not agent.lower().startswith('python-urllib'), (method, agent))
        self.assertEqual((self.dest / 'Whisper-Base.hef').read_bytes(),
                         FakeNet.body('https://dev-public.hailo.ai/v5.3.0/blob/Whisper-Base.hef'))
        # ... and the real urllib.request.Request carries it, for HEAD and for GET
        import urllib.request
        for method in ('HEAD', None):
            request = urllib.request.Request('https://dev-public.hailo.ai/v5.3.0/blob/Whisper-Base.hef', method=method, headers=tool.HEADERS)
            self.assertEqual(request.get_header('User-agent'), tool.HEADERS['User-Agent'])
        self.assertNotIn('urlretrieve', (Path(tool.__file__).read_text(encoding='utf-8').split('"""', 2)[2]).replace('(urlretrieve cannot', ''))

    def test_a_refused_request_does_not_suggest_the_release_that_was_asked_for(self):
        class Refuses(FakeNet):
            def _check(self, request):
                raise urllib.error.HTTPError(request.full_url, 403, 'Forbidden', {}, None)
        code, out, err = run(['--hailort', '5.3.0'], Refuses(), self.dest)
        self.assertEqual(code, 1)
        self.assertIn('cannot fetch it (HTTP 403', err)
        self.assertNotIn('or pass --hailort 5.3.0', err)
        code, out, err = run(['--hailort', '5.2.0'], Refuses(), self.dest)       # another release: the hint still helps
        self.assertIn('pass --hailort 5.3.0', err)


if __name__ == '__main__':
    unittest.main()
