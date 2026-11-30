"""V2 acceptance must use bounded queries for large contract payloads."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
from minecraft.catalog.store import CatalogStore


class V2AcceptanceTests(unittest.TestCase):
    def test_acceptance_reads_contracts_and_shared_contexts_without_payload(self):
        from minecraft.catalog.acceptance import audit_all
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            (project/'catalog/source-registry.json').write_text(json.dumps({
                'platform_sources':{'fixture':{'label':'Fixture'}},'ancillary_sources':{}}))
            (data/'android.json').write_text(json.dumps({'device':'android','versions':[
                {'v':'1.20.0','device':'android','channel':'release','meta':{},
                 'offers':[{'source':'fixture','url':'https://example.test/a.apk'}]}]}))
            (data/'catalog.json').write_text(json.dumps({'devices':{'android':{'count':1}}}))
            (project/'catalog/published-routes.json').write_text(json.dumps({'schema_version':1,
                'kind':'published-route-baseline','publication_commit':'a'*40,
                'publication_sha256':'b'*64,'routes':{'mc':['index.html'], 'game':['index.html'], 'svdl':['index.html']}}))
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            projected=root/'projected'
            for site in ('mc','game','svdl'):
                (projected/site).mkdir(parents=True)
                (projected/site/'index.html').write_text('<article></article>')
            store=CatalogStore(root/'snapshot')
            with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                  patch.object(CatalogStore,'payload',side_effect=AssertionError('whole v2 payload forbidden')),
                  patch.object(CatalogStore,'platform',side_effect=AssertionError('whole v2 platform forbidden')),
                  patch('minecraft.catalog.acceptance.audit_projection_ancestry',
                        side_effect=AssertionError('all controls must not be gathered for annotation'))):
                report=audit_all(store,projected,output=root/'audit')
            self.assertIn('all-source-audit.json',report)
            self.assertIn('compatibility-audit.json',report)
            self.assertIn('content-audit.json',report)
            self.assertFalse(report['all-source-audit.json']['success'])
            self.assertGreater(report['all-source-audit.json']['missing_route_count'],0)
            self.assertNotIn('rows',report['all-source-audit.json'])
            self.assertTrue((root/'audit'/report['all-source-audit.json']['rows_file']).is_file())
            # A valid page is checked against the same frozen owner; changing
            # its real target must fail even when the presentation ID remains.
            from minecraft.catalog.render import render_downloads
            from minecraft.ore.render import _markdown
            row=next(store.iter_versions('android'))
            leaf=projected/'mc/download/android/1-20/1-20-0/index.html'
            leaf.parent.mkdir(parents=True)
            text='<article>'+_markdown().convert(render_downloads(row))+'</article>'
            leaf.write_text(text)
            from minecraft.catalog.render import render_control
            contract=store.payload_view('render-contract.json')
            for location in contract['routes']:
                if location=='mc/download/android/1-20/1-20-0/index.html':continue
                target=projected/location;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text('<article>'+''.join(render_control(contract['controls'][ident])
                    for ident in contract['routes'][location])+'</article>')
            report=audit_all(store,projected,output=root/'audit-valid')
            self.assertTrue(report['all-source-audit.json']['success'],report)
            from minecraft.catalog.audit import audit_site
            with patch.object(CatalogStore,'platform',side_effect=AssertionError('whole platform forbidden')):
                platform=audit_site(root/'snapshot',projected/'mc',output=root/'platform-rows.jsonl')
            self.assertTrue(platform['success'],platform)
            self.assertNotIn('rows',platform)
            self.assertEqual(platform['pages_verified'],1)
            self.assertEqual(len((root/'platform-rows.jsonl').read_text().splitlines()),1)
            leaf.write_text(text.replace('https://example.test/a.apk','https://example.test/foreign.apk'))
            report=audit_all(store,projected,output=root/'audit-mutated')
            self.assertFalse(report['all-source-audit.json']['success'])
            self.assertEqual(report['all-source-audit.json']['failed_pages'],1)

    def test_ancestry_and_source_denominators_match_independent_legacy_verifier(self):
        from minecraft.catalog.bounded_acceptance import _Ancestry,_coverage
        from minecraft.catalog.acceptance import audit_projection_ancestry,source_coverage
        from minecraft.catalog.store import write_snapshot
        import sqlite3
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            registry={'papermc':{'label':'PaperMC 官方'}}
            declared={'platform_sources':registry,'ancillary_sources':registry}
            (project/'catalog/source-registry.json').write_text(json.dumps(declared))
            (data/'android.json').write_text(json.dumps({'device':'android','versions':[
                {'v':'1.20.0','device':'android','channel':'release','meta':{},
                 'offers':[{'source':'papermc','url':'https://example.test/a.apk'}]}]}))
            (data/'catalog.json').write_text(json.dumps({'sources':[{'key':'papermc','ok':False}],
                'devices':{'android':{'count':1}}}))
            (data/'server.json').write_text(json.dumps({'sources':{'papermc':{'ok':False,'state':'retained'}},
                'cores':{'paper':{'name':'Paper','versions':[
                    {'v':'1.0','channel':'release','offers':[{'source':'papermc','url':'https://example.test/r.jar'}]},
                    {'v':'1.1','channel':'beta','offers':[{'source':'papermc','url':'https://example.test/b.jar'}]}]}}}))
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            store=CatalogStore(root/'snapshot')
            controls=dict(store.payload_view('render-contract.json')['controls'])
            payloads={
                'source-registry.json':store.small_payload('source-registry.json'),
                'catalog.json':store.small_payload('catalog.json'),
                'server.json':store.payload_view('server.json'),
                'ancillary-catalog.json':store.payload_view('ancillary-catalog.json'),
                'render-contract.json':{'controls':controls}}
            expected_ancestry=audit_projection_ancestry(list(controls.values()),payloads)
            with sqlite3.connect(root/'check.sqlite') as db:
                annotate=_Ancestry(store,db)
                self.assertEqual([annotate(row) for row in controls.values()],expected_ancestry)
                actual=_coverage(store,controls,{'papermc'},0,db)
            expected=source_coverage({'android':{'source_registry':registry,
                'versions':list(store.iter_versions('android'))}},payloads,{'papermc'},set())
            self.assertEqual(actual,expected)


if __name__=='__main__':unittest.main()
