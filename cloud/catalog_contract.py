"""One fail-closed contract for every normal publication entry point.

This verifies the run-private data/static/audit binding. A pre-catalog release is
an explicit whole-deployment rollback target, never a normal build input.
"""
from pathlib import Path,PurePosixPath
import hashlib,json,re,tarfile

REQUIRED_AUDITS=('catalog-validation.json','all-source-audit.json',
                 'compatibility-audit.json','content-audit.json','reproducibility.json','static-audit.json')


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def require_audits(build,revision):
    if not re.fullmatch(r'[0-9a-f]{64}',str(revision)):
        raise ValueError('Exact catalog revision is required')
    result={}
    for name in REQUIRED_AUDITS:
        path=Path(build)/name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Run-private audit receipt is required: '+name)
        report=json.loads(path.read_text())
        if report.get('success') is not True or report.get('revision')!=revision:
            raise ValueError('Failed or foreign catalog audit: '+name)
        result[name]={'sha256':sha(path)}
    return result


def safe_map(files):
    if not isinstance(files,dict) or not files:raise ValueError('Nonempty sealed file map required')
    for name,value in files.items():
        if (not isinstance(name,str) or not name or PurePosixPath(name).is_absolute()
                or '..' in name.split('/') or str(PurePosixPath(name))!=name
                or not re.fullmatch(r'[0-9a-f]{64}',str(value))):
            raise ValueError('Unsafe sealed file identity')
    return files


def require_archive(path,expected):
    expected=safe_map(expected);actual={}
    try:
        with tarfile.open(path,mode='r|gz') as archive:
            for member in archive:
                if not member.isfile() or member.name in actual or member.name not in expected:
                    raise ValueError('Unexpected archive member: '+member.name)
                stream=archive.extractfile(member)
                if stream is None:raise ValueError('Unreadable archive member')
                with stream:actual[member.name]=hashlib.file_digest(stream,'sha256').hexdigest()
    except (tarfile.TarError,EOFError,OSError) as error:
        raise ValueError('Invalid sealed archive') from error
    if actual!=expected:raise ValueError('Archive file map differs from sealed manifest')


def require_catalog(build,revision):
    from minecraft.catalog.compile import digest
    build=Path(build);path=build/'catalog-manifest.json'
    manifest=json.loads(path.read_text());body=dict(manifest);sealed=body.pop('revision',None)
    if manifest.get('schema_version')==2:
        if (manifest.get('kind')!='canonical-catalog-snapshot' or sealed!=revision
                or digest(body)!=sealed or not isinstance(manifest.get('platforms'),dict)
                or not manifest['platforms'] or not isinstance(manifest.get('payloads'),dict)):
            raise ValueError('Catalog manifest revision mismatch')
        import tarfile,tempfile
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory(prefix='catalog-check-') as folder:
            destination=Path(folder)
            with tarfile.open(build/'catalog-state.tar.gz',mode='r|gz') as archive:
                for member in archive:
                    target=(destination/member.name).resolve()
                    if not target.is_relative_to(destination.resolve()) or not member.isfile():
                        raise ValueError('Unexpected archive member: '+member.name)
            with tarfile.open(build/'catalog-state.tar.gz') as archive:
                archive.extractall(destination,filter='data')
            if hashlib.sha256((destination/'manifest.json').read_bytes()).hexdigest()!=sha(path):
                raise ValueError('Catalog manifest archive differs')
            store=CatalogStore(destination)
            if store.revision!=revision or store.verify_all().get('success') is not True:
                raise ValueError('Catalog archive failed verification')
        return manifest
    if (manifest.get('schema_version')!=1 or manifest.get('kind')!='canonical-catalog-snapshot'
            or sealed!=revision or digest(body)!=sealed):
        raise ValueError('Catalog manifest revision mismatch')
    expected={'manifest.json':sha(path)}
    for kind in ('platforms','payloads'):
        entries=manifest.get(kind)
        if not isinstance(entries,dict) or (kind=='platforms' and not entries):
            raise ValueError('Catalog manifest namespaces missing')
        for name,entry in entries.items():
            file=name+'.json' if kind=='platforms' else 'payloads/'+name
            if (not re.fullmatch(r'[a-zA-Z0-9_.-]+',name) or entry.get('file')!=file
                    or not isinstance(entry.get('bytes'),int) or entry['bytes']<=0):
                raise ValueError('Unsafe catalog namespace')
            expected[file]=entry['sha256']
    require_archive(build/'catalog-state.tar.gz',expected)
    return manifest


def require_transaction(build):
    build=Path(build)
    tx=json.loads((build/'transaction.json').read_text())
    if (tx.get('contract_version')!=2 or tx.get('success') is not True
            or not re.fullmatch(r'[0-9a-f]{64}',str(tx.get('catalog_revision') or ''))
            or not re.fullmatch(r'[0-9a-f]{40}',str(tx.get('commit') or ''))
            or not str(tx.get('run_id') or '').isdigit()
            or not re.fullmatch(r'[0-9a-f]{40}',str(tx.get('base_publication') or ''))):
        raise ValueError('Canonical catalog publication contract v2 is required')
    verification=json.loads((build/'verification.json').read_text())
    if (verification.get('success') is not True or verification.get('catalog_revision')!=tx['catalog_revision']
            or set(verification.get('audits',{}))!=set(REQUIRED_AUDITS)):
        raise ValueError('Complete revision-bound verification is required')
    receipts=require_audits(build,tx['catalog_revision'])
    for name in REQUIRED_AUDITS:
        entry=verification['audits'][name]
        if entry!=receipts[name]:raise ValueError('Audit receipt changed: '+name)
    require_catalog(build,tx['catalog_revision'])
    if (sha(build/'catalog-state.tar.gz')!=tx.get('catalog_state_sha256')
            or sha(build/'source-state.tar.gz')!=tx.get('source_state_sha256')
            or sha(build/'live.tar.gz')!=tx.get('publication_sha256')):
        raise ValueError('Sealed catalog/source/static archive mismatch')
    static=json.loads((build/'manifest.json').read_text())
    if (static.get('archive_sha256')!=tx['publication_sha256']
            or static.get('catalog_revision')!=tx['catalog_revision']
            or static.get('sites')!=tx.get('sites')
            or set(tx.get('sites') or {})!={'mc','game','svdl'}):
        raise ValueError('All three exact static file maps are required')
    for site,files in tx['sites'].items():
        safe_map(files)
        if 'index.html' not in files:
            raise ValueError('Invalid static file map: '+site)
    from minecraft.catalog.compile import digest
    for name in REQUIRED_AUDITS:
        if json.loads((build/name).read_text()).get('sites_sha256')!=digest(tx['sites']):
            raise ValueError('Audit is not bound to the final three-site file map: '+name)
    require_archive(build/'live.tar.gz',tx['sites']['mc'])
    if sha(build/'auxiliary.tar.gz')!=tx.get('auxiliary_sha256'):
        raise ValueError('Sealed sibling archive mismatch')
    require_archive(build/'auxiliary.tar.gz',{site+'/'+path:value for site in ('game','svdl')
                    for path,value in tx['sites'][site].items()})
    return tx
