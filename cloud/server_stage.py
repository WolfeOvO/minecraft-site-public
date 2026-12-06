"""Run an HK-A build stage inside a delegated, killable cgroup v2."""
from pathlib import Path
import os
import subprocess
import tempfile
import time


CGROUP_MOUNT = Path('/sys/fs/cgroup')


def delegated_cgroup():
    for line in Path('/proc/self/cgroup').read_text().splitlines():
        hierarchy, controllers, relative = line.split(':', 2)
        if hierarchy == '0' and not controllers:
            root = (CGROUP_MOUNT / relative.lstrip('/')).resolve()
            if not root.is_relative_to(CGROUP_MOUNT):
                break
            return root
    raise RuntimeError('A delegated cgroup v2 is required')


def new_stage_group(root):
    if not (root / 'cgroup.procs').is_file() or not (root / 'cgroup.kill').is_file():
        raise RuntimeError('A delegated cgroup v2 is required')
    try:
        return Path(tempfile.mkdtemp(prefix='mc-stage-', dir=root))
    except OSError as error:
        raise RuntimeError('The build service requires Delegate=yes') from error


def require_delegation():
    root = delegated_cgroup()
    new_stage_group(root).rmdir()
    return root


def _sample_group(group, metrics):
    """Sample the exact owned cgroup, not every Python process on the host."""
    processes = set()
    for path in (group, *group.rglob('*')):
        if not path.is_dir():
            continue
        try:
            processes.update(int(pid) for pid in (path/'cgroup.procs').read_text().split())
        except (OSError, ValueError):
            pass
    rss = swap = reads = 0
    for pid in processes:
        try:
            status = (Path('/proc')/str(pid)/'status').read_text()
            for line in status.splitlines():
                if line.startswith('VmRSS:'):rss += int(line.split()[1])
                if line.startswith('VmSwap:'):swap += int(line.split()[1])
            for line in (Path('/proc')/str(pid)/'io').read_text().splitlines():
                if line.startswith('read_bytes:'):reads += int(line.split()[1])
        except (OSError, ValueError):
            pass
    metrics['tree_peak_rss_kib'] = max(metrics.get('tree_peak_rss_kib', 0), rss)
    metrics['tree_peak_swap_kib'] = max(metrics.get('tree_peak_swap_kib', 0), swap)
    metrics['sampled_read_bytes_peak'] = max(metrics.get('sampled_read_bytes_peak', 0), reads)
    for filename, key in (('memory.peak', 'cgroup_memory_peak_bytes'),
                          ('memory.swap.peak', 'cgroup_swap_peak_bytes')):
        try:metrics[key] = int((group/filename).read_text().strip())
        except (OSError, ValueError):metrics.setdefault(key, None)
    # A delegated root can lack controllers on its children. Report the service
    # peak with a distinct scope, never mislabel it as a per-stage measurement.
    for filename, key in (('memory.peak', 'parent_memory_peak_bytes'),
                          ('memory.swap.peak', 'parent_swap_peak_bytes')):
        try:metrics[key] = int((group.parent/filename).read_text().strip())
        except (OSError, ValueError):metrics.setdefault(key, None)


def run_stage(command, *, cwd, env, timeout, cgroup_root=None, metrics=None):
    root = Path(cgroup_root) if cgroup_root is not None else delegated_cgroup()
    group = new_stage_group(root)
    process = None
    try:
        def join_group():
            (group / 'cgroup.procs').write_text(str(os.getpid()))
        process = subprocess.Popen(command, cwd=cwd, env=env, preexec_fn=join_group)
        deadline = time.monotonic() + timeout
        while True:
            if metrics is not None:_sample_group(group, metrics)
            remaining = deadline - time.monotonic()
            if remaining <= 0:return 124
            try:
                return process.wait(timeout=min(0.1, remaining))
            except subprocess.TimeoutExpired:
                pass
    finally:
        if metrics is not None:_sample_group(group, metrics)
        # cgroup.kill covers descendants which create their own process session.
        # Hold the caller's build lock until the entire group is empty.
        (group / 'cgroup.kill').write_text('1')
        if process is not None and process.poll() is None:
            process.wait()
        while 'populated 1' in (group / 'cgroup.events').read_text().splitlines():
            time.sleep(0.05)
        group.rmdir()
