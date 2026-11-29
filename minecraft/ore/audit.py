from pathlib import Path
from .reference import reference_contract

from .workers import iter_jobs
_AUDIT_CONTEXT=None
def _init_audit(candidate,manifest,old,source_signatures,docs,forbidden):
 global _AUDIT_CONTEXT
 _AUDIT_CONTEXT=(candidate,manifest,old,source_signatures,docs,forbidden)
def _audit_one(page):
 candidate,manifest,old,source_signatures,docs,forbidden=_AUDIT_CONTEXT
 f=candidate/page.output_rel;issues=[]
 if not f.exists():return None
 text=f.read_text();sig=signature(text,'https://docs.wolfeovo.top'+page.url)
 if 'data-renderer="standalone-ore"' not in text:issues.append('standalone-marker')
 if any(re.search(p,text,re.I) for p in forbidden):issues.append('framework-dependency')
 b=old.get(page.source_rel)
 generated=(source_signatures or {}).get(page.source_rel)
 if b and generated and b.get('source_sha256') and b['source_sha256']!=generated['source_sha256']:b=None
 differences={}
 source_diff=None
 if docs is not None:
  try:
   expected_source=reference_contract(page,Path(docs),manifest)
   source_diff=[k for k in ['text_sha256','links','images','tabs','keys'] if sig[k]!=expected_source[k]]
   if source_diff:issues.append('source-contract');differences['source']=source_diff
  except Exception as e:issues.append('source-contract');differences['source-error']=str(e)
 if b and page.source_rel!='minecraft/index.md':
  for key in ['text_sha256','images','tabs','keys']:
   # A historical baseline contains the old verbose title. Only waive its
   # text digest when the complete current independent source contract passes
   # and at least one precisely marked version heading was presented.
   title_only=(key=='text_sha256' and source_diff==[] and page.kind in {'major','platform','group','version','server','launcher','resource'} and ('data-ore-version=' in text or 'ore-version-badge' in text))
   if sig[key]!=b[key] and not title_only:differences[key]={'old':b[key] if key=='text_sha256' else len(b[key]),'new':sig[key] if key=='text_sha256' else len(sig[key])}
  oldlinks=collections.Counter(b['links']);newlinks=collections.Counter(sig['links'])
  # Headline permalink UI and radio label anchors are internal enhancements;
  # meaningful article links keep exact targets/multiplicity.
  clean=lambda c:collections.Counter({k:v for k,v in c.items() if not k.startswith('https://docs.wolfeovo.top'+page.url+'#__tabbed_')})
  if clean(oldlinks)!=clean(newlinks):differences['links']={'missing':list((clean(oldlinks)-clean(newlinks)).elements())[:20],'added':list((clean(newlinks)-clean(oldlinks)).elements())[:20]}
  missing=set(b['ids'])-set(sig['ids'])
  # Old tab radios may have renamed generated IDs, but source explicit anchors must remain.
  missing={x for x in missing if not x.startswith(('__tabbed_','__code_'))}
  if missing:differences['ids']=sorted(missing)
  if differences:issues.append('content-contract')
 return {'source':page.source_rel,'success':not issues,'signature':sig,'issues':issues,'differences':differences}

def verify_ore(candidate,manifest,baseline,evidence,source_signatures=None,docs=None):
 from .scope import is_minecraft
 candidate=Path(candidate);evidence=Path(evidence);evidence.mkdir(parents=True,exist_ok=True)
 bp=Path(baseline)/'pages.json';old=json.loads(bp.read_text()) if bp.exists() else {};rows=[];failures=[]
 expected={p.output_rel for p in manifest.pages};actual={p.relative_to(candidate).as_posix() for p in candidate.rglob('*.html') if is_minecraft(p.relative_to(candidate).as_posix())}
 if actual!=expected:failures.append({'check':'route-set','missing':sorted(expected-actual),'extra':sorted(actual-expected)})
 forbidden=[r'<meta[^>]+name=["\']generator["\'][^>]+(?:Zensical|Material)',r'(?:src|href)=["\'][^"\']*(?:assets/stylesheets/modern|assets/javascripts/bundle|workers/search|stylesheets/theme\.v3|javascripts/ux\.v1|javascripts/search\.v1)',r'\bid=["\']__config["\']',r'class=["\'][^"\']*(?:md-header|md-sidebar|md-nav--primary)']
 for row in iter_jobs(_audit_one,manifest.pages,_init_audit,(candidate,manifest,old,source_signatures,docs,forbidden)):
  if row is None:continue
  issues=row.pop('issues');differences=row.pop('differences')
  if issues:failures.append({'source':row['source'],'issues':issues,'differences':differences})
  rows.append(row)
  if len(rows)%200==0:(evidence/'progress.json').write_text(json.dumps({'checked':len(rows),'failures':len(failures)}));print('AUDIT_PROGRESS',len(rows),'failures',len(failures),flush=True)
 result={'success':not failures,'pages':len(rows),'expected_pages':len(manifest.pages),'failures':failures,'rows':rows};(evidence/'audit-result.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')));return result

