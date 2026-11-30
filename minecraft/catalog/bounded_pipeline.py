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
            for platform in platforms:job.write_platform(platform)
            job.prepare_contracts()
            for name in job.source_names:job.write_shared(name)
            job.write_derived()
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
        stage='compile:'+platform;self._begin(stage);self._require('initialize')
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
        return receipt

    def compile_shared(self):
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

    def write_platform(self,platform):
        stage='write:'+platform;self._begin(stage);self._require('shared','compile:'+platform)
        writer=self._writer();writer.write_platform(platform)
        write_routes(platform,self.spool,writer,aliases=self.spool.get('compilation-config','route-aliases.json'))
        write_listings(platform,self.spool,writer);write_platform_evidence(platform,self.spool,writer)
        write_history_media(platform,self.spool,writer)
        writer.checkpoint();self._done(stage)

    def prepare_contracts(self):
        self._begin('contracts')
        for platform in self.platforms:self._require('write:'+platform)
        index=(self.tree.value(self.tree.at('source:latest_releases.json'),max_bytes=2*1024**2)
               if 'latest_releases.json' in self.source_names else {})
        result=prepare_contracts(self.platforms,self.spool,index=index,
            declared={**self.declared['platform_sources'],**self.declared.get('ancillary_sources',{})},
            aliases=self.spool.get('compilation-config','route-aliases.json'))
        self._done('contracts',result)

    def write_shared(self,name):
        if name not in self.source_names:raise ValueError('Shared namespace outside compilation scope')
        stage='payload:'+name;self._begin(stage);self._require('contracts')
        writer=self._writer();node=self.tree.at('source:'+name)
        if name in SMALL_NAMES:
            value=self.tree.value(node,max_bytes=2*1024**2)
            if name=='catalog.json':
                for platform in self.platforms:
                    count=self.spool.count('platform:'+platform)
                    display=self.spool.connection.execute('SELECT COUNT(*) FROM display_listing WHERE platform=?',(platform,)).fetchone()[0]
                    value.setdefault('devices',{}).setdefault(platform,{}).update(count=count,display_count=display)
            writer.write_small_payload(name,value)
        else:writer.write_tree_payload(name,self.tree,node)
        if name in ('wiki_content.json','wiki_changelog.json','wiki_version_images.json'):
            owners=self.tree.child(node,'pages') if name=='wiki_version_images.json' else node
            for key,_ in self.tree.children(owners):
                token=json.dumps([name,' '.join(key.replace('_',' ').split())],ensure_ascii=False,separators=(',',':'))
                if self.spool.contains('wiki-normalized-owner',token):
                    if name=='wiki_version_images.json':self.spool.replace('wiki-normalized-owner',token,key)
                else:self.spool.put('wiki-normalized-owner',token,key)
        writer.checkpoint();self._done(stage)

    def write_derived(self):
        self._begin('derived');self._require('contracts')
        for name in self.source_names:self._require('payload:'+name)
        writer=self._writer()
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

    def finish(self):
        self._begin('finished');self._require('derived')
        writer=self._writer();manifest=writer.commit()
        result={'success':True,'revision':manifest['revision'],
                'platforms':{p:self.spool.get('compilation-complete','compile:'+p) for p in self.platforms},
                'phase':'v2-compiled-not-published','scope':'opt-in migration compiler; production acceptance required'}
        self._done('finished',result)
        return result
