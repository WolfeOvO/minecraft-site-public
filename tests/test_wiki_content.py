import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from minecraft import wikicontent
from scripts import wiki_content


class WikiContentTests(unittest.TestCase):
    def test_private_fixes_keep_descriptions_without_inventing_issue_ids(self):
        article = """== 修复 ==
{{fixes|fixedin=23w51b|showdesc=1
|;priv
|1.|看到正在睡觉、游泳或死亡的玩家的名称标签时游戏会崩溃。
}}</onlyinclude>
"""
        self.assertEqual(wiki_content.parse(article)['blocks'], [
            {'kind': 'h2', 'text': '修复'},
            {'kind': 'bold', 'text': '未公开漏洞'},
            {'kind': 'li', 'text': '看到正在睡觉、游泳或死亡的玩家的名称标签时游戏会崩溃。'},
        ])

    def test_fixes_keep_public_ids_and_optional_descriptions(self):
        article = """== 修复 ==
{{fixes|fixedin=23w51b|showdesc=1
|;old
|12345|修复了[[错误|显示问题]]。
|23456
|;priv
|1.|修复了崩溃。
|2.|修复了{{cmd|link=none|effect @e}}。
|;prev
|34567|修复了卡顿。
}}
"""
        self.assertEqual(wiki_content.parse(article)['blocks'][1:], [
            {'kind': 'bold', 'text': '更早开发版本的漏洞'},
            {'kind': 'li', 'text': 'MC-12345 — 修复了显示问题。'},
            {'kind': 'li', 'text': 'MC-23456'},
            {'kind': 'bold', 'text': '未公开漏洞'},
            {'kind': 'li', 'text': '修复了崩溃。'},
            {'kind': 'li', 'text': '修复了`effect @e`。'},
            {'kind': 'bold', 'text': '上个开发版本的漏洞'},
            {'kind': 'li', 'text': 'MC-34567 — 修复了卡顿。'},
        ])

    def test_sync_repairs_legacy_private_sections_before_fetching_missing_pages(self):
        title = 'Java版23w51b'
        legacy = {'blocks': [{'kind': 'bold', 'text': 'priv'}], 'fetched': int(time.time())}
        healthy = {'blocks': [{'kind': 'h2', 'text': '修复'}]}
        article = '== 修复 ==\n{{fixes|;priv|1.|修复了崩溃。}}'

        with TemporaryDirectory() as directory:
            data = Path(directory)
            cache = data / 'wiki_content.json'
            cache.write_text(json.dumps({title: legacy, 'Java版23w51a': healthy}), encoding='utf-8')
            (data / 'java.json').write_text(json.dumps({'versions': [
                {'v': '23w52a'}, {'v': '23w51a'}, {'v': '23w51b'},
            ]}), encoding='utf-8')

            with patch.multiple(wiki_content, DATA=data, CACHE=cache), \
                    patch.object(wiki_content.wc, 'api_wikitext', return_value=article) as api:
                wiki_content.backfill(dev='java', limit=1, workers=1, missing_only=True)
                api.assert_called_once_with(title)
                saved = wiki_content.load_cache()

            self.assertEqual(saved['Java版23w51a'], healthy)
            self.assertNotIn('Java版23w52a', saved)
            with patch.multiple(wikicontent, CONTENT=cache, _content_cache=None, _content_norm=None):
                page = wikicontent.article_block({'v': '23w51b'}, saved[title]['url'])
                self.assertIn('**未公开漏洞**\n\n- 修复了崩溃。', page)

    def test_failed_legacy_cache_refresh_keeps_content_and_backs_off(self):
        title = 'Java版23w51b'
        legacy = {'blocks': [{'kind': 'bold', 'text': 'priv'}]}
        with TemporaryDirectory() as directory:
            data = Path(directory)
            cache = data / 'wiki_content.json'
            cache.write_text(json.dumps({title: legacy}), encoding='utf-8')
            (data / 'java.json').write_text('{"versions": [{"v": "23w51b"}]}', encoding='utf-8')

            with patch.multiple(wiki_content, DATA=data, CACHE=cache), \
                    patch.object(wiki_content.wc, 'api_wikitext', return_value=None) as api:
                for _ in range(2):
                    wiki_content.backfill(dev='java', limit=1, workers=1, missing_only=True)
                api.assert_called_once_with(title)
                self.assertEqual(wiki_content.load_cache(), {title: legacy})