from html.parser import HTMLParser
from urllib.parse import urljoin
import re,json,hashlib,collections
class Signature(HTMLParser):
 def __init__(self,url):
  super().__init__(convert_charrefs=True);self.url=url;self.text=[];self.links=[];self.images=[];self.ids=[];self.tabs=[];self.keys=[];self.headings=[];self.skip=0;self.stack=[];self.heading=None;self.label=None
 def handle_starttag(self,tag,attrs):
  a=dict(attrs);classes=set((a.get('class') or '').split());skip=self.skip>0 or bool(classes&{'md-tags','headerlink','md-code__button','md-clipboard','ore-copy'}) or 'data-ore-ui' in a
  if tag not in ('img','br','hr','input','meta','link','source','wbr'):self.stack.append((tag,self.skip));self.skip+=int(skip)
  if skip:return
  if 'id' in a:self.ids.append(a['id'])
  if tag=='a' and 'href'in a and not str(a['href']).startswith('#__tabbed_'):self.links.append(urljoin(self.url,a['href']))
  if tag=='img':self.images.append([urljoin(self.url,a.get('src','')),a.get('alt','')])
  if 'data-k'in a:self.keys.append(a['data-k'])
  if re.fullmatch('h[1-6]',tag):self.heading=[a.get('id',''),int(tag[1]),[]]
  if tag=='label':self.label=[]
 def handle_endtag(self,tag):
  if self.heading and tag=='h'+str(self.heading[1]):
   self.headings.append({'id':self.heading[0],'level':self.heading[1],'text':''.join(self.heading[2]).strip()});self.heading=None
  if tag=='label' and self.label is not None:self.tabs.append(''.join(self.label).strip());self.label=None
  for i in range(len(self.stack)-1,-1,-1):
   if self.stack[i][0]==tag:self.skip=self.stack[i][1];self.stack=self.stack[:i];break
 def handle_data(self,data):
  if self.skip:return
  self.text.append(data)
  if self.heading:self.heading[2].append(data)
  if self.label is not None:self.label.append(data)
 def value(self):
  text=re.sub(r'\s+','',''.join(self.text)).replace('¶','')
  return {'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'text_length':len(text),'links':self.links,'images':self.images,'ids':self.ids,'tabs':self.tabs,'keys':self.keys,'headings':self.headings}
def signature(text,url):
 m=re.search(r'<article\b[^>]*>([\s\S]*?)</article>',text)
 s=Signature(url);s.feed(m[1] if m else text);return s.value()
def snapshot_live(site,manifest,output):
 site=Path(site);output=Path(output);output.mkdir(parents=True,exist_ok=True);rows={};missing=[]
 for p in manifest.pages:
  f=site/p.output_rel
  if f.exists():rows[p.source_rel]=signature(f.read_text(),'https://docs.wolfeovo.top'+p.url)
  else:missing.append(p.source_rel)
 (output/'pages.json').write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')))
 outputs={q.output_rel for q in manifest.pages}
 hashes={str(p.relative_to(site)):hashlib.sha256(p.read_bytes()).hexdigest() for p in site.rglob('*') if p.is_file() and p.relative_to(site).as_posix() not in outputs}
 (output/'outside-hashes.json').write_text(json.dumps(hashes,sort_keys=True));result={'pages':len(rows),'missing':missing,'outside_files':len(hashes)};(output/'baseline-result.json').write_text(json.dumps(result));return result
