"""Safe byte-cache receipts with kernel write invalidation and measured reads."""
import hashlib
import os
import stat

from .file_identity import FileIdentities
from .snapshot_io import open_bound, safe_relative


class BoundIdentities:
    """Only identity receipts survive; every hit safely reopens the path chain.

    Watches are installed before hashing the same opened fd. Unsupported or
    overflowed watchers force fresh byte reads, never timestamp-only reuse.
    """
    def __init__(self):
        self.watcher = FileIdentities()
        self.receipts = {}
        self.pid = os.getpid()

    def read(self, root, descriptor, *, max_bytes, stats, allow_cached=False):
        relative = safe_relative(descriptor['file'])
        expected = descriptor['bytes']
        if type(expected) is not int or not 0 <= expected <= max_bytes:
            raise ValueError('Snapshot file exceeds byte budget')
        if self.pid != os.getpid():
            self.watcher.close()
            self.watcher = FileIdentities()
            self.receipts.clear()
            self.pid = os.getpid()
        watcher = self.watcher
        if watcher.drain():
            self.receipts.clear()
        with open_bound(root, relative) as (directory, leaf, chain):
            stats['physical_opens'] += 1
            before = os.fstat(leaf)
            if not stat.S_ISREG(before.st_mode) or before.st_size != expected:
                raise ValueError('Snapshot file identity/size differs')
            parent = os.fstat(directory)
            parent_key = (parent.st_dev, parent.st_ino)
            if watcher.fd >= 0 and watcher.libc is not None and parent_key not in watcher.directories:
                mask = 0x2 | 0x4 | 0x8 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800 | 0x01000000
                wd = watcher.libc.inotify_add_watch(watcher.fd, os.fsencode('/proc/self/fd/'+str(directory)), mask)
                if wd < 0:
                    watcher.close()
                    self.receipts.clear()
                else:
                    watcher.directories[parent_key] = wd
            fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
            identity = (chain, tuple(getattr(before, key) for key in fields), descriptor['sha256'])
            if watcher.drain():
                self.receipts.clear()
            if allow_cached and watcher.fd >= 0 and self.receipts.get(relative) == identity:
                stats['validated_byte_cache_hits'] = stats.get('validated_byte_cache_hits', 0)+1
                return None
            with os.fdopen(leaf, 'rb', closefd=False) as stream:
                body = stream.read(max_bytes+1)
            stats['bytes_read'] += len(body)
            after = os.fstat(leaf)
            if (len(body) != expected or any(getattr(before, key) != getattr(after, key) for key in fields)
                    or hashlib.sha256(body).hexdigest() != descriptor['sha256']):
                raise ValueError('Snapshot file differs from sealed descriptor')
            if watcher.fd >= 0 and not watcher.drain():
                if len(self.receipts) >= 128:
                    self.receipts.clear()
                self.receipts[relative] = identity
            return body

    def close(self):
        self.watcher.close()
        self.receipts.clear()

    def __del__(self):
        self.close()
