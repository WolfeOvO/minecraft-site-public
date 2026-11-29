"""MC-owned candidate discovery, ported from the storage collector."""
import ast,hashlib,json,os,re
from pathlib import Path
from datetime import datetime,timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit,urlunsplit
from urllib.request import Request,urlopen

class Node:
    def __init__(self, tag='', attrs=None):
        self.tag, self.attrs, self.children = tag, dict(attrs or []), []

    def walk(self, tag=None):
        for child in self.children:
            if isinstance(child, Node):
                if tag is None or child.tag == tag:
                    yield child
                yield from child.walk(tag)

    def text(self):
        return ' '.join(' '.join(c.text() if isinstance(c, Node) else c for c in self.children).split())

class Tree(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, text):
        self.stack[-1].children.append(text)

def validate_body(text):
    if not text.strip():
        raise ValueError('empty upstream body')
    if re.search(r'cf-chl-|challenge-platform|<title>\s*(Just a moment|Attention Required|Checking your Browser|Security Verification)|UAM_CHECKING|SECURITY_VERIFICATION|verify you are human|安全验证|浏览器验证', text, re.I):
        raise ValueError('upstream challenge/interstitial; previous baseline retained')

def parse_mcnav(text):
    validate_body(text)
    root = Tree(text).root
    containers = [n for n in root.walk() if 'sites-list' in n.attrs.get('class','').split()]
    if not containers:
        raise ValueError('MCNav sites-list structure missing')
    rows, category = [], ''
    for node in containers[0].walk():
        if node.tag == 'i' and node.attrs.get('id'):
            category = node.attrs['id']
        if node.tag == 'a' and node.attrs.get('title','').startswith(('http://','https://')):
            title = next(node.walk('strong'), None)
            if title:
                desc = next(node.walk('p'), None)
                rows.append({'url':node.attrs['title'], 'title':title.text(), 'category':category,
                             'description':desc.text() if desc else ''})
    return rows

def parse_mcjpg(text):
    """Parse a literal TS data assignment with a closed grammar; never eval JS."""
    match = re.search(r'export\s+const\s+NAV_DATA[^=]*=\s*', text)
    if not match:
        raise ValueError('NAV_DATA assignment missing')
    text = text[match.end():]
    token = re.compile(r'''\s+|//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[\[\]{},:]|[A-Za-z_$][\w$]*''', re.S)
    tokens, pos = [], 0
    while pos < len(text):
        m = token.match(text,pos)
        if not m:
            if text[pos:].strip() in ('',';'):
                break
            raise ValueError('non-literal TypeScript is not accepted')
        value=m.group();pos=m.end()
        if value.isspace() or value.startswith(('//','/*')):
            continue
        tokens.append(value)
    index=0
    def take():
        nonlocal index
        if index >= len(tokens):
            raise ValueError('truncated TS literal')
        value=tokens[index];index+=1
        return value
    def parse():
        value=take()
        if value[0] in ('\"', "'"):
            return ast.literal_eval(value)
        if value == '[':
            items=[]
            while tokens[index] != ']':
                items.append(parse())
                if tokens[index] != ',':
                    break
                take()
            if take() != ']':
                raise ValueError('invalid array')
            return items
        if value == '{':
            obj={}
            while tokens[index] != '}':
                key=take()
                if key[0] in ('\"', "'"):
                    key=ast.literal_eval(key)
                if take() != ':':
                    raise ValueError('invalid object')
                obj[key]=parse()
                if tokens[index] != ',':
                    break
                take()
            if take() != '}':
                raise ValueError('invalid object ending')
            return obj
        if value in ('true','false','null'):
            return {'true':True,'false':False,'null':None}[value]
        raise ValueError('executable TypeScript expression rejected')
    try:
        data=parse()
    except (IndexError, SyntaxError) as exc:
        raise ValueError('invalid literal data') from exc
    if index != len(tokens):
        raise ValueError('trailing TypeScript not accepted')
    return parse_json_navigation(data)

def parse_json_navigation(data, category='', base_url=None):
    """Whitelist semantic fields. Counters, capture dates and sort order are ignored."""
    rows=[]
    if isinstance(data,list):
        for item in data:
            rows.extend(parse_json_navigation(item,category,base_url))
    elif isinstance(data,dict):
        if isinstance(data.get('sites',data.get('items')),list):
            return parse_json_navigation(data.get('sites',data.get('items')),data.get('category',data.get('title',category)),base_url)
        url = data.get('url') or data.get('link') or data.get('github') or data.get('download')
        title=data.get('title') or data.get('name')
        if url and title:
            if base_url and url.startswith('#'):
                url=base_url.rstrip('/')+'/'+url
            row={'url':url,'title':title,'category':category}
            for field in ('desc','description','search','version','download','github','platforms','types'):
                if field in data:
                    row[field]=data[field]
            rows.append(row)
        else:
            for key,value in data.items():
                if isinstance(value,(list,dict)):
                    rows.extend(parse_json_navigation(value,key,base_url))
    return rows

