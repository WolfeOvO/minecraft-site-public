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


def run_stage(command, *, cwd, env, timeout, cgroup_root=None):
    root = Path(cgroup_root) if cgroup_root is not None else delegated_cgroup()
    group = new_stage_group(root)
    process = None
    try:
        def join_group():
            (group / 'cgroup.procs').write_text(str(os.getpid()))
        process = subprocess.Popen(command, cwd=cwd, env=env, preexec_fn=join_group)
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124
    finally:
        # cgroup.kill covers descendants which create their own process session.
        # Hold the caller's build lock until the entire group is empty.
        (group / 'cgroup.kill').write_text('1')
        if process is not None and process.poll() is None:
            process.wait()
        while 'populated 1' in (group / 'cgroup.events').read_text().splitlines():
            time.sleep(0.05)
        group.rmdir()
