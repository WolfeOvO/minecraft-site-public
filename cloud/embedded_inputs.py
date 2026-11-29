"""Offline embedded assembly from exact tracked code, JSON/XML and local policy."""
from pathlib import Path,PurePosixPath
import hashlib,json,re,shutil,tempfile
import xml.etree.ElementTree as ET
from urllib.parse import urljoin,urlsplit,unquote
from lxml import html

ROOT=Path(__file__).resolve().parents[1]
DATA_FILES=('bedrock_main.json','bedrock_versions.json','database.xml','donors.json',
            'education_main.json','messages.xml','reciprocal_links.json','status.xml')


def _path(root,name):
    if (not isinstance(name,str)or str(PurePosixPath(name))!=name
            or PurePosixPath(name).is_absolute()or '..'in name.split('/')or '\\'in name):
        raise ValueError('Unsafe embedded input path')
    root=Path(root).resolve();path=root/name
    if path.is_symlink()or not path.resolve().is_relative_to(root):
        raise ValueError('Unsafe embedded input target')
    return path


def _sha(body):
    return hashlib.sha256(body).hexdigest()


def _read(root,row):
    path=_path(root,row['source']);body=path.read_bytes()
    if len(body)!=row['bytes']or _sha(body)!=row['sha256']:
        raise ValueError('Embedded input differs from lock: '+row['source'])
    return body


def _parse(name,body):
    if name.endswith('.json'):
        # This is the upstream browser's JSON-with-comments grammar, not
        # normalization of its data. Preserve the original input/output bytes.
        return json.loads(re.sub(r' //.*|/\*[\s\S]*?\*/','',body.decode()))
    return ET.fromstring(body)


def _inputs(root):
    root=Path(root);lock=json.loads((root/'inputs/embedded/manifest.json').read_text())
    if (lock.get('schema_version')!=1 or lock.get('kind')!='tracked-embedded-inputs'
            or set(lock.get('components',{}))!={'spectrollay','bbk'}
            or set(lock.get('data_files',{}))!=set(DATA_FILES)-{'status.xml','education_main.json'}
            or lock.get('data_repository')!='Spectrollay/data'
            or not re.fullmatch(r'[0-9a-f]{40}',lock.get('data_commit')or '')):
        raise ValueError('Complete fixed embedded input contract required')
    for name,row in lock['components'].items():
        if not re.fullmatch(r'[0-9a-f]{40}',row.get('commit')or ''):
            raise ValueError('Fixed embedded code revision required')
        folder=root/'embedded'/name
        if any(p.is_symlink()for p in folder.rglob('*')):raise ValueError('Symlinked embedded input')
        actual={p.relative_to(folder).as_posix():{'bytes':p.stat().st_size,'sha256':_sha(p.read_bytes())}
                for p in folder.rglob('*')if p.is_file()}
        if actual!=row['files']:raise ValueError('Tracked embedded code tree differs: '+name)
    data={name:_read(root,row)for name,row in lock['data_files'].items()}
    data['status.xml']=_read(root,lock['local_status'])
    if lock['education_placeholder'].get('content')!='[]\n':raise ValueError('Foreign education placeholder')
    data['education_main.json']=b'[]\n'
    for name,body in data.items():_parse(name,body)
    return lock,data


def receipt(root,lock,name):
    from minecraft.catalog.compile import digest
    component=lock['components'][name]
    result={'schema_version':1,'kind':'tracked-embedded-inputs','repository':component['repository'],
            'commit':component['commit'],'patch_sha256':component['patch_sha256'],
            'tracked_source_files_sha256':digest(component['files']),
            'projection_sha256':_sha((Path(root)/'cloud/refresh_embedded.py').read_bytes()),
            'assembly_sha256':_sha(Path(__file__).read_bytes()),'input_lock_sha256':digest(lock)}
    if name=='spectrollay':
        result.update(data_repository=lock['data_repository'],data_commit=lock['data_commit'],
                      local_status_sha256=lock['local_status']['sha256'],
                      data_files={p:r['sha256']for p,r in lock['data_files'].items()})
    return result


