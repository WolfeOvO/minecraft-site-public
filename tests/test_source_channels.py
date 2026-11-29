"""Channel contracts; inline HTML/catalog fixtures are synthetic unittest input."""
import importlib.util
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest


def contract():
    spec = importlib.util.find_spec('minecraft.channel_contract')
    if spec is None:
        raise AssertionError('minecraft.channel_contract is not implemented')
    from minecraft import channel_contract
    return channel_contract


def tabs(labels_and_bodies, name='t'):
    """Synthetic pymdownx alternate tabs, including icon and anchor labels."""
    inputs = ''.join(f'<input type="radio" id="{name}{i}">' for i, _ in enumerate(labels_and_bodies))
    labels = ''.join(f'<label for="{name}{i}"><a href="#{name}{i}"><img alt="ignored" src="icon"> {label}</a></label>'
                     for i, (label, _) in enumerate(labels_and_bodies))
    bodies = ''.join(f'<div class="tabbed-block">{body}</div>' for _, body in labels_and_bodies)
    return (f'<div class="tabbed-set">{inputs}<div class="tabbed-labels">{labels}</div>'
            f'<div class="tabbed-content">{bodies}</div></div>')


def button(href, key=''):
    return f'<a class="md-button mc-button" href="{href}">download<span data-k="{key}">0</span></a>'


