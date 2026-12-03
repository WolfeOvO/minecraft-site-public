"""Complete source transaction in a CI or isolated HK-A runtime layout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
import signal
import io
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud.public_state import sanitize_bytes

ROOT = Path(__file__).resolve().parents[1]
SOURCES = Path(os.environ.get('MC_SERVER_SOURCES') or '/data/minecraft-sources')
PY = sys.executable


def unpack(archive, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as t:
        for member in t.getmembers():
            path = (destination / member.name).resolve()
            if not path.is_relative_to(destination.resolve()) or not member.isfile():
                raise ValueError('Unsafe metadata archive member: ' + member.name)
        t.extractall(destination, filter='data')


HEAVY_STAGES = {'sync.py', 'sync_server.py', 'sync_atomlib.py'}

# full 模式逐源跑 sync.py（顺序沿 sync.py 内部的 all 顺序：mojang 先跑，
# 无极镜像/FastMirror 依赖它写出的 manifest）。
SYNC_SOURCES = ('mojang', 'mcdl', 'mcdwei', 'mcapks', 'mcappx', 'mcappx_edu', 'spectro',
                'mcarc', 'xiaobu', 'iaarchive', 'gdklinks', 'ipaarchive', 'ganquan',
                'mcpelife', 'nullatom', 'mcarc_static', 'bmclresources', 'stardew')


def stages(mode):
    base = str(SOURCES / 'scripts')
    if mode not in {'offline', 'hot', 'full'}:
        raise ValueError('Unsupported source refresh mode')
    rows = []
    if mode == 'full':
        rows += [[base + '/' + n] for n in ('wiki_dev.py', 'wiki_release_builds.py')]
        # `sync.py --only all` 在 hosted runner 上跑不完（实测 1503s 撞预算被 SIGTERM，
        # 数据回滚成上一轮而流水线照绿）。按来源拆成独立阶段：每个源各自落盘
        # （sync.py 的 merge_previous 会保留本轮没跑到的来源），慢的源只影响自己。
        rows += [[base + '/sync.py', '--only', n, '--defer-repair'] for n in SYNC_SOURCES]
        rows += [[base + '/' + n] for n in ('mcappx_reconcile.py', 'data_cleanup.py', 'mcdwei_refresh.py',
                                         'catpan_sync.py', 'wiki_resolve.py', 'wiki_dates.py',
                                         'sync_server.py', 'sync_atomlib.py', 'fetch_launchers.py', 'wiki_game_history.py')]
        rows += [[str(ROOT / 'scripts' / n)] for n in ('wiki_update_names.py', 'wiki_update_links.py', 'fetch_logos.py')]
    elif mode == 'hot':
        rows += [[base + '/sync.py', '--only', name, '--defer-repair'] for name in ('mcapks', 'xiaobu', 'mcarc', 'mcpelife', 'ganquan', 'spectro')]
        rows += [[base + '/' + n] for n in ('data_cleanup.py', 'mcdwei_refresh.py', 'catpan_sync.py', 'wiki_resolve.py', 'wiki_dates.py')]
    if mode != 'offline':
        rows += [[str(ROOT / 'scripts/wiki_content.py'), 'backfill', '--missing-only', '--limit', '24', '--workers', '2', '--retry-after', '86400'],
                 [str(ROOT / 'scripts/wiki_version_images.py'), '--limit', '50']]
    rows += [[base + '/source_refresh.py', '--base', str(SOURCES), *(['--cached-only'] if mode == 'offline' else [])]]
    if mode != 'offline':
        rows += [[base + '/latest_refresh.py', '--data-dir', str(SOURCES / 'data'), '--cache-dir', str(SOURCES / 'cache/latest-refresh'), '--project-root', str(ROOT)]]
        rows += [[str(ROOT / 'scripts/refresh_file_metadata.py'), '--limit', '40', '--budget', '120']]
    rows += [[str(ROOT / 'cloud/public_state.py'), '--root', str(SOURCES)]]
    rows += [[base + '/release_identity_refresh.py', '--data', str(SOURCES / 'data'), '--entries', str(SOURCES / 'data/release_identity_entries.json')]]
    rows += [[str(ROOT / 'scripts/refresh_file_metadata.py'), '--cached-only']]
    rows += [[str(ROOT / 'scripts/refresh_source_contract.py'), '--data', str(SOURCES / 'data'),
              '--output', str(SOURCES / 'data/source_contract.json')]]
    return rows


def setup(archive):
    from cloud.execution import require_build_host
    mode = require_build_host(ROOT)
    if mode != 'github-actions' and SOURCES.resolve() != Path(os.environ['MC_SERVER_RUN_ROOT']).resolve() / 'sources':
        raise RuntimeError(f'{mode} source state must be run-private')
    if SOURCES.exists():
        raise RuntimeError('Refuse to overwrite existing source state')
    Path('/data').mkdir(exist_ok=True)
    SOURCES.mkdir()
    unpack(archive, SOURCES)
    shutil.copytree(ROOT / 'collectors/scripts', SOURCES / 'scripts')
    (SOURCES / 'logs').mkdir(exist_ok=True)
    (SOURCES / 'tg-outbox').mkdir(exist_ok=True)
    public = ROOT / 'collectors/public'
    if public.exists():
        shutil.copytree(public, SOURCES / 'docs/public')
    project = Path('/data/minecraft-site')
    if project.exists() or project.is_symlink():
        if mode == 'github-actions' or not project.is_symlink() or project.resolve() != ROOT.resolve():
            raise RuntimeError('Unexpected deployment path already exists')
    else:
        project.symlink_to(ROOT, target_is_directory=True)
    os.environ['MINECRAFT_DATA'] = str(SOURCES / 'data')
    (ROOT / 'logs').mkdir(exist_ok=True)


def run_source_stage(command, base, log_path, timeout):
    base, log_path = Path(base), Path(log_path)
    backup = base / 'before-source-stage'
    backup.mkdir()
    for name in ('data', 'cache', 'repairs'):
        shutil.copytree(base / name, backup / name)
    code = 124
    try:
        with log_path.open('w') as log:
            process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
        if code:
            for name in ('data', 'cache', 'repairs'):
                shutil.rmtree(base / name)
                (backup / name).rename(base / name)
        return code
    finally:
        shutil.rmtree(backup)


def stage_budget(script, critical, mode, args=()):
    """单阶段超时预算。

    full 模式下 `sync.py` 已是逐源一阶段（SYNC_SOURCES），单源 600s 够用；
    `sync_server.py` / `sync_atomlib.py` 仍是一次跑几十个上游，需要更大预算——
    600s（full）/ 180s（hot）会 SIGTERM，随后 `last_complete_retained` 保留上一轮
    数据、流水线照绿，改动永远上不了线（2026-11-24 实测卡在 603s / 1503s）。
    """
    if critical:
        return 900
    default = 180 if mode == 'hot' else 600
    if script not in HEAVY_STAGES:
        return default
    if script == 'sync.py':          # 逐源阶段：单源不需要巨预算
        return default
    try:
        override = int(os.environ.get('HEAVY_STAGE_BUDGET', '1500'))
    except ValueError:
        override = 1500
    return max(default, override)


def refresh(mode):
    receipts = []
    os.environ.update(MINECRAFT_DATA=str(SOURCES / 'data'), SITE_BASE='/gamelib',
                      PYTHONPATH=str(ROOT), PYTHONUNBUFFERED='1')
    logdir = ROOT / 'build/source-evidence'
    logdir.mkdir(parents=True, exist_ok=True)
    for number, row in enumerate(stages(mode), 1):
        script = Path(row[0]).name
        critical = script in {'source_refresh.py', 'release_identity_refresh.py', 'refresh_source_contract.py', 'public_state.py'}
        started = time.time()
        print('SOURCE_STAGE', number, script, 'started', flush=True)
        code = run_source_stage([PY, *row], SOURCES, logdir / f'{number:02}-{script}.log',
                                stage_budget(script, critical, mode, row[1:]))
        record = {'stage': number, 'script': script, 'args': row[1:], 'returncode': code,
                  'elapsed': round(time.time() - started, 3), 'last_complete_retained': code != 0}
        receipts.append(record)
        (logdir / 'stages.json').write_text(json.dumps(receipts, ensure_ascii=False, indent=2))
        print('SOURCE_STAGE_RESULT', json.dumps(record), flush=True)
        if code and critical:
            raise RuntimeError('Mandatory source integrity stage failed: ' + script)
    validate_relation_inputs()
    return receipts


def validate_relation_inputs():
    # Relation evidence must name these exact device documents, not an earlier raw batch.
    relation = json.loads((SOURCES / 'data/release_relations.json').read_text())
    for device in ('java', 'android', 'ios', 'windows', 'edu_uwp', 'edu_win32'):
        expected = hashlib.sha256((SOURCES / 'data' / (device + '.json')).read_bytes()).hexdigest()
        if relation['inputs'].get(device + '_sha256') != expected:
            raise RuntimeError('Release identity input provenance mismatch: ' + device)


def run_transaction(archive, mode):
    if mode not in {'frozen', 'offline', 'hot', 'full'}:
        raise ValueError('Unsupported source transaction mode')
    setup(archive)
    if mode == 'frozen':
        validate_relation_inputs()
        print('FROZEN_SOURCE_RESTORED_NO_REFRESH', flush=True)
    else:
        refresh(mode)


def pack_state(destination):
    destination = Path(destination)
    with tarfile.open(destination, 'w:gz', compresslevel=1) as t:
        for folder in ('data', 'cache', 'repairs'):
            for p in sorted((SOURCES / folder).rglob('*')):
                metadata_cursor = p.relative_to(SOURCES).as_posix() == 'data/download_file_metadata.progress.json'
                if not p.is_file() or p.is_symlink() or p.name.startswith('.') or p.name in {'tg_state.json', 'repair-report.json'} or any(k in p.name for k in ('coverage', '.status')) or ('.progress' in p.name and not metadata_cursor):
                    continue
                name = p.relative_to(SOURCES).as_posix()
                body, report = sanitize_bytes(name, p.read_bytes())
                if report['redactions']:
                    raise ValueError('Source state changed after public identity sealing: ' + name)
                member = tarfile.TarInfo(name)
                member.size = len(body)
                member.mode = 0o644
                t.addfile(member, io.BytesIO(body))
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--mode', choices=['frozen', 'offline', 'hot', 'full'], default='offline')
    a = parser.parse_args()
    run_transaction(a.state, a.mode)
    print('SOURCE_TRANSACTION_VALIDATED', flush=True)
