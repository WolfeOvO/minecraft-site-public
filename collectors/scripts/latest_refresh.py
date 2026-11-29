#!/usr/bin/env python3
"""Bounded fresh publication evidence, independent of package availability.

Only latest_releases.json is the public commit point. Never reuse stale cache on
failure. Transport is injectable for real-response offline replay. Education is
intentionally excluded; Windows evidence is family-level, not Win32/UWP proof.
"""
import argparse
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
from urllib.parse import urlencode
from latest_wiki_parser import parse_record, parse_infobox, platforms, version_key, field

SEEDS = ('基岩版版本记录', '基岩版版本记录/开发版本')
PLATFORMS = ('android', 'ios', 'windows')
MANIFEST = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'


def semantic_fingerprint(value):
    """Stable evidence identity; transport retrieval time is not a publication."""
    def clean(item):
        if isinstance(item, dict):
            return {k: clean(v) for k, v in item.items() if k != 'retrieved_at'}
        if isinstance(item, list):
            return [clean(v) for v in item]
        return item
    payload = json.dumps(clean(value), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode()).hexdigest()


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def atomic_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def http_json(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'GamelibLatestRefresh/1.0 (publication evidence)', 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=45) as response:
        if response.status != 200:
            raise ValueError(f'HTTP {response.status}: {url}')
        return json.load(response)


def wiki_url(titles):
    return 'https://zh.minecraft.wiki/api.php?' + urlencode({
        'action': 'query', 'prop': 'revisions|info', 'rvprop': 'ids|timestamp|content',
        'rvslots': 'main', 'inprop': 'url', 'redirects': '1', 'format': 'json',
        'formatversion': '2', 'titles': '|'.join(titles), 'maxlag': '5'})


def decode_pages(data, requested, retrieved):
    if 'error' in data or 'warnings' in data or 'continue' in data:
        raise ValueError('Wiki API error/warning/truncation: ' + str(data.get('error') or data.get('warnings') or data.get('continue')))
    query = data.get('query', {})
    aliases = {a['from']: a['to'] for a in query.get('normalized', []) + query.get('redirects', [])}
    pages = {}
    for page in query.get('pages', []):
        if page.get('missing') is not None or page.get('invalid') is not None or not page.get('revisions'):
            raise ValueError('Wiki missing/invalid revision: ' + page.get('title', '?'))
        rev = page['revisions'][0]
        wt = rev.get('slots', {}).get('main', {}).get('content')
        if not wt or not rev.get('revid') or not rev.get('timestamp') or not page.get('fullurl'):
            raise ValueError('Wiki incomplete evidence: ' + page['title'])
        pages[page['title']] = {'wiki_title': page['title'], 'url': page['fullurl'],
            'revid': rev['revid'], 'revision_time': rev['timestamp'],
            'retrieved_at': retrieved, 'wikitext': wt}
    result = {}
    for title in requested:
        target, seen = title, set()
        while target in aliases:
            if target in seen:
                raise ValueError('Wiki redirect cycle')
            seen.add(target)
            target = aliases[target]
        if target not in pages:
            raise ValueError('Wiki partial response: ' + title)
        result[title] = pages[target]
    return result


def dev_candidates(wt):
    # Bullet entries only; section parents and plans are not publication evidence.
    titles = []
    for line in wt.splitlines():
        if line.startswith('*'):
            for title in re.findall(r'\[\[(基岩版\d+(?:\.\d+)+)(?=[|\]])', line):
                if title not in titles:
                    titles.append(title)
    return titles


def build_entries(pages, release_rows, dev_titles):
    entries = []
    for requested, page in pages.items():
        if requested in SEEDS:
            continue
        wt = page['wikitext']
        parsed = parse_infobox(wt)
        if parsed['edition'].strip().lower() != 'bedrock':
            raise ValueError('Not a Bedrock infobox: ' + requested)
        intro = wt.split('\n}}', 1)[-1].split('\n==', 1)[0]
        plain = re.sub(r"'{2,}", '', intro)
        names = {}
        if requested in release_rows:
            match = re.fullmatch(r'基岩版(\d+(?:\.\d+)+)', requested)
            for platform, date in release_rows[requested].items():
                if platform in PLATFORMS:
                    info_date = parsed['dates'].get(platform)
                    if not info_date or info_date != date:
                        raise ValueError(f'Conflicting/missing date: {requested} {platform}')
                    names[platform] = (match[1], 'release', date, 'exact_release_table+infobox_date')
        elif requested in dev_titles:
            for match in re.finditer(r'(Beta|Preview)\s+(\d+(?:\.\d+)+)\s*[（(]([^）)]+)[）)]', plain, re.I):
                for platform in platforms(match[3]):
                    date = parsed['dates'].get(platform)
                    if not date:
                        raise ValueError(f'Missing development date: {requested} {platform}')
                    value = (match[2], match[1].lower(), date, 'exact_dev_list+platform_intro+infobox_date')
                    if platform in names and names[platform] != value:
                        raise ValueError(f'Ambiguous platform intro: {requested} {platform}')
                    names[platform] = value
            expected_scopes = set(platforms(parsed['internal_raw'] + parsed['date_raw'] + field(wt, 'build')))
            if expected_scopes - set(names):
                raise ValueError('Infobox platform has no explicit development intro: ' + requested + ' ' + str(sorted(expected_scopes - set(names))))
            if not names:
                raise ValueError('Missing explicit platform Beta/Preview: ' + requested)
        for platform, (raw, channel, date, basis) in names.items():
            base = {k: page[k] for k in ('wiki_title', 'url', 'revid', 'revision_time', 'retrieved_at')}
            base.update(platform=platform, raw=raw, key=version_key(raw, platform), channel=channel,
                        date=date, basis=basis, role='release_name' if channel == 'release' else 'development_name')
            entries.append(base)
            # Unscoped internal values are deliberately not promoted to any platform.
            for internal in parsed['internal'][platform]:
                entries.append(dict(base, raw=internal, key=version_key(internal, platform),
                                    role='internal', basis='platform_infobox_internal'))
    return entries


