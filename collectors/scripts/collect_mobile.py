"""Lightweight public metadata collector; never requests APK/IPA or redirect tokens.

Use existing production caches by default. --refresh refreshes only Xiaobu JSON
and MCPELIFE HTML (TTL); Catpan/MCDL reuse their owning sync jobs' raw caches.
A complete snapshot is written atomically only after all page guards pass.
"""
import argparse
import gzip
import html
import json
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

HOST = 'https://mcpelife.com/'
LIST = re.compile(r'https://mcpelife\.com/(?:download/)?minecraft(?:-pe)?-\d+(?:-\d+)+/')


def slug(path):
    return re.sub(r'[^0-9a-zA-Z]+', '_', path).strip('_')[:150]


def require_page(text, path):
    if not text or not re.search(r'<h1\b', text, re.I) or any(x in text.lower() for x in ['just a moment...', 'cf-chl-', 'verify you are human']):
        raise ValueError('incomplete public HTML: ' + path)
    return text


def collect_mcpelife(reader, extra_pages):
    first = require_page(reader('download/'), 'download/')
    total = max([int(n) for n in re.findall(r'/download/page/(\d+)/', first)] or [1])
    pages = set(LIST.findall(first)) | set(extra_pages)
    for n in range(2, total + 1):
        path = f'download/page/{n}/'
        text = require_page(reader(path), path)
        if not LIST.search(text):
            raise ValueError('incomplete index page: ' + path)
        pages.update(LIST.findall(text))
    if not pages:
        raise ValueError('incomplete index: no source pages')
    records = []
    for page in sorted(pages):
        path = page.removeprefix(HOST)
        hub = require_page(reader(path), path)
        raw = re.search(r'minecraft(?:-pe)?-(\d+(?:-\d+)*)/$', page).group(1).replace('-', '.')
        titles = re.findall(r'<h1[^>]*>(.*?)</h1>', hub, re.S | re.I)
        title = html.unescape(re.sub('<[^>]+>', '', titles[0])) if titles else ''
        nums = sorted({int(n) for n in re.findall(re.escape(page) + r'download/(\d+)/', hub)})
        texts = [hub]
        subs = []
        for n in nums:
            sub = path + f'download/{n}/'
            text = require_page(reader(sub), sub)
            texts.append(text)
            subs.append(HOST + sub)
        targets = set()
        apks = set()
        for text in texts[1:] if nums else texts:
            # Source target anchors only; exclude image/script URLs and unrelated links.
            for tag in re.findall(r'<a\b[^>]*>', text, re.I):
                if 'newmc-download-primary' in tag:
                    match = re.search(r'href=["\']([^"\']+)["\']', tag)
                    if match:
                        targets.add(html.unescape(match.group(1)))
            for url in re.findall(r'https?://[^\s"\'<>]+', text):
                url = html.unescape(url)
                if re.search(r'\.apk(?:[?#]|$)', url, re.I):
                    apks.add(url)
                if re.search(r'\.(?:apk|ipa|appx|apks)(?:[?#]|$)', url, re.I) or (
                        nums and (url.startswith(('https://dl.mcpelife.com/', 'https://dl.minecraftandroid.net/')))):
                    targets.add(url)
        records.append({'page': page, 'version': raw, 'raw_name': raw, 'title': title,
                        'category': '/download/minecraft' in page, 'subpages': subs,
                        'apk_urls': sorted(apks), 'targets': sorted(targets)})
    return records


def read_catpan(root):
    root = Path(root)
    shares = json.loads((root / 'shares.json').read_text())
    shares = shares.get('value', shares) if isinstance(shares, dict) else shares
    trees = {}
    for p in sorted((root / 'tree').glob('*.json')):
        value = json.loads(p.read_text())
        trees[p.stem] = value.get('value', value) if isinstance(value, dict) else value
    return {'shares': shares, 'trees': trees}


def read_mcdl(root):
    root = Path(root)
    first = json.loads((root / 'page1.json').read_text())
    total = int(first['totalPages'])
    rows = []
    for n in range(1, total + 1):
        p = root / f'page{n}.json'
        if not p.exists():
            raise ValueError('incomplete MCDL page ' + str(n))
        doc = json.loads(p.read_text())
        if doc.get('totalPages') != total or not doc.get('data'):
            raise ValueError('incomplete MCDL pagination')
        rows.extend(doc['data'])
    if len({r['id'] for r in rows}) != len(rows):
        raise ValueError('duplicate MCDL resource IDs')
    return rows


