#!/usr/bin/env python3
"""Compose exact source repairs from complete snapshots, then commit together.

Plan format: {"adapters": [{"name": "source", "module": "path.py",
                           "snapshot": "snapshot.json"}]}.
Relative paths resolve from the plan directory. This runner never fetches the
network; each source collector must first provide a complete validated snapshot.
"""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import re
import sys
from contextlib import contextmanager

from repair_pipeline import (apply_all, commit_json_batch, data_fingerprint,
                             fingerprint, rebuild_catalog, validate_documents)

DEVICES=('java','android','ios','windows','edu_uwp','edu_win32','stardew')


@contextmanager
def local_imports(folder):
    names={p.stem for p in folder.glob('*.py')}
    saved={name:sys.modules[name] for name in names if name in sys.modules}
    old_path=list(sys.path)
    for name in names:sys.modules.pop(name,None)
    sys.path.insert(0,str(folder))
    try:yield
    finally:
        sys.path[:]=old_path
        for name in names:sys.modules.pop(name,None)
        sys.modules.update(saved)


def isolated_apply(module,folder):
    def invoke(docs,snapshot):
        with local_imports(folder):
            return module.apply(docs,snapshot)
    return invoke


def load_adapters(plan_path):
    plan_path=Path(plan_path).resolve()
    plan=json.loads(plan_path.read_text(encoding='utf-8'))
    adapters=[];seen=set()
    for item in plan['adapters']:
        name=item['name']
        if not isinstance(name,str) or not re.fullmatch(r'[a-z][a-z0-9_-]*',name) or name in seen:
            raise ValueError('invalid or duplicate adapter name')
        seen.add(name)
        module_path=(plan_path.parent/item['module']).resolve()
        snapshot_path=(plan_path.parent/item['snapshot']).resolve()
        if not module_path.is_file() or not snapshot_path.exists():
            raise FileNotFoundError(f'incomplete adapter inputs: {name}')
        spec=importlib.util.spec_from_file_location('source_repair_adapter_'+name,module_path)
        module=importlib.util.module_from_spec(spec)
        with local_imports(module_path.parent):
            sys.modules[spec.name]=module
            try:spec.loader.exec_module(module)
            finally:sys.modules.pop(spec.name,None)
        if not callable(getattr(module,'apply',None)):
            raise TypeError(f'no pure apply(docs,snapshot) function: {name}')
        loader=item.get('snapshot_loader')
        if loader is not None:
            if loader!='load_snapshot' or not callable(getattr(module,loader,None)):
                raise ValueError(f'invalid snapshot loader: {name}')
            with local_imports(module_path.parent):snapshot=module.load_snapshot(snapshot_path)
        else:
            snapshot=json.loads(snapshot_path.read_text(encoding='utf-8'))
        catalog_hook=getattr(module,'update_catalog',None)
        if catalog_hook is not None and not callable(catalog_hook):
            raise TypeError(f'invalid catalog hook: {name}')
        adapters.append((name,isolated_apply(module,module_path.parent),snapshot,item.get('owns',{}),catalog_hook))
    if not adapters:raise ValueError('repair plan has no adapters')
    return adapters


def run_plan(data_dir,plan_path,output_dir):
    data_dir=Path(data_dir);output_dir=Path(output_dir)
    docs={device:json.loads((data_dir/(device+'.json')).read_text(encoding='utf-8'))
          for device in DEVICES if (data_dir/(device+'.json')).exists()}
    if not docs:raise ValueError('no device documents in input data directory')
    catalog=json.loads((data_dir/'catalog.json').read_text(encoding='utf-8'))
    missing=set(catalog.get('devices',{}))-set(docs)
    if missing:raise ValueError(f'incomplete device input: {sorted(missing)}')
    source_keys=[row['key'] for row in catalog.get('sources',[])]
    validate_documents(docs,source_keys)
    adapters=load_adapters(plan_path)
    updated,report=apply_all(docs,adapters)
    repeated,_=apply_all(updated,adapters)
    if fingerprint(updated)!=fingerprint(repeated):
        raise AssertionError('source repair composition is not idempotent')
    validate_documents(updated,source_keys)
    report['idempotent']=True
    payload={device+'.json':document for device,document in updated.items()}
    catalog=rebuild_catalog(catalog,updated)
    for adapter in adapters:
        if adapter[4] is not None:
            catalog=adapter[4](catalog,updated,copy.deepcopy(adapter[2]))
    payload['catalog.json']=catalog
    payload['repair-report.json']=report
    commit_json_batch(output_dir,payload)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,default=Path('/data/minecraft-sources/data'))
    parser.add_argument('--plan',type=Path)
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--fingerprint',action='store_true')
    args=parser.parse_args(argv)
    if args.fingerprint:
        print(data_fingerprint(args.data_dir));return 0
    if args.plan is None or args.output_dir is None:
        parser.error('--plan and --output-dir are required for repair execution')
    report=run_plan(args.data_dir,args.plan,args.output_dir)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
