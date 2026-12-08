"""What every UGen300 result file must say about itself.

meta() returns: the date, the HailoRT and firmware versions, the host model, the USB-C power warning as HailoRT
prints it, and that the numbers are measured on this host, not estimated. The USB warning comes from
`hailortcli fw-control identify`, which opens the device: call meta() while no other process holds the UGen300
(Windows lets one process open the USB device at a time).

    python tools/hailo_meta.py evaluation/results/hailo_day1.json   # add the block to a file another script wrote
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The one host description every result file uses (meta() and the burn-in scripts' top-level host_note).
# Files written before 12-03 by hailo_overnight*.py carry an older top-level string about an "N150 box": that kit was
# never built and no N150 was measured (docs/FACTS.md, "Stale host_note text").
HOST_NOTE = 'ASUS UX310UQ notebook (i7-7500U): the final station (the N150 kit was never built)'
HAILORT_BIN = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'HailoRT' / 'bin'


def hailortcli():
    """hailortcli is on PATH only in shells opened after HailoRT was installed."""
    found = shutil.which('hailortcli')
    if found:
        return found
    exe = HAILORT_BIN / 'hailortcli.exe'
    return str(exe) if exe.exists() else None


def _run(args, timeout=30):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, encoding='utf-8', errors='replace')
        return p.returncode, p.stdout, p.stderr
    except Exception as exc:
        return None, '', repr(exc)


def _host_model():
    if sys.platform != 'win32':
        return platform.node()
    code, out, _ = _run(['powershell', '-NoProfile', '-Command',
                         '$c = Get-CimInstance Win32_ComputerSystem; $p = Get-CimInstance Win32_Processor;'
                         '"$($c.Manufacturer) $($c.Model) | $($p.Name) | $([math]::Round($c.TotalPhysicalMemory/1GB,1)) GB RAM"'])
    return out.strip() or None


def _usb_fw():
    """The FW Update tool's own log: the USB bridge firmware it found and the one it ships."""
    log = Path(os.environ.get('LOCALAPPDATA', '')) / 'Hailo' / 'fw_update.log'
    if not log.exists():
        return None
    lines = [ln for ln in log.read_text(encoding='utf-8', errors='replace').splitlines() if 'current_fw=' in ln]
    return lines[-1].strip() if lines else None


def meta(device=True):
    out = {'date': time.strftime('%Y-%m-%d %H:%M:%S %z'),
           'kind': 'measured on this host with the UGen300 plugged in; not an estimate',
           'host_model': _host_model(),
           'host_note': HOST_NOTE,
           'os': platform.platform(), 'python': platform.python_version()}
    try:
        import hailo_platform
        out['hailort_python'] = getattr(hailo_platform, '__version__', None)
    except Exception as exc:
        out['hailort_python'] = f'import failed: {exc!r}'[:200]
    cli = hailortcli()
    if cli:
        _, ver, _ = _run([cli, '--version'])
        out['hailortcli_version'] = ver.strip()
        if device:
            code, ident, err = _run([cli, 'fw-control', 'identify'])
            fw = re.search(r'Firmware Version:\s*(.+)', ident)
            out['firmware_version'] = fw.group(1).strip() if fw else None
            out['identify_exit_code'] = code
            warnings = [ln.strip() for ln in (err + ident).splitlines() if '[warning]' in ln or 'electrical current' in ln]
            out['usb_power_warning_verbatim'] = warnings or 'no HailoRT power warning printed'
            if code != 0:
                out['identify_error'] = (ident + err).strip()[-600:]
    else:
        out['hailortcli_version'] = 'hailortcli not found'
    out['usb_bridge_fw_update_log'] = _usb_fw()
    return out


def stamp(path):
    """Add (or refresh) the meta block of a result file written by another script."""
    path = Path(path)
    data = json.loads(path.read_text(encoding='utf-8'))
    data['meta'] = meta()
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    return data['meta']


if __name__ == '__main__':
    if len(sys.argv) > 1:
        for p in sys.argv[1:]:
            print(p, json.dumps(stamp(p), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(meta(), ensure_ascii=False, indent=2))
