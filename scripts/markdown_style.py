"""FEX Markdown + sparanoid Chinese typography, with protected technical syntax."""
from __future__ import annotations
import re
from html import unescape
from pathlib import Path
import json
from functools import lru_cache

CJK=r'\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af'
TOKEN=r'\ue000(\d+)\ue001'
UNITS=r'(?:[KMGT]i?B|[kMGT]?bps|[kMGT]?Hz|ms|px)'

def split_front(text):
    m=re.match(r'\A---\n.*?\n---(?:\n|$)',text,re.S)
    return (m[0],text[m.end():]) if m else ('',text)

def protected(text):
    """Tokens never normalize their payloads; nesting is restored inside-out."""
    saved=[]
    def store(value,kind='syntax'):
        saved.append((kind,value));return '\ue000'+str(len(saved)-1)+'\ue001'
    def hide(pattern,kind='syntax',flags=0):
        nonlocal text
        text=re.sub(pattern,lambda m:store(m[0],kind),text,flags=flags)
    hide(r'<!--.*?-->','comment',re.S)
    hide(r'<(script|style|pre|code|textarea)\b[^>]*>.*?</\1\s*>','raw',re.S|re.I)
    hide(r'\b(?:python[23]?|node|bash|sh)[ \t]+(?:-[A-Za-z]+[ \t]+)*-(?:c|e)[ \t]+\'(?:\\.|[^\'\n])*\'','command')
    hide(r'\b(?:python[23]?|node|bash|sh)[ \t]+(?:-[A-Za-z]+[ \t]+)*-(?:c|e)[ \t]+"(?:\\.|[^"\n])*"','command')
    # Fence payloads stay opaque, including longer closers and EOF-open fences.
    source_lines=text.splitlines(keepends=True);blocks=[];i=0
    while i<len(source_lines):
        m=re.match(r'^([ \t]*(?:>[ \t]*)*)(`{3,}|~{3,})([^\n]*)',source_lines[i])
        if not m:blocks.append(source_lines[i]);i+=1;continue
        j=i+1
        while j<len(source_lines):
            prefix=''.join('>' for x in m[1] if x=='>')
            close=source_lines[j].lstrip(' \t')
            for _ in prefix:
                if close.startswith('>'):close=close[1:].lstrip(' \t')
                else:break
            c=re.fullmatch(re.escape(m[2][0])+'{'+str(len(m[2]))+r',}[ \t]*(?:\n|$)',close)
            if c:j+=1;break
            j+=1
        raw=''.join(source_lines[i:j]);blocks.append(store(raw.rstrip('\n'),'fence')+ ('\n' if raw.endswith('\n') else ''));i=j
    text=''.join(blocks)
    # True top-level indented code is converted to fences; component/list bodies are not.
    source_lines=text.splitlines(keepends=True);blocks=[];container=False;i=0
    while i<len(source_lines):
        line=source_lines[i]
        if line.strip() and not line.startswith((' ','\t')):
            container=bool(re.match(r'^(?:[-*+] |\d+[.)] |!!!|\?\?\?|===|>|<)',line))
        if line.startswith(('    ','\t')) and line.strip() and not container and (i==0 or not source_lines[i-1].strip()):
            j=i;code=[]
            while j<len(source_lines) and (source_lines[j].startswith(('    ','\t')) or not source_lines[j].strip()):
                code.append(source_lines[j][4:] if source_lines[j].startswith('    ') else source_lines[j][1:] if source_lines[j].startswith('\t') else source_lines[j]);j+=1
            while code and not code[-1].strip():code.pop();j-=1
            raw=''.join(code).rstrip('\n');fence='`'*max(3,max((len(x) for x in re.findall(r'`+',raw)),default=0)+1)
            blocks.append(store(fence+'text\n'+raw+'\n'+fence,'fence')+'\n'+ ('\n' if j<len(source_lines) and source_lines[j].strip() else ''));i=j
        else:blocks.append(line);i+=1
    text=''.join(blocks)
    # Inline parsing is paragraph-local; an unmatched opener cannot consume later blocks.
    paragraphs=re.split(r'(\n[ \t]*\n)',text)
    for i in range(0,len(paragraphs),2):
        parts=re.split(r'(?m)(^[ \t]*\|[^\n]*(?:\n|$))',paragraphs[i])
        for j,part in enumerate(parts):
            if re.match(r'^[ \t]*\|',part):
                part=re.sub(r'(?<!`)(`+)(?!`)[^\n]*?(?<!`)\1(?!`)',lambda m:store(m[0],'inline'),part)
                # Incomplete table cells must not pair with backticks in another row.
                part=re.sub(r'`+',lambda m:store(m[0],'inline-marker'),part)
            else:part=re.sub(r'(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)',lambda m:store(m[0],'inline'),part)
            parts[j]=part
        paragraphs[i]=''.join(parts)
    text=''.join(paragraphs)
    # Reference IDs are syntax, unlike the visible text of an ordinary inline link.
    labels=re.findall(r'(?m)^[ \t]{0,3}\[([^\]^\n][^\]\n]*)\]:',text)
    hide(r'(?m)^[ \t]{0,3}\[(?!\^)[^\]\n]+\]:[^\n]*','reference')
    hide(r'\[\^[^\]\n]+\]','reference-id')
    for label in sorted(set(labels),key=len,reverse=True):
        hide(r'\['+re.escape(label)+r'\]','reference-id')
    hide(r'!\[','image-open')
    hide(r'\\[\\`*{}\[\]()#+.!_>~-]','escape')
    # Balanced inline link destinations, including spaces and parenthesized paths.
    result=[];i=0
    while i<len(text):
        start=text.find('](',i)
        if start<0:
            result.append(text[i:]);break
        result.append(text[i:start]);i=start
        if i==0 or text[i-1]!='\\':
            j=i+2;depth=1;angle=False;quote=None
            while j<len(text):
                c=text[j]
                if c=='\\':j+=2;continue
                if c=='<' and not quote:angle=True
                elif c=='>' and angle:angle=False
                elif not angle and quote is not None and c==quote:quote=None
                elif not angle and quote is None and c in '\"\'' and text[j-1].isspace():quote=c
                elif not angle and quote is None:
                    if c=='(':depth+=1
                    elif c==')':
                        depth-=1
                        if depth==0:break
                j+=1
            if depth==0:
                result.append(store(text[i:j+1],'link'));i=j+1;continue
        result.append(text[i:i+2]);i+=2
    text=''.join(result)
    hide(r'(?m)^[ \t]{0,3}(?:\[[^\]^\n][^\]\n]*\]|\ue000\d+\ue001):[ \t]*(?:https?://|/|\.{1,2}/|<)[^\n]*','reference')
    hide(r'<(?:https?://|mailto:)[^>\n]+>','url')
    hide(r'<[A-Za-z/!?](?:[^>\"\']|\"[^\"]*\"|\'[^\']*\')*>','html',re.S)
    # Decode JSON incrementally to protect complete nested examples as a single payload.
    decoder=json.JSONDecoder();pieces=[];pos=0
    while pos<len(text):
        m=re.search(r'\{[ \t]*"',text[pos:])
        if not m:pieces.append(text[pos:]);break
        start=pos+m.start();pieces.append(text[pos:start])
        try:value,end=decoder.raw_decode(text[start:])
        except ValueError:pieces.append(text[start]);pos=start+1;continue
        if isinstance(value,dict):pieces.append(store(text[start:start+end],'json'));pos=start+end
        else:pieces.append(text[start]);pos=start+1
    text=''.join(pieces)
    hide(r'\{\{[^}\n]*\}\}|\{%[^%\n]*%\}|\{[^{}\n]*\}','attributes')
    hide(r'https?://[^\s<>\[\]「」『』，。；！？（）]+','url')
    hide(r'(?<![A-Za-z0-9_])(?:[A-Za-z0-9_][A-Za-z0-9_.+@-]*/)+[A-Za-z0-9_.+@-]+','identifier')
    hide(r'(?<![A-Za-z0-9_])[A-Za-z0-9_][A-Za-z0-9_.+@-]*\.(?:exe|msi|dmg|apk|apks|appx|msix|zip|7z|tar|gz|xz|json|yaml|yml|toml|py|js|css|md|dll|so|jar)(?![A-Za-z0-9_])','identifier',re.I)
    hide(r':[a-zA-Z0-9_+]+(?:-[a-zA-Z0-9_+]+)*:','icon')
    hide(r'(?:&(?:#[0-9]+|#x[0-9a-fA-F]+|[A-Za-z]+);)+','entity')
    hide(r'(?:豆瓣FM|QQ音乐|微信读书|哔哩哔哩|Bilibili)','official')
    hide(fr'「(?=[^「」\n]*[A-Za-z])[^「」\n{CJK}]*」','english-quote')
    return text,saved

