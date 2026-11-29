"""Loopback-only transport for sealed GitHub or server-local publications.

Authentication remains in the existing reverse proxy. The default mode reads
GitHub directly; the optional ``MC_RELAY_LOCAL_ROOT`` mode reads a verified,
immutable server publication selected by the deployment synchronizer.
"""
from collections import OrderedDict
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import quote, unquote, urlsplit
import urllib.error
import urllib.request

REPO = 'WolfeOvO/minecraft-site-public'
TOKEN_FILE = Path(os.environ.get('MC_RELAY_TOKEN_FILE', '/home/hermes/.config/gh/hosts.yml'))
LOCAL_ROOT = Path(os.environ['MC_RELAY_LOCAL_ROOT']) if os.environ.get('MC_RELAY_LOCAL_ROOT') else None
LOCAL_HOSTING = os.environ.get('MC_RELAY_HOSTING', 'server-local-publication')
MAX_FILE = 25 * 1024**2
MAX_CACHE = 64 * 1024**2
_state_lock = threading.Lock()
_state = None
_state_at = 0
_cache_lock = threading.Lock()
_cache = OrderedDict()
_cache_bytes = 0
HOST_SITES = {'127.0.0.1':'mc', 'localhost':'mc', 'mc.wolfeovo.top':'mc',
              'mc.wolfe.tw.kg':'mc', 'game.wolfeovo.top':'game', 'svdl.wolfeovo.top':'svdl'}


def site_for_host(host):
    return HOST_SITES.get(host)


def read_token(path=TOKEN_FILE):
    text = Path(path).read_text().strip()
    if str(path).endswith(('.yml', '.yaml')):
        return next((line.split('oauth_token:', 1)[1].strip().strip('\"\'')
                     for line in text.splitlines() if 'oauth_token:' in line), '')
    return text


def remote(url, limit):
    token = read_token()
    if not token:
        raise RuntimeError('GitHub read authorization unavailable')
    # Both origins are fixed here, never derived from a request path or manifest.
    if urlsplit(url).hostname not in {'api.github.com', 'raw.githubusercontent.com'}:
        raise ValueError('Unapproved GitHub transport origin')
    request = urllib.request.Request(url, headers={
        'Authorization': 'Bearer ' + token, 'User-Agent': 'MCReadOnlyRelay/1.0',
        'Accept': 'application/vnd.github+json' if 'api.github.com/' in url else '*/*'})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('GitHub response exceeds bounded metadata/file size')
    return data


def publication(site='mc'):
    global _state, _state_at
    with _state_lock:
        local = LOCAL_ROOT.resolve(strict=True) if LOCAL_ROOT is not None else None
        if (_state is not None and time.monotonic() - _state_at < 30
                and _state['local_root'] == (str(local) if local is not None else '')):
            return dict(_state, site=site, files=_state['sites'][site])
        if local is not None:
            document = json.loads((local / 'publication.json').read_text())
            commit = document.get('producer_commit') or document.get('source_commit')
            sites = document.get('sites') or {}
            if document.get('schema') != 1:
                raise ValueError('Invalid local publication schema')
        else:
            document = None
            commit = json.loads(remote('https://api.github.com/repos/' + REPO + '/git/ref/heads/pages-release', 65536))['object']['sha']
            sites = None
        if not re.fullmatch(r'[0-9a-f]{40}', commit):
            raise ValueError('Invalid GitHub publication commit')
        row = None
        if sites is None:
            row = json.loads(remote('https://raw.githubusercontent.com/' + REPO + '/' + commit + '/publication.json', 2 * 1024**2))
            sites = row.get('sites') or {}
        source_document = document if document is not None else row
        if source_document is None or source_document.get('schema') != 1 or not isinstance(sites.get('mc'), dict):
            raise ValueError('Incomplete GitHub MC publication')
        for name,files in sites.items():
            if (name not in {'mc','game','svdl'} or not isinstance(files,dict) or 'index.html' not in files
                    or any(not isinstance(k,str) or not re.fullmatch(r'[0-9a-f]{64}',str(v)) for k,v in files.items())):
                raise ValueError('Invalid publication file map')
        producer_run = document.get('producer_run') if document is not None else (row or {}).get('producer_run')
        _state = {'commit': commit, 'sites': sites, 'producer_run': producer_run,
                  'local_root': str(local) if local is not None else ''}
        _state_at = time.monotonic()
        return dict(_state, site=site, files=sites[site])


