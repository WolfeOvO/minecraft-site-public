"""Source -> v2 compiler orchestrator, with run-private disk state only.

This is an opt-in migration path until full consumer and publication acceptance
passes. The production CLI must not switch on the strength of fixture tests.
"""
from pathlib import Path
import json
import tempfile

from .compile_records import compile_platform_records
from .contract_records import prepare_contracts
from .delivery import load_policy
from .history import iter_history
from .json_spool import JsonSpool
from .media_records import write_history_media
from .projections import write_routes, write_listings, write_platform_evidence
from .record_inputs import prepare_route_inputs
from .shared_compile import compile_shared_nodes
from .shared_history import merge_fcl_nodes
from .shared_inputs import SMALL_NAMES, TREE_NAMES
from .snapshot_writer import SnapshotWriter
from .spool import RecordSpool
from .streaming import read_metadata

CONTROL_NAMES=frozenset(('server.json','resources.json','atomlib.json','mcdwei.json',
                        'launchers.json','launchers_extra.json','launchers_policy.json'))
DERIVED=frozenset(('catalog-policy.json','source-registry.json','render-contract.json',
    'ancillary-catalog.json','editorial-content.json','compatibility.json','latest-projections.json',
    'search-projections.json','editorial-links.json','editorial-templates.json','route-aliases.json',
    'published-routes.json','launchers-effective.json'))
PLATFORMS=('java','android','ios','windows','edu_uwp','edu_win32','stardew')


def _generated_tree(writer,spool,name,fields,*,metadata=None):
    """Serialize keyed cursor fields to a temporary stream, then shard nodes."""
    tree=JsonSpool(spool)
    with tempfile.TemporaryDirectory(prefix='shared-generated-',dir=spool.path.parent) as folder:
        path=Path(folder)/name
        with path.open('x',encoding='utf-8') as stream:
            stream.write('{');first=True
            for key,value in (metadata or {}).items():
                if not first:stream.write(',')
                first=False;stream.write(json.dumps(key)+':'+json.dumps(value,ensure_ascii=False,separators=(',',':')))
            for field,namespace,kind in fields:
                if not first:stream.write(',')
                first=False;stream.write(json.dumps(field)+':'+('[' if kind=='array' else '{'))
                own_first=True
                for key,body in spool.iter_encoded(namespace):
                    if not own_first:stream.write(',')
                    own_first=False
                    if kind!='array':stream.write(json.dumps(key,ensure_ascii=False)+':')
                    stream.write(body)
                stream.write(']' if kind=='array' else '}')
            stream.write('}\n')
        node=tree.import_file('derived:'+name,path)
        writer.write_tree_payload(name,tree,node)


def compile_snapshot_v2(data,destination,*,project,platforms=PLATFORMS):
    destination=Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='catalog-compile-',dir=destination.parent) as folder:
        with RecordSpool(Path(folder)/'records.sqlite') as spool:
            job=V2Compilation(data,destination,project=project,platforms=platforms,spool=spool,identity={})
            job.initialize()
            for platform in platforms:job.compile_platform(platform)
            job.compile_shared()
            job.prepare_contracts()
            for name in job.source_names:job.write_shared(name)
            job.write_derived()
            for platform in platforms:job.write_platform(platform)
            return job.finish()


