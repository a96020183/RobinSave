"""What a test file needs besides Python itself, and a clean skip when it is not installed.

The README's first row ("Python only") installs nothing: numpy, OpenCV, onnxruntime and PyAV come with
requirements-ai.txt or requirements-hailo.txt. A test file that needs one of them calls needs.packages('numpy', ...)
before it imports them. Without the package the whole file is reported as skipped, with the reason, where it used to
be an import error (15 errors and 2 failures in an empty environment). One test or class: @needs.installed('cv2').

Two programs besides Python: node() for the tests that run prototype/engine.js, posix_sh() for the one test that
parses the kit's shell scripts. Each skips the calling test, with the reason, when the program is not there.
"""
import importlib.util
import os
import shutil
import subprocess
import unittest
from pathlib import Path

HOW = 'pip install -r requirements-ai.txt (or requirements-hailo.txt on the UGen300 host)'


def missing(*names):
    out = []
    for name in names:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            out.append(name)
    return out


def why(*names):
    return 'needs ' + ', '.join(missing(*names)) + ': ' + HOW


def packages(*names):
    """At the top of a test module, before the imports that need them: skip the module when one is not installed."""
    if missing(*names):
        raise unittest.SkipTest(why(*names))


def installed(*names):
    """Decorator for one test or one class."""
    return unittest.skipIf(bool(missing(*names)), why(*names))


def node():
    """The path of Node.js. Without it the calling test is skipped: the scenario engine (prototype/engine.js) is the
    page's own JavaScript, and these tests run it to hold it to the Python copy of the rules."""
    path = shutil.which('node')
    if not path:
        raise unittest.SkipTest('needs Node.js (node on the PATH): this test runs prototype/engine.js')
    return path


def _in_system32(path):
    """The bash.exe in Windows' System32 folder is the WSL launcher: it reads a Windows path as a Linux one, and with no Linux
    installed it only prints how to install one."""
    root = os.environ.get('SystemRoot') or 'C:\\Windows'
    try:
        return Path(root).resolve() in Path(path).resolve().parents
    except OSError:
        return False


def posix_sh():
    """A POSIX shell that can read a script in the current folder, or a skip that says why there is none.

    Windows PowerShell has no sh on its PATH, so on Windows the shell of Git for Windows is looked up: on the PATH
    (Git Bash), next to git (git --exec-path), then where its installer puts it."""
    if os.name != 'nt':
        found = shutil.which('sh') or shutil.which('bash')
        if not found:
            raise unittest.SkipTest('no POSIX shell (sh or bash) on the PATH')
        return found
    seen = [shutil.which('sh'), shutil.which('bash')]
    git = shutil.which('git')
    if git:
        try:
            done = subprocess.run([git, '--exec-path'], capture_output=True, text=True, timeout=20)
            at = Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None
        except (OSError, subprocess.SubprocessError):
            at = None
        for up in ([at] + list(at.parents) if at else []):   # from Git/mingw64/libexec/git-core up to Git
            seen += [str(up / 'bin' / 'sh.exe'), str(up / 'usr' / 'bin' / 'sh.exe')]
    for var in ('ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)', 'LocalAppData'):
        base = os.environ.get(var)
        if base:
            sub = Path(base) / 'Programs' / 'Git' if var == 'LocalAppData' else Path(base) / 'Git'
            seen += [str(sub / 'bin' / 'sh.exe'), str(sub / 'usr' / 'bin' / 'sh.exe')]
    wsl = False
    for path in seen:
        if not path or not Path(path).is_file():
            continue
        if _in_system32(path):
            wsl = True
            continue
        return path
    if wsl:
        raise unittest.SkipTest('the only shell here is the WSL launcher (System32\\bash.exe), which does not read '
                                'Windows paths: install Git for Windows, or run this test under Linux')
    raise unittest.SkipTest('no POSIX shell here: Git for Windows brings one (sh.exe)')
