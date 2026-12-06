
"""Page metadata belongs to the article title, never ahead of platform navigation."""
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest

from minecraft.ore.model import AssetManifest, PageSpec, RenderedBody
from minecraft.ore.template import render_page



class ArticleOrder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.order=[]
        self.in_article=False
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='article' and attrs.get('id')=='content':
            self.in_article=True
        if not self.in_article:
            return
        if tag=='h1':
            self.order.append('title')
        if 'data-mc-platform-nav' in attrs:
            self.order.append('platforms')
        if 'md-tags' in (attrs.get('class') or '').split():
            self.order.append('tags')
    def handle_endtag(self,tag):
        if tag=='article':
            self.in_article=False


class PageTagPlacementTests(unittest.TestCase):
    def test_template_has_no_post_render_tag_repair(self):
        import inspect
        self.assertNotIn('place_page_tags',inspect.getsource(render_page))

    def test_tags_follow_title_and_platforms_remain_first(self):
        page=PageSpec('minecraft/java.md','java/index.html','/java/','Java 版',
                      ('Minecraft','Java版'),'java','platform')
        body=RenderedBody('<nav data-mc-platform-nav=""><a href="/ios/">iOS</a></nav>'
                          '<h1 id="java">Minecraft Java版 版本库</h1><p>Existing article.</p>',
                          (),page.tags)
        html=render_page(page,body,(),AssetManifest({'ore.css':'/assets/ore/ore.test.css'},{}))
        parser=ArticleOrder();parser.feed(html)
        self.assertEqual(parser.order,['platforms','title','tags'],
                         'Page tags must not appear above the platform navigation')
        self.assertEqual(html.count('aria-label="页面标签"'),1)
        self.assertIn('<span class="md-tag">Minecraft</span>',html)
        self.assertIn('<span class="md-tag">Java版</span>',html)
        self.assertIn('<a href="/ios/">iOS</a>',html)
        self.assertIn('<p>Existing article.</p>',html)


    def test_non_article_navigation_is_untouched_and_labels_stay_escaped(self):
        page=PageSpec('resources/launchers.md','launchers/index.html','/launchers/','Launchers',
                      ('Minecraft','<Java & more>'),None,'resource')
        body=RenderedBody('<h1 id="launchers">Launchers</h1><p>Body</p>',(),page.tags)
        html=render_page(page,body,(),AssetManifest({'ore.css':'/assets/ore/ore.test.css'},{}))
        parser=ArticleOrder();parser.feed(html)
        self.assertEqual(parser.order,['title','tags'])
        self.assertIn('&lt;Java &amp; more&gt;',html)
        self.assertLess(html.index('class="ore-appbar"'),html.index('<article'))



if __name__=='__main__':
    unittest.main()
