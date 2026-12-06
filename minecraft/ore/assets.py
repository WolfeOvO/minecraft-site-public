from pathlib import Path
import hashlib,shutil
from .model import AssetManifest
OWN=('ore.css','app.js','tabs.js','motion.js','theme.js','catalog.css','catalog.js','versions.css','versions.js','filters.css','filters.js','portal.css','file-facts.css')
REUSE={'device.js':'javascripts/device.v1.js','dl-options.js':'javascripts/dl-options.js','dlcount.v1.js':'javascripts/dlcount.v1.js','sounds.v1.js':'javascripts/sounds.v1.js','tabscroll.v4.js':'javascripts/tabscroll.v4.js'}
def build_assets(source_root,output):
 root=Path(source_root);output=Path(output);dest=output/'assets/ore';dest.mkdir(parents=True,exist_ok=True);urls={};hashes={}
 for name in OWN+tuple(REUSE):
  src=root/'docs'/REUSE[name] if name in REUSE else root/'docs/assets/ore'/name
  if not src.exists():continue
  data=src.read_bytes();digest=hashlib.sha256(data).hexdigest();p=Path(name);target=dest/(p.stem+'.'+digest[:8]+p.suffix);target.write_bytes(data);urls[name]='/gamelib/'+target.relative_to(output).as_posix();hashes[target.relative_to(output).as_posix()]=digest
 return AssetManifest(urls,hashes)