def restore(text,saved):
    for _ in range(len(saved)+1):
        new=re.sub(TOKEN,lambda m:saved[int(m[1])][1],text)
        if new==text:return text
        text=new
    raise ValueError('Unresolved protected token')

@lru_cache(maxsize=32768)
def format_plain(text):
    text=text.translate(str.maketrans({chr(0xff10+i):str(i) for i in range(10)}))
    text=re.sub(r'\b(?:Github|github|GITHUB|gitHub)\b','GitHub',text)
    text=re.sub(fr'([{CJK}])([A-Za-z0-9])',r'\1 \2',text)
    text=re.sub(fr'([A-Za-z0-9%°])([{CJK}])',r'\1 \2',text)
    text=re.sub(r'(?<![A-Za-z0-9_])(?:Github|github|GITHUB|gitHub)(?![A-Za-z0-9_])','GitHub',text)
    text=re.sub(fr'(?<=\d)(?={UNITS}\b)',' ',text)
    text=re.sub(r'(?<=\d)[ \t]+([%°])',r'\1',text)
    if re.search(fr'[{CJK}]',text):
        # Convert only prose punctuation adjoining Chinese or ending a mixed clause.
        for old,new in [(',', '，'),(';','；'),(':','：'),('!','！'),('?','？')]:
            text=re.sub(fr'([{CJK}]){re.escape(old)}',lambda m:m[1]+new,text)
            text=re.sub(fr'([A-Za-z0-9]){re.escape(old)}[ \t]+(?=[{CJK}])',lambda m:m[1]+new,text)
        text=re.sub(r'([！？])\1+',r'\1',text)
        text=re.sub(r'(?<=\S)[ \t]+(?=[，。；：、！？（）「」『』])','',text)
        text=re.sub(r'([，。；：、！？（）「」『』])[ \t]+(?=\S)',r'\1',text)
        while True:
            new=re.sub(fr'\(([^()\n]*[{CJK}][^()\n]*)\)',r'（\1）',text)
            if new==text:break
            text=new
        text=text.replace('“','「').replace('”','」').replace('‘','『').replace('’','』')
        text=re.sub(r'\"([^\"\n]*)\"',r'「\1」',text)
        text=re.sub(r"(?<![A-Za-z0-9])'([^'\n]+)'(?![A-Za-z0-9])",r'『\1』',text)
        text=re.sub(r'(?<=\S)[ \t]+(?=[，。；：、！？（）「」『』])','',text)
        text=re.sub(r'([，。；：、！？（）「」『』])[ \t]+(?=\S)',r'\1',text)
        text=re.sub(fr'([{CJK}])\.(?![A-Za-z0-9.])',r'\1。',text)
        text=re.sub(r'\.{3,}','……',text)
        text=re.sub(r'([，。；：、！？（）「」『』])[ \t]+(?=\S)',r'\1',text)
    return text

