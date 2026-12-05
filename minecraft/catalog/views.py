"""Compilation freezes release and latest presentation instead of rendering it."""
from collections import OrderedDict
from copy import deepcopy
from pathlib import Path
import json

from ..release_identity import ReleaseView
from .compile import digest,revision_for


def control_identity(entry):
    """Identity of one rendered control, independent of its group member."""
    return (entry['source_id'],tuple(entry['path']),entry['href'],entry['count_key'],
            digest(entry.get('delivery_options') or []))


def merge_member_presentation(members):
    """Collapse one release group's member controls onto identical render targets.

    Every member keeps its offers: a merged control carries the union of the
    member offer IDs, so grouping never drops a compiled download from the
    evidence, only the duplicate button that pointed at the same target again
    (WOLFE-70). Only the repeated control leaves the group union.
    """
    merged=OrderedDict()
    for member in members:
        for entry in member['presentation']['entries']:
            key=control_identity(entry);row=merged.get(key)
            if row is None:
                merged[key]=deepcopy(entry)
                continue
            row['offer_ids']=sorted(set(row['offer_ids'])|set(entry['offer_ids']))
            if entry.get('evidence_refs') or row.get('evidence_refs'):
                row['evidence_refs']=sorted(set(row.get('evidence_refs') or ())
                                            |set(entry.get('evidence_refs') or ()))
            if not row.get('password'):row['password']=entry.get('password') or ''
            for facts in entry.get('file_facts') or []:
                if facts not in row.setdefault('file_facts',[]):row['file_facts'].append(deepcopy(facts))
    return list(merged.values())


def attach_views(document,data,*,compute_revision=True):
    """Materialize exact release relations and latest pointers into catalog JSON."""
    path=Path(data)/'release_relations.json'
    mapping=json.loads(path.read_text()) if path.is_file() else {}
    versions=document['versions'];platform=document['device']
    # Keep source member metadata detached from the views added below. Otherwise
    # later members copy earlier compiled overlays and grow recursively.
    # ReleaseView only reads source versions. Copying the whole platform here
    # duplicates hundreds of MB before the first catalog record is emitted.
    # Its detail() method detaches group members and strips view overlays.
    view=ReleaseView(platform,versions,mapping)
    from .metadata_controls import compile_detail_reference

    for version in versions:
        detail=view.detail(version)
        detail_reference=compile_detail_reference(detail)
        version['catalog_detail_reference']=compile_detail_reference(version)
        members=(detail.get('meta') or {}).get('release_members') or []
        entries=merge_member_presentation(members)
        excluded=[deepcopy(entry) for member in members for entry in member['presentation']['excluded']]
        # Store only overlays plus member IDs; original offers remain owned by
        # their raw versions and are not duplicated under an invented package.
        version['catalog_view']={
            'member_ids':[v['version_id'] for v in members],
            'presentation':{'version_id':version['version_id'],'entries':entries,'excluded':excluded},
            'meta':{k:deepcopy(v) for k,v in (detail.get('meta') or {}).items()
                    if k in ('display_name','release_identity','wiki_page','wiki_repair')},
            'released':detail.get('released') or '',
            'detail_reference':detail_reference,
            'group_id':(detail.get('meta') or {}).get('release_identity',{}).get('id'),
            'representative':(detail.get('meta') or {}).get('release_identity',{}).get('representative')}
    if compute_revision:
        document['revision']=revision_for(document)
    return document


class CompiledReleaseView:
    """Projection of sealed member IDs; never discovers or joins source records."""
    def __init__(self,platform,versions,*,detached=True):
        self.platform=platform
        self.detached=detached
        self.by_id={v['version_id']:v for v in versions}
        self.by_name={v['v']:v for v in versions}

    def detail(self,version):
        if version.get('catalog_latest_projection'):return version
        view=version.get('catalog_view') or {}
        if not view.get('member_ids'):
            return version
        members=[self.by_id[ident] for ident in view['member_ids']]
        copy=deepcopy if self.detached else lambda value:value
        out=deepcopy(version) if self.detached else dict(version)
        if not self.detached:out['meta']=dict(version.get('meta') or {})
        out.setdefault('meta',{}).update(copy(view['meta']))
        out['released']=view['released']
        if 'detail_reference'in view:out['catalog_detail_reference']=copy(view['detail_reference'])
        out['meta']['release_members']=[copy({k:v for k,v in m.items()
            if k not in ('catalog_view','catalog_editorial','catalog_compatibility')}) for m in members]
        out['offers']=[copy(o) for m in members for o in m['offers']]
        if 'presentation' in view:
            out['presentation']=copy(view['presentation'])
        else:
            # Compatibility for explicitly constructed legacy test callers.
            out['presentation']={'version_id':version['version_id'],
                'entries':merge_member_presentation(members),
                'excluded':[copy(row) for member in members for row in member['presentation']['excluded']]}
        out['sources']=sorted({o['source_id'] for o in out['offers']})
        out['offer_count']=len(out['offers'])
        return out

    def listings(self,versions):
        result=[];seen=set()
        for version in versions:
            view=version.get('catalog_view') or {}
            group=view.get('group_id')
            if not group:
                result.append(version)
            elif group not in seen:
                seen.add(group)
                representative=self.by_name.get(view.get('representative')) or version
                result.append(self.detail(representative))
        return result
