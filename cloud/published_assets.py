"""Preserve exact old CSS/JS URLs as explicit tracked immutable asset inputs."""
from pathlib import Path
import hashlib,json,re
from cloud.embedded_inputs import _path


def _entries(root):
    root=Path(root);lock=json.loads((root/'inputs/published-assets/manifest.json').read_text())
    if (lock.get('schema_version')!=1 or lock.get('kind')!='immutable-published-css-js'
            or not re.fullmatch(r'[0-9a-f]{40}',lock.get('publication_commit')or '')):
        raise ValueError('Fixed published asset baseline required')
    seen=set();result=[]
    for row in lock['files']:
        site,path=row['site'],row['path']
        if (site not in ('mc','game','svdl')or not path.startswith(('assets/ore/','javascripts/'))
                or Path(path).suffix not in ('.js','.css')or (site,path)in seen):
            raise ValueError('Only unique prior CSS/JS assets are allowed')
        seen.add((site,path));_path(root,path)
        source=_path(root,row['source']);body=source.read_bytes()
        if len(body)!=row['bytes']or hashlib.sha256(body).hexdigest()!=row['sha256']:
            raise ValueError('Historical asset digest differs')
        blob=hashlib.sha1(b'blob '+str(len(body)).encode()+b'\0'+body).hexdigest()
        if blob!=row['blob']:raise ValueError('Historical Git blob differs')
        result.append((row,body))
    if not result:raise ValueError('Historical asset list must not be empty')
    return lock,result


def install(root,projected):
    lock,entries=_entries(root);projected=Path(projected)
    for row,body in entries:
        target=_path(projected/row['site'],row['path'])
        if target.exists()and target.read_bytes()!=body:
            raise ValueError('Historical asset collides with current source output: '+row['path'])
    for row,body in entries:
        target=_path(projected/row['site'],row['path']);target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():target.write_bytes(body)
    return audit(root,projected)


def audit(root,projected):
    lock,entries=_entries(root);failures=[]
    for row,body in entries:
        target=_path(Path(projected)/row['site'],row['path'])
        if not target.is_file()or target.read_bytes()!=body:
            failures.append({'site':row['site'],'path':row['path'],'reason':'missing_or_different_prior_asset'})
    return {'success':not failures,'publication_commit':lock['publication_commit'],
            'files_expected':len(entries),'failures':failures,'scope':lock['scope']}
