"""Explicit opt-in phase runner; no publication or retention of older runs.

The caller owns host/cgroup/resource admission, frozen input identities and the
exclusive build lock. This module only dispatches one private compiler phase.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import sqlite3
import tempfile

from minecraft.catalog.bounded_pipeline import V2Compilation


def _open_directory(path):
    """Pin an existing absolute directory without following any symlink."""
    path = Path(os.path.abspath(os.fspath(path)))
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def phase_plan(platforms):
    platforms = tuple(platforms)
    return ('initialize', *('compile:' + p for p in platforms),
            'shared', 'contracts', 'payloads', 'derived',
            *('write:' + p for p in platforms), 'finish', 'verify')


def run_phase(job, phase):
    """Run or recover a phase without recreating a completed namespace."""
    if not isinstance(job, V2Compilation):
        raise TypeError('A bound V2Compilation is required')
    if phase not in phase_plan(job.platforms):
        raise ValueError('Unregistered compiler phase')
    if phase == 'initialize':
        return job.initialize()
    if phase.startswith('compile:'):
        return job.compile_platform(phase.split(':', 1)[1])
    if phase == 'shared':
        return job.compile_shared()
    if phase == 'contracts':
        return job.prepare_contracts()
    if phase == 'payloads':
        for name in job.source_names:
            job.write_shared(name)
        return
    if phase == 'derived':
        return job.write_derived()
    if phase.startswith('write:'):
        return job.write_platform(phase.split(':', 1)[1])
    if phase == 'finish':
        return job.finish()
    from minecraft.catalog.store import CatalogStore
    store = CatalogStore(job.destination)
    result = store.verify_all()
    return {**result, 'read_stats': store.read_stats()}


def storage_state(spool):
    """Actual allocation, not an estimate from JSON text lengths."""
    db = spool.connection
    stat = spool.path.stat()
    return {'logical_bytes': stat.st_size, 'allocated_bytes': stat.st_blocks * 512,
            'page_size': db.execute('PRAGMA page_size').fetchone()[0],
            'page_count': db.execute('PRAGMA page_count').fetchone()[0],
            'freelist_count': db.execute('PRAGMA freelist_count').fetchone()[0],
            'auto_vacuum': db.execute('PRAGMA auto_vacuum').fetchone()[0]}


def retire_spool(path, snapshot, receipt_path, *, expected_revision):
    """Seal recovery evidence, verify independent files, then remove this new DB.

    Caller must hold the build lock, close its RecordSpool and explicitly choose
    the new run's paths. Historical attempts are never discovered or swept.
    """
    from minecraft.catalog.store import CatalogStore
    path, snapshot, receipt_path = map(lambda p: Path(os.path.abspath(os.fspath(p))),
                                       (path, snapshot, receipt_path))
    if not re.fullmatch(r'[0-9a-f]{64}', expected_revision):
        raise ValueError('Exact verified snapshot revision required')
    if any(p.is_symlink() for target in (path, snapshot, receipt_path)
           for p in (target, *target.parents)):
        raise ValueError('Retirement paths must not be symlinked')
    if receipt_path == snapshot or snapshot in receipt_path.parents:
        raise ValueError('Retirement receipt cannot be inside the snapshot tree')
    if not receipt_path.parent.is_dir():
        raise ValueError('Retirement receipt directory must already exist')
    store = CatalogStore(snapshot)
    if store.revision != expected_revision:
        raise ValueError('Retirement snapshot revision differs')
    verification = store.verify_all()
    if not verification['success']:
        raise ValueError('Snapshot verification failed')
    manifest_sha = hashlib.sha256((snapshot / 'manifest.json').read_bytes()).hexdigest()
    if not path.exists():
        saved = json.loads(receipt_path.read_text())
        if (saved.get('spool') != str(path.absolute()) or saved.get('snapshot') != str(snapshot.absolute())
                or saved.get('revision') != expected_revision or saved.get('manifest_sha256') != manifest_sha):
            raise ValueError('Retirement evidence belongs to another run')
        return {'success': True, 'already_retired': True, 'revision': expected_revision}
    if not path.is_file() or any(Path(str(path) + suffix).exists()
                                 for suffix in ('-wal', '-shm', '-journal')):
        raise ValueError('Closed private spool without sidecars required')
    before = path.stat()
    db = sqlite3.connect(path.absolute().as_uri() + '?mode=ro&immutable=1', uri=True)
    try:
        if db.execute('PRAGMA auto_vacuum').fetchone()[0] != 2:
            raise ValueError('Legacy spools are not eligible for automatic retirement')
        if db.execute('SELECT 1 FROM cleanup_progress LIMIT 1').fetchone():
            raise ValueError('Pending cleanup must finish before retirement')
        def records(namespace):
            return {key: json.loads(body) for key, body in db.execute(
                'SELECT key,body FROM records WHERE namespace=? ORDER BY key', (namespace,))}
        state = records('compilation-state')
        complete = records('compilation-complete')
        identity = state['identity']
        required = ('initialize', 'shared', 'contracts', 'derived', 'finished',
                    *('compile:' + p for p in identity['platforms']),
                    *('write:' + p for p in identity['platforms']))
        if (identity['destination'] != str(snapshot.absolute())
                or any(not complete.get(stage, {}).get('success') for stage in required)
                or complete['finished']['revision'] != expected_revision):
            raise ValueError('Incomplete or foreign compilation cannot be retired')
        cleanup = records('cleanup-state')
    finally:
        db.close()
    with path.open('rb') as stream:
        spool_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    saved = {'schema': 1, 'success': True, 'phase': 'sealed-before-unlink',
             'spool': str(path.absolute()), 'snapshot': str(snapshot.absolute()),
             'spool_sha256': spool_sha, 'logical_bytes': before.st_size,
             'allocated_bytes': before.st_blocks * 512, 'revision': expected_revision,
             'manifest_sha256': manifest_sha, 'compilation_state': state,
             'compilation_complete': complete, 'cleanup_receipts': cleanup,
             'verification': verification}
    body = json.dumps(saved, sort_keys=True, separators=(',', ':')) + '\n'
    if receipt_path.exists():
        if receipt_path.read_text(encoding='utf-8') != body:
            raise ValueError('Retirement evidence already exists for different bytes')
    else:
        descriptor, temporary = tempfile.mkstemp(prefix=receipt_path.name + '.pending-',
                                                dir=receipt_path.parent)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                stream.write(body); stream.flush(); os.fsync(stream.fileno())
            # No overwrite: a concurrent/different receipt is a hard failure.
            receipt_directory = _open_directory(receipt_path.parent)
            try:
                current_receipt_dir = os.stat(receipt_path.parent, follow_symlinks=False)
                pinned_receipt_dir = os.fstat(receipt_directory)
                if (current_receipt_dir.st_dev, current_receipt_dir.st_ino) != (
                        pinned_receipt_dir.st_dev, pinned_receipt_dir.st_ino):
                    raise ValueError('Retirement receipt directory changed')
                os.link(temporary, receipt_path.name, dst_dir_fd=receipt_directory,
                        follow_symlinks=False)
                os.fsync(receipt_directory)
            finally:
                os.close(receipt_directory)
        finally:
            Path(temporary).unlink()
    # Read back the exact durable receipt before the only destructive operation.
    if receipt_path.read_text(encoding='utf-8') != body:
        raise ValueError('Retirement evidence readback failed')
    directory = _open_directory(receipt_path.parent)
    try:
        receipt_directory_stat = os.fstat(directory)
        current_receipt_dir = os.stat(receipt_path.parent, follow_symlinks=False)
        if (receipt_directory_stat.st_dev, receipt_directory_stat.st_ino) != (
                current_receipt_dir.st_dev, current_receipt_dir.st_ino):
            raise ValueError('Retirement receipt directory changed before readback')
        receipt_fd = os.open(receipt_path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        try:
            with os.fdopen(receipt_fd, 'r', encoding='utf-8', closefd=False) as stream:
                if stream.read() != body:
                    raise ValueError('Retirement evidence readback failed')
        finally:
            os.close(receipt_fd)
        os.fsync(directory)
    finally:
        os.close(directory)
    directory = _open_directory(path.parent)
    try:
        current_parent = os.stat(path.parent, follow_symlinks=False)
        pinned_parent = os.fstat(directory)
        if (current_parent.st_dev, current_parent.st_ino) != (pinned_parent.st_dev, pinned_parent.st_ino):
            raise ValueError('Spool parent directory changed before retirement')
        current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns):
            raise ValueError('Spool changed before retirement')
        # Unlink precisely the file entry whose inode and content were verified.
        os.unlink(path.name, dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)
    return {'success': True, 'already_retired': False, 'revision': expected_revision,
            'unlinked_allocated_bytes': before.st_blocks * 512}