def fetch_metadata(url):
    if re.search(r'\.(apk|ipa|apks|msix|appx)([?#]|$)', url, re.I) or 'redirect?' in url:
        raise ValueError('not a public metadata endpoint')
    with urlopen(Request(url, headers={'User-Agent': 'Gamelib-Metadata/1.0'}), timeout=30) as response:
        if response.status != 200:
            raise ValueError('metadata HTTP status ' + str(response.status))
        body = response.read(4_000_001)
        if len(body) > 4_000_000:
            raise ValueError('metadata response too large')
        return body.decode('utf-8')


def read_mcdl_targets(path, rows):
    """Saved redirect tokens rotate; resource id and platform/raw stay stable."""
    from urllib.parse import urlsplit, parse_qs
    cache = json.loads(Path(path).read_text()) if Path(path).exists() else {}
    resources = {str(r['id']): r for r in rows}
    targets = {}
    for token, url in cache.items():
        if not isinstance(url, str) or not url.startswith('https://'):
            continue
        if token.startswith('redacted:mcdl:'):
            fields = token.split(':')
            ids = fields[2:3] if len(fields) == 4 else []
        else:
            p = urlsplit(token)
            ids = parse_qs(p.query).get('id') or []
            if p.hostname != 'api.mc.minebbs.com' or p.path != '/api/v1/redirect':
                continue
        if len(ids) != 1 or not ids[0].isdigit():
            continue
        row = resources.get(ids[0])
        if row is None:
            continue
        targets[(ids[0], url)] = {'resource_id': row['id'], 'platform': row['platform'],
                                 'raw_version': row['version'], 'url': url}
    return [targets[key] for key in sorted(targets)]


def collect(cache, previous=None, refresh=False, extras=(), fetch=fetch_metadata):
    cache = Path(cache)
    previous = previous or {}
    def reader(path):
        p = cache / 'mcpelife' / (slug(path) + '.html.gz')
        ttl = 3600 if path.startswith('download') else 30 * 86400
        if p.exists() and (not refresh or time.time() - p.stat().st_mtime < ttl):
            return gzip.decompress(p.read_bytes()).decode('utf-8')
        if not refresh:
            raise ValueError('incomplete metadata cache: ' + path)
        text = require_page(fetch(HOST + path), path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix('.tmp')
        tmp.write_bytes(gzip.compress(text.encode()))
        tmp.replace(p)
        return text
    extra = {r['page'] for r in previous.get('mcpelife', [])} | set(extras)
    if refresh:
        index = fetch(HOST + 'sitemap_index.xml')
        if '<sitemapindex' not in index:
            raise ValueError('incomplete sitemap index')
        for url in re.findall(r'<loc>(https://mcpelife.com/[^<]+)</loc>', index):
            text = fetch(url)
            if '<urlset' not in text:
                raise ValueError('incomplete sitemap: ' + url)
            extra.update(LIST.findall(text))
    xbu_path = cache / 'xiaobu' / 'data.json'
    xbu = json.loads(fetch('https://mcdl.xbu.hk/api/data')) if refresh else json.loads(xbu_path.read_text())
    if not all(xbu.get('versions', {}).get(k) for k in ['stable', 'beta']):
        raise ValueError('incomplete Xiaobu buckets')
    records = collect_mcpelife(reader, extra)
    prior_by_page={row['page']:row for row in previous.get('mcpelife',[])}
    for record in records:
        old=prior_by_page.get(record['page'],{})
        if old.get('observations'):
            record['observations']=old['observations']
    result = {'schema': 1, 'xiaobu': xbu, 'catpan': read_catpan(cache / 'catpan'),
              'mcdl': read_mcdl(cache / 'mcdl'), 'mcpelife': records}
    result['mcdl_targets'] = read_mcdl_targets(cache / 'mcdl_redirects.json', result['mcdl'])
    if previous and len(result['mcpelife']) < len(previous.get('mcpelife', [])):
        raise ValueError('incomplete source enumeration regression')
    return result


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    tmp.replace(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--extra-pages', type=Path)
    args = parser.parse_args()
    previous = json.loads(args.snapshot.read_text()) if args.snapshot.exists() else {}
    extra = json.loads(args.extra_pages.read_text()) if args.extra_pages else []
    result = collect(args.cache, previous, args.refresh, extra)
    atomic_json(args.snapshot, result)
    print(json.dumps({'mcdl': len(result['mcdl']), 'mcpelife': len(result['mcpelife']),
                      'catpan_shares': len(result['catpan']['shares'])}))
