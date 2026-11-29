"""Acceptance inspects real ownership, fragments, content and undeclared links."""
from pathlib import Path
import tempfile,unittest


class CatalogAcceptanceTests(unittest.TestCase):
    def test_fragment_alias_must_target_the_same_tab_path(self):
        from minecraft.catalog.acceptance import audit_compatibility_page
        contract={'ids':['old'], 'tabs':[{'id':'old','path':['Alpha']}], 'headings':[]}
        text='<span id="old" data-tab-target="new"></span><div class="tabbed-set"><input id="new"><div class="tabbed-labels"><label for="new">Alpha</label></div><div class="tabbed-content"><div class="tabbed-block">content</div></div></div>'
        self.assertTrue(audit_compatibility_page(text,contract)['success'])
        self.assertFalse(audit_compatibility_page(text.replace('Alpha','Beta'),contract)['success'])
        self.assertFalse(audit_compatibility_page('',contract)['success'])

    def test_editorial_asserts_images_links_text_and_order(self):
        from minecraft.catalog.acceptance import audit_editorial_page
        document={'nodes':[{'tag':'h2','attrs':{'id':'wiki'},'children':['版本更新内容']},
            {'tag':'p','attrs':{},'children':['保留文字',{'tag':'a','attrs':{'href':'https://example.test/wiki'},'children':['来源']}]},
            {'tag':'img','attrs':{'src':'/img/one.png','alt':'图注'},'children':[]}]}
        text='<article><h2 id="wiki">版本更新内容</h2><p>保留文字<a href="https://example.test/wiki">来源</a></p><img src="/img/one.png" alt="图注"></article>'
        self.assertTrue(audit_editorial_page(text,document)['success'])
        for old,new in [('保留文字','删掉正文'),('/img/one.png','/img/two.png'),('https://example.test/wiki','https://example.test/foreign')]:
            self.assertFalse(audit_editorial_page(text.replace(old,new),document)['success'])

    def test_unmarked_package_link_is_an_undeclared_download(self):
        from minecraft.catalog.acceptance import undeclared_downloads
        self.assertEqual(undeclared_downloads('<article><a href="https://example.test/one.apk">获取</a></article>'),['https://example.test/one.apk'])
        self.assertEqual(undeclared_downloads('<article><a data-presentation-id="registered" href="https://example.test/one.apk">获取</a></article>'),[])
        self.assertEqual(undeclared_downloads('<article><a href="https://example.test/wiki">Wiki</a></article>'),[])

    def test_heading_alias_cannot_point_to_another_same_level_section(self):
        from minecraft.catalog.acceptance import audit_compatibility_page
        contract={'ids':['old'], 'tabs':[], 'headings':[{'id':'old','level':2,'text':'版本更新内容'}]}
        wrong='<span id="old" data-anchor-target="other"></span><h2 id="other">下载</h2>'
        self.assertFalse(audit_compatibility_page(wrong,contract)['success'])

    def test_unregistered_counted_detail_link_is_a_download(self):
        from minecraft.catalog.acceptance import undeclared_downloads
        self.assertEqual(undeclared_downloads('<a class="mc-button" href="https://example.test/detail/1"><span data-k="opaque">查看原帖</span></a>'),['https://example.test/detail/1'])


if __name__=='__main__':unittest.main()
