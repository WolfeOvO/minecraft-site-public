from pathlib import Path
from dataclasses import asdict
import json,traceback,shutil,hashlib
from .scope import discover
from .render import render_body
from .navigation import build_navigation
from .template import render_page
from .assets import build_assets
from .model import BuildReceipt
from .workers import iter_jobs
_CONTEXT=None
def _init_render(docs,output,manifest,nav,assets,old):
 global _CONTEXT
 _CONTEXT=(docs,output,manifest,nav,assets,old)
def _render_one(p):
 docs,output,manifest,nav,assets,old=_CONTEXT
 try:
  b=render_body(p,docs,manifest,old.get(p.source_rel,{}).get('headings',()))
  from .audit import signature
  contract={'source_sha256':hashlib.sha256((docs/p.source_rel).read_bytes()).hexdigest(),'signature':signature(b.html,'https://docs.wolfeovo.top'+p.url)}
  text=render_page(p,b,nav,assets);f=output/p.output_rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(text)
  return {'source':p.source_rel,'output':p.output_rel,'signature':contract}
 except Exception as e:return {'source':p.source_rel,'error':str(e)}

def build_ore(docs,output,baseline,evidence,only=(),*,source_root=None):
 docs=Path(docs);output=Path(output);evidence=Path(evidence);evidence.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True);errors=[];written=[];source_signatures={}
 manifest=discover(docs);root=Path(source_root)if source_root is not None else docs.parent;assets=build_assets(root,output);nav=build_navigation(manifest);oldpath=Path(baseline)/'pages.json';old=json.loads(oldpath.read_text()) if oldpath.exists() else {}
 (evidence/'manifest.json').write_text(json.dumps({'base':manifest.base,'pages':[asdict(p) for p in manifest.pages]},ensure_ascii=False,indent=2));(evidence/'assets.json').write_text(json.dumps(asdict(assets),indent=2))
 selected=(p for p in manifest.pages if not only or p.source_rel in only)
 for n,row in enumerate(iter_jobs(_render_one,selected,_init_render,(docs,output,manifest,nav,assets,old)),1):
  if 'error' in row:errors.append({'source':row['source'],'error':row['error']})
  else:written.append(row['output']);source_signatures[row['source']]=row['signature']
  if n%100==0:(evidence/'progress.json').write_text(json.dumps({'written':len(written),'errors':errors}));print('ORE_PROGRESS',len(written),'errors',len(errors),flush=True)
 # Shared content images/logos/sounds are self-hosted, not framework runtime.
 for name in ['img','assets/sounds']:
  if (docs/name).exists():shutil.copytree(docs/name,output/name,dirs_exist_ok=True)
 from .search_identity import build_search_index
 from ..model import loads
 index=build_search_index(manifest.pages,manifest.base,loads('release_relations.json'));(output/'search').mkdir(exist_ok=True);(output/'search/ore-index.json').write_text(json.dumps(index,ensure_ascii=False,separators=(',',':')))
 (evidence/'source-signatures.json').write_text(json.dumps(source_signatures,ensure_ascii=False,separators=(',',':')))
 (evidence/'render-errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2))
 r=BuildReceipt(not errors,len(written),str(evidence/'manifest.json'),str(evidence/'assets.json'),tuple(str(e) for e in errors));(evidence/'build-result.json').write_text(json.dumps(asdict(r),ensure_ascii=False,indent=2));return r
