"""MC-only offline builder. Never imports publisher or writes live paths."""
from pathlib import Path
import json,os,sys,shutil,subprocess,hashlib,re,collections
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def project_search(rows,env):
 result=[]
 for entry in rows:
  row=dict(entry)
  for key in ['location','canonical_location']:
   if key in row:
    row[key]=env.url('/gamelib/'+row[key],'index.html','mc').lstrip('/')
  result.append(row)
 return result

def copy_support_assets(docs,combined):
 source=Path(docs)/'assets/mcdwei'
 if source.is_dir():shutil.copytree(source,Path(combined)/'assets/mcdwei',dirs_exist_ok=True)

def main():
 os.chdir(ROOT)
 from cloud.execution import require_build_host
 require_build_host(ROOT)
 os.environ['MINECRAFT_DATA']=str(ROOT/'inputs/raw');os.environ['SITE_BASE']='/gamelib'
 os.environ['MINECRAFT_COUNTS_DB']=str(ROOT/'inputs/no-counts-database')
 work=ROOT/'build';work.mkdir(exist_ok=False)
 from cloud.document_inputs import prepare_documents
 docs=prepare_documents(ROOT,work/'docs')
 os.environ['MINECRAFT_DOCS']=str(docs)
 # Generated Markdown is isolated from authored documents and static assets.
 subprocess.run([sys.executable,'-m','minecraft.build'],check=True)
 subprocess.run([sys.executable,'scripts/apply_tags.py'],check=True)
 from minecraft.ore.build import build_ore
 from minecraft.ore.scope import discover
 from minecraft.projection.projector import project,Projector
 manifest=discover(docs)
 combined=work/'combined'
 receipt=build_ore(docs,combined,ROOT/'inputs/baseline',work/'ore-evidence',source_root=ROOT)
 if not receipt.success:raise RuntimeError(receipt.errors)
 copy_support_assets(docs,combined)
 # Native renderer is limited to shared documents + Java article. Projection
 # then transplants these articles into the actual dark standalone Ore shell.
 native=work/'native-docs';native.mkdir()
 shared=['about.md','preread.md','changelog.md','tags.md','runtime/java/index.md']
 for rel in shared:
  target=native/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(docs/rel,target)
 cfg=work/'native.yml'
 cfg.write_text('''site_name: MC 仓库
site_url: https://docs.wolfeovo.top/gamelib/
docs_dir: native-docs
site_dir: native-site
use_directory_urls: true
theme:
  name: material
  font: false
plugins: []
markdown_extensions:
  - tables
  - attr_list
  - md_in_html
  - admonition
  - pymdownx.details
  - pymdownx.tabbed:
      alternate_style: true
  - pymdownx.superfences
  - toc:
      permalink: true
''')
 subprocess.run([sys.executable,'-m','mkdocs','build','--config-file',str(cfg)],check=True)
 for p in (work/'native-site').rglob('*.html'):
  rel=p.relative_to(work/'native-site');q=combined/rel;q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,q)
 (combined/'index.html').write_text('<!doctype html><html><head><title>Internal projection root</title></head><body><article>Internal only</article></body></html>')
 apex=work/'unused-apex.html';apex.write_text('Not published')
 r=project(combined,work/'projected',apex)
 dest=ROOT/'dist/mc';dest.parent.mkdir(exist_ok=True);shutil.move(work/'projected/mc',dest)
 # Use pre-projection metadata, not titles-only reconstruction. All raw aliases
 # and canonical route identities survive unchanged except owned URL mapping.
 source_index=json.loads((combined/'search/ore-index.json').read_text())
 env=Projector([p.relative_to(combined).as_posix() for p in combined.rglob('*.html')])
 index=project_search(source_index,env)
 existing=json.loads((dest/'search/ore-index.json').read_text());known={x['location'] for x in index}
 index.extend(x for x in existing if x['location'] not in known)
 (dest/'search/ore-index.json').write_text(json.dumps(index,ensure_ascii=False,separators=(',',':')))
 from cloud.embedded_inputs import install
 install(ROOT,dest)
 (dest/'robots.txt').write_text('User-agent: *\nDisallow: /\n')
 # Do not expose these artifacts with Pages/GitHub Pages; edge gate is required.
 from cloud.verify import verify
 verification=verify(dest,combined,manifest,source_index)
 verification['build']={'ore_pages':receipt.pages if hasattr(receipt,'pages') else len(manifest.pages),'phase':'cloud-built-not-deployed','projected_only':'mc','raw_inputs':len(list((ROOT/'inputs/raw').glob('*.json')))}
 (work/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2))
 if not verification['success']:raise RuntimeError('Cloud acceptance failed: '+repr(verification['failures'][:12]))
 print(json.dumps(verification['summary'],ensure_ascii=False))

if __name__=='__main__':main()