def fetch(url):
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0 bookmarks-upstream-readonly/1.0','Accept':'application/json,text/html,text/plain;q=0.9'}),timeout=25) as response:
        body=response.read(12*1024*1024+1)
        if len(body)>12*1024*1024:
            raise ValueError('upstream too large')
        text=body.decode('utf-8-sig')
        validate_body(text)
        return text, {'url':url,'final_url':response.url,'sha256':hashlib.sha256(body).hexdigest(),'bytes':len(body)}

def current_links(docs,pages,catalog=None):
    urls=set()
    for page in pages:
        path=Path(docs)/page
        if not path.is_file():
            raise ValueError('local comparison page missing: '+str(path))
        for raw in re.findall(r'https?://[^\s<>\"\)]+',path.read_text()):
            try:
                urls.add(normalize_url(raw))
            except ValueError:
                pass
    if catalog:
        for entry in catalog.get('entries',[]):
            for key in ('url','repository','source_url','app_store_url','download_url'):
                if entry.get(key):
                    try:
                        urls.add(normalize_url(entry[key]))
                    except ValueError:
                        pass
    return urls

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

def normalize_url(value):
    parts = urlsplit(value.strip())
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        raise ValueError('invalid public URL: ' + value)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or '/', parts.query, parts.fragment))

def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    os.replace(temporary, path)

def observe(root, source_id, url, records, current_urls, metadata=None):
    """Persist validated semantic baseline and a content-addressed review candidate."""
    root = Path(root)
    state_path = root / 'last-seen' / (source_id + '.json')
    normalized = []
    for record in records:
        record = dict(record)
        record['url'] = normalize_url(record['url'])
        for field in ('title','category','description','desc','content','text'):
            if isinstance(record.get(field),str):
                record[field]=' '.join(record[field].split())
        normalized.append(record)
    records = sorted({digest(r): r for r in normalized}.values(), key=digest)
    if not records:
        raise ValueError('empty semantic result')
    previous = json.loads(state_path.read_text()) if state_path.exists() else None
    if previous and len(records) < len(previous['records']) * 0.6:
        raise ValueError('large-drop: keeping previous baseline')
    if previous:
        old_counts=previous.get('metadata',{}).get('dataset_counts',{})
        new_counts=(metadata or {}).get('dataset_counts',{})
        for dataset,count in old_counts.items():
            if new_counts.get(dataset,0)<count*0.6:
                raise ValueError('large-drop in dataset '+dataset+'; keeping previous baseline')
    checksum = digest(records)
    candidate_path = root / 'candidates' / source_id / (checksum + '.json')
    result = {'id': source_id, 'url': url, 'digest': checksum, 'count': len(records),
              'candidate_path': str(candidate_path), 'review_required': []}
    if previous and previous['digest'] == checksum:
        result['status'] = 'unchanged_since_last_observation'
        write_json(state_path, {'digest':checksum,'records':records,'metadata':metadata or {},
                                'observed_at':datetime.now(timezone.utc).isoformat()})
        return result
    old = {digest(r): r for r in previous['records']} if previous else {}
    new = {digest(r): r for r in records}
    details = {'baseline_only': previous is None,
               'historical_import_comparison_available': False,
               'novel_urls': sorted({r['url'] for r in records} - current_urls),
               'added': [new[k] for k in sorted(new.keys() - old.keys())],
               'removed': [old[k] for k in sorted(old.keys() - new.keys())]}
    candidate = {'id': source_id, 'url': url, 'digest': checksum, 'details': details,
                 'observed_at':datetime.now(timezone.utc).isoformat(),
                 'records': records, 'metadata': metadata or {}}
    write_json(candidate_path, candidate)
    write_json(state_path, {'digest': checksum, 'records': records, 'metadata': metadata or {},
                            'observed_at':candidate['observed_at']})
    result['status'] = 'baseline_established' if previous is None else 'semantic_change'
    result['review_required'] = [{k: candidate[k] for k in ('id', 'url', 'digest', 'details')} | {'candidate_path': str(candidate_path)}]
    return result
