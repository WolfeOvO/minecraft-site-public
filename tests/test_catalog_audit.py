"""Independent DOM audit must reject missing, extra and mis-owned controls."""
from copy import deepcopy
import unittest
from minecraft.catalog.audit import audit_page
from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.render import render_downloads
from minecraft.ore.render import _markdown


class CatalogAuditTests(unittest.TestCase):
    def test_parser_ignores_shell_and_compares_only_article_download_controls(self):
        doc=compile_document({'device':'ios','versions':[{'v':'1.0','offers':[
            {'source':'alpha','url':'https://example.test/a.ipa'}]}]}, {'alpha':{'label':'Alpha'}})
        version=doc['versions'][0];version['presentation']=plan_version(version,doc['source_registry'])
        body=_markdown().convert(render_downloads(version))
        shell='<header><a class="mc-button" href="https://example.test/not-a-download"><span data-k="opaque">Menu</span></a></header>'
        self.assertTrue(audit_page(shell+'<article>'+body+'</article>',version)['success'])

    def test_real_dom_is_compared_in_both_directions(self):
        doc=compile_document({'device':'ios','versions':[{'v':'1.0','device':'ios','offers':[
            {'source':'alpha','url':'https://example.test/a.ipa','scope':'file'},
            {'source':'beta','url':'https://example.test/b.ipa','scope':'file'}]}]},
            {'alpha':{'label':'Alpha'},'beta':{'label':'Beta'}})
        version=doc['versions'][0];version['presentation']=plan_version(version,doc['source_registry'])
        html=_markdown().convert(render_downloads(version))
        self.assertTrue(audit_page(html,version)['success'])
        for old,new in [('https://example.test/a.ipa','https://example.test/unowned.ipa'),
                        ('Alpha','Foreign Source'),
                        (version['presentation']['entries'][0]['count_key'],'f'*16)]:
            with self.subTest(old=old):
                from bs4 import BeautifulSoup
                tree=BeautifulSoup(html,'html.parser')
                if old=='Alpha':
                    node=next(n for n in tree.find_all('label') if n.get_text()=='Alpha')
                    node.string=new
                    mutated=str(tree)
                else:mutated=html.replace(old,new)
                self.assertFalse(audit_page(mutated,version)['success'])
        extra='<a class="mc-button" href="https://example.test/extra"><span data-k="0000000000000000">extra</span></a>'
        self.assertFalse(audit_page(html+extra,version)['success'])
        self.assertFalse(audit_page('',version)['success'])

    def test_declared_delivery_menu_is_included_in_both_directions(self):
        doc=compile_document({'device':'java','versions':[{'v':'1.0','offers':[
            {'source':'alpha','url':'https://example.test/a.jar','delivery_options':[
                {'label':'原站','url':'https://example.test/a.jar'},
                {'label':'备用','url':'https://example.test/b.jar'}]}]}]}, {'alpha':{'label':'Alpha'}})
        version=doc['versions'][0];version['presentation']=plan_version(version,doc['source_registry'])
        html=_markdown().convert(render_downloads(version))
        self.assertTrue(audit_page(html,version)['success'])
        self.assertFalse(audit_page(html.replace('https://example.test/b.jar','https://example.test/evil.jar'),version)['success'])

    def test_visible_label_whitespace_is_not_a_different_download_owner(self):
        doc=compile_document({'device':'android','versions':[{'v':'0.17.0','offers':[
            {'source':'mcpelife','url':'https://example.test/old.apk'}]}]},
            {'mcpelife':{'label':'MCPELIFE'}})
        version=doc['versions'][0];version['presentation']=plan_version(version,doc['source_registry'])
        # Exact frozen MCPELIFE path from the failed independent platform audit.
        version['presentation']['entries'][0]['path']=['MCPELIFE','ARMv8','APK ']
        text=_markdown().convert(render_downloads(version))
        self.assertTrue(audit_page(text,version)['success'])
        from bs4 import BeautifulSoup
        for original,replacement in [('APK','APKS'),('ARMv8','x86'),('MCPELIFE','Foreign')]:
            with self.subTest(label=original):
                tree=BeautifulSoup(text,'html.parser')
                node=next(n for n in tree.find_all('label')if n.get_text().strip()==original)
                node.string=replacement
                self.assertFalse(audit_page(str(tree),version)['success'])
        self.assertFalse(audit_page(text.replace('https://example.test/old.apk',
                                               'https://example.test/foreign.apk'),version)['success'])


if __name__=='__main__':unittest.main()
