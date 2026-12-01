import csv
import json
import os
import pathlib
import platform
import random
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXE = ROOT / 'build' / ('pool_lab.exe' if os.name == 'nt' else 'pool_lab')


def make_trace(path, *, requests=120, files=3, read=50, rate=300, pattern='steady', target='uniform', seed=42, **_):
    rng = random.Random(seed)
    operations = [0] * round(requests * read / 100)
    operations += [1] * (requests - len(operations))
    rng.shuffle(operations)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['id', 'file', 'write', 'scheduled_ms'])
        for i, write in enumerate(operations):
            scheduled = (i // 12 * 12 if pattern == 'burst' else i) * 1000 / rate
            writer.writerow([i + 1, 0 if target == 'hot' else rng.randrange(files), write, f'{scheduled:.6f}'])


def run(config, trace, out, timeout=60, live=False):
    out.mkdir(parents=True, exist_ok=True)
    args = [str(EXE), '--trace', str(trace), '--out', str(out)]
    for key, value in config.items():
        args += ['--' + key, str(value)]
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    (out / 'command.json').write_text(json.dumps(args, indent=2))
    if result.returncode:
        raise RuntimeError(f'Engine failed ({result.returncode}): {result.stderr}\n{result.stdout}')
    summary = json.loads((out / 'summary.json').read_text())
    if summary['errors'] or summary['rejected']:
        raise RuntimeError('Invalid comparison: errors or rejected requests')
    return summary


def environment():
    info = {'platform': platform.platform(), 'python': platform.python_version(),
            'logical_cores': os.cpu_count(), 'physical_cores': None,
            'cpu': platform.processor(), 'build_flags': '-std=c++20 -O2 -pthread',
            'io_policy': 'Buffered independent handles; flush/close writes; no fsync or cache eviction. Warm OS cache.',
            'filesystem': 'Unmeasured; record storage device and filesystem on presentation machine.'}
    if os.name == 'nt':
        command = 'Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors | ConvertTo-Json -Compress'
        try:
            info['processors'] = json.loads(subprocess.check_output(['powershell', '-NoProfile', '-Command', command], text=True, timeout=15, stderr=subprocess.DEVNULL))
            cpus = info['processors'] if isinstance(info['processors'], list) else [info['processors']]
            info['physical_cores'] = sum(p['NumberOfCores'] for p in cpus)
        except (subprocess.SubprocessError, ValueError):
            pass
    try:
        info['compiler'] = subprocess.check_output(['g++', '--version'], text=True).splitlines()[0]
    except OSError:
        info['compiler'] = None
    return info
