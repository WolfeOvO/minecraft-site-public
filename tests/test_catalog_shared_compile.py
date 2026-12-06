"""Shared source controls keep legacy identities at record-sized seams."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.json_spool import JsonSpool


class SharedCompileTests(unittest.TestCase):
    def test_mcdwei_and_launchers_keep_controls_policy_and_effective_union(self):
        from minecraft.catalog.shared_compile import compile_shared_nodes
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        payloads={'mcdwei.json':{'fcl':{'versions':[{'github_url':'https://example.test/release','name':'FCL',
            'assets_files':[{'name':'all.apk','download_url':'https://example.test/all.apk'}]}]},
            'static':{'tools':[{'name':'tool','downloads':[{'arch':'x64','url':'https://example.test/tool.exe'}]}]}},
            'launchers.json':{'data':{'WindowsLauncher':[
                {'abbr':'one','title':'One','download':'https://example.test/one.exe'}]}},
            'launchers_extra.json':{'data':{'WindowsLauncher':[
                {'abbr':'two','title':'Two','download':'https://example.test/two.exe','cloud_urls':['https://example.test/share']}]}},
            'launchers_policy.json':{'excluded_abbr':['one']}}
        registry={name:{'label':name} for name in ('mcdwei','mcisee','editorial_launcher')}
        expected=compile_payloads(payloads,registry,load_policy())
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                nodes=JsonSpool(spool)
                for name,value in payloads.items():
                    path=root/name;path.write_text(json.dumps(value));nodes.import_file('source:'+name,path)
                compile_shared_nodes(spool,registry=registry,policy=load_policy(),names=tuple(payloads))
                for name in payloads:self.assertEqual(nodes.value(nodes.at('source:'+name)),expected[name])
                self.assertEqual(spool.get('shared-effective','launchers-effective.json'),expected['launchers-effective.json'])
                self.assertEqual([value for _,value in spool.iter_items('ancillary-controls')],expected['ancillary-catalog.json']['controls'])

    def test_server_and_resources_match_legacy_controls_without_payload_assembly(self):
        from minecraft.catalog.shared_compile import compile_shared_nodes
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        payloads={'server.json':{'cores':{'paper':{'name':'Paper','versions':[
            {'v':'1.20.0','channel':'release','offers':[{'source':'github','url':'https://example.test/a.jar'}],
             'all_builds':{'github':[['one','https://example.test/one.jar'],['two','https://example.test/two.jar']]}}]}}},
            'resources.json':{'forge':[{'mcversion':'1.20','version':'1','url':'https://example.test/f.jar'}],
                              'fabric':{'loader':[{'version':'0.1','url':'https://example.test/l.jar'}]}}}
        registry={name:{'label':name} for name in ('github','bmclapi','fabric')}
        expected=compile_payloads(payloads,registry,load_policy())
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                nodes=JsonSpool(spool)
                for name,value in payloads.items():
                    path=root/name;path.write_text(json.dumps(value));nodes.import_file('source:'+name,path)
                result=compile_shared_nodes(spool,registry=registry,policy=load_policy(),names=tuple(payloads))
                for name in payloads:
                    self.assertEqual(nodes.value(nodes.at('source:'+name)),expected[name])
                actual=[value for _,value in spool.iter_items('ancillary-controls')]
                self.assertEqual(actual,expected['ancillary-catalog.json']['controls'])
                self.assertTrue(result['success'])


if __name__=='__main__':unittest.main()
