"""Pick the least-busy physical cores for a pinned measurement, and log per-core load around it."""
import time

import psutil


def pick_cores(n, sample_s=3.0):
    """The first logical CPU of each of the n physical cores whose hyper-threads were least busy just now."""
    logical, physical = psutil.cpu_count(), psutil.cpu_count(logical=False)
    step = logical // physical if physical else 1
    psutil.cpu_percent(percpu=True)
    time.sleep(sample_s)
    load = psutil.cpu_percent(percpu=True)
    per_core = sorted(range(physical), key=lambda c: sum(load[c * step:(c + 1) * step]))
    chosen = sorted(c * step for c in per_core[:n])
    return chosen, {'per_logical_cpu_percent_before': load, 'pinned_logical_cpus': chosen}


def core_load(cpus):
    """Average load of the chosen logical CPUs and of their hyper-thread siblings since the last call."""
    load = psutil.cpu_percent(percpu=True)
    return {'pinned': round(sum(load[c] for c in cpus) / len(cpus), 1),
            'siblings': round(sum(load[c + 1] for c in cpus if c + 1 < len(load)) / len(cpus), 1)}