@lru_cache(maxsize=16384)
def inline_text(text):
    masked,saved=protected(text)
    masked=format_plain(masked)
    def boundary(m):
        idx=int(m[1]);kind=saved[idx][0]
        if kind not in {'inline','url','identifier','official'}:return m[0]
        start,end=m.span();before=masked[start-1:start];after=masked[end:end+1]
        return (' ' if before and re.fullmatch(fr'[{CJK}]',before) else '')+m[0]+(' ' if after and re.fullmatch(fr'[{CJK}]',after) else '')
    masked=re.sub(TOKEN,boundary,masked)
    # A link/emphasis delimiter is not prose, but separates adjacent visible CJK/ASCII.
    masked=re.sub(fr'([{CJK}])(?=\[(?!\^)[^\]\n]+\]\ue000)',r'\1 ',masked)
    return restore(masked,saved)

@lru_cache(maxsize=32768)
def heading_key(text):
    text=unescape(text)
    text,saved=protected(text)
    text=re.sub(TOKEN,lambda m:'' if saved[int(m[1])][0] in {'link','html','attributes','image-open'} else restore(m[0],saved),text)
    text=re.sub(r'\{[^{}]*\}','',text)
    text=re.sub(r'<[^>]*>','',text)
    text=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',text)
    return re.sub(r'[\s*`_¶#\[\]]+','',text).casefold()

