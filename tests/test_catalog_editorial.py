"""Historical prose is typed data, never an entire restored download page."""
import unittest


class CatalogEditorialTests(unittest.TestCase):
    def test_historical_editorial_keeps_prose_links_images_and_explicit_anchors_only(self):
        from minecraft.catalog.editorial import extract_editorial,render_editorial
        html='<article><h1 id="v">1.0</h1><h2>下载</h2><a class="mc-button" href="https://example.test/file"><span data-k="opaque">下载</span></a><h2 id="updates">版本更新内容</h2><p>原文 <strong>重点</strong><a href="https://example.test/wiki">来源</a></p><h3 id="changes">更改</h3><ul><li>保留全部条目</li></ul><figure><img src="https://example.test/a.png" alt="图一"><figcaption>图注</figcaption></figure><p><a href="index.html">← 返回大版本页</a></p></article>'
        doc=extract_editorial(html)
        text=render_editorial(doc)
        self.assertIn('保留全部条目',text)
        self.assertIn('https://example.test/wiki',text)
        self.assertIn('https://example.test/a.png',text)
        self.assertIn('图注',text)
        self.assertIn('id="changes"',text)
        self.assertNotIn('data-k',text)
        self.assertNotIn('https://example.test/file',text)
        self.assertNotIn('返回大版本页',text)

    def test_editorial_rejects_executable_or_download_markup(self):
        from minecraft.catalog.editorial import render_editorial
        for node in ({'tag':'script','children':['alert(1)']},
                     {'tag':'a','attrs':{'href':'javascript:alert(1)'},'children':['click']},
                     {'tag':'span','attrs':{'data-k':'opaque'},'children':[]}):
            with self.subTest(node=node),self.assertRaises(ValueError):render_editorial({'nodes':[node]})

    def test_command_placeholders_are_inert_text_not_browser_custom_elements(self):
        from minecraft.catalog.editorial import extract_editorial,render_editorial
        doc=extract_editorial('<article><h2>版本更新内容</h2><p>timeline <timeline> repetitions</timeline></p></article>')
        text=render_editorial(doc)
        from lxml import html
        parsed=html.fromstring('<article>'+text+'</article>')
        self.assertIn('<timeline>',parsed.text_content())
        self.assertEqual(parsed.xpath('.//timeline'),[])
        self.assertNotIn('<timeline>',text)

    def test_typed_historical_prose_survives_markdown_normalization_literally(self):
        from minecraft.catalog.editorial import render_editorial
        from minecraft.catalog.acceptance import audit_editorial_page
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        values=["加入了新的可选语法 `schedule ... [append。",
                "填'true'隐藏粒子效果，'false'则是出现；在没有数据时默认为false。",
                '例子：{{cmd|tellraw @a {text:"Hover here",hoverEvent:{action:show_entity}}}}显示为“CLICK”。',
                'MC-310115 — 除“英语（美国）”外的语言中，提示包含格式化占位符。-->']
        document={'nodes':[{'tag':'p','attrs':{},'children':[value]}for value in values]}
        rendered=_markdown().convert(normalize_page(render_editorial(document),'probe.md'))
        self.assertTrue(audit_editorial_page(rendered,document)['success'])

    def test_typed_bare_urls_keep_exact_spelling_through_repeated_normalization(self):
        from minecraft.catalog.editorial import render_editorial
        from minecraft.catalog.acceptance import audit_editorial_page
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        from lxml import html
        cases={
            '1.13-pre9':'加入了一些遗漏的字幕。https://pokechu22.github.io/Burger/diff_1.13-pre8_1.13-pre9#language:subtitles',
            '1.20.2':'以下升级资源包的过程可以用自动化的 Slicer 工具辅助完成 https://github.com/Mojang/slicer/releases/tag/v1.1：',
            '1.6.1':'取代了纹理包系统。https://gist.github.com/Dinnerbone/5662824',
            '23w31a':'以下升级资源包的过程可以用自动化的 Slicer 工具辅助完成 https://github.com/Mojang/slicer/releases/tag/v1.1：',
            '20w14infinite':'这个物品是基于「脚印」粒子被经常要求加入的命令社区的玩笑。https://gist.github.com/boq/8e65cb85badc75765eeb8956af78aaa5'}
        for version,value in cases.items():
            with self.subTest(version=version):
                document={'nodes':[{'tag':'p','attrs':{},'children':[value]}]}
                normalized=render_editorial(document)
                for _ in range(2):normalized=normalize_page(normalized,'literal-prose.md')
                rendered=_markdown().convert(normalized)
                self.assertEqual(html.fromstring(rendered).text_content(),value)
                self.assertTrue(audit_editorial_page(rendered,document)['success'])
                damaged=html.fromstring(rendered)
                damaged.text=damaged.text.replace('github','GitHub')
                self.assertFalse(audit_editorial_page(html.tostring(damaged,encoding='unicode'),document)['success'])

    def test_five_historical_pages_keep_their_complete_editorial_through_ore_projection(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from collections import Counter
        import json
        from lxml import html
        from minecraft.catalog.editorial import render_editorial
        from minecraft.catalog.acceptance import audit_editorial_page
        from minecraft.ore.model import PageSpec,Manifest,AssetManifest
        from minecraft.ore.render import render_body
        from minecraft.ore.template import render_page
        from minecraft.projection.projector import Projector
        from scripts.markdown_style import normalize_page
        fixtures={
            '622284cdb1811ab99cc9d2e96769d538b1e4a8880697dc73e0cc4766e346fd9f':'download/java/1-13/1-13-pre9/index.html',
            '915f5817fd36f605d8d1d59d202f89b1c5c9617a4f8ddc7132f733fce3423c6a':'download/java/1-20/1-20-2/index.html',
            '0e9c5615510be379f936a1cb027e23f295b30ac7eca9c46e6d51c1f5639048ac':'download/java/1-6/1-6-1/index.html',
            'db2f3816e0503b5f04b2665e876f68034c2fbc55c0117a7d2bd6255902a851ed':'download/java/snapshots-2023/23w31a/index.html',
            '1d6e04e3c14272e7f4734d56147b8d991825f751753c8ac63324d0bf6cabd054':'download/java/special/20w14infinite/index.html'}
        root=Path(__file__).resolve().parents[1]
        for ident,route in fixtures.items():
            with self.subTest(route=route),TemporaryDirectory() as folder:
                document=json.loads((root/'catalog/editorial/java'/(ident+'.json')).read_text())
                self.assertEqual(document['route'],route)
                source_rel=route.removesuffix('.html')+'.md'
                page=PageSpec(source_rel,route,'/gamelib/'+route.removesuffix('index.html'),
                              'Historical version',(),'java','version')
                manifest=Manifest('/gamelib',(page,),frozenset({source_rel}),frozenset(),())
                target=Path(folder)/source_rel;target.parent.mkdir(parents=True)
                source='# Historical version\n\n'+render_editorial(document)
                target.write_text(normalize_page(source,source_rel))
                body=render_body(page,folder,manifest)
                full=render_page(page,body,(),AssetManifest({},{}))
                projected=Projector([route]).html(full,route,'mc',route)
                report=audit_editorial_page(projected,document)
                self.assertTrue(report['success'],report)
                before=html.fromstring('<article>'+render_editorial(document)+'</article>')
                after=html.fromstring(projected).xpath('//article')[0]
                for attr in ('href','src','id'):
                    self.assertFalse(Counter(before.xpath('.//@'+attr))-Counter(after.xpath('.//@'+attr)))

    def test_private_fix_correction_is_compiled_from_source_not_repaired_in_html(self):
        from minecraft.catalog.editorial import compile_editorial,render_editorial
        from copy import deepcopy
        doc={'route':'download/java/snapshots-2023/23w51b/index.html','nodes':[
            {'tag':'h2','attrs':{'id':'wiki'},'children':['版本更新内容']},
            {'tag':'h3','attrs':{'id':'fixes'},'children':['修复']},
            {'tag':'p','attrs':{},'children':[{'tag':'strong','children':['priv']}]},
            {'tag':'p','attrs':{},'children':['来源：',{'tag':'a','attrs':{
                'href':'https://zh.minecraft.wiki/w/Java%E7%89%8823w51b'},'children':['Wiki']}]}]}
        source={'Java版23w51b':{'title':'Java版23w51b','blocks':[
            {'kind':'h2','text':'修复'},{'kind':'bold','text':'未公开漏洞'},
            {'kind':'li','text':'看到正在睡觉、游泳或死亡的玩家的名称标签时游戏会崩溃。'}]}}
        original=deepcopy(doc)
        result=compile_editorial(doc,source)
        self.assertEqual(doc,original)
        text=render_editorial(result)
        from lxml import html
        visible=html.fromstring('<article>'+text+'</article>').text_content()
        self.assertIn(source['Java版23w51b']['blocks'][-1]['text'],visible)
        self.assertNotIn('priv',visible)
        self.assertIn('id="fixes"',text)
        with self.assertRaises(ValueError):compile_editorial(doc,{})


if __name__=='__main__':unittest.main()
