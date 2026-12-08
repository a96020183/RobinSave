"""Shared pieces for the notebook UGen300 measurements (tools/hailo_*.py). Measurement only: backends/ is not changed.

ChipQwen is HailoBackend with one difference: when the start-up gate fails (a wrong prefill answer, a failed
self-test, timeouts) the station would move the classifier to the host CPU; ChipQwen records why and keeps Qwen
on the UGen300, so the chip's own accuracy, format errors and timing can be measured. A turn the chip could not
answer is counted (chip_failures) and labelled OTHER, never silently answered by the CPU.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
RES = ROOT / 'evaluation' / 'results'
HEF = ROOT / 'models' / 'hailo'
CLIPS = ROOT / 'evaluation' / 'clips'
USB_ID = 'VID_0B05&PID_1D6F'


class _ChipFailed:
    """Stands where the station's CPU classifier would be: counts the turns the chip did not answer."""

    def __init__(self):
        self.calls = 0

    def raw_intent(self, text, constrained=None):
        self.calls += 1
        return 'OTHER'

    def confirm_comply(self, text):
        self.calls += 1
        return False


def chip_qwen(**kwargs):
    """HailoBackend that keeps Qwen on the chip whatever its start-up gate says (see the module docstring)."""
    from backends.hailo import HailoBackend

    class ChipQwen(HailoBackend):
        def __init__(self, **kw):
            self.gate = []        # what would have moved the classifier to the CPU on the station
            self.raw_log = []     # (persona, raw model text or None) for every classifier call
            self.no_cpu = _ChipFailed()
            super().__init__(make_cpu_llm=lambda: self.no_cpu, **kw)
            self.cpu_llm = self.no_cpu
            if 'intent' in self.snapshots and not self.self_test:  # start-up stopped before the self-test: run it, record it
                try:
                    self._self_test()
                except Exception as exc:
                    self.gate.append('self-test: ' + repr(exc)[:300])

        def _classifier_to_cpu(self, why):
            self.gate.append(str(why)[:300])
            self.classifier_timeouts = self.classifier_errors = 0

        def _classify(self, name, builder, text, n):
            try:
                out = super()._classify(name, builder, text, n)
            except Exception as exc:  # raw_intent / confirm_comply then ask the stand-in, which counts the miss
                self.raw_log.append((name, None, repr(exc)[:160]))
                return None
            self.raw_log.append((name, out, None))
            return out

    return ChipQwen(**kwargs)


def kernel_pnp_events(since, ids=(1010,)):
    """Windows Kernel-PnP events for the UGen300 since `since` (time.time()); 1010 is the stick dropping off.
    ids=None returns every Kernel-PnP event for the stick (start, configure, removal...)."""
    start = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(since))
    id_filter = f"@({','.join(str(i) for i in ids)}) -contains $_.Id -and " if ids else ''
    ps = (f"$s=[datetime]'{start}';"
          "$e=Get-WinEvent -ListLog * -ErrorAction SilentlyContinue | Where-Object { $_.LogName -match 'Kernel-PnP' -or $_.LogName -eq 'System' } | "
          "ForEach-Object { Get-WinEvent -FilterHashtable @{LogName=$_.LogName; StartTime=$s} -ErrorAction SilentlyContinue } | "
          f"Where-Object {{ $_.ProviderName -match 'Kernel-PnP' -and {id_filter}$_.Message -match '{USB_ID.replace('&', '.')}' }};"
          "@($e | ForEach-Object { [pscustomobject]@{time=$_.TimeCreated.ToString('s'); id=$_.Id; log=$_.LogName; message=$_.Message} }) | ConvertTo-Json -Depth 3")
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=120,
                             encoding='utf-8', errors='replace').stdout.strip()
        data = json.loads(out) if out else []
        return data if isinstance(data, list) else [data]
    except Exception as exc:
        return [{'error': repr(exc)[:200]}]


def device_state():
    """The UGen300 as Windows sees it now: present, status, instance id."""
    ps = (f"Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object {{ $_.InstanceId -match '{USB_ID.replace('&', '.')}' }} | "
          "ForEach-Object { [pscustomobject]@{status=$_.Status; name=$_.FriendlyName; id=$_.InstanceId} } | ConvertTo-Json")
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=60,
                             encoding='utf-8', errors='replace').stdout.strip()
        return json.loads(out) if out else 'not present'
    except Exception as exc:
        return {'error': repr(exc)[:200]}


def zh_clips(limit=None):
    """The Mandarin synthetic clips hailo_day1.py scores (intent_holdout.json items with a wav)."""
    items = [it for it in json.loads((ROOT / 'evaluation' / 'intent_holdout.json').read_text(encoding='utf-8'))['items']
             if it['lang'] == 'zh' and (CLIPS / (it['id'] + '.wav')).exists()]
    return items[:limit] if limit else items


def write(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
