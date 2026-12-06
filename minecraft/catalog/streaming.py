"""Strict bounded JSON record iteration over a locked streaming parser.

Pointers are tuples of literal object keys, never dot-delimited parser prefixes.
Objects outside the selected record are walked, not materialized. Duplicate keys
in large container maps are tracked on disk so skipping data cannot hide damage.
"""
from decimal import Decimal
from pathlib import Path
import json
import math
import sqlite3
import tempfile


DEFAULT_RECORD_BYTES = 32 * 1024**2


def _scalar(value):
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Non-finite JSON number')
    return value


class _Reader:
    def __init__(self, events, pointer, mode, limit, disk, observe=None, exclude=()):
        self.events = iter(events)
        self.pointer = pointer
        self.mode = mode
        self.limit = limit
        self.disk = disk
        self.frame = 0
        self.used = 0
        self.found = False
        self.observe = observe
        self.exclude = frozenset(exclude)

    def next(self):
        try:
            return next(self.events)
        except StopIteration as error:
            raise ValueError('Truncated JSON document') from error

    def account(self, amount):
        self.used += amount
        if self.used > self.limit:
            raise ValueError('JSON record exceeds byte budget')

    def read(self, first, path, capture=False):
        event, value = first
        if self.observe is not None:
            self.observe(path, event)
        selected = not capture and path == self.pointer
        if selected:
            expected = 'start_array' if self.mode == 'array' else 'start_map'
            if event != expected:
                raise ValueError('JSON pointer has the wrong container type')
            self.found = True
        if event not in ('start_map', 'start_array'):
            if event in ('map_key', 'end_map', 'end_array'):
                raise ValueError('Unexpected JSON event')
            result = _scalar(value)
            if capture:
                self.account(len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')))
            return result if capture else None
        self.frame += 1
        frame = self.frame
        is_map = event == 'start_map'
        result = {} if capture and is_map else [] if capture else None
        local_keys = set() if capture and is_map else None
        if capture:
            self.account(2)
        ordinal = 0
        while True:
            token = self.next()
            if token[0] == ('end_map' if is_map else 'end_array'):
                break
            if is_map:
                if token[0] != 'map_key':
                    raise ValueError('JSON object key expected')
                key = token[1]
                if local_keys is not None:
                    if key in local_keys:
                        raise ValueError('Duplicate JSON object key')
                    local_keys.add(key)
                else:
                    try:
                        self.disk.execute('INSERT INTO keys VALUES (?,?)', (frame, key))
                    except sqlite3.IntegrityError as error:
                        raise ValueError('Duplicate JSON object key') from error
                token = self.next()
                child_path = path + (key,)
                if capture:
                    self.account(len(json.dumps(key, ensure_ascii=False).encode('utf-8')) + 1)
            else:
                key = ordinal
                child_path = path + (str(ordinal),)
            if selected:
                if self.mode == 'metadata' and key in self.exclude:
                    yield from self.read(token,child_path,False)
                    ordinal += 1
                    continue
                self.used = 0
                child = yield from self.read(token, child_path, True)
                yield (key, child) if is_map else child
                child = None
            else:
                child = yield from self.read(token, child_path, capture)
                if capture:
                    if is_map:
                        assert isinstance(result, dict)
                        result[key] = child
                    else:
                        assert isinstance(result, list)
                        result.append(child)
                    if ordinal:
                        self.account(1)
            ordinal += 1
        if is_map and local_keys is None:
            self.disk.execute('DELETE FROM keys WHERE frame=?', (frame,))
        return result


def _iterate(path, pointer, mode, max_record_bytes, backend, exclude=()):
    import ijson
    if not isinstance(pointer, tuple) or not all(isinstance(k, str) for k in pointer):
        raise ValueError('JSON pointer must be a tuple of literal keys')
    if not isinstance(max_record_bytes, int) or max_record_bytes < 1:
        raise ValueError('Positive record byte budget required')
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('JSON input missing or symlinked')
    with tempfile.TemporaryDirectory(prefix='mc-json-keys-') as folder:
        with sqlite3.connect(str(Path(folder) / 'keys.sqlite')) as disk, path.open('rb') as stream:
            disk.execute('PRAGMA cache_size=-2048')
            disk.execute('PRAGMA temp_store=FILE')
            disk.execute('CREATE TABLE keys (frame INTEGER, key TEXT, PRIMARY KEY(frame,key)) WITHOUT ROWID')
            parser = ijson.get_backend(backend) if backend else ijson
            reader = _Reader(parser.basic_parse(stream, use_float=False), pointer, mode,
                             max_record_bytes, disk, exclude=exclude)
            try:
                yield from reader.read(reader.next(), ())
                try:
                    next(reader.events)
                except StopIteration:
                    pass
                else:
                    raise ValueError('Extra JSON document data')
            except (ijson.JSONError, UnicodeError, OverflowError) as error:
                raise ValueError('Invalid streaming JSON input') from error
            if not reader.found:
                raise ValueError('JSON pointer is absent')


def iter_array(path, pointer=(), *, max_record_bytes=DEFAULT_RECORD_BYTES, backend=None):
    yield from _iterate(path, pointer, 'array', max_record_bytes, backend)


def iter_object(path, pointer=(), *, max_record_bytes=DEFAULT_RECORD_BYTES, backend=None):
    yield from _iterate(path, pointer, 'object', max_record_bytes, backend)


def read_metadata(path, pointer=(), *, exclude, max_bytes=2 * 1024**2, backend=None):
    """Read a bounded object header, walking excluded collections strictly."""
    result={}
    size=2
    for key,value in _iterate(path,pointer, 'metadata',max_bytes,backend,exclude):
        size += len(json.dumps(key,ensure_ascii=False).encode('utf-8'))+1
        size += len(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8'))
        size += bool(result)
        if size>max_bytes:
            raise ValueError('JSON metadata exceeds byte budget')
        result[key]=value
    return result


def collection_counts(path, pointers, *, backend=None, container_type='any'):
    """Count children of exact/wildcard containers without loading their data.

    A wildcard is one path component, not an ijson dot-prefix. Counts of nested
    offers are therefore distinct from the number of top-level schema keys.
    """
    import ijson
    patterns = tuple(pointers)
    if container_type not in ('any','array','object'):
        raise ValueError('Invalid counting container type')
    if any(not isinstance(p, tuple) or not all(isinstance(k, str) for k in p) for p in patterns):
        raise ValueError('Count pointers must be tuples of literal keys')
    counts = dict.fromkeys(patterns, 0)
    containers = {}
    def observe(path, event):
        parent = containers.get(len(path)-1)
        containers[len(path)] = event
        for pattern in patterns:
            if (len(path) == len(pattern) + 1 and
                    (container_type == 'any' or parent == 'start_'+('map' if container_type == 'object' else 'array')) and
                    all(a == '*' or a == b for a, b in zip(pattern, path[:-1]))):
                counts[pattern] += 1
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('JSON input missing or symlinked')
    parser = ijson.get_backend(backend) if backend else ijson
    with tempfile.TemporaryDirectory(prefix='mc-json-count-') as folder:
        with sqlite3.connect(str(Path(folder)/'keys.sqlite')) as disk, path.open('rb') as stream:
            disk.execute('PRAGMA cache_size=-2048')
            disk.execute('PRAGMA temp_store=FILE')
            disk.execute('CREATE TABLE keys (frame INTEGER, key TEXT, PRIMARY KEY(frame,key)) WITHOUT ROWID')
            reader = _Reader(parser.basic_parse(stream, use_float=False), None, None,
                             DEFAULT_RECORD_BYTES, disk, observe)
            try:
                for _ in reader.read(reader.next(), ()):
                    raise AssertionError('Counting must not yield records')
                if next(reader.events, None) is not None:
                    raise ValueError('Extra JSON document data')
            except (ijson.JSONError, UnicodeError, OverflowError) as error:
                raise ValueError('Invalid streaming JSON input') from error
    return counts
