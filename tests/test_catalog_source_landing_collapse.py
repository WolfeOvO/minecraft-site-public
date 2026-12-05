"""One source landing page is one control, and files are described once.

Reported on mc.wolfeovo.top/windows/ (WOLFE-70): every MCAPPX package record of
a build resolved to the same version landing page, so the card rendered the same
"MCAPPX 下载页" button five times next to a lone "目录文件详情" table that only
repeated the file facts printed directly above it.
"""
import unittest

from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.targets import resolve_targets

LANDING = 'https://www.mcappx.com/bedrock/26.60/26.65/'
EXE = 'Microsoft.MinecraftUWP_1.26.6501.0_x64__8wekyb3d8bbwe.exe'
MSIXVC = 'Microsoft.MinecraftUWP_1.26.6501.0_x64__8wekyb3d8bbwe.msixvc'
MSIXVC_URL = ('http://assets1.xboxlive.cn/8/19ef2a46-d048-420e-93f1-1d386d81c65d/'
              '7792d9ce-355a-493c-afbd-768f4a77c3b0/1.26.6501.0/Microsoft.MinecraftUWP_'
              '1.26.6501.0_x64__8wekyb3d8bbwe.msixvc')


def facts(name, size, modified='2026-11-17T12:16:59+08:00'):
    return {'raw_version': '26.65', 'item': {'name': name, 'size': size, 'modified': modified,
                                            'created': modified, 'type': 'file'},
            'files': [{'name': name, 'size': size, 'modified': modified, 'created': modified}]}


def version():
    """The real 26.65 offer set: four packages plus two sources' own page records."""
    return {'v': '26.65', 'device': 'windows', 'meta': {}, 'offers': [
        {'source': 'mcappx', 'url': 'https://1817430.share.123pan.cn/123pan/gZD9-0Te7v',
         'kind': 'share', 'scope': 'package', 'arch': 'x64', 'provider': 'MCAPPX · 123云盘',
         'artifact': 'exe (GDK(1))', 'count_key': 'd8e44e9c2ee4c0a8',
         'source_ref': {'raw_version': '26.65', 'page': LANDING},
         'catalog_file_facts': facts(EXE, 918251800)},
        {'source': 'mcappx', 'url': 'https://dl.mcappx.com/be-1-26-6501-x64-jp',
         'kind': 'direct', 'scope': 'package', 'arch': 'x64',
         'provider': 'MCAPPX 加速节点 · 日本', 'artifact': 'exe (GDK(1))',
         'count_key': '96737f723b26c721',
         'source_ref': {'raw_version': '26.65', 'page': LANDING}},
        {'source': 'mcappx', 'url': MSIXVC_URL, 'kind': 'direct', 'scope': 'package',
         'arch': 'x64', 'provider': 'Xbox CDN · MSIXVC', 'artifact': 'msixvc',
         'count_key': '9d9fbd093faff353', 'catalog_file_facts': facts(MSIXVC, 2087256064)},
        {'source': 'mcappx', 'url': LANDING, 'kind': 'page', 'scope': 'source_entry',
         'provider': 'MCAPPX', 'count_key': '269a1d6633f95b7a',
         'legacy_presentation': {'ancestors': ['MCAPPX'], 'label': 'MCAPPX 下载页'}},
        {'source': 'mcdwei', 'url': 'https://1817430.share.123pan.cn/123pan/gZD9-0Te7v',
         'kind': 'share', 'scope': 'file', 'arch': 'x64', 'provider': '123盘（exe）',
         'count_key': 'd8e44e9c2ee4c0a8',
         'legacy_presentation': {'ancestors': ['MCDownload', 'x64', '123盘（exe）'], 'label': '下载'},
         'catalog_file_facts': facts(EXE, 918251800)},
        {'source': 'mcdwei', 'url': 'https://yun.139.com/shareweb/#/w/i/2yA8H8sTMGgqf',
         'kind': 'share', 'scope': 'file', 'arch': 'x64', 'provider': '移动云盘',
         'count_key': '54c3e118bbc62fc2',
         'legacy_presentation': {'ancestors': ['MCDownload', 'x64', '移动云盘'], 'label': '下载'}},
        {'source': 'mcdwei', 'url': MSIXVC_URL, 'kind': 'direct', 'scope': 'file',
         'arch': 'x64', 'provider': 'Xbox Live 直链', 'count_key': '9d9fbd093faff353',
         'legacy_presentation': {'ancestors': ['MCDownload', 'Xbox Live'], 'label': '26.65 · 1.94 GB'},
         'catalog_file_facts': facts(MSIXVC, 2087256064)},
        {'source': 'mcdwei', 'url': LANDING, 'kind': 'page', 'scope': 'file', 'arch': 'x64',
         'provider': 'MCAPPX 下载页', 'count_key': '269a1d6633f95b7a',
         'legacy_presentation': {'ancestors': ['MCDownload', 'MCAPPX 下载页'], 'label': 'MCAPPX 下载页'}},
    ]}


REGISTRY = {'mcappx': {'label': 'MCAPPX'}, 'mcdwei': {'label': 'MCDownload'}}


