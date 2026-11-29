"""Hash reuse with kernel write invalidation; never trust timestamps alone."""
from pathlib import Path
import ctypes
import hashlib
import os
import struct
import sys


class FileIdentities:
    def __init__(self):
        self.pid = os.getpid()
        self.fd = -1
        self.libc = None
        self.directories = {}
        self.digests = {}
        if sys.platform.startswith('linux'):
            try:
                libc = ctypes.CDLL(None, use_errno=True)
                libc.inotify_init1.argtypes = [ctypes.c_int]
                libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
                self.fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
                if self.fd >= 0:
                    self.libc = libc
            except (AttributeError, OSError):
                pass

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
        self.directories.clear()
        self.digests.clear()

    def drain(self):
        changed = False
        while self.fd >= 0:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            except OSError:
                self.close()
                return True
            if not data:
                self.close()
                return True
            changed = True
            offset = 0
            while offset < len(data):
                wd, mask, cookie, length = struct.unpack_from('iIII', data, offset)
                offset += 16 + length
                if mask & (0x00000400 | 0x00000800 | 0x00008000):
                    self.directories = {p: n for p, n in self.directories.items() if n != wd}
        if changed:
            self.digests.clear()
        return changed

    def read(self, path):
        path = Path(path).absolute()
        self.drain()
        parent = str(path.parent)
        if self.fd >= 0 and self.libc is not None and parent not in self.directories:
            # MODIFY, ATTRIB, CLOSE_WRITE, MOVE, CREATE, DELETE and watch removal.
            mask = 0x00000002 | 0x00000004 | 0x00000008 | 0x00000040 | 0x00000080
            mask |= 0x00000100 | 0x00000200 | 0x00000400 | 0x00000800 | 0x01000000
            wd = self.libc.inotify_add_watch(self.fd, os.fsencode(parent), mask)
            if wd < 0:
                self.close()
            else:
                self.directories[parent] = wd
        key = str(path)
        if self.fd >= 0 and key in self.digests:
            return self.digests[key]
        for _ in range(3):
            with path.open('rb') as stream:
                identity = hashlib.file_digest(stream, 'sha256').hexdigest()
            if self.fd < 0:
                return identity  # Unsupported watcher: hash every call, fail safe.
            if not self.drain():
                if len(self.digests) >= 128:
                    self.digests.clear()
                self.digests[key] = identity
                return identity
        raise ValueError('Catalog input changed while hashing')


_identities = FileIdentities()


def content_identity(path):
    global _identities
    if _identities.pid != os.getpid():
        _identities.close()
        _identities = FileIdentities()
    return _identities.read(path)
