"""Version JSON is checked-in authority; generated download Markdown is not."""
from pathlib import Path
import json
import tempfile
import unittest


class VersionSourceTests(unittest.TestCase):
    def document(self):
        return {'schema_version':1,'kind':'version-download-sources','platform':'ios',
                'publication_commit':'a'*40,'versions':[
                    {'v':'26.60','channel':'release','route':'download/ios/26-x/26-60/index.html',
                     'publication_sha256':'b'*64,'offers':[
                         {'source_id':'mcappx','url':'https://example.com/26.60.ipa',
                          'count_key':'0123456789abcdef',
                          'presentation':{'source_label':'MCAPPX','ancestors':['MCAPPX','ARM64'],
                                          'label':'26.60 · 10 MB 0'}}]}]}

    def expected(self):
        return {'route':'download/ios/26-x/26-60/index.html','sha256':'b'*64,
                'raw_version':'26.60','channel':'release','channels':[
                    {'source':'MCAPPX','href':'https://example.com/26.60.ipa',
                     'count_key':'0123456789abcdef','ancestors':['MCAPPX','ARM64'],
                     'label':'26.60 · 10 MB 0'}]}

    def test_compiler_reads_versions_and_offers_without_old_markdown_or_history(self):
        from minecraft.catalog.history import load_history
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'versions').mkdir()
            (root/'versions/ios.json').write_text(json.dumps(self.document()))
            (root/'source-registry.json').write_text(json.dumps({'platform_sources':{
                'mcappx':{'label':'MCAPPX'}}}))
            self.assertEqual(load_history(root,platforms=('ios',)),[self.expected()])

    def test_source_id_does_not_silently_change_to_another_source_label(self):
        from minecraft.catalog.history import load_history
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'versions').mkdir()
            document=self.document()
            document['versions'][0]['offers'][0]['source_id']='foreign'
            (root/'versions/ios.json').write_text(json.dumps(document))
            (root/'source-registry.json').write_text(json.dumps({'platform_sources':{
                'mcappx':{'label':'MCAPPX'}}}))
            with self.assertRaises(ValueError):load_history(root,platforms=('ios',))

    def test_distinct_historical_routes_keep_the_same_literal_version(self):
        from minecraft.catalog.history import load_history
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'versions').mkdir()
            document=self.document()
            alias=json.loads(json.dumps(document['versions'][0]))
            alias['route']='download/ios/26-60/26-60/index.html'
            document['versions'].append(alias)
            (root/'versions/ios.json').write_text(json.dumps(document))
            (root/'source-registry.json').write_text(json.dumps({'platform_sources':{
                'mcappx':{'label':'MCAPPX'}}}))
            rows=load_history(root,platforms=('ios',))
            self.assertEqual(len(rows),2)
            self.assertEqual([r['route']for r in rows],[v['route']for v in document['versions']])
            self.assertEqual(rows[0]['channels'],rows[1]['channels'])

    def test_additional_offer_preserves_its_own_publication_evidence(self):
        from minecraft.catalog.history import _source_observations
        from minecraft.catalog.migrate import merge_history
        document=self.document();offer=document['versions'][0]['offers'][0]
        proof={'commit':'c'*40,'sha256':'d'*64,'route':document['versions'][0]['route']}
        offer['publication_evidence']=proof
        registry={'mcappx':{'label':'MCAPPX'}}
        history=_source_observations(document,'ios',registry,set())
        self.assertEqual(history[0]['channels'][0]['publication_evidence'],proof)
        merged,_=merge_history({'device':'ios','versions':[]},history,registry)
        self.assertEqual(merged['versions'][0]['offers'][0]['historical_observations'][0]['publication_sha256'],'d'*64)
        offer['publication_evidence']['route']='download/android/26-x/26-60/index.html'
        with self.assertRaises(ValueError):_source_observations(document,'ios',registry,set())

    def test_small_per_version_json_shards_are_the_only_authoritative_records(self):
        from minecraft.catalog.history import load_history
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'versions/ios/26-x').mkdir(parents=True)
            (root/'versions/ios/26-x/26-60.json').write_text(json.dumps(self.document()))
            index={'schema_version':1,'kind':'version-download-index','platform':'ios',
                   'files':['ios/26-x/26-60.json']}
            (root/'versions/ios.json').write_text(json.dumps(index))
            (root/'source-registry.json').write_text(json.dumps({'platform_sources':{
                'mcappx':{'label':'MCAPPX'}}}))
            self.assertEqual(load_history(root,platforms=('ios',)),[self.expected()])
            (root/'versions/ios/26-x/26-60.json').unlink()
            with self.assertRaises((ValueError,FileNotFoundError)):
                load_history(root,platforms=('ios',))

    def test_legacy_java_group_does_not_depend_on_a_checked_in_generated_file(self):
        from minecraft import pages
        import inspect
        self.assertNotIn('(DOCS / former).exists()',inspect.getsource(pages.platform_page))

    def test_generated_download_markdown_cannot_be_a_tracked_source(self):
        import subprocess
        root=Path(__file__).resolve().parents[1]
        tracked=subprocess.check_output(['git','ls-files','--','docs/download'],cwd=root,text=True).splitlines()
        self.assertEqual([p for p in tracked if p.endswith('.md')],[])
        self.assertFalse((root/'catalog/history').exists(),'No second live history authority')

    def test_every_checked_in_version_shard_obeys_the_published_source_schema(self):
        from jsonschema import Draft202012Validator
        root=Path(__file__).resolve().parents[1]
        schema=json.loads((root/'schemas/version-source-v1.schema.json').read_text())
        Draft202012Validator.check_schema(schema)
        validator=Draft202012Validator(schema)
        for path in sorted((root/'catalog/versions').rglob('*.json')):
            errors=list(validator.iter_errors(json.loads(path.read_text())))
            self.assertFalse(errors,path.as_posix()+': '+str(errors[:1]))

    def test_reported_version_keeps_every_download_through_real_json_to_dom(self):
        from minecraft.catalog.history import load_history
        from minecraft.catalog.migrate import merge_history
        from minecraft.catalog.compile import compile_document
        from minecraft.catalog.presentation import plan_version
        from minecraft.catalog.render import render_downloads
        from minecraft.catalog.audit import audit_page
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        from collections import Counter
        root=Path(__file__).resolve().parents[1]
        route='download/android/0-10/a0-10-0-b9/index.html'
        rows=[r for r in load_history(root/'catalog')if r['route']==route]
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]['channels']),14)
        registry=json.loads((root/'catalog/source-registry.json').read_text())['platform_sources']
        merged,receipt=merge_history({'device':'android','versions':[]},rows,registry)
        self.assertFalse(receipt['unresolved'])
        document=compile_document(merged,registry);version=document['versions'][0]
        version['presentation']=plan_version(version,document['source_registry'])
        rendered=_markdown().convert(normalize_page(render_downloads(version),'reported-version.md'))
        result=audit_page(rendered,version)
        self.assertTrue(result['success'],result)
        self.assertEqual(result['expected'],14)
        self.assertEqual(Counter((r['href'],r['count_key'])for r in rows[0]['channels']),
                         Counter((r['href'],r['count_key'])for r in version['presentation']['entries']))


if __name__=='__main__':unittest.main()
