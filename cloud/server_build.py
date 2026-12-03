"""Explicit deployment-host candidate builder; never deploys or impersonates Actions.

Run from a clean commit in /data/minecraft-server/runs/<numeric-id>/source.
All old catalog, two-clean-build, editorial and security gates are retained.
"""
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cloud.execution import SERVER_ROOT, require_build_host
from cloud.server_stage import require_delegation, run_stage


def verify_input(archive, expected):
    archive = Path(archive)
    if archive.is_symlink() or not archive.is_file() or not re.fullmatch(r'[0-9a-f]{64}', expected):
        raise ValueError('Exact source archive and digest required')
    with archive.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected:
        raise ValueError('Immutable source archive digest mismatch')
    return actual


def run_build_stage(name, command, run, env, receipts, cgroup_root, timeout=3600):
    started = time.time()
    print('SERVER_STAGE', name, flush=True)
    invocation = [sys.executable, *map(str, command)]
    metrics = {}
    code = run_stage(invocation, cwd=ROOT, env=env, timeout=timeout,
                     cgroup_root=cgroup_root, metrics=metrics)
    receipts.append({'stage': name, 'returncode': code,
                     'success': code == 0, 'metrics': metrics,
                     'elapsed': round(time.time() - started, 3)})
    temporary = run / ('.stages-' + str(os.getpid()) + '.json')
    temporary.write_text(json.dumps(receipts, indent=2) + '\n')
    os.replace(temporary, run / 'stages.json')
    if code:
        raise subprocess.CalledProcessError(code, invocation)


def build(args):
    if os.environ.get('GITHUB_ACTIONS'):
        raise RuntimeError('The server entry must not impersonate GitHub Actions')
    require_build_host(ROOT)
    cgroup_root = require_delegation()
    run = Path(os.environ['MC_SERVER_RUN_ROOT']).resolve()
    if ROOT != run / 'source' or str(args.run_id) != run.name:
        raise ValueError('Run identity does not match the source checkout')
    if not re.fullmatch(r'[0-9a-f]{40}', args.base):
        raise ValueError('Exact previous publication commit is required')
    changed = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=ROOT, text=True)
    if changed.strip():
        raise ValueError('A clean, committed source checkout is required')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    verify_input(args.state, args.sha256)
    if shutil.disk_usage(run).free < 6 * 1024**3:
        raise RuntimeError('Insufficient /data headroom for two clean builds and rollback')
    sources = run / 'sources'
    env = dict(os.environ, MC_SERVER_SOURCES=str(sources), MINECRAFT_DATA=str(sources / 'data'),
               GITHUB_REPOSITORY='WolfeOvO/minecraft-site-public', ORE_WORKERS='1', RAYON_NUM_THREADS='1',
               PYTHONUNBUFFERED='1', TMPDIR=str(SERVER_ROOT / 'tmp'))
    with (SERVER_ROOT / 'build.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for alias, suffix in (('/data/minecraft-sources', 'sources'), ('/data/minecraft-site', 'source')):
            path = Path(alias)
            if not path.is_symlink() or os.readlink(path) != str(SERVER_ROOT / 'active' / suffix):
                raise RuntimeError('Expected isolated compatibility alias is missing: ' + alias)
        active = SERVER_ROOT / 'active'
        if active.exists() and not active.is_symlink():
            raise ValueError('Unsafe active build pointer')
        temporary = SERVER_ROOT / ('.active-' + str(os.getpid()))
        temporary.symlink_to(run)
        os.replace(temporary, active)
        receipts = []
        def stage(name, *command, timeout=3600):
            run_build_stage(name, command, run, env, receipts, cgroup_root, timeout=timeout)
        stage('source-transaction', 'cloud/runtime.py', '--state', args.state, '--mode', args.mode)
        stage('compile-json', 'cloud/compile_catalog.py', '--data', sources / 'data', '--output', 'build/canonical', timeout=3600)
        # The two clean builds are the expensive part, but their renderer
        # stages are independently bounded by cloud/full_build.py.  A generous
        # outer bound avoids killing a healthy full build while still making a
        # runaway process recoverable by the delegated cgroup guard.
        stage('two-clean-builds', 'cloud/reproduce_catalog.py', '--catalog', 'build/canonical', timeout=14400)
        stage('editorial-replay', 'cloud/replay_editorial.py', '--catalog', 'build/canonical',
              '--expected-pages', '3718', '--output', 'build/editorial-replay.json')
        stage('all-audits', 'cloud/audit_catalog.py', '--catalog', 'build/canonical')
        os.environ.update(env)
        from cloud.runtime import pack_state
        pack_state(ROOT / 'build/source-state.tar.gz')
        from cloud.seal_catalog import seal
        tx = seal(ROOT, ROOT / 'build/canonical', commit=commit, run_id=args.run_id, base=args.base)
        result = {'success': True, 'phase': 'audited-candidate-not-published', 'producer_commit': commit,
                  'run_id': args.run_id, 'catalog_revision': tx['catalog_revision'],
                  'source_input_sha256': args.sha256, 'sites': {s: len(f) for s, f in tx['sites'].items()},
                  'transaction_sha256': hashlib.sha256((ROOT / 'build/transaction.json').read_bytes()).hexdigest()}
        (run / 'server-result.json').write_text(json.dumps(result, indent=2) + '\n')
        print('SERVER_CANDIDATE_VERIFIED', json.dumps(result), flush=True)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--base', required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--mode', choices=['frozen', 'offline', 'hot', 'full'], default='frozen')
    return build(parser.parse_args())


if __name__ == '__main__':
    main()
