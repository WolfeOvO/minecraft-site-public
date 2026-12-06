"""Run-owned refresh references live outside the candidate component tree."""
from pathlib import Path
import json,os,shutil
from cloud.catalog_contract import REQUIRED_AUDITS,require_transaction,safe_map,sha
from minecraft.catalog.compile import digest


def preserve_prior(build):
    """Keep the already validated transaction intact across refresh and reseal."""
    build=Path(build);require_transaction(build)
    destination=build/'embedded-prior';destination.mkdir()
    names=(*REQUIRED_AUDITS,'transaction.json','verification.json','manifest.json',
           'catalog-manifest.json','catalog-state.tar.gz','source-state.tar.gz',
           'live.tar.gz','auxiliary.tar.gz')
    for name in names:
        if name.endswith('.json'):shutil.copyfile(build/name,destination/name)
        else:os.link(build/name,destination/name)
    require_transaction(destination)
    return destination


def load(path,build):
    """Accept only this Actions run's explicit independent-build reference.

    Unchanged component identities are authenticated by the prior sealed static
    map. Changed identities and maps come from refresh_component's second build,
    not from the candidate receipt. The CLI never discovers a reference inside
    the candidate or selects a trust mode based on candidate-controlled fields.
    """
    build=Path(build);path=Path(path)
    if (os.environ.get('GITHUB_ACTIONS')!='true' or path.is_symlink()
            or path.resolve()!=(build/'embedded-reference.json').resolve()):
        raise ValueError('Explicit run-private refresh reference required')
    reference=json.loads(path.read_text())
    prior=build/'embedded-prior';previous=require_transaction(prior)
    desired_path=build/'embedded-desired.json'
    desired=json.loads(desired_path.read_text())
    if (reference.get('schema_version')!=1
            or reference.get('kind')!='independent-embedded-refresh'
            or reference.get('commit')!=os.environ.get('GITHUB_SHA')
            or reference.get('run_id')!=os.environ.get('GITHUB_RUN_ID')
            or reference.get('prior_transaction_sha256')!=sha(prior/'transaction.json')
            or reference.get('prior_sites_sha256')!=digest(previous['sites'])
            or reference.get('desired_sha256')!=sha(desired_path)
            or set(reference.get('components',{}))!={'spectrollay','bbk'}
            or set(desired)!={'spectrollay','bbk'}):
        raise ValueError('Foreign or incomplete refresh authority')
    refreshed=reference.get('refreshed')
    if (not isinstance(refreshed,list) or len(refreshed)!=len(set(refreshed))
            or not set(refreshed)<={'spectrollay','bbk'}):
        raise ValueError('Foreign refreshed component set')
    for name,identity in reference['components'].items():
        if not isinstance(identity,dict):raise ValueError('Invalid reference identity')
        if any(identity.get(k)!=v for k,v in desired[name].items()):
            raise ValueError('Reference differs from probed immutable revisions')
        safe_map(identity.get('output_files'))
        if name in refreshed:
            if identity.get('kind')!='refreshed-embedded-inputs':
                raise ValueError('Independent refreshed build identity required')
        else:
            body=(json.dumps(identity,sort_keys=True,indent=2)+'\n').encode()
            expected=previous['sites']['mc'].get(name+'/.cloud-source.json')
            import hashlib
            if hashlib.sha256(body).hexdigest()!=expected:
                raise ValueError('Unchanged identity differs from sealed prior transaction')
            for filename,value in identity['output_files'].items():
                if previous['sites']['mc'].get(name+'/'+filename)!=value:
                    raise ValueError('Unchanged reference map differs from sealed prior transaction')
    return reference
