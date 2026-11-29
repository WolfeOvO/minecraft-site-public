from pathlib import Path,PurePosixPath
from urllib.parse import quote
import re,yaml
from .model import PageSpec,Manifest
from ..config import GAMES,PLATFORM_PATH
DEVICES=frozenset(GAMES['minecraft']['devices'])
EMBEDDED=('minecraft/spectrollay/','minecraft/bbk/')
def is_minecraft(rel):
 parts=PurePosixPath(str(rel)).parts
 return bool(parts) and not any(str(rel).startswith(x) for x in EMBEDDED) and (str(rel)=='download/index.md' or parts[0] in ('minecraft','resources','server') or (parts[0]=='download' and len(parts)>1 and parts[1] in DEVICES))
def canonical_url(source_rel,base='/gamelib'):
 p=PurePosixPath(source_rel)
 if p.is_absolute() or '..' in p.parts or p.suffix!='.md':raise ValueError('Invalid source path: '+source_rel)
 q=p.parent if p.name=='index.md' else p.with_suffix('')
 return base.rstrip('/')+'/'+(q.as_posix().strip('.')+'/').lstrip('/')
def split_front(text):
 m=re.match(r'\A---\r?\n(.*?)\r?\n---\r?\n',text,re.S)
 if not m:return {},text
 meta=yaml.safe_load(m[1]) or {}
 if not isinstance(meta,dict):raise ValueError('Invalid front matter')
 return meta,text[m.end():]
def discover(docs,base='/gamelib'):
 docs=Path(docs).resolve();all_md=sorted(docs.rglob('*.md'));pages=[];seen=set()
 platforms={str(Path(v)):k for k,v in PLATFORM_PATH.items() if k in DEVICES}
 for p in all_md:
  rel=p.relative_to(docs).as_posix()
  if not is_minecraft(rel):continue
  if not p.resolve().is_relative_to(docs):raise ValueError('Source escapes docs: '+rel)
  from scripts.markdown_style import title_text
  meta,body=split_front(p.read_text());title=(title_text(body) or meta.get('title') or p.stem).strip()
  title=re.sub(r'\s*\{#[^}]+\}\s*$','',title)
  platform=platforms.get(rel);parts=Path(rel).parts
  kind='topic' if rel=='minecraft/index.md' else 'platform' if platform else 'server' if rel.startswith('server/') else 'help' if rel.startswith('minecraft/help/') else 'launcher' if rel.startswith('minecraft/launchers/') else 'resource' if rel.startswith('resources/') else None
  if rel=='download/index.md':kind='downloads'
  elif parts[0]=='download':platform=parts[1];kind='group' if parts[2]=='groups' else 'major' if p.name=='index.md' else 'version'
  if rel.startswith('minecraft/guide/'):kind='guide'
  if rel=='minecraft/versions/index.md':kind='versions'
  if not kind:raise ValueError('Unclassified Minecraft page: '+rel)
  url=canonical_url(rel,base);output=url[len(base.rstrip('/')):].lstrip('/')+'index.html'
  if output in seen:raise ValueError('Output collision: '+output)
  seen.add(output);pages.append(PageSpec(rel,output,url,title,tuple(str(t) for t in meta.get('tags',[])),platform,kind))
 return Manifest(base,tuple(pages),frozenset(p.relative_to(docs).as_posix() for p in all_md),frozenset(p.relative_to(docs).as_posix() for p in docs.rglob('*') if p.is_file() and p.suffix!='.md'),('/gamelib/minecraft/spectrollay/','/gamelib/minecraft/bbk/','/gamelib/api/','/api/','/go/','/gamelib/go/'))