class V2Compilation:
    """One frozen candidate, split into namespace-complete foreground stages.

    The caller supplies verified source/input digests in identity on every
    invocation. Checkpoints bind that identity and exact paths; successful
    namespaces cannot be rerun or silently mixed with another candidate.
    """
    def __init__(self,data,destination,*,project,platforms,spool,identity):
        self.data,self.destination,self.project=map(Path,(data,destination,project))
        self.platforms=tuple(platforms);self.spool=spool;self.tree=JsonSpool(spool)
        if not self.platforms or len(set(self.platforms))!=len(self.platforms) or any(p not in PLATFORMS for p in self.platforms):
            raise ValueError('Explicit registered platform set required')
        self.identity={'context':identity,'data':str(self.data.absolute()),'project':str(self.project.absolute()),
                       'destination':str(self.destination.absolute()),'platforms':list(self.platforms)}
        if spool.contains('compilation-state','identity'):
            if spool.get('compilation-state','identity')!=self.identity:
                raise ValueError('Compilation checkpoint identity changed')
        else:spool.put('compilation-state','identity',self.identity)
        self.declared=read_metadata(self.project/'catalog/source-registry.json',exclude=())
        self.policy=load_policy()

    @property
    def source_names(self):
        return self.spool.get('compilation-state','source-names')

    def _require(self,*stages):
        for stage in stages:
            if not self.spool.contains('compilation-complete',stage):
                raise ValueError('Incomplete compiler prerequisite: '+stage)

    def _begin(self,stage):
        if self.spool.contains('compilation-complete',stage):
            raise ValueError('Compiler stage already completed: '+stage)

    def _done(self,stage,receipt=None):
        self.spool.put('compilation-complete',stage,receipt or {'success':True})
        self.spool.checkpoint()

    def _writer(self):
        if self.spool.connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shard_writer_checkpoint'").fetchone():
            return SnapshotWriter.resume(self.destination,self.spool)
        return SnapshotWriter(self.destination,self.spool)

    def initialize(self):
        if self.spool.contains('compilation-complete','initialize'):
            return self.spool.get('compilation-complete','initialize')
        self._begin('initialize');names=[]
        for path in sorted(self.data.glob('*.json')):
            if path.stem in PLATFORMS:continue
            if path.name not in TREE_NAMES|SMALL_NAMES:raise ValueError('Unregistered shared input: '+path.name)
            if path.name in DERIVED:continue
            names.append(path.name);self.tree.import_file('source:'+path.name,path)
        self.spool.put('compilation-state','source-names',names)
        self._done('initialize')

    def compile_platform(self,platform):
        if platform not in self.platforms:raise ValueError('Platform outside compilation scope')
        stage='compile:'+platform
        if self.spool.contains('compilation-complete',stage):
            receipt=self.spool.get('compilation-complete',stage)
            self._release_compiled_platform(platform)
            if all(self.spool.contains('compilation-complete','compile:'+item)
                   for item in self.platforms):
                self._release_compilation_inputs()
            return receipt
        self._begin(stage);self._require('initialize')
        route_inputs=(prepare_route_inputs(self.project/'catalog',self.data,self.spool,platforms=(platform,))
                      if platform!='stardew' and (self.project/'catalog/compatibility'/(platform+'.json')).is_file() else {})
        history=(iter_history(self.project/'catalog',platforms=(platform,),spool=self.spool)
                 if platform!='stardew' and (self.project/'catalog/versions'/(platform+'.json')).is_file() else ())
        receipt=compile_platform_records(platform,self.data,self.spool,
            registry=self.declared['platform_sources'],history=history,**route_inputs)
        if platform=='java':
            groups=read_metadata(self.project/'data/java_version_groups.json',exclude=())
            groups['archive']=read_metadata(self.project/'data/java_archive_groups.json',exclude=())['versions']
            meta=self.spool.get('platform-meta',platform);meta['grouping_evidence']=groups
            self.spool.replace('platform-meta',platform,meta)
        self._done(stage,receipt)
        self._release_compiled_platform(platform)
        if all(self.spool.contains('compilation-complete','compile:'+item)
               for item in self.platforms):
            self._release_compilation_inputs()
        return receipt

    def _release_compiled_platform(self,platform):
        namespaces=('source-versions:'+platform, 'directory-base:'+platform,
                    'directory-fingerprints:'+platform, 'mcdwei-catalog:'+{
                        'android':'mcbe','windows':'mcpc'}.get(platform,platform))
        prefixes=('source-alias:'+platform, 'raw-attachment-plans:'+platform,
                  'compiled-name:'+platform, 'folded-build:'+platform,
                  'release-group:'+platform, 'history-files:'+platform)
        if platform=='android':prefixes+=('mirror-targets:',)
        self.spool.release_namespaces(namespaces,namespace_prefixes=prefixes,
                                      receipt_key='compile:'+platform+':raw-released')
        self.spool.release_platform_indices(platform,tables=(
            'compile_order','compile_donors','directory_identity'),
            receipt_key='compile:'+platform+':indices-released')
        if platform=='android':
            self.spool.release_global_indices(('compile_mcarc_sources','compile_mirrors'),
                                               receipt_key='compile:android:mirror-indices-released')

    def _release_compilation_inputs(self):
        # Directory ancestry tables point into this shared JSON tree. They no
        # longer have consumers after every platform compiler has completed.
        self.spool.release_global_indices(
            ('directory_tree_rows','directory_tree_checked','directory_tree_visit'),
            receipt_key='compile:directory-tree-indices-released')
        self.spool.release_namespaces(
            ('wiki-input','history-seen-routes','mcdwei-details'),
            json_namespaces=('input:download_file_metadata.json',),
            receipt_key='compile:shared-inputs-released')

    def compile_shared(self):
        if self.spool.contains('compilation-complete','shared'):
            self.spool.release_namespaces(('ancillary-controls',), receipt_key='shared:controls-released')
            self.spool.release_global_indices(('fcl_release_owners',),
                                               receipt_key='shared:fcl-index-released')
            return
        self._begin('shared');self._require('initialize')
        for platform in self.platforms:self._require('compile:'+platform)
        names=self.source_names
        if merge_fcl_nodes(self.spool,self.project/'catalog/fcl-history.json') and 'mcdwei.json' not in names:
            names.append('mcdwei.json');self.spool.replace('compilation-state','source-names',names)
        from .editorial_links import compile_links,render_links
        path=self.project/'catalog/route-aliases.json'
        aliases=read_metadata(path,exclude=()) if path.is_file() else {'schema_version':1,'routes':[]}
        path=self.project/'catalog/editorial-links.json'
        links=compile_links(read_metadata(path,exclude=()) if path.is_file() else {'schema_version':1,'records':[]})
        templates={};size=2
        for path in sorted((self.project/'content/minecraft/catalog').glob('*.md')):
            if path.is_symlink() or path.stat().st_size>2*1024**2:raise ValueError('Unbounded or symlinked editorial template')
            text=path.read_text(encoding='utf-8');render_links(text,path.stem,links)
            size+=len(json.dumps([path.stem,text],ensure_ascii=False).encode('utf-8'))
            if size>2*1024**2:raise ValueError('Editorial templates exceed byte budget')
            templates[path.stem]=text
        for name,value in (('route-aliases.json',aliases),('editorial-links.json',links),
                           ('editorial-templates.json',{'schema_version':1,'templates':templates})):
            self.spool.put('compilation-config',name,value)
        compile_shared_nodes(self.spool,registry=self.declared.get('ancillary_sources') or {},policy=self.policy,
                             names=tuple(n for n in names if n in CONTROL_NAMES))
        ordinal=0
        def observe(control):
            nonlocal ordinal
            ident=control['presentation_id']
            if self.spool.contains('ancillary-controls',ident):
                if self.spool.get('ancillary-controls',ident)!=control:
                    raise ValueError('Conflicting ancillary control identity')
            else:self.spool.put('ancillary-controls',ident,control)
            self.spool.put('ancillary-observations',str(ordinal).zfill(16),control)
            ordinal+=1
        # The array is an observation stream, not a set of presentation IDs.
        # Preserve the old base sort, platform/member order and editorial tail.
        for _,control in self.spool.iter_items('ancillary-controls'):observe(control)
        for platform in self.platforms:
            for _,row in self.spool.iter_items('platform:'+platform):
                for control in row.get('catalog_metadata_controls') or []:
                    observe(control)
        for row in links['records']:
            if 'catalog_control' in row:observe(row['catalog_control'])
        self._done('shared')
        self.spool.release_namespaces(('ancillary-controls',), receipt_key='shared:controls-released')
        self.spool.release_global_indices(('fcl_release_owners',),
                                           receipt_key='shared:fcl-index-released')

    def write_platform(self,platform):
        if platform not in self.platforms:raise ValueError('Platform outside compilation scope')
        stage='write:'+platform
        if self.spool.contains('compilation-complete',stage):
            self._release_written_platform(platform)
            return
        self._begin(stage);self._require('shared','compile:'+platform,'contracts','derived')
        writer=self._writer()
        if platform not in writer.platforms:
            writer.write_platform(platform)
            write_routes(platform,self.spool,writer,aliases=self.spool.get('compilation-config','route-aliases.json'))
            write_listings(platform,self.spool,writer);write_platform_evidence(platform,self.spool,writer)
            write_history_media(platform,self.spool,writer)
        cleanup_key='platform:'+platform+':sealed'
        if not self._cleanup_started(cleanup_key):
            writer.validate_platform_members(platform)
        writer.checkpoint()
        self._release_written_platform(platform)
        self._done(stage)

    def _cleanup_started(self, key):
        return (self.spool.contains('cleanup-state',key) or bool(self.spool.connection.execute(
            'SELECT 1 FROM cleanup_progress WHERE receipt_key=? LIMIT 1',(key,)).fetchone()))

    def _release_written_platform(self,platform):
        if (not self._cleanup_started('platform-evidence:all-sealed')
                and not self.spool.contains('platform-evidence-sealed',platform)):
            self.spool.put('platform-evidence-sealed',platform,{
                'source_directories':self.spool.count('source-directories:'+platform),
                'source_records':self.spool.count('source-records:'+platform),
                'directory_bindings':self.spool.count('directory-bindings:'+platform),
                'directory_observations':self.spool.count('directory-observations:'+platform),
            })
        self.spool.release_namespaces(
            ('source-directories:'+platform, 'source-records:'+platform,
             'directory-bindings:'+platform, 'directory-observations:'+platform),
            receipt_key='platform:'+platform+':evidence-released')
        self._release_platform_records(platform)
        self.spool.release_platform_indices(
            platform,tables=('compile_routes','compile_order','compile_donors','directory_identity',
                             'display_candidates','display_listing','display_seen','display_summary',
                             'media_seen','projected_routes','shard_offer_ids'),
            receipt_key='platform:'+platform+':indices-released')
        self._release_global_tree_indices_if_ready()

    def _release_platform_records(self,platform):
        self.spool.release_namespaces(
            ('platform:'+platform,'history-media:'+platform,
             'payload:routes.'+platform+'.json','payload:listings.'+platform+'.json',
             'payload:platform-evidence.'+platform+'.json','payload:history-media.'+platform+'.json'),
            json_namespaces=('platform-evidence:'+platform,),
                                      receipt_key='platform:'+platform+':sealed')

    def _release_global_tree_indices_if_ready(self):
        key='platform-evidence:all-sealed'
        if not self._cleanup_started(key) and any(
                not self.spool.contains('platform-evidence-sealed',platform) for platform in self.platforms):
            return
        self.spool.release_global_indices(
            ('directory_tree_rows','directory_tree_checked','directory_tree_visit'),
            receipt_key='directory-tree:indices-released')
        self.spool.release_namespaces(('platform-evidence-sealed',),
                                      receipt_key=key)

    def prepare_contracts(self):
        if self.spool.contains('compilation-complete','contracts'):
            return
        self._begin('contracts')
        self._require('shared')
        for platform in self.platforms:self._require('compile:'+platform)
        db=self.spool.connection
        # contracts is one deterministic namespace stage. If the process died
        # before its completion receipt, discard only its derived working rows
        # and rerun from the still-retained canonical platform records.
        db.execute('DROP TABLE IF EXISTS temp.contract_seen_groups')
        db.execute('DROP TABLE IF EXISTS temp.selected_listing')
        for table in ('contract_route_controls','display_summary','display_listing',
                      'display_candidates','display_seen'):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                          (table,)).fetchone():
                db.execute('DELETE FROM '+table)
        db.execute("DELETE FROM records WHERE namespace IN ('contract-controls','contract-routes',"
                   "'latest-projections','search-projections')")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                       ('contract_route_controls',)).fetchone():
            db.execute('DELETE FROM contract_route_controls')
        self.spool.checkpoint()
        index=(self.tree.value(self.tree.at('source:latest_releases.json'),max_bytes=2*1024**2)
               if 'latest_releases.json' in self.source_names else {})
        result=prepare_contracts(self.platforms,self.spool,index=index,
            declared={**self.declared['platform_sources'],**self.declared.get('ancillary_sources',{})},
            aliases=self.spool.get('compilation-config','route-aliases.json'))
        self._done('contracts',result)

    def write_shared(self,name):
        if name not in self.source_names:raise ValueError('Shared namespace outside compilation scope')
        self._require('contracts')
        stage='payload:'+name
        if self.spool.contains('compilation-complete',stage):
            self._release_shared_tree(name)
            return
        self._begin(stage)
        writer=self._writer()
        if name not in writer.payloads:
            node=self.tree.at('source:'+name)
            if name in SMALL_NAMES:
                value=self.tree.value(node,max_bytes=2*1024**2)
                if name=='catalog.json':
                    for platform in self.platforms:
                        count=self.spool.count('platform:'+platform)
                        display=self.spool.connection.execute('SELECT COUNT(*) FROM display_listing WHERE platform=?',(platform,)).fetchone()[0]
                        value.setdefault('devices',{}).setdefault(platform,{}).update(count=count,display_count=display)
                writer.write_small_payload(name,value)
            else:writer.write_tree_payload(name,self.tree,node)
            # The payload descriptor and normalized owners commit together. Once
            # checkpointed, replay cleanup without rereading a partial tree.
            if name in ('wiki_content.json','wiki_changelog.json','wiki_version_images.json'):
                owners=self.tree.child(node,'pages') if name=='wiki_version_images.json' else node
                for key,_ in self.tree.children(owners):
                    token=json.dumps([name,' '.join(key.replace('_',' ').split())],ensure_ascii=False,separators=(',',':'))
                    if self.spool.contains('wiki-normalized-owner',token):
                        if name=='wiki_version_images.json':self.spool.replace('wiki-normalized-owner',token,key)
                    else:self.spool.put('wiki-normalized-owner',token,key)
            writer.checkpoint()
        self._release_shared_tree(name);self._done(stage)

    def _release_shared_tree(self,name):
        self.spool.release_namespaces(('payload:'+name,),json_namespaces=('source:'+name,),
                                      receipt_key='payload:'+name+':source-released')

    def write_derived(self):
        if self.spool.contains('compilation-complete','derived'):
            self._release_derived_records()
            return
        self._begin('derived');self._require('contracts')
        for name in self.source_names:self._require('payload:'+name)
        writer=self._writer()
        # A killed worker may have committed all namespace output/checkpoint
        # but not yet the stage marker. Never write a second copy on recovery.
        if 'render-contract.json' in writer.payloads and 'ancillary-catalog.json' in writer.payloads:
            self._done('derived');self._release_derived_records()
            return
        if any(name in self.source_names for name in ('wiki_content.json','wiki_changelog.json','wiki_version_images.json')):
            writer.write_payload_records('wiki-lookup.json',self.spool.iter_items('wiki-normalized-owner'),metadata={})
        if self.spool.contains('shared-effective','launchers-effective.json'):
            writer.write_small_payload('launchers-effective.json',self.spool.get('shared-effective','launchers-effective.json'))
        writer.write_small_payload('catalog-policy.json',self.policy);writer.write_small_payload('source-registry.json',self.declared)
        for name,value in self.spool.iter_items('compilation-config'):writer.write_small_payload(name,value)
        baseline=self.project/'catalog/published-routes.json'
        if baseline.is_file():writer.write_small_payload('published-routes.json',read_metadata(baseline,exclude=()))
        writer.write_payload_records('latest-projections.json',self.spool.iter_items('latest-projections'),metadata={})
        for name,namespace in (('search-projections.json','search-projections'),('compatibility.json','compatibility-input'),
                               ('editorial-content.json','editorial-input')):
            writer.write_payload_records(name,self.spool.iter_items(namespace),metadata={'schema_version':1},root_key='routes')
        _generated_tree(writer,self.spool,'render-contract.json',[
            ('controls','contract-controls','object'),('routes','contract-routes','object')],metadata={'schema_version':1})
        _generated_tree(writer,self.spool,'ancillary-catalog.json',[
            ('controls','ancillary-observations','array')],metadata={'schema_version':1,'kind':'ancillary-download-controls',
                                                             'source_registry':self.declared.get('ancillary_sources') or {}})
        writer.checkpoint();self._done('derived')
        self._release_derived_records()

    def _release_derived_records(self):
        self.spool.release_namespaces(
            ('contract-controls','contract-routes','latest-projections','search-projections',
             'wiki-normalized-owner','ancillary-observations','shared-effective',
             'compatibility-input','editorial-input'),
            namespace_prefixes=('payload:',),
            json_namespace_prefixes=('derived:',),
            receipt_key='derived:records-released')
        self.spool.release_global_indices(('contract_route_controls',),
                                           receipt_key='derived:route-control-index-released')

    def finish(self):
        if self.spool.contains('compilation-complete','finished'):
            result=self.spool.get('compilation-complete','finished')
            from .store import CatalogStore
            store=CatalogStore(self.destination)
            if store.revision!=result.get('revision'):
                raise ValueError('Finished snapshot revision differs from its durable receipt')
            SnapshotWriter.verify_committed(self.destination,self.spool,store.manifest)
            return result
        self._begin('finished');self._require('derived')
        for platform in self.platforms:self._require('write:'+platform)
        manifest_path=self.destination/'manifest.json'
        if manifest_path.is_file() and not manifest_path.is_symlink():
            # Recover a process death in the narrow window after manifest-last
            # commit but before the durable compiler-complete receipt.
            from .store import CatalogStore
            store=CatalogStore(self.destination)
            manifest=store.manifest
            checkpoint=self.spool.connection.execute(
                'SELECT body FROM shard_writer_checkpoint WHERE id=1').fetchone()
            if checkpoint is None:
                raise ValueError('Committed snapshot has no writer checkpoint')
            state=json.loads(checkpoint[0])
            if (manifest.get('platforms')!=state.get('platforms')
                    or manifest.get('payloads')!=state.get('payloads')):
                raise ValueError('Committed manifest differs from its writer checkpoint')
            SnapshotWriter.verify_committed(self.destination,self.spool,manifest)
        else:
            writer=self._writer();manifest=writer.commit()
        result={'success':True,'revision':manifest['revision'],
                'platforms':{p:self.spool.get('compilation-complete','compile:'+p) for p in self.platforms},
                'phase':'v2-compiled-not-published','scope':'opt-in migration compiler; production acceptance required'}
        self._done('finished',result)
        return result
