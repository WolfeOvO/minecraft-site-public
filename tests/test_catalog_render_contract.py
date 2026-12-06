"""Rendering must consume declared JSON targets, keys and source ownership."""
import importlib
import unittest
from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.channel_contract import extract_channels


def version():
    doc=compile_document({'device':'android','versions':[{'v':'1.0','device':'android','offers':[
        {'source':'alpha','url':'https://example.test/a.apk','kind':'direct','scope':'file','arch':'arm64-v8a',
         'provider':'123云盘','count_key':'0123456789abcdef'},
        {'source':'beta','url':'https://example.test/b.apk','kind':'direct','scope':'file','arch':'armeabi-v7a',
         'provider':'夸克网盘','count_key':'fedcba9876543210'}]}]},
        {'alpha':{'label':'Alpha'},'beta':{'label':'Beta'}})
    current=doc['versions'][0]
    current['presentation']=plan_version(current,doc['source_registry'])
    return current


class CatalogRenderTests(unittest.TestCase):
    def test_nested_github_menus_survive_the_real_markdown_style_pipeline(self):
        from minecraft.catalog.delivery import attach_options,load_policy
        from minecraft.catalog.render import render_downloads
        from minecraft.catalog.audit import audit_page
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        raw={'device':'java','versions':[{'v':'1.0','offers':[
            {'source':'github','url':'https://github.com/example/repo/releases/download/v1/server.jar',
             'provider':'GitHub · 服务端'},
            {'source':'github','url':'https://github.com/example/repo/releases/download/v1/client.jar',
             'provider':'GitHub · 客户端'}]}]}
        doc=compile_document(attach_options(raw,load_policy()),{'github':{'label':'GitHub'}})
        current=doc['versions'][0];current['presentation']=plan_version(current,doc['source_registry'])
        text=normalize_page(render_downloads(current),'download/java/1-0/v.md')
        html=_markdown().convert(text)
        self.assertNotIn('<code>',html)
        self.assertTrue(audit_page(html,current)['success'])

    def test_rendered_downloads_match_declared_href_source_arch_and_key(self):
        api=importlib.import_module('minecraft.catalog.render')
        current=version()
        text=api.render_downloads(current)
        from minecraft.ore.render import _markdown
        channels=extract_channels(_markdown().convert(text))
        self.assertEqual({(r['source'],r['href'],r['count_key']) for r in channels},
                         {('Alpha','https://example.test/a.apk','0123456789abcdef'),
                          ('Beta','https://example.test/b.apk','fedcba9876543210')})
        for row in channels:
            self.assertIn('ARMv8' if row['source']=='Alpha' else 'ARMv7',row['ancestors'])
        self.assertIn('data-catalog-version=',text)
        self.assertIn('data-presentation-id=',text)

    def test_rendering_cannot_fall_back_to_uncompiled_offers(self):
        api=importlib.import_module('minecraft.catalog.render')
        with self.assertRaisesRegex(ValueError,'presentation'):
            api.render_downloads({'v':'1.0','offers':[{'source':'alpha','url':'https://example.test/a'}]})

    def test_caption_is_escaped_without_changing_target(self):
        api=importlib.import_module('minecraft.catalog.render')
        current=version();current['presentation']['entries'][0]['label']='<script>alert(1)</script> [click]'
        text=api.render_downloads(current)
        self.assertNotIn('<script>',text)
        self.assertIn('https://example.test/a.apk',text)

    def test_compiled_tab_labels_are_not_reinterpreted_as_editorial_prose(self):
        from minecraft.catalog.render import render_downloads
        from minecraft.catalog.audit import audit_page
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        current=version()
        current['presentation']['entries'][0]['path']=[current['presentation']['entries'][0]['path'][0],'123云盘']
        html=_markdown().convert(normalize_page(render_downloads(current),'fixture.md'))
        self.assertTrue(audit_page(html,current)['success'])


if __name__=='__main__':unittest.main()
