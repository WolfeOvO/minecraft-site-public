"""Compile a source document into an effective JSON view before any rendering.

This module is the only caller allowed to attach source relationships. Rendering
must consume the sealed result rather than repeat these transformations.
"""
from copy import deepcopy
from pathlib import Path
import json


def prepare_platform(platform,source,data,*,in_place=False):
    from .. import model
    from ..directory_links import compile_links,attach_links
    data=Path(data)
    def read(name,default):
        path=data/name
        return json.loads(path.read_text()) if path.is_file() else default
    document=source if in_place else deepcopy(source)
    model.spread_directories(platform,document)
    metadata=read('download_file_metadata.json',{}).get('entries',{})
    if document.get('directories'):
        compiled=compile_links(platform,document,metadata,read('release_identity_entries.json',[]))
        attach_links(platform,document,compiled)
        document['directory_link_audit']=compiled
    for version in document.get('versions',[]):
        meta=version.setdefault('meta',{})
        if (meta.get('mcappx_lost') or meta.get('mcappx_unconfirmed')) and not version.get('offers'):
            meta['wiki_only']=True
    document['versions']+=model.wiki_only_versions(platform,document['versions'],data=data)
    document['versions']+=model.record_only_versions(platform,document['versions'],data=data)
    if platform in ('android','windows'):
        from ..mcdwei import attach_metadata
        attach_metadata(document,read('mcdwei.json',{}))
    if platform=='android':
        from ..raw_source_attachment import attach
        attach(platform,document)
        from ..wolfe_mirror import attach as attach_wolfe
        attach_wolfe(platform,document,data=data)
    return document