def title_text(text):
    """Read both FEX Setext H1 and legacy ATX H1 without consuming code."""
    _,body=split_front(text)
    # Generated pages start with a plain H1, often above megabytes of literal
    # HTML. Do not tokenize that payload just to recover the first line. Keep
    # the legacy ATX-over-Setext precedence and use the full parser for syntax.
    leading=re.match(r'\A(?:[ \t]*\n)*(?:# +([^\n]+)|([^\n]+)\n={3,}[ \t]*(?:\n|$))',body)
    if leading:
        title=re.sub(r'\s*\{#[^}]+\}\s*$','',leading[1] or leading[2]).strip()
        if not (leading[2] or '').startswith(('    ','\t')) and re.fullmatch(r'[\w .·()+/,:;!?%°–—-]+',title) and (leading[1] or not re.search(r'^# +',body,re.M)):
            return title
    masked,saved=protected(body)
    m=re.search(r'^# +(.+)$',masked,re.M) or re.search(r'^([^\n]+)\n={3,}[ \t]*$',masked,re.M)
    return re.sub(r'\s*\{#[^}]+\}\s*$','',restore(m[1],saved)).strip() if m else ''

def structure(masked,saved,heading_ids):
    ids={}
    for row in heading_ids or []:
        ids.setdefault((int(row['level']),heading_key(row['text'])),[]).append(row['id'])
    lines=masked.splitlines();out=[];i=0
    while i<len(lines):
        line=lines[i]
        m=re.match(r'^( {0,3})(#{1,6})(?!#)[ \t]*(\S.*)$',line)
        if m and len(m[2])==1 and not re.match(r'^# +',line):m=None
        setext=(i+1<len(lines) and re.fullmatch(r'={3,}[ \t]*',lines[i+1]) and bool(line.strip()))
        if m or setext:
            indent=m[1] if m else '';level=len(m[2]) if m else 1
            raw=m[3] if m else line
            raw=re.sub(r'[ \t]+#+[ \t]*$','',raw)
            title=restore(raw,saved)
            attr=re.search(r'\s*\{[^{}]*\}\s*$',title)
            matches=ids.get((level,heading_key(title)),[])
            old_id=matches.pop(0) if matches else None
            if attr:
                value=attr[0].strip()
                if old_id and not re.search(r'(?:^|\s)#[^\s}]+',value[1:]):value=value[:-1].rstrip()+' #'+old_id+' }'
                formatted=inline_text(title[:attr.start()]).rstrip()+' '+value
            else:
                formatted=inline_text(title)
                if old_id:formatted=formatted.rstrip()+' {#'+old_id+'}'
            if out and out[-1].strip():out.append('')
            # Protect heading punctuation/attributes from the later prose pass.
            saved.append(('heading',formatted));tok='\ue000'+str(len(saved)-1)+'\ue001'
            if level==1:out.extend([indent+tok,'=========================='])
            else:out.append(indent+'#'*level+' '+tok)
            if i+(2 if setext else 1)<len(lines) and lines[i+(2 if setext else 1)].strip():out.append('')
            i+=2 if setext else 1
        else:
            nested=re.match(r'^([ \t]*(?:[-*+]|\d+[.)])[ \t]+)(#{1,6})[ \t]*(\S.*)$',line)
            if nested:
                title=restore(nested[3],saved);attr=re.search(r'\s*\{[^{}]*\}\s*$',title)
                matches=ids.get((len(nested[2]),heading_key(title)),[])
                old_id=matches.pop(0) if matches else None
                if attr or old_id:
                    formatted=inline_text(title[:attr.start()] if attr else title).rstrip()+' '+(attr[0].strip() if attr else '{#'+old_id+'}')
                    saved.append(('heading',formatted));line=nested[1]+nested[2]+' '+'\ue000'+str(len(saved)-1)+'\ue001'
            out.append(line);i+=1
    return '\n'.join(out)+ ('\n' if masked.endswith('\n') else '')

