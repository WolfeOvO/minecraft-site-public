"""A proven old route reuses the current JSON owner, never an old HTML page."""
from pathlib import Path
import json,tempfile,unittest


class ExplicitRouteAliasTests(unittest.TestCase):
    def mapping(self):
        return {'schema_version':1,'routes':[{'platform':'ios',
            'route':'download/ios/26-x/26-60/index.html',
            'target':'download/ios/26-x/26-60-1/index.html',
            'publication_commit':'a'*40,'publication_sha256':'b'*64,'search_aliases':['26.60'],
            'compatibility':{'route':'download/ios/26-x/26-60/index.html','sha256':'b'*64,
                             'ids':[],'headings':[],'tabs':[]}}]}

    def test_same_owner_generates_a_real_old_route_without_old_document_reads(self):
        from minecraft.catalog.route_aliases import alias_pages
        pages=[('download/ios/26-x/26-60-1.md','# current JSON version\n\nnew and old offers')]
        result=alias_pages('ios',pages,self.mapping())
        self.assertEqual(result[0],pages[0])
        self.assertEqual(result[1],('download/ios/26-x/26-60.md',pages[0][1]))
        with self.assertRaises(ValueError):alias_pages('ios',[],self.mapping())

    def test_alias_controls_are_bound_to_the_same_literal_target(self):
        from minecraft.catalog.route_aliases import compile_aliases
        from minecraft.catalog.compile import compile_document
        document=compile_document({'device':'ios','versions':[{'v':'26.60.1','offers':[]}]},{})
        payloads={'render-contract.json':{'routes':{'mc/download/ios/26-x/26-60-1/index.html':['control']},
                    'controls':{'control':{'href':'https://example.test/file.ipa'}}},
                  'search-projections.json':{'routes':{}}}
        result=compile_aliases(self.mapping(),{'ios':document},payloads)
        self.assertEqual(result['render-contract.json']['routes']['mc/download/ios/26-x/26-60/index.html'],['control'])
        self.assertEqual(result['search-projections.json']['routes']['download/ios/26-x/26-60/index.html']['canonical_location'],
                         'download/ios/26-x/26-60-1/')
        self.assertEqual(result['route-aliases.json'],self.mapping())

    def test_identical_automatic_alias_page_is_reused_but_foreign_page_fails(self):
        from minecraft.catalog.route_aliases import alias_pages
        text='# current JSON version\n\nnew and old offers'
        pages=[('download/ios/26-x/26-60-1.md',text),('download/ios/26-x/26-60.md',text)]
        self.assertEqual(alias_pages('ios',pages,self.mapping()),pages)
        pages[1]=(pages[1][0],'# foreign owner')
        with self.assertRaisesRegex(ValueError,'collides'):
            alias_pages('ios',pages,self.mapping())

    def test_serving_26_66_resolver_controls_remain_structured_source_records(self):
        root=Path(__file__).resolve().parents[1]
        document=json.loads((root/'catalog/versions/android/26-x/26-66-1.json').read_text())
        offers=document['versions'][0]['offers']
        for token,key,arch in (('2yA8JPAhjAKnw','eb13dc7770cfe5a2','ARMv8'),
                               ('2yA8HXwt0iL85','9d4b5736f169c492','ARMv7')):
            rows=[o for o in offers if o['source_id']=='mcdwei' and o['count_key']==key]
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['url'],'https://ruanhor.dpdns.org/a/g/download-netdist-files/'+token)
            self.assertEqual(rows[0]['presentation']['ancestors'],['MCDownload',arch,'移动云盘','本站解析页'])

    def test_static_html_attribution_is_a_shared_asset_not_a_game_only_page(self):
        from minecraft.projection.projector import project
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);source=root/'source';source.mkdir()
            (source/'index.html').write_text('<html><head><title>home</title></head><body><article>Home</article></body></html>')
            notice=source/'img/portal-icons/SOURCES.html';notice.parent.mkdir(parents=True)
            notice.write_text('<html><body>Attribution and licences</body></html>')
            apex=root/'apex';apex.write_text('unchanged')
            project(source,root/'output',apex)
            for site in ('mc','game','svdl'):
                self.assertEqual((root/'output'/site/'img/portal-icons/SOURCES.html').read_bytes(),notice.read_bytes())

    def test_explicit_alias_accepts_the_identical_automatic_rename_only(self):
        from minecraft.catalog.route_aliases import compile_aliases
        from minecraft.catalog.compile import compile_document
        document=compile_document({'device':'ios','versions':[{'v':'26.60.1','offers':[]}]},{})
        target='mc/download/ios/26-x/26-60-1/index.html'
        alias='mc/download/ios/26-x/26-60/index.html'
        payloads={'render-contract.json':{'routes':{target:['control'],alias:['control']},'controls':{}},
                  'search-projections.json':{'routes':{}}}
        result=compile_aliases(self.mapping(),{'ios':document},payloads)
        self.assertEqual(result['render-contract.json']['routes'][alias],['control'])
        payloads['render-contract.json']['routes'][alias]=['foreign']
        with self.assertRaisesRegex(ValueError,'already owned'):
            compile_aliases(self.mapping(),{'ios':document},payloads)

    def test_reported_route_keeps_old_fragments_on_the_current_generated_target(self):
        from minecraft.catalog.compatibility import render_aliases
        from minecraft.catalog.acceptance import audit_compatibility_page
        from minecraft.catalog.render import render_downloads
        from minecraft.catalog.editorial import render_editorial
        from minecraft.catalog.history import load_editorial
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        root=Path(__file__).resolve().parents[1]
        evidence=root/'tests/fixtures/26-66-controls-exact.json'
        controls=json.loads(evidence.read_text())['controls']
        row=json.loads((root/'catalog/route-aliases.json').read_text())['routes'][0]
        ident='version:exact-frozen-controls'
        version={'version_id':ident,'presentation':{'version_id':ident,'entries':controls}}
        editorial=load_editorial(root/'catalog')[row['target']]
        source='# 26.66.1 正式版\n\n## 下载\n\n'+render_downloads(version)+'\n\n'+render_editorial(editorial)
        fresh=_markdown().convert(normalize_page(source,'download/android/26-x/26-66.md'))
        text=render_aliases(fresh,row['compatibility'])
        self.assertTrue(audit_compatibility_page(text,row['compatibility'])['success'])

    def test_published_route_missing_outside_current_catalog_still_fails(self):
        from minecraft.catalog.acceptance import audit_published_routes
        baseline={'schema_version':1,'kind':'published-route-baseline',
                  'publication_commit':'a'*40,'publication_sha256':'b'*64,
                  'routes':{'mc':['index.html','download/android/26-x/26-66/index.html',
                                  'img/portal-icons/SOURCES.html'],
                            'game':['index.html'],'svdl':['index.html']}}
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)
            for site in baseline['routes']:
                (root/site).mkdir();(root/site/'index.html').write_text('<article>home</article>')
            result=audit_published_routes(root,baseline)
            self.assertFalse(result['success'])
            self.assertEqual(set(result['missing_routes']),{
                'mc/download/android/26-x/26-66/index.html','mc/img/portal-icons/SOURCES.html'})
            for route in baseline['routes']['mc'][1:]:
                p=root/'mc'/route;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('generated')
            self.assertTrue(audit_published_routes(root,baseline)['success'])


if __name__=='__main__':unittest.main()
