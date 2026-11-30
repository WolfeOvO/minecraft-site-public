"""Shared v2 page emitters retain legacy text without whole-namespace loads."""
from copy import deepcopy
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
from minecraft.catalog.store import CatalogStore


class SharedPageTests(unittest.TestCase):
    def test_server_pages_keep_channel_and_source_order_without_detaching_core(self):
        from minecraft.catalog.shared_pages import emit_server
        from minecraft.server import server_index, core_page
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        from minecraft.ore.render import _markdown
        from minecraft.catalog.acceptance import audit_projection_ancestry
        from minecraft.catalog.audit import audit_controls
        from scripts.markdown_style import normalize_page
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            registry={'github':{'label':'GitHub Releases'},'papermc':{'label':'PaperMC 官方'}}
            declared={'platform_sources':{},'ancillary_sources':registry}
            (project/'catalog/source-registry.json').write_text(json.dumps(declared))
            (data/'android.json').write_text('{"device":"android","versions":[]}')
            doc={'schema':1,'cores':{'paper':{'name':'Paper','kind':'插件服','latest':'1.20.2',
                'desc':'原始介绍','homepage':'https://example.test/','count':3,'offer_count':3,'versions':[
                {'v':'1.20.2','channel':'release','offers':[{'source':'papermc','url':'https://example.test/2.jar'}],
                 'all_builds':{'papermc':[['one','https://example.test/one.jar'],['two','https://example.test/two.jar']]}},
                {'v':'1.20.3-pre1','channel':'snapshot','offers':[{'source':'github','url':'https://example.test/3.jar'}]},
                {'v':'1.20.1','channel':'release','offers':[{'source':'github','url':'https://example.test/1.jar'}]}]},
                'empty':{'name':'Empty','kind':'代理','count':0,'versions':[]},
                'vanilla':{'name':'Hidden','versions':[]}}}
            (data/'server.json').write_text(json.dumps(doc,ensure_ascii=False))
            compiled=compile_payloads({'server.json':deepcopy(doc)},registry,load_policy())
            cores={k:v for k,v in compiled['server.json']['cores'].items() if k!='vanilla'}
            expected={'server/index.md':server_index({**compiled['server.json'],'cores':cores})}
            expected.update({f'server/{key}/index.md':core_page(key,cores,cores) for key in cores})
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            store=CatalogStore(root/'snapshot')
            with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                  patch.object(CatalogStore,'payload',side_effect=AssertionError('Whole payload forbidden')),
                  patch('minecraft.catalog.tree_payload.materialize',side_effect=AssertionError('Whole core forbidden'))):
                receipts=list(emit_server(store,docs=root/'docs'))
            actual={r['route']:(root/'docs'/r['route']).read_text() for r in receipts}
            self.assertEqual(actual,expected)
            self.assertTrue(all(set(r)=={'route','bytes','sha256'} for r in receipts))
            controls=[r for r in compiled['ancillary-catalog.json']['controls'] if r['catalog_visible']]
            controls=audit_projection_ancestry(controls,compiled)
            text=_markdown().convert(normalize_page(actual['server/paper/index.md'],'server/paper/index.md'))
            report=audit_controls(text,controls)
            self.assertTrue(report['success'],report)

    def test_no_server_and_only_hidden_cores_emit_no_pages(self):
        from minecraft.catalog.shared_pages import emit_server
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            (project/'catalog/source-registry.json').write_text('{"platform_sources":{},"ancillary_sources":{}}')
            (data/'android.json').write_text('{"device":"android","versions":[]}')
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            self.assertEqual(list(emit_server(CatalogStore(root/'snapshot'),docs=root/'docs')),[])


if __name__=='__main__':unittest.main()
