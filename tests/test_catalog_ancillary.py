"""Ancillary namespaces are structured inputs, never recovered page bodies."""
import unittest
from minecraft.catalog.ancillary import inventory_payloads


class AncillaryTests(unittest.TestCase):
    def test_source_pointer_and_distinct_architectures_survive_shared_urls(self):
        data={'server.json':{'cores':{'paper':{'versions':[{'v':'1.0','offers':[
            {'source':'papermc','url':'https://example.test/a.jar','arch':'x64'},
            {'source':'papermc','url':'https://example.test/a.jar','arch':'arm64'}]}]}}}}
        rows=inventory_payloads(data)
        self.assertEqual(len(rows),2)
        self.assertEqual({r['source_id'] for r in rows},{'papermc'})
        self.assertEqual(len({r['offer_id'] for r in rows}),2)
        self.assertEqual({r['arch'] for r in rows},{'x64','arm64'})

    def test_documentary_wiki_urls_do_not_create_download_sources(self):
        rows=inventory_payloads({'wiki_content.json':{'url':'https://example.test/wiki'},
                                'resources.json':{'forge':[{'url':'https://example.test/f.jar'}]}})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['namespace'],'resources.json')

    def test_server_all_builds_is_not_a_hidden_download_side_channel(self):
        rows=inventory_payloads({'server.json':{'cores':{'paper':{'versions':[{
            'v':'1.0','all_builds':{'papermc':[['build 1','https://example.test/a.jar']]}}]}}}})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['source_id'],'papermc')

    def test_nonrendered_vanilla_has_explicit_exclusion_in_compiled_data(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        result=compile_payloads({'server.json':{'cores':{'vanilla':{'versions':[{
            'v':'1.0','offers':[{'source':'mojang','url':'https://example.test/server.jar'}]}]}}}},
            {'mojang':{'label':'Mojang'}},load_policy())
        row=result['ancillary-catalog.json']['controls'][0]
        self.assertFalse(row['catalog_visible'])
        self.assertEqual(row['catalog_status'],'represented_in_java_catalog')

    def test_launcher_backup_download_is_compiled_not_literal_prose(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        from minecraft.launchers import _launcher_block
        result=compile_payloads({'launchers_extra.json':{'data':{'WindowsLauncher':[
            {'abbr':'one','title':'One','download':'https://example.test/one.exe',
             'cloud_urls':['https://pan.quark.cn/s/test']} ]}}},
            {'editorial_launcher':{'label':'Editorial'}},load_policy())
        node=result['launchers-effective.json']['data']['WindowsLauncher'][0]
        self.assertEqual(node['catalog_cloud_downloads'][0]['catalog_control']['href'],'https://pan.quark.cn/s/test')
        text=_launcher_block(node)
        self.assertIn('data-presentation-id=',text)

    def test_metadata_links_are_declared_without_becoming_new_counted_downloads(self):
        from minecraft.catalog.metadata_controls import attach_metadata_controls
        from minecraft.mcdwei import metadata_notes
        version={'device':'android','v':'1.0','version_id':'version:'+'1'*64,'meta':{'mcdwei':{
            'records':[{'version':'1.0','details':{'arm64':{'downloads':[
                {'url':'https://example.test/a.apk','name':'one','type':'file'}]}}}]}}}
        compiled=attach_metadata_controls(version,{})
        control=compiled['catalog_metadata_controls'][0]
        self.assertFalse(control['counted'])
        self.assertIn('data-presentation-id=',metadata_notes(compiled))

    def test_record_ids_are_stable_under_source_array_reordering(self):
        a={'source':'papermc','url':'https://example.test/a.jar','arch':'x64'}
        b={'source':'papermc','url':'https://example.test/b.jar','arch':'arm64'}
        def rows(items):
            return {r['url']:r['offer_id'] for r in inventory_payloads({'server.json':{
                'cores':{'paper':{'versions':[{'v':'1.0','offers':items}]}}}})}
        self.assertEqual(rows([a,b]),rows([b,a]))

    def test_compiled_payload_control_owns_literal_target_and_scope(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        source={'server.json':{'cores':{'paper':{'versions':[{'v':'1.0','offers':[
            {'source':'papermc','url':'https://example.test/a.jar','kind':'direct'}]}]}}}}
        compiled=compile_payloads(source,{'papermc':{'label':'PaperMC'}},load_policy())
        offer=compiled['server.json']['cores']['paper']['versions'][0]['offers'][0]
        self.assertEqual(offer['catalog_control']['href'],'https://example.test/a.jar')
        self.assertEqual(offer['catalog_control']['source_id'],'papermc')
        self.assertEqual(offer['catalog_control']['scope'],'source_declared')
        self.assertNotIn('catalog_control',source['server.json']['cores']['paper']['versions'][0]['offers'][0])

    def test_payload_compile_rejects_unregistered_server_source(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        source={'server.json':{'cores':{'paper':{'versions':[{'v':'1.0','offers':[
            {'source':'unknown','url':'https://example.test/a.jar'}]}]}}}}
        with self.assertRaises(ValueError):compile_payloads(source,{},load_policy())

    def test_server_renderer_uses_compiled_target_not_mutable_raw_field(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        from minecraft.server import _source_body
        source={'server.json':{'cores':{'paper':{'versions':[{'v':'1.0','offers':[
            {'source':'papermc','url':'https://example.test/a.jar','kind':'direct'}]}]}}}}
        compiled=compile_payloads(source,{'papermc':{'label':'PaperMC'}},load_policy())
        offer=compiled['server.json']['cores']['paper']['versions'][0]['offers'][0]
        offer['url']='https://example.test/uncompiled.jar'
        text=_source_body([offer])
        self.assertIn('https://example.test/a.jar',text)
        self.assertNotIn('uncompiled.jar',text)

    def test_all_ancillary_renderers_use_only_compiled_download_targets(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        from minecraft.resources import _loader_table
        from minecraft.atomlib import _table
        from minecraft.launchers import _launcher_block
        from minecraft.mcdwei import build_fcl_pages
        url='https://example.test/original.jar'
        payloads={'resources.json':{'fabric':{'loader':[{'version':'1.0','url':url}]}},
            'atomlib.json':{'libraries':{'java':{'products':[{'label':'JRE','files':[
                {'name':'a.jar','url':url,'version':'1.0'}]}]}}},
            'launchers.json':{'data':{'WindowsLauncher':[{'title':'Example','download':url}]}},
            'mcdwei.json':{'fcl':{'versions':[{'name':'1.0','assets_files':[
                {'name':'a.jar','download_url':url}]}]}}}
        registry={s:{'label':s} for s in ('fabric','nullatom','mcisee','mcdwei')}
        compiled=compile_payloads(payloads,registry,load_policy())
        resource=compiled['resources.json']['fabric']['loader'][0]
        atom=compiled['atomlib.json']['libraries']['java']['products'][0]['files'][0]
        launcher=compiled['launchers.json']['data']['WindowsLauncher'][0]
        release=compiled['mcdwei.json']['fcl']['versions'][0]
        for node,field in ((resource,'url'),(atom,'url'),(launcher,'download'),
                           (release['assets_files'][0],'download_url')):
            node[field]='https://example.test/uncompiled.jar'
        outputs=[_loader_table([resource]),_table([atom]),_launcher_block(launcher),
                 next(text for route,text in build_fcl_pages({'versions':[release]}).items()
                      if not route.endswith('/index.md'))]
        for text in outputs:
            self.assertIn(url,text)
            self.assertNotIn('uncompiled.jar',text)


if __name__=='__main__':unittest.main()
