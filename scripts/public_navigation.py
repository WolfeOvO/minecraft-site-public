"""Public game-library sidebar portals; preserve each app's internal navigation."""
from html.parser import HTMLParser
from html import escape,unescape
from pathlib import PurePosixPath
import re
TARGETS={'Minecraft':'/gamelib/minecraft/','星露谷物语':'/gamelib/stardew/'}
INTERNAL={'minecraft','resources','download','server','stardew','terraria','rustedwarfare','runtime'}
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
class _Spans(HTMLParser):
 def __init__(self,text):
  super().__init__(convert_charrefs=False);self.text=text;self.lines=[0];self.stack=[];self.nodes=[]
  for m in re.finditer('\n',text):self.lines.append(m.end())
 def position(self):
  line,col=self.getpos();return self.lines[line-1]+col
 def handle_starttag(self,tag,attrs):
  start=self.position();node={'tag':tag,'attrs':dict(attrs),'start':start,'end':start+len(self.get_starttag_text()),'parent':self.stack[-1] if self.stack else None};self.nodes.append(node)
  if tag not in VOID:self.stack.append(node)
 def handle_startendtag(self,tag,attrs):
  self.handle_starttag(tag,attrs)
  if self.stack and self.stack[-1]['tag']==tag:self.stack.pop()
 def handle_endtag(self,tag):
  for i in range(len(self.stack)-1,-1,-1):
   if self.stack[i]['tag']==tag:
    self.stack[i]['end']=self.text.find('>',self.position())+1;self.stack=self.stack[:i];break


def remove_standalone_server_portal(text):
 # Native global navigation must not duplicate the Minecraft-owned server entry.
 if 'data-renderer="standalone-ore"' in text:return text
 parser=_Spans(text);parser.feed(text);edits=[]
 for nav in parser.nodes:
  classes=set(nav['attrs'].get('class','').split())
  if nav['tag']!='nav' or not classes.intersection({'md-tabs','md-nav--primary'}):continue
  def belongs(node):
   parent=node['parent']
   while parent is not None:
    if parent is nav:return True
    if parent['tag']=='nav':return False
    parent=parent['parent']
   return False
  ul=next((n for n in parser.nodes if n['tag']=='ul' and (n['parent'] is nav or 'md-tabs' in classes and belongs(n))),None)
  if ul is None:continue
  for li in parser.nodes:
   if li['tag']!='li' or li['parent'] is not ul:continue
   raw=text[li['start']:li['end']];head=raw.split('<nav',1)[0]
   match=re.search(r'<a\b[^>]*>([\s\S]*?)</a>',head) or re.search(r'<label\b[^>]*>([\s\S]*?)</label>',head)
   if match and re.sub(r'\s+',' ',unescape(re.sub(r'<[^>]+>','',match[1]))).strip()=='服务端核心':edits.append((li['start'],li['end']))
 for start,end in sorted(set(edits),reverse=True):text=text[:start]+text[end:]
 return text

def flatten_public_sidebar(text,rel):
 text=remove_standalone_server_portal(text)
 parts=PurePosixPath(str(rel)).parts
 if parts and parts[0] in INTERNAL or 'data-renderer="standalone-ore"' in text:return text
 if 'md-nav--primary' not in text:return text
 parser=_Spans(text);parser.feed(text);primary=next((n for n in parser.nodes if n['tag']=='nav' and 'md-nav--primary' in n['attrs'].get('class','').split()),None)
 if primary is None:return text
 ul=next((n for n in parser.nodes if n['tag']=='ul' and n['parent'] is primary),None)
 if ul is None:return text
 edits=[]
 for li in parser.nodes:
  if li['tag']!='li' or li['parent'] is not ul:continue
  raw=text[li['start']:li['end']];head=raw.split('<nav',1)[0];a=re.search(r'<a\b[^>]*>([\s\S]*?)</a>',head)
  if not a:a=re.search(r'<label\b[^>]*>([\s\S]*?)</label>',head)
  if not a:continue
  label=re.sub(r'\s+',' ',unescape(re.sub(r'<[^>]+>','',a[1]))).strip()
  if label not in TARGETS:continue
  link='<li class="md-nav__item"><a href="'+TARGETS[label]+'" class="md-nav__link"><span class="md-ellipsis">'+escape(label)+'</span></a></li>'
  if raw!=link:edits.append((li['start'],li['end'],link))
 for start,end,new in reversed(edits):text=text[:start]+new+text[end:]
 return text