def attest(folder,identity):
    """Bind the projected component bytes, not only upstream revision labels."""
    folder=Path(folder)
    if any(p.is_symlink()for p in folder.rglob('*')):raise ValueError('Unsafe embedded output')
    result=dict(identity)
    result['output_files']={p.relative_to(folder).as_posix():_sha(p.read_bytes())
                            for p in sorted(folder.rglob('*'))if p.is_file()and p.name!='.cloud-source.json'}
    if folder.name=='spectrollay'or 'data_repository'in identity:
        result['runtime_data_sha256']={name:_sha((folder/'data/minecraft_repository'/name).read_bytes())for name in DATA_FILES}
    (folder/'.cloud-source.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    return result


def _assemble(root,site,lock,data):
    from cloud.refresh_embedded import project
    if any((site/name).exists()for name in lock['components']):
        raise ValueError('Fresh embedded component destination required')
    identities={}
    for name in ('spectrollay','bbk'):
        destination=site/name;shutil.copytree(root/'embedded'/name,destination)
        if name=='spectrollay':
            folder=destination/'data/minecraft_repository';folder.mkdir(parents=True,exist_ok=True)
            for filename,body in data.items():(folder/filename).write_bytes(body)
            artwork=destination/'mclang_cn/KeyArt.jpg'
            artwork.write_bytes(_read(root,lock['artwork']))
        project(destination,name)
        identities[name]=attest(destination,receipt(root,lock,name))
    return identities


def install(root,site):
    """Assemble only in a fresh private candidate; no network or live writes."""
    root=Path(root);site=Path(site);lock,data=_inputs(root)
    _assemble(root,site,lock,data)
    result=audit(site,root=root)
    if not result['success']:raise ValueError('Embedded candidate failed: '+str(result['failures'][:5]))
    return result


def audit(site,*,root=ROOT,reference=None):
    """Check independent runtime data and all same-origin HTML dependencies."""
    site=Path(site);root=Path(root);lock,data=_inputs(root);failures=[];checked=0;components={}
    if reference is None:
        # A candidate and its reissued receipt cannot choose their own expected
        # bytes. Reassemble from the independently locked versioned inputs.
        with tempfile.TemporaryDirectory(prefix='embedded-audit-')as folder:
            expected_components=_assemble(root,Path(folder),lock,data)
    else:
        # The refresh caller supplies this only after validating its external,
        # run-bound double-build reference against the sealed prior transaction.
        expected_components=reference['components']
        if set(expected_components)!={'spectrollay','bbk'}:
            raise ValueError('Complete independent refresh reference required')
    for name in ('spectrollay','bbk'):
        folder=site/name
        if not folder.is_dir():
            failures.append({'component':name,'reason':'missing_component'});continue
        if any(p.is_symlink()for p in folder.rglob('*')):
            failures.append({'component':name,'reason':'symlinked_component'});continue
        identity=folder/'.cloud-source.json'
        try:actual=json.loads(identity.read_text())
        except (OSError,ValueError):
            failures.append({'component':name,'reason':'missing_or_invalid_identity'});actual={}
        expected=expected_components[name]
        if actual!=expected:
            failures.append({'component':name,'reason':'foreign_component_identity'})
        outputs={p.relative_to(folder).as_posix():_sha(p.read_bytes())
                 for p in folder.rglob('*')if p.is_file()and p.name!='.cloud-source.json'}
        if expected.get('output_files')!=outputs:
            failures.append({'component':name,'reason':'component_output_identity_mismatch'})
        for required in ('index.html','LICENSE'):
            if not (folder/required).is_file():failures.append({'component':name,'path':required,'reason':'missing_entry_or_license'})
        for path in folder.rglob('*.html'):
            try:document=html.fromstring(path.read_text())
            except ValueError:
                failures.append({'component':name,'path':path.relative_to(site).as_posix(),'reason':'invalid_html'});continue
            url='https://mc.wolfeovo.top/'+path.relative_to(site).as_posix()
            bases=document.xpath('//base/@href');base=urljoin(url,bases[0])if bases else url
            for value in document.xpath('//script/@src|//img/@src|//link[@rel="stylesheet"]/@href|//link[@type="application/rss+xml"]/@href'):
                # Empty image placeholders are populated by the component JS;
                # they do not declare a file dependency on the directory URL.
                if not value.strip():continue
                parsed=urlsplit(urljoin(base,value))
                if parsed.netloc!='mc.wolfeovo.top'or parsed.scheme not in ('http','https'):continue
                rel=unquote(parsed.path).lstrip('/')
                rel=re.sub(r'^gamelib/minecraft/(spectrollay|bbk)(/|$)',r'\1\2',rel)
                checked+=1
                target=_path(site,rel)
                if not target.is_file():failures.append({'component':name,'path':path.relative_to(site).as_posix(),'asset':rel,'reason':'missing_runtime_asset'})
        components[name]={'identity':actual,'html_files':len(list(folder.rglob('*.html')))}
    for name,body in data.items():
        path=site/'spectrollay/data/minecraft_repository'/name
        try:
            actual=path.read_bytes();_parse(name,actual)
            expected=expected_components['spectrollay']['runtime_data_sha256'][name]
            if name in ('education_main.json','status.xml'):expected=_sha(body)
            if _sha(actual)!=expected:raise ValueError('runtime input digest differs')
        except (OSError,ValueError,ET.ParseError):failures.append({'path':'spectrollay/data/minecraft_repository/'+name,'reason':'missing_invalid_or_foreign_runtime_data'})
    return {'success':not failures,'scope':'embedded fixed-input identity, eight runtime JSON/XML and HTML script/style/image/feed dependencies',
            'runtime_data_files_expected':len(DATA_FILES),'html_dependencies_checked':checked,
            'failures':failures,'components':components}
