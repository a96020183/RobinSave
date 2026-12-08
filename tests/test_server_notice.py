"""server.py says why it is in rules mode (no model, no stick, standard library only).

Started with a Python that lacks the AI packages (a plain `python` where the setup page builds .venv-hailo), the
station used to print one line among the start-up lines and run on in rules mode. Now it prints a block.
Run: python -m unittest tests.test_server_notice
"""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402


class RulesModeNotice(unittest.TestCase):
    def test_a_missing_package_names_this_python_and_the_two_environments(self):
        text = server.rules_mode_notice(ModuleNotFoundError("No module named 'faster_whisper'"), 'auto', python='C:/x/python.exe')
        self.assertIn('RULES MODE', text)
        self.assertIn('Model loading failed; staying in rules mode', text)     # the line older notes and logs quote
        self.assertIn("No module named 'faster_whisper'", text)
        self.assertIn('This Python (C:/x/python.exe) lacks a package the auto backend needs', text)
        self.assertIn('.venv-hailo', text)
        self.assertIn('--backend cpu-kit', text)
        self.assertIn('load_error "ModuleNotFoundError"', text)
        self.assertTrue(text.startswith('\n=') and text.endswith('=\n'))        # a block, not a line among the others

    def test_a_missing_model_file_points_at_the_download_script(self):
        text = server.rules_mode_notice(FileNotFoundError('models/qwen/qwen2.5-1.5b-instruct-q4_k_m.gguf'), 'cpu-kit')
        self.assertIn('tools/prepare_models.py', text)
        self.assertNotIn('lacks a package', text)

    def test_models_not_fetched_yet_is_a_missing_file_that_names_the_folder(self):
        # With the packages installed and tools/prepare_models.py not run yet, faster-whisper answered
        # ValueError("Invalid model size '...\models\whisper-base' ...") and the notice gave only the general hint.
        from backends import cpu
        loaded = []
        fakes = {'faster_whisper': types.SimpleNamespace(WhisperModel=lambda *a, **k: loaded.append('whisper')),
                 'llama_cpp': types.SimpleNamespace(Llama=lambda *a, **k: loaded.append('llama'))}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, fakes), mock.patch.object(cpu, 'ROOT', Path(tmp)):
            with self.assertRaises(FileNotFoundError) as none_there:
                cpu.CpuBackend(threads=1)
            (Path(tmp) / 'models' / 'qwen').mkdir(parents=True)
            (Path(tmp) / 'models' / 'qwen' / 'qwen2.5-1.5b-instruct-q4_k_m.gguf').write_bytes(b'')
            with self.assertRaises(FileNotFoundError) as no_whisper:
                cpu.CpuBackend(threads=1)
        self.assertEqual(loaded, [])                                   # checked before any loader is handed a path
        self.assertIn(str(Path('models') / 'qwen'), str(none_there.exception))
        self.assertIn(str(Path('models') / 'whisper-base'), str(no_whisper.exception))
        for exc in (none_there.exception, no_whisper.exception):
            self.assertIn(sys.executable + ' tools/prepare_models.py', str(exc))   # the same Python as the notice's line
            text = server.rules_mode_notice(exc, 'cpu-kit', python='C:/x/python.exe')
            self.assertIn('C:/x/python.exe tools/prepare_models.py', text)
            self.assertIn('load_error "FileNotFoundError"', text)

    def test_a_step_after_the_models_is_not_called_rules_mode(self):
        """12-05f: the models were serving and the console said RULES MODE because Paraformer or --compare-small failed."""
        text = server.load_failed_notice(FileNotFoundError('models/paraformer'), 'cpu-kit', serving=True)
        self.assertNotIn('RULES MODE', text)
        self.assertIn('NOT rules mode', text)
        self.assertIn("FileNotFoundError('models/paraformer')", text)
        self.assertEqual(server.load_failed_notice(ImportError('x'), 'auto', serving=False, python='C:/x/python.exe'),
                         server.rules_mode_notice(ImportError('x'), 'auto', python='C:/x/python.exe'))
        source = Path(server.__file__).read_text(encoding='utf-8')
        self.assertIn('if Handler.ai is None:   # nothing serves', source)            # load_error only when nothing serves
        self.assertIn('Handler.small = SmallStt(threads=min(4, args.threads))\n                    except Exception', source.replace('\r\n', '\n'))

    def test_anything_else_points_at_the_setup_page(self):
        text = server.rules_mode_notice(RuntimeError('no UGen300 found'), 'hailo')
        self.assertIn('docs/SETUP_UGEN300_WINDOWS.md', text)
        self.assertIn("RuntimeError('no UGen300 found')", text)


if __name__ == '__main__':
    unittest.main()
