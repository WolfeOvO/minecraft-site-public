"""Retired MCARC archive facts must not claim a pending collection job."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from minecraft import file_metadata
from minecraft.catalog.compile import compile_document
from minecraft.catalog.facts import attach_facts
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.render import render_downloads


class RetiredMcarcDetailsTests(unittest.TestCase):
    def test_legacy_archive_keeps_download_without_file_facts(self):
        offer = {'source': 'mcarc_static', 'kind': 'direct', 'scope': 'file',
                 'url': 'https://remycn-my.sharepoint.cn/old.apk'}
        before = deepcopy(offer)
        with patch.object(file_metadata, 'cache', return_value={}):
            self.assertEqual(file_metadata.visible_facts(offer), '')
            self.assertEqual(str(file_metadata.caption(offer, 'a0.10.0-b9', with_time=False)), 'a0.10.0-b9')
        self.assertEqual(offer, before)

    def test_catalog_archive_keeps_source_url_and_key_without_facts(self):
        url = 'https://remycn-my.sharepoint.cn/old.apk'
        source = {'device': 'android', 'versions': [{'v': 'a0.10.0-b9', 'offers': [
            {'source': 'mcarc_static', 'url': url, 'kind': 'direct', 'scope': 'file',
             'count_key': 'a' * 16, 'source_metadata': {'name': 'old.apk', 'size': 1234}}]}]}
        prepared = attach_facts(source, {})
        doc = compile_document(prepared, {'mcarc_static': {'label': 'MCARC 旧版归档'}})
        version = doc['versions'][0]
        version['presentation'] = plan_version(version, doc['source_registry'])
        text = render_downloads(version)
        self.assertIn(url, text)
        self.assertIn('a' * 16, text)
        self.assertIn('data-source-id="mcarc_static"', text)
        self.assertNotIn('mc-file-facts', text)
        self.assertEqual(source['versions'][0]['offers'][0]['source_metadata']['size'], 1234)

    def test_live_zihao_and_other_sources_keep_their_facts(self):
        for source in ('mcarc', 'mcapks'):
            offer = {'source': source, 'url': 'https://example.test/current.apk',
                     'kind': 'direct', 'scope': 'file', 'source_metadata': {'name': 'current.apk', 'size': 4321}}
            with self.subTest(source=source), patch.object(file_metadata, 'cache', return_value={}):
                self.assertIn('current.apk', file_metadata.visible_facts(offer))
                doc = compile_document(attach_facts({'device': 'android', 'versions': [
                    {'v': '1.0', 'offers': [offer]}]}, {}), {source: {'label': source}})
                version = doc['versions'][0]
                version['presentation'] = plan_version(version, doc['source_registry'])
                self.assertIn('mc-file-facts', render_downloads(version))

    def test_obsolete_archive_page_is_never_a_file_detail_target(self):
        from minecraft.source_references import resolve_detail
        for host in ('mcarc.github.io', 'mcarc.gitee.io'):
            version = {'device': 'android', 'meta': {'page': 'https://' + host + '/old/'},
                       'offers': [{'source': 'mcarc_static', 'url': 'https://remycn-my.sharepoint.cn/old.apk'}]}
            with self.subTest(host=host):
                self.assertEqual(resolve_detail(version), ('', ''))

    def test_other_detail_source_is_used_instead_of_obsolete_archive(self):
        from minecraft.source_references import resolve_detail
        version = {'device': 'android', 'meta': {'page': 'https://mcarc.github.io/old/',
                    'mcpelife': {'page': 'https://mcpelife.com/minecraft-1-0/'}}, 'offers': []}
        self.assertEqual(resolve_detail(version), ('https://mcpelife.com/minecraft-1-0/', 'MCPELIFE 版本页'))

    def test_uncollected_active_sources_still_report_the_real_gap(self):
        offer = {'source': 'mcarc', 'url': 'https://bbk.endyun.ltd/s/current',
                 'kind': 'share', 'scope': 'file'}
        with patch.object(file_metadata, 'cache', return_value={}):
            self.assertIn('待采集（尚未取得）', file_metadata.visible_facts(offer))
        observed = {offer['url']: {'network_success': True, 'item': file_metadata.item('current.apk')}}
        with patch.object(file_metadata, 'cache', return_value=observed):
            self.assertIn('公开元数据未提供', file_metadata.visible_facts(offer))
            self.assertNotIn('待采集', file_metadata.visible_facts(offer))


if __name__ == '__main__':
    unittest.main()
