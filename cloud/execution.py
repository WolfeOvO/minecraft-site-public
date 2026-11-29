"""Admission for CI or the explicit MC38 server build, never CI impersonation."""
from pathlib import Path
import os
import socket

SERVER_ROOT = Path('/data/minecraft-server')
SERVER_HOST = 'ser263687748747.local'


def require_build_host(root):
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        return 'github-actions'
    if os.environ.get('MC_SERVER_BUILD') != 'mc38' or socket.getfqdn() != SERVER_HOST:
        raise RuntimeError('Production builds require CI or the explicit MC38 runner')
    run = Path(os.environ.get('MC_SERVER_RUN_ROOT') or '/')
    runs = SERVER_ROOT / 'runs'
    source = Path(root).resolve()
    if (not run.is_absolute() or run.resolve().parent != runs
            or not run.name.isdigit() or not source.is_relative_to(run.resolve() / 'source')):
        raise RuntimeError('MC38 builds require a run-private source under /data/minecraft-server/runs')
    return 'mc38'
