"""Opt-in child-process JSON counters; never record JSON content or credentials.

Read opens and Python json.loads calls are different measurements. Loads of
anonymous strings are attributed to the call site, not guessed to a filename.
Only normally exited Python processes flush complete counters; a failed stage
cannot treat these counters as a complete observation of killed descendants.
"""
import atexit
from collections import Counter
import json
import os
from pathlib import Path
import sys
import time


_INSTALLED = False


class _ReadText(str):
    pass


class _ReadBytes(bytes):
    pass


def install():
    global _INSTALLED
    if _INSTALLED or not os.environ.get('MC_JSON_PROFILE_DIR'):
        return
    _INSTALLED = True
    output = Path(os.environ['MC_JSON_PROFILE_DIR'])
    roots = tuple(Path(p).absolute() for p in json.loads(os.environ['MC_JSON_PROFILE_ROOTS']))
    counters = Counter()
    original_loads = json.loads
    original_dumps = json.dumps
    original_text = Path.read_text
    original_bytes = Path.read_bytes
    active = True
    started = time.time_ns()

    def in_scope(path):
        return any(path.is_relative_to(root) for root in roots)

    def tag_read(method, result_type):
        def read(self, *args, **kwargs):
            value = method(self, *args, **kwargs)
            absolute = self.absolute()
            if self.suffix.lower() == '.json' and in_scope(absolute):
                tagged = result_type(value)
                tagged.profile_path = str(absolute)
                return tagged
            return value
        return read

    def opened(event, args):
        if not active or event != 'open':
            return
        filename, mode, flags = args
        if not isinstance(filename, (str, bytes, os.PathLike)):
            return
        if isinstance(mode, str) and not ('r' in mode or '+' in mode):
            return
        if mode is None and (flags & os.O_ACCMODE) == os.O_WRONLY:
            return
        try:
            path = Path(os.fsdecode(filename)).absolute()
            if path.suffix.lower() in ('.json', '.jsonc', '.xml') and in_scope(path):
                counters['open', str(path), ''] += 1
        except (ValueError, OSError):
            pass

    def loads(*args, **kwargs):
        frame = sys._getframe(1)
        try:
            caller = str(Path(frame.f_code.co_filename).absolute())
            line = frame.f_lineno
            # json.load delegates to loads with its real input file in scope.
            stream = frame.f_locals.get('fp') if frame.f_globals.get('__name__') == 'json' else None
            filename = getattr(stream, 'name', None)
            path = str(Path(filename).absolute()) if isinstance(filename, str) else ''
            if args:
                path = getattr(args[0], 'profile_path', path)
            counters['parse', path, caller + ':' + str(line)] += 1
        finally:
            del frame
        return original_loads(*args, **kwargs)

    def flush():
        nonlocal active
        active = False
        output.mkdir(parents=True, exist_ok=True)
        path = output / (str(os.getpid()) + '-' + str(started) + '.jsonl')
        with path.open('x', encoding='utf-8') as stream:
            for (kind, filename, caller), count in sorted(counters.items()):
                row = {'kind': kind, 'path': filename, 'caller': caller, 'count': count,
                       'pid': os.getpid(), 'process_started_ns': started}
                stream.write(original_dumps(row, ensure_ascii=False, sort_keys=True) + '\n')

    sys.addaudithook(opened)
    Path.read_text = tag_read(original_text, _ReadText)
    Path.read_bytes = tag_read(original_bytes, _ReadBytes)
    json.loads = loads
    atexit.register(flush)
