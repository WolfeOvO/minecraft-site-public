"""Production helpers cannot fall back to monolithic payloads for v2."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore
from minecraft.catalog.json_spool import JsonSpool


class BoundedConsumerTests(unittest.TestCase):
    def test_ore_timeline_reads_only_required_article_owners(self):
        from minecraft.ore import update_timeline
        from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            (project/'catalog/source-registry.json').write_text(json.dumps({
                'platform_sources':{},'ancillary_sources':{}}))
            (data/'android.json').write_text('{"device":"android","versions":[]}')
            values={'wiki_update_links.json':{'devices':{'android':{'1.20':{
                'name':'足迹与故事','update':{'page':'足迹与故事'},'release':{'page':'基岩版1.20.0'}}}}},
                'wiki_dates.json':{'android':{'1.20.0':'2023-06-07'}},'wiki_artwork.json':{},
                'wiki_content.json':{'基岩版1.20.0':{'intro':'此次更新新增了竹木。','blocks':[]},
                    'unrelated':{'intro':'not used','blocks':[]}}}
            for name,value in values.items():(data/name).write_text(json.dumps(value))
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            expected=update_timeline.compile_updates(values['wiki_update_links.json'],values['wiki_dates.json'],
                values['wiki_content.json'],values['wiki_artwork.json'])
            update_timeline.update_records.cache_clear()
            try:
                with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                      patch.object(CatalogStore,'payload',side_effect=AssertionError('Whole payload forbidden'))):
                    self.assertEqual(update_timeline.update_records(),expected)
            finally:update_timeline.update_records.cache_clear()

    def test_wiki_article_and_images_use_exact_sharded_title_queries(self):
        from minecraft import wikicontent,version_images
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            title='Java版Beta 1.8'
            article={'title':title,'intro':'原始正文','blocks':[{'kind':'p','text':'literal github'}]}
            image={'title':title,'status':'found','images':[{'url':'https://minecraft.wiki/images/A.png',
                'width':10,'height':10,'label':'版本图'}]}
            values={'wiki_content.json':{'Java版Beta_1.8':article},
                    'wiki_changelog.json':{},'wiki_version_images.json':{'pages':{title:image}}}
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                for name,value in values.items():
                    path=root/name;path.write_text(json.dumps(value))
                    nodes=JsonSpool(spool);node=nodes.import_file(name,path)
                    writer.write_tree_payload(name,nodes,node,leaf_bytes=128)
                writer.write_payload_records('wiki-lookup.json',iter([
                    (json.dumps(['wiki_content.json',title],ensure_ascii=False,separators=(',',':')),'Java版Beta_1.8')]),metadata={})
                writer.commit()
            row={'device':'java','v':'b1.8','meta':{}}
            with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                  patch.object(wikicontent,'_content',side_effect=AssertionError('Whole Wiki payload')),
                  patch.object(version_images,'load_metadata',side_effect=AssertionError('Whole image payload'))):
                self.assertEqual(wikicontent.article(row,'https://zh.minecraft.wiki/w/Java版Beta_1.8'),article)
                self.assertIn('https://minecraft.wiki/images/A.png',version_images.render_version_images(
                    row,'https://zh.minecraft.wiki/w/Java版Beta_1.8'))

    def test_directory_render_uses_v2_query_without_monolithic_file_stamp(self):
        from minecraft.catalog.render import _facts
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);url='https://example.test/share'
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_payload_records('download_file_metadata.json',iter([(url,{
                    'files':[{'relative_path':'folder/a.apk','size':12}]} )]),metadata={})
                writer.commit()
            entry={'source_id':'spectro','file_facts':[{'files_ref':{
                'payload':'download_file_metadata.json','url':url}}]}
            with patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}):
                self.assertIn('folder/a.apk',_facts(entry))

    def test_model_small_configuration_uses_declared_budgeted_file(self):
        from minecraft.model import loads
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_small_payload('update_names.json',{'bedrock':{'1.20':'足迹与故事'}})
                writer.commit()
            with patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),patch.object(
                    CatalogStore,'payload',side_effect=AssertionError('Whole payload read')):
                self.assertEqual(loads('update_names.json')['bedrock']['1.20'],'足迹与故事')

    def test_model_large_shared_input_returns_lazy_tree_not_whole_payload(self):
        from minecraft.model import loads
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                source=root/'server.json';source.write_text(json.dumps({'cores':{
                    'paper':{'versions':[{'v':'1.20.0','offers':[]}]}}}))
                nodes=JsonSpool(spool);node=nodes.import_file('server.json',source)
                writer.write_tree_payload('server.json',nodes,node,leaf_bytes=128);writer.commit()
            with patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),patch.object(
                    CatalogStore,'payload',side_effect=AssertionError('Whole payload read')):
                document=loads('server.json')
                self.assertEqual(document['cores']['paper']['versions'][0]['v'],'1.20.0')

    def test_latest_and_route_records_are_lazy_not_mistaken_for_small_payloads(self):
        from minecraft.model import loads,newest
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            selected={'v':'1.20.0','device':'android','channel':'release','offers':[],
                      'meta':{'latest':{'scope':'platform_exact'}},'catalog_latest_projection':True}
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_payload_records('latest-projections.json',iter([
                    ('android',{'release':selected,'development':None})]),metadata={})
                writer.write_payload_records('search-projections.json',iter([
                    ('download/android/one/index.html',{'identity_id':'one'})]),
                    metadata={'schema_version':1},root_key='routes')
                writer.write_payload_records('compatibility.json',iter([
                    ('download/android/one/index.html',{'ids':['historical']})]),
                    metadata={'schema_version':1},root_key='routes')
                writer.commit()
            with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                  patch.object(CatalogStore,'payload',side_effect=AssertionError('Whole payload forbidden'))):
                self.assertEqual(newest([],True,dev='android'),selected)
                self.assertEqual(loads('search-projections.json')['routes'][
                    'download/android/one/index.html'],{'identity_id':'one'})
                self.assertEqual(loads('compatibility.json')['routes'][
                    'download/android/one/index.html'],{'ids':['historical']})

    def test_file_facts_resolve_exact_url_tree_without_loading_other_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'input.json'
            url='https://example.test/a.b?x=1&x=2'
            value={'entries':{url:{'item':{'type':'folder'},'descendant_files':[
                {'name':str(i),'type':'file'} for i in range(200)]},'unrelated':{'item':{'type':'file'}}}}
            source.write_text(json.dumps(value))
            with RecordSpool(root/'state.sqlite') as spool:
                nodes=JsonSpool(spool);node=nodes.import_file('input',source)
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=2048,hard_bytes=4096)
                writer.write_tree_payload('download_file_metadata.json',nodes,node,leaf_bytes=512)
                writer.commit()
            store=CatalogStore(root/'snapshot')
            with patch.object(store,'payload',side_effect=AssertionError('Whole payload read')):
                actual=store.file_facts({'payload':'download_file_metadata.json','url':url})
                self.assertEqual(actual['item'],{'type':'folder'})
                self.assertEqual([v for v in actual['descendant_files']],value['entries'][url]['descendant_files'])
            self.assertEqual(store.read_stats()['unrelated_parts_parsed'],0)


if __name__=='__main__':unittest.main()