def resolve(path, files):
    decoded = unquote(path)
    if (not decoded.startswith('/') or any(ord(c) < 32 for c in decoded) or '\\' in decoded
            or '%' in decoded or any(part in {'.', '..'} for part in decoded.split('/'))):
        return None, None
    rel = decoded.lstrip('/')
    if any(part in {'.git', '_worker.js', '_headers', '_routes.json'} for part in rel.split('/')):
        return None, None
    if not rel or decoded.endswith('/'):
        target = rel + 'index.html'
        return (target, None) if target in files else (None, None)
    if rel in files:
        return rel, None
    if rel + '/index.html' in files:
        return None, path + '/'
    if rel + '.html' in files:
        return rel + '.html', None
    return None, None


def checked_body(body, expected):
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError('GitHub file differs from sealed publication')
    return body


def content(state, rel):
    global _cache_bytes
    expected = state['files'][rel]
    site = state.get('site','mc')
    key = (site, rel, expected)
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    if site not in {'mc','game','svdl'}:
        raise ValueError('Unapproved site namespace')
    if state.get('local_root'):
        root = Path(state['local_root']).resolve()
        target = (root / 'sites' / site / rel).resolve()
        if not target.is_relative_to(root / 'sites' / site) or not target.is_file():
            raise ValueError('Local publication path is unavailable')
        with target.open('rb') as stream:
            body = stream.read(MAX_FILE + 1)
        if len(body) > MAX_FILE:
            raise ValueError('Local publication file exceeds bounded size')
    else:
        url = 'https://raw.githubusercontent.com/' + REPO + '/' + state['commit'] + '/sites/' + site + '/' + quote(rel, safe='/')
        body = remote(url, MAX_FILE)
    body = checked_body(body, expected)
    with _cache_lock:
        if key not in _cache:
            _cache[key] = body
            _cache_bytes += len(body)
        while _cache_bytes > MAX_CACHE or len(_cache) > 256:
            _old, removed = _cache.popitem(last=False)
            _cache_bytes -= len(removed)
    return body


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'MCGitHubRelay/1.0'

    def log_message(self, format, *args):
        pass

    def send(self, status, body=b'', kind='text/plain; charset=utf-8', location=None, commit=None):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'private, no-store, max-age=0, no-transform')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-MC-Hosting', LOCAL_HOSTING if LOCAL_ROOT is not None else 'github-readonly-relay')
        if commit:
            self.send_header('X-MC-Publication', commit)
        if location:
            self.send_header('Location', location)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_GET(self):
        site = site_for_host(self.headers.get('Host', '').split(':')[0])
        if site is None:
            return self.send(403)
        request = urlsplit(self.path)
        try:
            state = publication(site)
            rel, redirect = resolve(request.path, state['files'])
            if redirect:
                return self.send(301, location=redirect + ('?' + request.query if request.query else ''))
            if rel is None:
                return self.send(404, b'Not found')
            body = content(state, rel)
            kind = mimetypes.guess_type(rel)[0] or 'application/octet-stream'
            if kind.startswith('text/') or kind in {'application/json', 'application/javascript'}:
                kind += '; charset=utf-8'
            return self.send(200, body, kind, commit=state['commit'])
        except (OSError, ValueError, KeyError, TypeError, RuntimeError):
            return self.send(503, b'Sealed GitHub publication temporarily unavailable')

    do_HEAD = do_GET


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', int(os.environ.get('MC_RELAY_PORT', '8899'))), Handler)
    server.daemon_threads = True
    server.serve_forever()
