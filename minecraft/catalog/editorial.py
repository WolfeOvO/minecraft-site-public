"""Typed, inert editorial blocks extracted once from publication evidence.

Only the Wiki/prose region is importable. Download controls, layout, scripts and
site navigation are never represented by this contract or restored at runtime.
"""
from html import escape
from urllib.parse import urlsplit,unquote
from copy import deepcopy
from lxml import html
import re

TAGS=frozenset('h1 h2 h3 h4 h5 h6 p ul ol li strong b em i a img figure figcaption blockquote pre code span div table thead tbody tr th td dl dt dd br hr small sup sub del s time details summary'.split())
ATTRS=frozenset('id href src alt title colspan rowspan start datetime'.split())
VOID=frozenset(('img','br','hr'))
PLACEHOLDERS=frozenset(('timeline','player','gamerule','value'))


def _safe_attr(key,value):
    if key not in ATTRS:raise ValueError('Unsupported editorial attribute: '+key)
    if key in ('href','src'):
        parsed=urlsplit(value)
        if parsed.scheme not in ('','http','https') or parsed.username or parsed.password:
            raise ValueError('Unsafe editorial URL')
    if any(ord(c)<32 for c in value):raise ValueError('Control character in editorial attribute')
    return value


def extract_editorial(text):
    """One-time migration: read only content after the explicit Wiki heading."""
    tree=html.fromstring(text)
    articles=tree.xpath('//article');article=articles[0] if articles else tree
    nodes=list(article)
    start=next((i for i,node in enumerate(nodes) if node.tag=='h2' and
                '版本更新内容' in node.text_content()),None)
    if start is None:return {'schema_version':1,'nodes':[]}
    def convert(node):
        if not isinstance(node.tag,str):return None
        classes=set((node.get('class') or '').split())
        if classes & {'headerlink','md-tag','dlc','ore-copy'}:return None
        if node.tag not in TAGS and node.tag not in PLACEHOLDERS and node.tag!='center':
            raise ValueError('Unsupported editorial element: '+str(node.tag))
        if node.get('data-k') is not None or classes & {'mc-button','md-button','dl-opts'}:
            raise ValueError('Download control inside editorial region')
        children=[]
        if node.text:children.append(node.text)
        for child in node:
            value=convert(child)
            if value is not None:children.append(value)
            if child.tail:children.append(child.tail)
        if node.tag in PLACEHOLDERS:
            return {'tag':'span','attrs':{},'children':['<'+node.tag+'>',*children]}
        return {'tag':'div' if node.tag=='center' else node.tag,
                'attrs':{k:_safe_attr(k,v) for k,v in node.attrib.items() if k in ATTRS},
                'children':children}
    result=[]
    for node in nodes[start:]:
        if node.tag=='p' and re.search(r'←\s*返回.*大版本页',node.text_content()):break
        value=convert(node)
        if value is not None:result.append(value)
    return {'schema_version':1,'nodes':result}


def compile_editorial(document,wiki_content):
    """Resolve stale template markers in typed source, before sealing/rendering."""
    def visible(node):
        return node if isinstance(node,str)else ''.join(visible(c)for c in node.get('children',[]))
    nodes=document['nodes']
    markers=[i for i,n in enumerate(nodes)if isinstance(n,dict)and n.get('tag')=='p'
             and visible(n).strip()in ('priv','private')]
    if not markers:return deepcopy(document)
    def links(node):
        if not isinstance(node,dict):return []
        return ([node['attrs']['href']]if node.get('tag')=='a'and 'href'in node.get('attrs',{})else [])+[
            url for child in node.get('children',[])for url in links(child)]
    attribution=[url for n in nodes if isinstance(n,dict)and n.get('tag')=='p'
                 and visible(n).startswith('来源：')for url in links(n)]
    titles={unquote(urlsplit(url).path.removeprefix('/w/')).replace('_',' ')for url in attribution
            if urlsplit(url).hostname=='zh.minecraft.wiki'and urlsplit(url).path.startswith('/w/')}
    if len(titles)!=1:raise ValueError('Exact Wiki attribution required for editorial correction')
    title=next(iter(titles));source=wiki_content.get(title)
    if not source or source.get('title',title)!=title:raise ValueError('Editorial correction source missing: '+title)
    sections=[];current=None
    for block in source.get('blocks')or []:
        if block.get('kind')=='bold'and block.get('text')=='未公开漏洞':
            current=[];sections.append(current)
        elif current is not None and block.get('kind')=='li':current.append(block)
        else:current=None
    if len(sections)!=len(markers):raise ValueError('Editorial/source private sections disagree: '+title)
    result=deepcopy(document);output=[];i=0;number=0
    while i<len(nodes):
        if i not in markers:output.append(deepcopy(nodes[i]));i+=1;continue
        end=i+1
        if end<len(nodes)and isinstance(nodes[end],dict)and nodes[end].get('tag')=='ul':end+=1
        original=nodes[i:end]
        if any(links(n)for n in original):raise ValueError('Correction cannot discard editorial links')
        def identities(node):
            if not isinstance(node,dict):return []
            return ([node['attrs']['id']]if node.get('attrs',{}).get('id')else [])+[
                value for c in node.get('children',[])for value in identities(c)]
        if any(identities(n)for n in original):raise ValueError('Correction cannot discard editorial anchors')
        section=sections[number];number+=1
        expected='\n'.join(b['text']for b in section)
        if set(re.findall(r'\bMC-\d+\b',''.join(visible(n)for n in original)))-set(re.findall(r'\bMC-\d+\b',expected)):
            raise ValueError('Correction would discard historical issue identity')
        output.append({'tag':'p','attrs':{},'children':[{'tag':'strong','attrs':{},'children':['未公开漏洞']}]})
        rows=[]
        for block in section:
            if block.get('depth'):raise ValueError('Nested correction needs explicit source structure')
            pieces=re.split(r'`([^`]+)`',block['text']);children=[]
            for j,piece in enumerate(pieces):
                if piece:children.append({'tag':'code','attrs':{},'children':[piece]}if j%2 else piece)
            rows.append({'tag':'li','attrs':{},'children':children})
        output.append({'tag':'ul','attrs':{},'children':rows});i=end
    result['nodes']=output
    from .compile import digest
    result['wiki_source_binding']={'title':title,'blocks_sha256':digest(source['blocks'])}
    return result


def render_editorial(document):
    def literal(value):
        # Typed prose is already authored content, not Markdown syntax. Protect
        # ASCII words as well as punctuation: escaping only URL separators lets
        # the normalizer mistake literal hostnames for prose (github -> GitHub).
        return ''.join(escape(char,quote=False) if char in '<>&' else
                       char if char.isspace() or char.isalpha() and not char.isascii()
                       else '&#'+str(ord(char))+';'
                       for char in value)
    def render(node):
        if isinstance(node,str):return literal(node)
        if not isinstance(node,dict) or node.get('tag') not in TAGS:
            raise ValueError('Unsupported editorial node')
        tag=node['tag'];attrs=node.get('attrs') or {}
        values=''.join(' '+key+'="'+escape(_safe_attr(key,str(value)),quote=True)+'"'
                       for key,value in sorted(attrs.items()))
        body=''.join(render(child) for child in node.get('children') or [])
        if tag in VOID:
            if body:raise ValueError('Void editorial node has children')
            return '<'+tag+values+'>'
        return '<'+tag+values+'>'+body+'</'+tag+'>'
    return '\n'.join(render(node) for node in document['nodes'])
