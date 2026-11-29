"""MCARC public static HTML adapter. Parsing/apply are pure; collection is separate.

Evidence declares metadata only, never package contents or live download reachability.
"""
from copy import deepcopy
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
import hashlib
import re

SOURCE = 'mcarc_static'
ORIGIN = 'https://mcarc.github.io'
ARCH = {'armv7': 'armeabi-v7a', 'armv8': 'arm64-v8a', 'x86': 'x86',
        'x64': 'x86_64', 'arm': 'arm', 'ARM32': 'ARM32', 'ARM64': 'ARM64'}

class Node:
    def __init__(self, tag='', attrs=(), parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children = []
    def text(self):
        return ''.join(c if isinstance(c, str) else c.text() for c in self.children)
    def has(self, cls):
        return cls in self.attrs.get('class', '').split()
    def all(self, tag=None):
        for child in self.children:
            if isinstance(child, Node):
                if tag is None or child.tag == tag:
                    yield child
                yield from child.all(tag)

class DOM(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append(node)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                self.stack = self.stack[:i]
                break
    def handle_data(self, text):
        self.stack[-1].children.append(text)

def ancestors(node):
    while node.parent:
        node = node.parent
        yield node

def clean(node):
    return re.sub(r'\s+', ' ', node.text().replace('¶', '')).strip()

def tabs(node):
    labels = []
    for block in ancestors(node):
        if not block.has('tabbed-block'):
            continue
        siblings = [c for c in block.parent.children if isinstance(c, Node) and c.has('tabbed-block')]
        labelset = next((c for c in block.parent.parent.children
                         if isinstance(c, Node) and c.has('tabbed-labels')), None)
        if labelset:
            items = [c for c in labelset.children if isinstance(c, Node) and c.tag == 'label']
            if siblings.index(block) < len(items):
                labels.append(clean(items[siblings.index(block)]))
    return labels

def parse_snapshot(pages):
    """Parse complete saved public HTML pages, never an audit-derived expected list."""
    records = {}
    manifest = []
    for page in pages:
        root = DOM(page['html']).root
        articles = list(root.all('article'))
        if not articles:
            raise ValueError('missing MCARC article: ' + page['source_url'])
        article = articles[0]
        branch = page['branch']
        manifest.append({'branch': branch, 'sourceURL': page['source_url'],
                         'sha256': hashlib.sha256(page['html'].encode()).hexdigest()})
        # Selected navigation ancestry carries the actual edition label. The
        # branch is retained as evidence, not interpreted as a Java version.
        nav = []
        for a in root.all('a'):
            if a.has('md-nav__link--active') and a.attrs.get('href') == './':
                for parent in ancestors(a):
                    if parent.tag == 'li':
                        for c in parent.children:
                            if isinstance(c, Node) and c.tag == 'label':
                                nav.append(clean(c))
                break
        page_text = clean(article)
        if 'Windows' in ' '.join(nav) or 'Windows 版' in page_text:
            page_platform = 'windows'
        elif '安卓' in ' '.join(nav) or 'Minecraft 安卓版' in page_text:
            page_platform = 'android'
        else:
            page_platform = None
        heading = ''
        section = []
        for n in article.all():
            if n.tag == 'h2':
                heading, section = clean(n), []
            if n.tag == 'p' and heading:
                section.append(n)
            href = n.attrs.get('href', '')
            if n.tag != 'a' or not href.startswith(('https://','http://')) or not clean(n).startswith('下载'):
                continue
            labs = tabs(n)
            block = next((a for a in ancestors(n) if a.has('tabbed-block')), None)
            if block is None:
                continue
            text = clean(block)
            is_home = branch == 'homepage'
            if is_home:
                mid = re.search(r'ID:\s*([0-9.]+)', text)
                fmt = re.search(r'格式:\s*(\w+)', text)
                if not mid or not fmt:
                    continue
                title_node = next((p for p in block.all('p') if p.has('admonition-title')), None)
                raw = clean(title_node) if title_node else ''
                platform = 'windows' if 'Windows版' in labs else 'android' if any('安卓' in l for l in labs) else None
                edition_labels = labs
            else:
                if not re.search(r'\d+\.\d+', heading):
                    continue
                raw, platform = heading, page_platform
                mid = None
                fmt = None
                edition_labels = nav
            if not platform:
                raise ValueError('platform not evidenced: ' + page['source_url'])
            context = ' '.join(edition_labels)
            variant = ('education' if '教育' in context else 'trial' if '试玩' in context
                       else 'demo' if '演示' in context else 'rtx-beta' if 'RTX Beta' in context else 'ordinary')
            ar = next((l for l in labs if l in ARCH), '')
            if not ar:
                match = re.search(r'架构:\s*(\w+)', text)
                ar = match[1] if match else ''
            filename = unquote(urlsplit(href).path.rsplit('/', 1)[-1])
            filename = filename if re.search(r'\.(apk|appx|msix|ipa|zip|exe)$', filename, re.I) else ''
            details = {}
            for p in block.all():
                if p.tag not in ('p', 'li'):
                    continue
                t = clean(p)
                match = re.match(r'(内部版本号|最低安卓版本|最低系统版本|更新日期|MD5|ID|架构|格式)\s*[:：]\s*(.*)', t)
                if match:
                    details[match[1]] = match[2]
            wiki = [{'title': clean(a), 'url': a.attrs.get('href')} for p in section for a in p.all('a')
                    if 'minecraft.fandom.com' in a.attrs.get('href','') or 'minecraft.wiki' in a.attrs.get('href','')]
            host = urlsplit(href).hostname or ''
            provider = ('ProjectXero 阿里源' if 'projectxero.top' in host else 'OneDrive 世纪互联' if host.endswith('sharepoint.cn')
                        else 'OneDrive（minecraftarchive）' if host.endswith('sharepoint.com') else host)
            suffix = re.fullmatch(r'a?(\d+(?:\.\d+)+)(.*)', raw)
            numeric_base, raw_suffix = (suffix[1], suffix[2]) if suffix else ('', '')
            channel = ('preview' if '最新预览版' in labs else 'beta' if '最新测试版' in labs
                       else 'release' if '最新正式版' in labs else 'unknown')
            early = bool(re.fullmatch(r'a\d.*', raw)) and platform == 'android'
            parts = {'base': numeric_base, 'suffix': raw_suffix,
                     'build_raw': raw_suffix[1:] if re.fullmatch(r'-(?:b|a)\d+', raw_suffix) else '',
                     'revision_raw': raw_suffix[1:] if re.fullmatch(r'-\d+', raw_suffix) else '',
                     'qualifier_raw': raw_suffix if re.fullmatch(r'[a-z]+', raw_suffix) else ''}
            record = {'platform': platform, 'branch': branch, 'rawVersion': raw,
                      'edition': 'education' if variant == 'education' else 'pocket' if early else 'bedrock',
                      'era': 'early-alpha' if early else 'source-unspecified', 'version_parts': parts,
                      'game_base_raw': numeric_base, 'version_suffix_raw': raw_suffix,
                      'variant': variant, 'url': href, 'url_raw': href, 'sourceURL': page['source_url'],
                      'arch_raw': ar, 'arch': ARCH.get(ar, ''), 'architecture_status': 'source-declared' if ar else 'unknown',
                      'filename_raw': filename, 'filename_status': 'source-url' if filename else 'not-disclosed',
                      'artifact': details, 'package_id_raw': mid[1] if mid else '',
                      'provider': provider, 'channel': channel,
                      'identity_status': 'pending', 'identity_reason': 'canonical mapping not independently verified',
                      'evidence': {'tabs': labs, 'navigation': nav, 'download_label': clean(n),
                                   'artifact_text': text, 'section_text': [clean(p) for p in section if not any(p.all('a'))],
                                   'wiki_links': wiki}}
            key = (platform, href)
            if key in records:
                records[key].setdefault('also_listed_on', []).append(record)
            else:
                records[key] = record
    return {'schema': 1, 'source': SOURCE, 'complete': True, 'pages': manifest,
            'records': list(records.values()),
            'limitations': ['HTML declarations only; no binary download/ABI/live-link verification.',
                            'Unverified canonical identities remain pending; raw variants are not merged.']}


def apply(docs, snapshot):
    """Return deep-copied documents/report; never perform IO or change other sources.

    Physical URL is a preservation key, NOT authority for canonical release mapping.
    Ambiguous names use isolated raw identities with an explicit pending status.
    """
    if not snapshot.get('complete') or snapshot.get('source') != SOURCE:
        raise ValueError('incomplete/wrong-source snapshot; keep previous catalog')
    out = deepcopy(docs)
    old_urls = {(d, o['url']) for d, doc in docs.items() for v in doc.get('versions', [])
                for o in v.get('offers', []) if o.get('source') == SOURCE}
    by_url = {}
    by_key = {}
    for d, doc in out.items():
        for v in doc.get('versions', []):
            by_key[(d, v['v'])] = v
            for o in v.get('offers', []):
                if o.get('source') == SOURCE:
                    by_url.setdefault((d, o['url']), []).append((v, o))
    touched = {}
    for record in snapshot['records']:
        d, url = record['platform'], record['url']
        if d not in out:
            out[d] = {'device': d, 'versions': [], 'directories': []}
        variant = record['variant']
        old = by_url.get((d, url), [])
        isolated = variant != 'ordinary'
        # Keep ordinary pre-existing URL location; never relocate other sources.
        if old and not isolated:
            version = old[0][0]
        else:
            raw = re.sub(r'^(?:v|beta\s+)', '', record['rawVersion'])
            key = raw + (' [MCARC ' + variant + ']' if isolated else '')
            # Early alpha stays raw: a0.1.3j and a0.1.3-1 are not synonyms.
            if (d, key) not in by_key:
                version = {'v': key, 'device': d, 'channel': record['channel'],
                           'channels': [] if record['channel'] == 'unknown' else [record['channel']],
                           'released': '', 'notes': '', 'meta': {}, 'fsrc': {},
                           'sources': [SOURCE], 'offers': []}
                major = re.search(r'(\d+\.\d+)', raw)
                version['major'] = major[1] if major else '其他'
                out[d]['versions'].append(version)
                by_key[(d, key)] = version
            version = by_key[(d, key)]
        if isolated:
            for prev, offer in old:
                if prev is not version and offer in prev['offers']:
                    prev['offers'].remove(offer)
                    touched[id(prev)] = prev
            old = [(v, o) for v, o in old if v is version]
        source_meta = version.setdefault('meta', {}).setdefault(SOURCE, {})
        source_meta.setdefault('source_records', [])
        source_meta['variant'] = variant
        source_meta['identity_status'] = 'pending'
        source_meta['identity_reason'] = 'source-only raw identity; await exact authoritative mapping'
        if record not in source_meta['source_records']:
            source_meta['source_records'].append(deepcopy(record))
        current = [o for v, o in old if v is version]
        if not current:
            o = {'source': SOURCE, 'provider': record['provider'], 'kind': 'direct',
                 'url': url, 'size': None, 'checksum_type': '', 'checksum': '',
                 'scope': 'file', 'password': '', 'note': '旧版归档 · 版本归属待核'}
            version['offers'].append(o)
            current = [o]
        for offer in current:
            offer.update({'arch': record['arch'], 'arch_raw': record['arch_raw'],
                          'rawVersion': record['rawVersion'], 'filename_raw': record['filename_raw'],
                          'artifact': deepcopy(record['artifact']), 'variant': variant,
                          'sourceURL': record['sourceURL'], 'identity_status': 'pending',
                          'architecture_status': record['architecture_status']})
        touched[id(version)] = version
    for v in touched.values():
        nonstatic = [s for s in v.get('sources', []) if s != SOURCE]
        v['sources'] = nonstatic + ([SOURCE] if any(o['source'] == SOURCE for o in v['offers']) else [])
        v['offer_count'] = len(v['offers'])
        v['providers'] = sorted({o['provider'] for o in v['offers']})
    expected = {(r['platform'], r['url']) for r in snapshot['records']}
    actual = {(d, o['url']) for d, doc in out.items() for v in doc.get('versions', [])
              for o in v.get('offers', []) if o.get('source') == SOURCE}
    missing = expected - actual
    if missing:
        raise ValueError('source URL loss')
    return out, {'source': SOURCE, 'expected_urls': len(expected), 'retained_urls': len(expected & actual),
                 'before_urls': len(old_urls), 'added_urls': len(expected - old_urls),
                 'missing_urls': len(missing), 'retained_previous_extra_urls': len(actual - expected),
                 'pending_identity_records': len(snapshot['records']),
                 'limitations': snapshot.get('limitations', [])}


def collect(base, fetch=None, max_age=86400, origin=ORIGIN):
    """Collect HTML with TTL under BASE/cache; publish only a complete snapshot.

    `fetch(url)->str` can reuse production HTTP helpers or offline saved responses.
    No absolute audit paths, package requests, or hidden installer probes.
    """
    from pathlib import Path
    from urllib.parse import urljoin
    from urllib.request import Request, urlopen
    import json
    import os
    import time
    cache = Path(base) / 'cache' / SOURCE
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / 'snapshot.json'
    if target.exists() and time.time() - target.stat().st_mtime <= max_age:
        snapshot = json.loads(target.read_text(encoding='utf-8'))
        if snapshot.get('complete'):
            return snapshot
    if fetch is None:
        def fetch(url):
            request = Request(url, headers={'User-Agent': 'Gamelib-MCARC-metadata/1.0'})
            with urlopen(request, timeout=60) as response:
                if response.status != 200:
                    raise OSError('MCARC HTTP status ' + str(response.status))
                return response.read().decode('utf-8')
    def html(url):
        key = hashlib.sha256(url.encode()).hexdigest() + '.html'
        path = cache / key
        if path.exists() and time.time() - path.stat().st_mtime <= max_age:
            return path.read_text(encoding='utf-8')
        text = fetch(url)
        if not text or '<article' not in text:
            raise ValueError('incomplete MCARC HTML: ' + url)
        temporary = path.with_suffix('.pending')
        temporary.write_text(text, encoding='utf-8')
        os.replace(temporary, path)
        return text
    home = origin.rstrip('/') + '/'
    pages = [{'branch': 'homepage', 'source_url': home, 'html': html(home)}]
    seen = set()
    index = 0
    while index < len(pages):
        page = pages[index]
        index += 1
        for link in DOM(page['html']).root.all('a'):
            absolute = urljoin(page['source_url'], link.attrs.get('href', ''))
            split = urlsplit(absolute)
            if split.netloc != urlsplit(home).netloc or split.query or split.fragment:
                continue
            branch = split.path.lstrip('/')
            if not re.fullmatch(r'(?:Android(?:-Demo|-Trial|-Education)?|Windows|iOS)/[^/]+/', branch):
                continue
            if branch in seen:
                continue
            seen.add(branch)
            if len(seen) > 500:
                raise ValueError('MCARC navigation safety bound exceeded')
            pages.append({'branch': branch, 'source_url': absolute, 'html': html(absolute)})
    if not seen:
        raise ValueError('MCARC branch navigation missing')
    # Branch records have canonical precedence over duplicate homepage cards.
    pages = sorted(pages, key=lambda p: (p['branch'] == 'homepage', p['branch']))
    snapshot = parse_snapshot(pages)
    pending = target.with_suffix('.pending')
    pending.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(pending, target)
    return snapshot