def refresh(data_dir, cache_dir, project_root, *, transport=http_json, per_platform=3, dev_limit=12):
    data_dir, cache_dir, project_root = map(Path, (data_dir, cache_dir, project_root))
    cache_dir.mkdir(parents=True, exist_ok=True)
    status = {'started_at': utcnow(), 'ok': False, 'requests': [], 'index': str(data_dir / 'latest_releases.json')}
    lock = (cache_dir / 'latest_refresh.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not 1 <= per_platform <= 5 or not 1 <= dev_limit <= 24:
            raise ValueError('candidate bounds: per-platform 1..5, dev-limit 1..24')
        run_dir = cache_dir / ('run-' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ'))
        run_dir.mkdir()

        def fetch(url):
            item = {'url': url, 'retrieved_at': utcnow()}
            status['requests'].append(item)
            try:
                result = transport(url)
                if not isinstance(result, dict):
                    raise ValueError('non-object JSON response')
                item['ok'] = True
                atomic_json(run_dir / f'request-{len(status["requests"]):02}.json', dict(item, response=result))
                return result, item['retrieved_at']
            except Exception as exc:
                item.update(ok=False, error=f'{type(exc).__name__}: {exc}')
                raise

        response, retrieved = fetch(wiki_url(SEEDS))
        seed_pages = decode_pages(response, SEEDS, retrieved)
        rows = parse_record(seed_pages[SEEDS[0]]['wikitext'])
        selected = set()
        required = {}
        for platform in PLATFORMS:
            recent = sorted((t for t, dates in rows.items() if platform in dates),
                            key=lambda t: (rows[t][platform], tuple(map(int, re.findall(r'\d+', t)))), reverse=True)[:per_platform]
            if not recent:
                raise ValueError('No release seed evidence: ' + platform)
            required[platform] = recent[0]
            selected.update(recent)
        development = dev_candidates(seed_pages[SEEDS[1]]['wikitext'])[:dev_limit]
        if not development:
            raise ValueError('No development seed candidates')
        selected.update(development)
        # Current maximum 39 titles: one bounded API batch; never full-library crawl.
        response, retrieved = fetch(wiki_url(sorted(selected)))
        pages = decode_pages(response, sorted(selected), retrieved)
        entries = build_entries(pages, rows, development)
        manifest, retrieved = fetch(MANIFEST)
        # Import only the pure renderer compiler at the explicitly selected root.
        spec = importlib.util.spec_from_file_location('latest_compiler', project_root / 'minecraft/latest.py')
        compiler = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compiler)
        index = compiler.compile_index(entries, manifest)
        for platform in ('android', 'ios', 'windows', 'java'):
            branches = index.get('devices', {}).get(platform, {})
            if set(branches) != {'release', 'development'}:
                raise ValueError('Incomplete latest evidence: ' + platform)
            for branch, evidence in branches.items():
                if not evidence.get('name') or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', evidence.get('date') or '') or evidence.get('scope') != 'platform_exact':
                    raise ValueError('Incomplete latest fields: ' + platform + '/' + branch)
                datetime.date.fromisoformat(evidence['date'])
                if not evidence.get('url') or not evidence.get('channel') or not evidence.get('keys'):
                    raise ValueError('Missing latest identity: ' + platform + '/' + branch)
                if platform == 'java':
                    if not re.fullmatch(r'[0-9a-f]{40}', evidence.get('sha1') or ''):
                        raise ValueError('Invalid Piston SHA1')
                    datetime.datetime.fromisoformat(evidence.get('releaseTime') or '')
        for platform, title in required.items():
            if index['devices'][platform]['release']['date'] != rows[title][platform]:
                raise ValueError('Latest release seed not represented: ' + platform)
        atomic_json(run_dir / 'entries.json', entries)
        atomic_json(run_dir / 'manifest.json', manifest)
        target = data_dir / 'latest_releases.json'
        fingerprint = semantic_fingerprint(index)
        changed = True
        if target.exists():
            try:
                changed = semantic_fingerprint(json.loads(target.read_text())) != fingerprint
            except (ValueError, UnicodeError):
                pass  # A complete verified result may replace a malformed old index.
        status.update(ok=True, changed=changed, semantic_fingerprint=fingerprint,
                      candidate_count=len(selected), entry_count=len(entries), run_dir=str(run_dir))
        # Keep this the last fallible operation before status reporting.
        if changed:
            atomic_json(target, index)
    except Exception as exc:
        status.update(ok=False, error=f'{type(exc).__name__}: {exc}')
    finally:
        status['finished_at'] = utcnow()
        atomic_json(cache_dir / 'latest_refresh_status.json', status)
        lock.close()
    print(json.dumps(status, ensure_ascii=False))
    return 0 if status['ok'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path('/data/minecraft-sources/data'))
    parser.add_argument('--cache-dir', type=Path, default=Path('/data/minecraft-sources/cache/latest-refresh'))
    parser.add_argument('--project-root', type=Path, default=Path('/data/minecraft-sources'))
    parser.add_argument('--per-platform', type=int, default=3)
    parser.add_argument('--dev-limit', type=int, default=12)
    args = parser.parse_args()
    return refresh(args.data_dir, args.cache_dir, args.project_root,
                   per_platform=args.per_platform, dev_limit=args.dev_limit)


if __name__ == '__main__':
    sys.exit(main())
