"""Cache-only refresh of independent complete source snapshots, then safe repair."""
import argparse
import json
from pathlib import Path
from repair_pipeline import atomic_json
from source_repair import run_plan, load_adapters
import archive_increment


def complete_or_previous(path,collector,validate=None):
    path=Path(path)
    try:
        snapshot=collector()
        if not isinstance(snapshot,dict) or not snapshot:raise ValueError('empty source snapshot')
        if validate is not None:validate(snapshot)
        atomic_json(path,snapshot)
        return snapshot,{'refreshed':True}
    except Exception as error:
        if not path.is_file():raise
        return json.loads(path.read_text()),{'refreshed':False,'error':str(error)}


def refresh(base,plan_path):
    base=Path(base);plan_path=Path(plan_path).resolve();cache=base/'cache'
    plan=json.loads(plan_path.read_text());states={}
    import source_repair_mcapks as mcapks
    import source_repair_static as static
    import collect_source_windows as windows
    import collect_mobile as mobile
    import collect_archives as archives
    import source_repair_stardew as stardew
    documents={name:json.loads((base/'data'/(name+'.json')).read_text())
               for name in ('java','android','ios','windows','edu_uwp','edu_win32','stardew')}
    collectors={
        'mcapks':lambda:mcapks.collect(cache),
        'static':lambda:json.loads((cache/'mcarc_static/snapshot.json').read_text()),
        'windows':lambda:windows.collect(cache,offline=True),
        'archives':lambda:archives.collect_snapshot(cache,cache/'archives/snapshot.json'),
        'stardew':lambda:stardew.collect(cache),
    }
    for row in plan['adapters']:
        name=row['name'];target=(plan_path.parent/row['snapshot']).resolve()
        if name=='java':
            import source_repair_java as java
            try:
                # The owning source sync has already verified the manifest and bytes.
                # Never launch another network refresh from the repair phase.
                snapshot=java.load_snapshot(cache/'mojang-snapshot')
                java.save_snapshot(snapshot,target)
                states[name]={'refreshed':True,'requests':0}
            except Exception as error:
                java.load_snapshot(target)
                states[name]={'refreshed':False,'error':str(error)}
        elif name=='mobile':
            previous=json.loads(target.read_text()) if target.exists() else {}
            _,states[name]=complete_or_previous(target,lambda:mobile.collect(cache,previous=previous,refresh=False))
        elif name=='wiki':
            from wiki_snapshot_cache import merge_image_cache
            previous=json.loads(target.read_text())
            _,states[name]=complete_or_previous(target,lambda:merge_image_cache(previous,cache/'wiki-version-images'))
        elif name in collectors:
            validator=(lambda snapshot:mcapks.apply(documents,snapshot)) if name=='mcapks' else None
            _,states[name]=complete_or_previous(target,collectors[name],validate=validator)
        else:
            states[name]={'refreshed':False,'retained_evidence_snapshot':True}
    report=run_plan(base/'data',plan_path,base/'data')
    # The 225 archive records live in an evidence snapshot, not a live collector;
    # re-merge them after every repair so a full sync cannot drop them.
    report['archive_increment']=archive_increment.apply_increment(base/'data')
    report['snapshot_refresh']=states
    atomic_json(base/'logs/source-repair-latest.json',report)
    print(json.dumps({'idempotent':report['idempotent'],'before':report['before'],'after':report['after'],'snapshot_refresh':states},ensure_ascii=False))
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base',type=Path,default=Path('/data/minecraft-sources'))
    ap.add_argument('--plan',type=Path)
    ap.add_argument('--cached-only',action='store_true')
    args=ap.parse_args()
    plan=args.plan or args.base/'repairs/plan.json'
    if args.cached_only:
        report=run_plan(args.base/'data',plan,args.base/'data')
        report['archive_increment']=archive_increment.apply_increment(args.base/'data')
        print(json.dumps({'idempotent':report['idempotent'],'before':report['before'],'after':report['after']},ensure_ascii=False))
    else:refresh(args.base,plan)

if __name__=='__main__':main()