class SourceChannels(unittest.TestCase):
    def test_published_minebbs_five_channels_match_recorded_evidence(self):
        evidence = Path(os.environ.get('MINECRAFT_CHANNEL_EVIDENCE',
                                      str(Path(__file__).resolve().parents[2] / 'evidence')))
        page = evidence / 'published-android-26-51-1.html'
        summary = evidence / 'minebbs-resource-588-channel-summary.json'
        if not page.is_file() or not summary.is_file():
            self.skipTest('local published evidence absent; set MINECRAFT_CHANNEL_EVIDENCE')
        expected = json.loads(summary.read_text(encoding='utf-8'))['published_page_minebbs_links']
        html = page.read_text(encoding='utf-8')
        rows = [r for r in contract().extract_channels(html)
                if r['source'] == 'MineBBS MCDL']
        self.assertEqual(len(rows), 5)
        self.assertEqual([(r['href'], r['ancestors']) for r in rows],
                         [(r['href'], r['ancestor_tabs']) for r in expected])
        self.assertTrue(all(r['count_key'] for r in rows))
        report = contract().compare_channels([
            {'source': 'MineBBS MCDL', 'href': r['href'],
             'required_ancestors': r['ancestor_tabs']} for r in expected], html)
        self.assertEqual(len(report['matched']), 5)
        self.assertEqual(report['missing'], [])
        self.assertEqual(report['wrong_source'], [])
        self.assertEqual(report['wrong_ancestors'], [])
        self.assertTrue(all(r['source'] != 'MineBBS MCDL' for r in report['extra']))

    def test_empty_inputs_have_no_channels(self):
        self.assertEqual(contract().extract_channels(''), [])
        self.assertTrue(contract().compare_channels([], '')['ok'])
        self.assertEqual(contract().catalog_channels({}), [])

    def test_unmarked_links_and_tab_label_anchors_are_not_download_channels(self):
        html = tabs([('MineBBS MCDL', '<a href="https://example.test/info">reference</a>'
                     + '<img src="unused"/>' + button('https://example.test/file'))])
        self.assertEqual([r['href'] for r in contract().extract_channels(html)],
                         ['https://example.test/file'])

    def test_comparison_does_not_borrow_identical_href_from_another_source(self):
        expected = [{'source': 'MineBBS MCDL', 'href': 'https://example.test/a'}]
        report = contract().compare_channels(expected, tabs([
            ('MineBBS MCDL', ''), ('MCAPKS', button('https://example.test/a'))]))
        self.assertFalse(report['ok'])
        self.assertEqual(report['missing'], expected)
        self.assertEqual(len(report['wrong_source']), 1)
        self.assertEqual(report['extra'][0]['source'], 'MCAPKS')

    def test_comparison_preserves_duplicate_counts_and_distinct_provider_hrefs(self):
        expected = [{'source': 'MineBBS MCDL', 'href': 'https://example.test/a'},
                    {'source': 'MineBBS MCDL', 'href': 'https://example.test/b'}]
        html = tabs([('MineBBS MCDL', tabs([('夸克网盘', button(expected[0]['href'])
                                            + button(expected[1]['href']))], 'p'))])
        report = contract().compare_channels(expected, html)
        self.assertTrue(report['ok'])
        self.assertEqual(len(report['matched']), 2)
        report = contract().compare_channels(expected + [expected[0]], html)
        self.assertEqual(report['missing'], [expected[0]])
        report = contract().compare_channels(expected[:1], html)
        self.assertEqual([r['href'] for r in report['extra']], [expected[1]['href']])
        report = contract().compare_channels([
            {'source': 'MineBBS MCDL', 'href': 'https://example.test/a#'}], html)
        self.assertEqual(len(report['missing']), 1)

    def test_comparison_requires_semantic_ancestors_in_order(self):
        href = 'https://example.test/a'
        html = tabs([('MineBBS MCDL', tabs([('26.51', tabs([
            ('ARMv8', tabs([('夸克网盘', button(href))], 'p'))], 'a'))], 'r'))])
        required = {'source': 'MineBBS MCDL', 'href': href,
                    'required_ancestors': ['26.51', 'ARMv7', '夸克网盘']}
        report = contract().compare_channels([required], html)
        self.assertFalse(report['ok'])
        self.assertEqual(report['missing'], [required])
        self.assertEqual(len(report['wrong_ancestors']), 1)
        self.assertEqual(report['wrong_source'], [])
        required['required_ancestors'] = ['26.51', '夸克网盘']
        self.assertTrue(contract().compare_channels([required], html)['ok'])
        required['required_ancestors'] = ['夸克网盘', '26.51']
        self.assertFalse(contract().compare_channels([required], html)['ok'])

    def test_constrained_duplicate_matches_before_unconstrained_row(self):
        href = 'https://example.test/a'
        html = tabs([('MineBBS MCDL', tabs([
            ('ARMv8', button(href)), ('ARMv7', button(href))], 'a'))])
        expected = [{'source': 'MineBBS MCDL', 'href': href},
                    {'source': 'MineBBS MCDL', 'href': href, 'required_ancestors': ['ARMv8']}]
        self.assertTrue(contract().compare_channels(expected, html)['ok'])

    def test_catalog_projection_preserves_raw_owners_objects_and_input(self):
        document = {'platform': 'android', 'versions': [
            {'v': '26.51.1', 'device': 'android', 'identity_id': 'raw-a',
             'meta': {'page': 'https://example.test/raw-a'}, 'offers': [
                 {'source': 'mcdl', 'provider': '夸克', 'arch': 'arm64',
                  'scope': 'file', 'url': 'https://example.test/a',
                  'object_id': 'obj-a', 'meta': {'bytes': 123}},
                 {'source': 'mcdl', 'provider': '夸克', 'arch': '',
                  'kind': 'directory', 'url': 'https://example.test/b'},
                 {'source': 'mcapks', 'url': 'https://example.test/a'}]},
            {'v': '1.26.51.1', 'device': 'android', 'identity_id': 'raw-b',
             'offers': [{'source': 'mcdl', 'url': 'https://example.test/a'}]},
            {'v': '26.51.1', 'device': 'android', 'identity_id': 'raw-c',
             'offers': [{'source': 'mcdl', 'url': 'https://example.test/a'}]},
        ], 'directories': [
            {'branch': 'release', 'type': 'APK', 'meta': {'catalog': 'raw'},
             'offers': [{'source': 'spectro', 'provider': '星月',
                         'url': 'https://example.test/dir'}]},
        ]}
        original = deepcopy(document)
        rows = contract().catalog_channels(document)
        self.assertEqual(len(rows), 6)
        self.assertEqual([(r['owner'], r['source'], r['provider'], r['arch'],
                           r['scope'], r['href']) for r in rows[:2]], [
            ('26.51.1', 'mcdl', '夸克', 'arm64', 'file', 'https://example.test/a'),
            ('26.51.1', 'mcdl', '夸克', '', 'directory', 'https://example.test/b')])
        self.assertEqual(rows[0]['owner_metadata']['identity_id'], 'raw-a')
        self.assertEqual(rows[0]['offer']['object_id'], 'obj-a')
        self.assertEqual(rows[0]['offer']['meta'], {'bytes': 123})
        self.assertEqual(rows[-1]['owner_kind'], 'directory')
        self.assertEqual(rows[-1]['scope'], 'directory')
        self.assertNotEqual(rows[0]['owner_index'], rows[4]['owner_index'])
        self.assertEqual(len(contract().catalog_channels(document, source='mcdl')), 4)
        rows[0]['offer']['meta']['bytes'] = 999
        rows[0]['owner_metadata']['meta']['page'] = 'changed'
        self.assertEqual(document, original)

    def test_extract_real_nested_tab_ancestors_and_count_keys(self):
        html = '<img src="outside">' + tabs([
            ('MineBBS MCDL', tabs([('夸克网盘', button('https://example.test/a?x=1&amp;y=2#', 'first')
                                  + button('https://example.test/b', 'second'))], 'p')),
            ('MCAPKS', tabs([('ARMv8', tabs([('夸克网盘', button('https://example.test/a?x=1&amp;y=2#', 'third'))], 'q'))], 'a')),
        ])
        rows = contract().extract_channels(html)
        self.assertEqual([(r['source'], r['href'], r['ancestors'], r['count_key']) for r in rows], [
            ('MineBBS MCDL', 'https://example.test/a?x=1&y=2#', ['MineBBS MCDL', '夸克网盘'], 'first'),
            ('MineBBS MCDL', 'https://example.test/b', ['MineBBS MCDL', '夸克网盘'], 'second'),
            ('MCAPKS', 'https://example.test/a?x=1&y=2#', ['MCAPKS', 'ARMv8', '夸克网盘'], 'third'),
        ])


if __name__ == '__main__':
    unittest.main()
