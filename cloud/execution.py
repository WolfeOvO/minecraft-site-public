"""Admission for CI or the explicit MC-PROD server build, never CI impersonation."""
from pathlib import Path
import os
import socket

SERVER_ROOT = Path('/srv/mc/build-server')


def build_host():
    """Build host identity is supplied by the deployment, never baked in.

    Set MC_SERVER_HOST to the build host's FQDN (e.g. 'build-host.example.com').
    """
    return os.environ.get('MC_SERVER_HOST', '')


def require_build_host(root):
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        return 'github-actions'
    if os.environ.get('MC_SERVER_BUILD') != 'mc-prod' or not build_host() or socket.getfqdn() != build_host():
        raise RuntimeError('Production builds require CI or the explicit MC-PROD runner')
    run = Path(os.environ.get('MC_SERVER_RUN_ROOT') or '/')
    runs = SERVER_ROOT / 'runs'
    source = Path(root).resolve()
    if (not run.is_absolute() or run.resolve().parent != runs
            or not run.name.isdigit() or not source.is_relative_to(run.resolve() / 'source')):
        raise RuntimeError('MC-PROD builds require a run-private source under /srv/mc/build-server/runs')
    return 'mc-prod'
