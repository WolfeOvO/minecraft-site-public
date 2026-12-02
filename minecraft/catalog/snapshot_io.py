"""Read immutable descriptors through nofollow parent/leaf directory fds."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import secrets
import stat
from contextlib import contextmanager


INDEX_LIMIT = 2 * 1024**2
PART_LIMIT = 32 * 1024**2


def safe_relative(value):
    if (not isinstance(value, str) or not value or '\\' in value
            or PurePosixPath(value).is_absolute() or str(PurePosixPath(value)) != value
            or any(part in ('', '.', '..') for part in value.split('/'))):
        raise ValueError('Unsafe snapshot relative path')
    return value


def _absolute_parts(root):
    path = Path(os.path.abspath(os.fspath(root)))
    return path.parts


def open_directory_bound(root, *, create=False):
    """Open an absolute directory without following any path component."""
    directory = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in _absolute_parts(root)[1:]:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            try:
                child = os.open(part, flags, dir_fd=directory)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, 0o755, dir_fd=directory)
                except FileExistsError:
                    pass
                os.fsync(directory)
                child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return directory
    except (OSError, ValueError) as error:
        os.close(directory)
        raise ValueError('Snapshot directory missing, symlinked or replaced') from error


def directory_identity(root, *, create=False):
    directory = open_directory_bound(root, create=create)
    try:
        value = os.fstat(directory)
        return value.st_dev, value.st_ino
    finally:
        os.close(directory)


def entry_exists_bound(root, relative, *, expected_root=None):
    safe_relative(relative)
    directory, leaf, _ = _open_parent_bound(root, relative, expected_root=expected_root)
    try:
        try:
            os.stat(leaf, dir_fd=directory, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False
    finally:
        os.close(directory)


def remove_empty_directory_bound(root, relative, *, expected_root=None):
    safe_relative(relative)
    directory, leaf, _ = _open_parent_bound(root, relative, expected_root=expected_root)
    try:
        os.rmdir(leaf, dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)


def discard_pending_manifest(root, *, expected_root=None):
    """Remove only the atomic manifest installer’s private temporary entries."""
    directory = open_directory_bound(root)
    try:
        root_stat = os.fstat(directory)
        if expected_root is not None and (root_stat.st_dev, root_stat.st_ino) != expected_root:
            raise ValueError('Snapshot root identity changed')
        changed = False
        for name in os.listdir(directory):
            if not name.startswith('.manifest.json.pending-'):
                continue
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Pending manifest entry is not a regular file')
            os.unlink(name, dir_fd=directory)
            changed = True
        if changed:
            os.fsync(directory)
    finally:
        os.close(directory)


def _open_parent_bound(root, relative, *, create=False, expected_root=None):
    safe_relative(relative)
    directory = open_directory_bound(root)
    chain = []
    try:
        root_stat = os.fstat(directory)
        if expected_root is not None and (root_stat.st_dev, root_stat.st_ino) != expected_root:
            raise ValueError('Snapshot root identity changed')
        parts = tuple(relative.split('/'))
        for part in parts[:-1]:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            try:
                child = os.open(part, flags, dir_fd=directory)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, 0o755, dir_fd=directory)
                except FileExistsError:
                    pass
                os.fsync(directory)
                child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
            identity = os.fstat(directory)
            chain.append((identity.st_dev, identity.st_ino))
        return directory, parts[-1], tuple(chain)
    except (OSError, ValueError) as error:
        os.close(directory)
        raise ValueError('Snapshot path missing, symlinked or replaced') from error


class BoundOutput:
    """A binary output stream pinned to a no-follow parent directory fd."""
    def __init__(self, directory, fd):
        self._directory = directory
        self._stream = os.fdopen(fd, 'wb')
        self._closed = False

    def write(self, body):
        return self._stream.write(body)

    def flush(self):
        return self._stream.flush()

    def fileno(self):
        return self._stream.fileno()

    def close(self):
        if self._closed:
            return
        try:
            self._stream.flush()
            os.fsync(self._stream.fileno())
        finally:
            try:
                self._stream.close()
            finally:
                try:
                    os.fsync(self._directory)
                finally:
                    os.close(self._directory)
                    self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        self.close()


def open_bound_writer(root, relative, *, expected_root=None):
    """Create one exclusive file while retaining its verified parent fd."""
    directory, leaf, _chain = _open_parent_bound(root, relative, create=True,
                                                  expected_root=expected_root)
    try:
        fd = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o644, dir_fd=directory)
        return BoundOutput(directory, fd)
    except (OSError, ValueError) as error:
        os.close(directory)
        raise ValueError('Snapshot output path is missing, symlinked or exists') from error


def atomic_install_bound(root, relative, body, *, expected_root=None):
    """Install a complete file atomically, with durable file and directory data."""
    safe_relative(relative)
    directory, leaf, _chain = _open_parent_bound(root, relative, create=False,
                                                  expected_root=expected_root)
    temporary = '.' + leaf + '.pending-' + secrets.token_hex(12)
    fd = None
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o644, dir_fd=directory)
        with os.fdopen(fd, 'wb') as stream:
            fd = None
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        # A hard-link install is atomic and refuses to replace any pre-existing
        # final entry, including one installed by a competing writer.
        os.link(temporary, leaf, src_dir_fd=directory, dst_dir_fd=directory,
                follow_symlinks=False)
        os.unlink(temporary, dir_fd=directory)
        os.fsync(directory)
    except BaseException:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass
        raise
    finally:
        os.close(directory)


def replace_bound(root, source, target, *, expected_root=None):
    """Rename one sealed output using pinned, no-follow parent directories."""
    safe_relative(source)
    safe_relative(target)
    source_dir, source_leaf, _ = _open_parent_bound(root, source,
                                                     expected_root=expected_root)
    try:
        target_dir, target_leaf, _ = _open_parent_bound(root, target,
                                                         expected_root=expected_root)
        try:
            os.replace(source_leaf, target_leaf,
                       src_dir_fd=source_dir, dst_dir_fd=target_dir)
            os.fsync(source_dir)
            if target_dir != source_dir:
                os.fsync(target_dir)
        finally:
            os.close(target_dir)
    finally:
        os.close(source_dir)


@contextmanager
def open_bound(root, relative, *, expected_root=None):
    """Safely open the absolute root and relative path, including all parents."""
    directory = leaf = None
    try:
        directory, leaf_name, chain = _open_parent_bound(root, relative,
                                                          expected_root=expected_root)
        leaf = os.open(leaf_name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        yield directory, leaf, tuple(chain)
    except OSError as error:
        raise ValueError('Snapshot path missing, symlinked or replaced') from error
    finally:
        if leaf is not None:os.close(leaf)
        if directory is not None:os.close(directory)


def read_bound(root, descriptor, *, max_bytes=PART_LIMIT):
    relative = safe_relative(descriptor['file'])
    expected = descriptor['bytes']
    if type(expected) is not int or expected < 0 or expected > max_bytes:
        raise ValueError('Snapshot file exceeds byte budget')
    with open_bound(root, relative) as (_directory, leaf, _chain):
        before = os.fstat(leaf)
        if not stat.S_ISREG(before.st_mode) or before.st_size != expected:
            raise ValueError('Snapshot file identity/size differs')
        with os.fdopen(leaf, 'rb', closefd=False) as stream:
            body = stream.read(max_bytes + 1)
        after = os.fstat(leaf)
        fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        if (len(body) != expected or any(getattr(before,k) != getattr(after,k) for k in fields)
                or hashlib.sha256(body).hexdigest() != descriptor['sha256']):
            raise ValueError('Snapshot file differs from sealed descriptor')
        return body


def canonical_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