def compiled_document():
    resolved = resolve_targets(version(), {})
    document = compile_document({'device': 'windows', 'versions': [resolved]}, REGISTRY)
    for current in document['versions']:
        current['presentation'] = plan_version(current, document['source_registry'])
    from minecraft.catalog.compile import revision_for
    document['revision'] = revision_for(document)
    return document


def compiled():
    return compiled_document()['versions'][0]


class SourceLandingCollapseTests(unittest.TestCase):
    def test_compiled_document_passes_schema_and_semantic_validation(self):
        from minecraft.catalog.validate import validate_document
        document = compiled_document()
        validate_document(document, revision=document['revision'])
        # Every offer is accounted for exactly once, duplicates as excluded rows.
        reasons = {row['reason'] for row in document['versions'][0]['presentation']['excluded']}
        self.assertIn('duplicate_source_landing', reasons)

    def test_every_package_of_one_landing_page_becomes_one_control(self):
        current = compiled()
        entries = current['presentation']['entries']
        landings = [e for e in entries if e['href'] == LANDING]
        self.assertEqual(sorted(e['source_id'] for e in landings), ['mcappx', 'mcdwei'])
        self.assertEqual({e['path'][0] for e in landings}, {'MCAPPX', 'MCDownload'})
        # The surviving MCAPPX control is the source's own page record.
        mcappx = [e for e in landings if e['source_id'] == 'mcappx'][0]
        self.assertEqual(mcappx['count_key'], '269a1d6633f95b7a')

    def test_replaced_package_records_stay_as_excluded_evidence(self):
        current = compiled()
        reasons = {row['reason'] for row in current['presentation']['excluded']}
        self.assertEqual(reasons, {'duplicate_source_landing'})
        excluded = {offer['offer_id']: offer for offer in current['offers']}
        for row in current['presentation']['excluded']:
            offer = excluded[row['offer_id']]
            self.assertFalse(offer['catalog_visible'])
            self.assertEqual(offer['catalog_policy'], 'duplicate_of_source_landing')
            self.assertEqual(offer['catalog_merged_into'], LANDING)

    def test_no_destination_is_offered_twice_by_one_source(self):
        entries = compiled()['presentation']['entries']
        seen = {(row['source_id'], row['href']) for row in entries}
        self.assertEqual(len(seen), len(entries))

    def test_rendered_page_has_one_button_per_destination_and_no_single_option_tabs(self):
        from minecraft.catalog.audit import audit_page, article_channels
        from minecraft.catalog.render import render_downloads
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        current = compiled()
        text = normalize_page(render_downloads(current), 'download/windows/26-x/26-65/index.md')
        html = _markdown().convert(text)
        self.assertTrue(audit_page(html, current)['success'])
        channels = article_channels(html)
        self.assertEqual(len(channels), len(current['presentation']['entries']))
        self.assertEqual(len({(row['source'], row['href']) for row in channels}), len(channels))
        # A tab row with one option is a dead control; tab labels are choices.
        for bar in html.split('<div class="tabbed-labels"')[1:]:
            self.assertGreaterEqual(bar.split('</div>')[0].count('<label'), 2)

    def test_single_file_does_not_get_a_directory_table(self):
        from minecraft.catalog.render import render_downloads
        current = compiled()
        text = render_downloads(current)
        self.assertNotIn('目录文件详情', text)
        self.assertIn('1.26.6501.0', text)          # the exe row is still described
        self.assertIn('2087256064', text)           # and so is the msixvc package

    def test_version_with_controls_is_not_treated_as_wiki_only(self):
        from minecraft.catalog.presentation import clear_wiki_only, plan_version
        current = compiled()
        current['meta'] = {'wiki_only': True, 'wiki_page': 'Test'}
        current['presentation'] = plan_version(current, {'mcappx': {'label': 'MCAPPX'},
                                                          'mcdwei': {'label': 'MCDownload'}})
        self.assertTrue(current['presentation']['entries'])
        clear_wiki_only(current)
        self.assertNotIn('wiki_only', current['meta'])
        self.assertEqual(current['meta']['wiki_page'], 'Test')

    def test_version_without_controls_stays_wiki_only(self):
        from minecraft.catalog.presentation import clear_wiki_only
        version = {'v': '0.1', 'device': 'windows', 'meta': {'wiki_only': True},
                   'offers': [], 'presentation': {'entries': []}}
        clear_wiki_only(version)
        self.assertTrue(version['meta']['wiki_only'])

    def test_directory_table_survives_for_a_real_multi_file_directory(self):
        from minecraft.catalog.render import _directory_table
        files = [{'name': 'a.apk', 'size': 1}, {'name': 'b.apk', 'size': 2}]
        self.assertIn('已记录 2 项', _directory_table(files, {'a.apk'}))
        self.assertEqual(_directory_table([{'name': 'a.apk', 'size': 1}], {'a.apk'}), '')
        self.assertIn('已记录 1 项', _directory_table([{'name': 'a.apk', 'size': 1}], set()))


if __name__ == '__main__':
    unittest.main()