def normalize_text(text,heading_ids=None, **kwargs):
    front,body=split_front(text)
    masked,saved=protected(body)
    masked=structure(masked,saved,heading_ids)
    out=[]
    for line in masked.splitlines(keepends=True):
        m=re.match(r'^(\s*(?:!!!|\?\?\?\+?|===)\s+(?:[^\"\n]*?)\")([^\"\n]*)(\".*?)(\n?)$',line)
        if m:
            value=inline_text(restore(m[2],saved))
            saved.append(('component-title',value));tok='\ue000'+str(len(saved)-1)+'\ue001'
            line=m[1]+tok+m[3]+m[4]
        else:
            prefix=re.match(r'^([ \t]*(?:(?:[-*+]|\d+[.)]|>)[ \t]+)+)',line)
            line=prefix[1]+format_plain(line[prefix.end():]) if prefix else format_plain(line)
        out.append(line)
    result=''.join(out)
    def boundary(m):
        kind=saved[int(m[1])][0]
        if kind not in {'inline','url','identifier','official'}:return m[0]
        a,b=m.span();before=result[a-1:a];after=result[b:b+1]
        return (' ' if before and re.fullmatch(fr'[{CJK}]',before) else '')+m[0]+(' ' if after and re.fullmatch(fr'[{CJK}]',after) else '')
    result=re.sub(TOKEN,boundary,result)
    result=re.sub(fr'([{CJK}])(?=\[(?!\^)[^\]\n]+\ue000)',r'\1 ',result)
    return front+restore(result,saved)

@lru_cache(maxsize=8)
def _anchor_map(filename):
    p=Path(filename)
    return json.loads(p.read_text('utf-8')) if p.is_file() else {}

def normalize_page(text,relative_path,anchor_file=None):
    filename=anchor_file or Path(__file__).resolve().parents[1]/'data/markdown-style-headings.json'
    return normalize_text(text,heading_ids=_anchor_map(str(filename)).get(str(relative_path),[]))

def strip_document_title(text):
    _,body=split_front(text)
    body=re.sub(r'(?m)^# +[^\n]*\n?', '',body,count=1)
    return re.sub(r'(?m)^[^\n]+\n={3,}[ \t]*\n?', '',body,count=1)

def main():
    import argparse,os
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--docs',default='docs');ap.add_argument('--apply',action='store_true');ap.add_argument('--anchors');a=ap.parse_args()
    root=Path(a.docs);files=sorted(root.rglob('*.md'));changed=0;checked=0
    for p in files:
        rel=p.relative_to(root).as_posix()
        if rel.startswith('superpowers/'):continue
        checked+=1;text=p.read_text('utf-8');new=normalize_page(text,rel,a.anchors)
        if new!=text:
            changed+=1
            if a.apply:
                st=p.stat();q=p.with_name('.'+p.name+'.markdown-style');q.write_text(new,'utf-8');os.chmod(q,st.st_mode&0o777)
                if os.geteuid()==0:os.chown(q,st.st_uid,st.st_gid)
                q.replace(p)
    print(json.dumps({'checked':checked,'changed':changed,'apply':a.apply},ensure_ascii=False))
    return 0 if a.apply or not changed else 1

if __name__=='__main__':raise SystemExit(main())
