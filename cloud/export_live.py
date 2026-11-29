"""Exact live output exporter; no synthesis, secret values or server builds."""
from pathlib import Path
import hashlib,json,os,tarfile,urllib.request

def main():
 root=Path('public');root.mkdir()
 req=urllib.request.Request('https://sites-origin.wolfeovo.top/mc/snapshot/live.tar.gz',headers={'X-Site-Origin-Key':os.environ['SITE_ORIGIN_KEY'],'User-Agent':'curl/8.5.0'})
 manifest_request=urllib.request.Request('https://sites-origin.wolfeovo.top/mc/snapshot/manifest.json',headers=dict(req.header_items()))
 with urllib.request.urlopen(manifest_request,timeout=30) as response:manifest=json.load(response)
 archive=Path('live.tar.gz')
 with urllib.request.urlopen(req,timeout=90) as response,archive.open('wb') as out:
  while b:=response.read(1024*1024):out.write(b)
 digest=hashlib.sha256(archive.read_bytes()).hexdigest()
 if digest!=manifest['archive_sha256']:raise RuntimeError('Live snapshot SHA mismatch')
 with tarfile.open(archive) as t:t.extractall(root,filter='data')
 actual={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
 if actual!=manifest['files_sha256']:raise RuntimeError('Published file byte manifest differs')
 # Fail-closed edge is inseparable from the static snapshot in every branch.
 (root/'_worker.js').write_bytes(Path('cloud/edge/worker.mjs').read_bytes())
 (root/'_routes.json').write_text(json.dumps({'version':1,'include':['/*'],'exclude':[]}))
 (root/'_headers').write_text('/*\n  Cache-Control: private, no-store, max-age=0, no-transform\n  X-Robots-Tag: noindex, nofollow\n')
 print('EXACT_LIVE_SNAPSHOT',digest,'files',sum(p.is_file() for p in root.rglob('*')))

if __name__=='__main__':main()
