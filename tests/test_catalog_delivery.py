"""Declared delivery options are data, not URLs invented by browser code."""
import unittest
from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.compile import revision_for


class DeliveryOptionTests(unittest.TestCase):
    def test_github_mirror_option_must_be_explicitly_declared(self):
        doc=compile_document({'device':'java','versions':[{'v':'1.0','device':'java','offers':[
            {'source':'github','url':'https://github.com/example/project/releases/download/v1/app.jar',
             'delivery_options':[{'label':'GitHub 源站','url':'https://github.com/example/project/releases/download/v1/app.jar'},
                                 {'label':'GitHub 镜像','url':'https://ghfast.top/https://github.com/example/project/releases/download/v1/app.jar'}]}]}]},
            {'github':{'label':'GitHub'}})
        row=plan_version(doc['versions'][0],doc['source_registry'])['entries'][0]
        self.assertEqual(row['delivery_options'],doc['versions'][0]['offers'][0]['delivery_options'])

    def test_renderer_outputs_declared_options_without_deriving_mirror_urls(self):
        from minecraft.catalog.render import render_downloads
        doc=compile_document({'device':'java','versions':[{'v':'1.0','offers':[
            {'source':'github','url':'https://example.test/a.jar','delivery_options':[
                {'label':'原站','url':'https://example.test/a.jar'},
                {'label':'备用','url':'https://example.test/b.jar'}]}]}]}, {'github':{'label':'GitHub'}})
        version=doc['versions'][0]
        version['presentation']=plan_version(version,doc['source_registry'])
        from bs4 import BeautifulSoup
        from minecraft.ore.render import _markdown
        tree=BeautifulSoup(_markdown().convert(render_downloads(version)),'html.parser')
        self.assertEqual([a['href'] for a in tree.select('.dl-opts__item')],
                         ['https://example.test/a.jar','https://example.test/b.jar'])

    def test_presentation_cannot_invent_an_undeclared_delivery_target(self):
        from minecraft.catalog.validate import validate_document
        doc=compile_document({'device':'java','versions':[{'v':'1.0','offers':[
            {'source':'github','url':'https://example.test/a.jar'}]}]}, {'github':{'label':'GitHub'}})
        version=doc['versions'][0]
        version['presentation']=plan_version(version,doc['source_registry'])
        version['presentation']['entries'][0]['delivery_options']=[
            {'label':'invented','url':'https://example.test/evil.jar'}]
        doc['revision']=revision_for(doc)
        with self.assertRaises(ValueError):validate_document(doc)

    def test_declared_mirror_policy_compiles_before_rendering(self):
        from minecraft.catalog.delivery import compile_options
        url='https://github.com/example/project/releases/download/v1/app.jar'
        policy={'schema_version':1,'github_delivery':{'hosts':['github.com','raw.githubusercontent.com'],
                'mirror_prefix':'https://ghfast.top/','origin_label':'GitHub 源站','mirror_label':'GitHub 镜像'}}
        self.assertEqual(compile_options(url,policy),[
            {'label':'GitHub 源站','url':url}, {'label':'GitHub 镜像','url':'https://ghfast.top/'+url}])
        self.assertEqual(compile_options('https://example.test/app.jar',policy),[])

    def test_browser_options_never_synthesize_a_download_target(self):
        from pathlib import Path
        text=(Path(__file__).resolve().parents[1]/'docs/javascripts/dl-options.js').read_text()
        self.assertNotIn('MIRROR + href',text)
        self.assertNotIn('isMirrorable',text)


if __name__=='__main__':unittest.main()
