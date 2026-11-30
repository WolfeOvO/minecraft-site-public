"""Read immutable descriptors through nofollow parent/leaf directory fds."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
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


@contextmanager
def open_bound(root, relative):
    """Safely open the absolute root and relative path, including all parents."""
    safe_relative(relative)
    directory = leaf = None
    try:
        directory = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        parts = Path(root).absolute().parts[1:] + tuple(relative.split('/'))
        chain = []
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
            identity = os.fstat(directory)
            chain.append((identity.st_dev, identity.st_ino))
        leaf = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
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
