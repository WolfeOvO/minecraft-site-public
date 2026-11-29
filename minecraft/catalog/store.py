"""Hash-bound read-only snapshots. No raw-data or historical-page fallback."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import re
import os
import tempfile
from functools import lru_cache

from .compile import canonical,digest
from .validate import validate_document


_validated_digests=set()


def _content_identity(path):
    # Filesystems may report identical mtime/ctime for consecutive writes.
    # Cache the expensive parse/validation, never trust stat as byte identity.
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


@lru_cache(maxsize=4)
def _manifest_document(path,device,inode,size,mtime_ns,ctime_ns,content_identity):
    document=json.loads(Path(path).read_text())
    body=dict(document);revision=body.pop('revision',None)
    if (body.get('schema_version')!=1 or body.get('kind')!='canonical-catalog-snapshot'
            or revision!=digest(body)):
        raise ValueError('Catalog snapshot manifest is not valid')
    return document


@lru_cache(maxsize=1)
def _validated_platform(path,digest_,size,mtime_ns,ctime_ns,content_identity):
    body=Path(path).read_bytes()
    if len(body)!=size or hashlib.sha256(body).hexdigest()!=digest_:
        raise ValueError('Catalog file differs from sealed manifest')
    document=json.loads(body)
    # Keep only small validation receipts across platform eviction. Re-parsing
    # still hashes the complete file; a receipt never authorizes changed bytes.
    if digest_ not in _validated_digests:
        validate_document(document)
        if len(_validated_digests)>=32:_validated_digests.clear()
        _validated_digests.add(digest_)
    return document


def write_snapshot(root,platforms,*,payloads=None):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    if any(root.iterdir()):
        raise ValueError('Fresh catalog destination required')
    entries={}
    for name,document in sorted(platforms.items()):
        if not re.fullmatch(r'[a-z][a-z0-9_-]*',name) or document['device']!=name:
            raise ValueError('Invalid catalog platform')
        validate_document(document)
        body=(canonical(document)+'\n').encode()
        (root/(name+'.json')).write_bytes(body)
        entries[name]={'file':name+'.json','sha256':hashlib.sha256(body).hexdigest(),
                       'revision':document['revision'],'bytes':len(body)}
    auxiliary={}
    for name,value in sorted((payloads or {}).items()):
        if not re.fullmatch(r'[a-zA-Z0-9_.-]+\.json',name):
            raise ValueError('Unsafe catalog payload name')
        body=(canonical(value)+'\n').encode()
        path=root/'payloads'/name;path.parent.mkdir(exist_ok=True)
        path.write_bytes(body)
        auxiliary[name]={'file':'payloads/'+name,'sha256':hashlib.sha256(body).hexdigest(),'bytes':len(body)}
    manifest={'schema_version':1,'kind':'canonical-catalog-snapshot','platforms':entries,'payloads':auxiliary}
    manifest['revision']=digest(manifest)
    # The manifest is the commit marker; an interrupted writer is not readable.
    (root/'manifest.json').write_text(canonical(manifest)+'\n')
    return manifest


class CatalogStore:
    def __init__(self,root):
        self.root=Path(root).resolve()
        path=self.root/'manifest.json'
        if path.is_symlink() or not path.is_file():
            raise ValueError('Catalog snapshot manifest missing or symlinked')
        stat=path.stat()
        self.manifest=deepcopy(_manifest_document(str(path),stat.st_dev,stat.st_ino,
            stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,_content_identity(path)))
        self.revision=self.manifest['revision']

    def verify_files(self):
        """Hash all sealed inputs without materializing their JSON trees.

        Semantic validation remains mandatory when a platform is consumed and
        again at the final audit. This preflight proves only file integrity.
        """
        expected={'manifest.json'}
        for namespace in ('platforms','payloads'):
            for name,entry in self.manifest.get(namespace,{}).items():
                relative=name+'.json' if namespace=='platforms' else 'payloads/'+name
                if (not re.fullmatch(r'[a-zA-Z0-9_.-]+',name)
                        or entry.get('file')!=relative):
                    raise ValueError('Unsafe catalog file identity')
                path=self.root/relative
                if (path.is_symlink() or not path.is_file()
                        or path.stat().st_size!=entry['bytes']):
                    raise ValueError('Catalog file differs from sealed manifest: '+relative)
                with path.open('rb') as stream:
                    if hashlib.file_digest(stream,'sha256').hexdigest()!=entry['sha256']:
                        raise ValueError('Catalog file differs from sealed manifest: '+relative)
                expected.add(relative)
        paths=list(self.root.rglob('*'))
        if any(path.is_symlink() for path in paths) or {
                path.relative_to(self.root).as_posix() for path in paths if path.is_file()}!=expected:
            raise ValueError('Catalog file set differs from sealed manifest')

    def platform(self,name,*,detached=True):
        """Return detached data by default; render-only callers may borrow it."""
        entry=self.manifest['platforms'].get(name)
        if entry is None:
            raise ValueError('Catalog platform is absent: '+str(name))
        if entry['file']!=name+'.json' or not re.fullmatch(r'[a-z][a-z0-9_-]*',name):
            raise ValueError('Unsafe catalog file')
        path=self.root/entry['file']
        if path.is_symlink() or not path.is_file():
            raise ValueError('Catalog file missing or symlinked')
        stat=path.stat()
        if stat.st_size!=entry['bytes']:
            raise ValueError('Catalog file differs from sealed manifest')
        document=_validated_platform(str(path),entry['sha256'],entry['bytes'],stat.st_mtime_ns,stat.st_ctime_ns,_content_identity(path))
        if document['revision']!=entry['revision'] or document['device']!=name:
            raise ValueError('Catalog identity differs from snapshot')
        return deepcopy(document) if detached else document

    def payload(self,name):
        if not re.fullmatch(r'[a-zA-Z0-9_.-]+\.json',name):
            raise ValueError('Unsafe catalog payload')
        entry=self.manifest.get('payloads',{}).get(name)
        if entry is None or entry['file']!='payloads/'+name:
            raise ValueError('Payload is not part of the sealed catalog: '+name)
        path=self.root/entry['file']
        if path.is_symlink() or not path.is_file():
            raise ValueError('Catalog payload missing or symlinked')
        stat=path.stat()
        if stat.st_size!=entry['bytes']:
            raise ValueError('Catalog payload differs from sealed manifest')
        return deepcopy(_payload_document(str(path),entry['sha256'],entry['bytes'],stat.st_mtime_ns,stat.st_ctime_ns,_content_identity(path)))

    def file_facts(self,reference):
        if reference.get('payload')!='download_file_metadata.json':
            raise ValueError('Unregistered file facts reference')
        entry=self.manifest.get('payloads',{}).get(reference['payload'])
        if entry is None:raise ValueError('File facts are absent from the sealed catalog')
        path=self.root/entry['file']
        if path.is_symlink() or not path.is_file():raise ValueError('Invalid file facts payload')
        stat=path.stat()
        if stat.st_size!=entry['bytes']:
            raise ValueError('File facts differ from sealed manifest')
        document=_payload_document(str(path),entry['sha256'],entry['bytes'],stat.st_mtime_ns,stat.st_ctime_ns,_content_identity(path))
        return deepcopy(document.get('entries',{}).get(reference.get('url')) or {})

    def compatibility(self,route):
        entry=self.manifest.get('payloads',{}).get('compatibility.json')
        if entry is None:raise ValueError('Compatibility input is absent from the catalog')
        path=self.root/entry['file']
        if path.is_symlink() or not path.is_file():raise ValueError('Compatibility input missing')
        stat=path.stat()
        if stat.st_size!=entry['bytes']:
            raise ValueError('Compatibility data differs from sealed manifest')
        return deepcopy(_compatibility_route(str(path),entry['sha256'],entry['bytes'],stat.st_mtime_ns,stat.st_ctime_ns,_content_identity(path),route))


@lru_cache(maxsize=2)
def _compatibility_document(path,sha,size,mtime_ns,ctime_ns,content_identity):
    body=Path(path).read_bytes()
    if len(body)!=size or hashlib.sha256(body).hexdigest()!=sha:
        raise ValueError('Compatibility data differs from sealed manifest')
    return json.loads(body)['routes']


def _compatibility_route(path,sha,size,mtime_ns,ctime_ns,content_identity,route):
    return _compatibility_document(path,sha,size,mtime_ns,ctime_ns,content_identity).get(route)


@lru_cache(maxsize=4)
def _payload_document(path,sha,size,mtime_ns,ctime_ns,content_identity):
    body=Path(path).read_bytes()
    if len(body)!=size or hashlib.sha256(body).hexdigest()!=sha:
        raise ValueError('Catalog payload differs from sealed manifest')
    return json.loads(body)


def clear_read_cache():
    """Release validated documents before a child render is spawned."""
    _validated_platform.cache_clear()
    _payload_document.cache_clear()
    _compatibility_document.cache_clear()
