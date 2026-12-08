"""The kit's shell scripts parse (sh -n). A syntax error would stop install_kit.sh before the service is installed.
Skipped, with the reason, where no POSIX shell is found. On Windows the shell is the one of Git for Windows, found
also from Windows PowerShell, where sh is not on the PATH; the bash.exe in System32 (the WSL launcher) is not used, it
does not read Windows paths. Run: python tests/test_kit_scripts.py
"""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

KIT = Path(__file__).resolve().parents[1] / 'kit'


class KitScripts(unittest.TestCase):
    def test_every_kit_script_parses(self):
        sh = needs.posix_sh()
        scripts = sorted(KIT.glob('*.sh'))
        self.assertTrue(scripts, 'no kit/*.sh found')
        for script in scripts:
            # the file name alone, from inside kit/: no drive letter or backslash for the shell to translate
            r = subprocess.run([sh, '-n', script.name], cwd=KIT, capture_output=True, text=True, errors='replace')
            self.assertEqual(r.returncode, 0, f'{script.name} ({sh}): {r.stderr}')


if __name__ == '__main__':
    unittest.main()
