"""Synthetic fixtures for bounded source-channel audit helpers."""
import unittest
from scripts.verify_source_channels import page_channels, retained_mcdl_targets


class SourceAuditHelpers(unittest.TestCase):
    def test_compaction_keeps_source_ownership_and_anchor_tables(self):
        before = ('<h2 id="download">下载</h2><div class="tabbed-set"><input id="r"/>'
                  '<div class="tabbed-labels"><label for="r">星月</label></div>'
                  '<div class="tabbed-content"><div class="tabbed-block">'
                  '<table class="mc-file-facts-table"><tr><td>file name</td></tr></table>'
                  '<a class="mc-button" href="https://example.test/share">directory</a>'
                  '<table class="mc-file-facts-table"><tr><td><a class="mc-button" href="https://example.test/keep">keep</a></td></tr></table>'
                  '</div></div></div><h2>版本更新内容</h2>')
        self.assertEqual([(r['source'], r['href']) for r in page_channels(before)], [
            ('星月', 'https://example.test/share'), ('星月', 'https://example.test/keep')])

    def test_retained_targets_remain_per_resource_not_provider(self):
        document = {'source_records': {'mcdl': [{'resource_id': 588, 'raw_version': '26.51.1',
                    'raw': {'downloadlinks': ['first', 'second']}}]}}
        targets = {'https://api.mc.minebbs.com/api/v1/redirect?id=588&url=one': 'https://pan.quark.cn/s/one',
                   'https://api.mc.minebbs.com/api/v1/redirect?id=588&url=two': 'https://pan.quark.cn/s/two',
                   'https://api.mc.minebbs.com/api/v1/redirect?id=999&url=other': 'https://example.test/other'}
        rows = list(retained_mcdl_targets(document, targets))
        self.assertEqual(rows[0]['declared_channels'], 2)
        self.assertEqual(len(rows[0]['retained_targets']), 2)
        self.assertIn('not_fresh_network', rows[0]['evidence_scope'])

    def test_two_lanes_to_same_url_are_not_inferred_to_be_unresolved(self):
        first = 'https://api.mc.minebbs.com/api/v1/redirect?id=588&url=one'
        second = 'https://api.mc.minebbs.com/api/v1/redirect?id=588&url=two'
        document = {'source_records': {'mcdl': [{'resource_id': 588, 'raw_version': '26.51.1',
                    'raw': {'downloadlinks': [first, second]}}]}}
        row = list(retained_mcdl_targets(document, {first: 'https://example.test/same',
                                                   second: 'https://example.test/same'}))[0]
        self.assertEqual(len(row['retained_targets']), 1)
        self.assertEqual(row['unresolved_channel_count'], 0)
        self.assertEqual(len(row['lane_observations']), 2)

    def test_same_source_href_in_wrong_architecture_is_not_displayed(self):
        from scripts import verify_source_channels as audit
        self.assertTrue(hasattr(audit, 'matching_channels'), 'semantic channel matcher missing')
        offer = {'source': 'mcdl', 'url': 'https://example.test/file', 'provider': '夸克网盘', 'arch': 'arm64-v8a'}
        wrong = [{'source': 'MineBBS MCDL', 'href': offer['url'],
                  'ancestors': ['MineBBS MCDL', 'ARMv7', '夸克网盘']}]
        self.assertEqual(audit.matching_channels(offer, wrong), [])
        right = [{'source': 'MineBBS MCDL', 'href': offer['url'],
                  'ancestors': ['MineBBS MCDL', 'ARMv8', '夸克网盘']}]
        self.assertEqual(audit.matching_channels(offer, right), right)

    def test_same_source_directory_does_not_satisfy_other_variant(self):
        from scripts import verify_source_channels as audit
        self.assertTrue(hasattr(audit, 'matching_channels'))
        offer = {'source': 'spectro', 'url': 'https://example.test/share',
                 'provider': '夸克网盘 · 去验证版', 'arch': ''}
        wrong = [{'source': '星月', 'href': offer['url'], 'ancestors': ['星月', '夸克网盘', '原版']}]
        self.assertEqual(audit.matching_channels(offer, wrong), [])

    def test_resource_audit_uses_unique_complete_retained_url_set_not_number_guessing(self):
        from scripts import verify_source_channels as audit
        evidence = {'resource_id':'514','raw_version':'1.21.12020.0',
                    'retained_targets':['https://example.test/a','https://example.test/b']}
        offers = [{'source':'mcdl','url':url} for url in evidence['retained_targets']]
        owner = {'v':'1.21.120.20','offers':offers}
        wrong_source = {'v':evidence['raw_version'],'offers':[dict(o,source='other') for o in offers]}
        self.assertEqual(audit.catalog_owners([owner],evidence),['1.21.120.20'])
        self.assertEqual(audit.catalog_owners([wrong_source],evidence),[])
        self.assertEqual(audit.catalog_owners([dict(owner,offers=offers[:1])],evidence),[])
        self.assertEqual(audit.catalog_owners([owner,dict(owner,v='independent-record')],evidence),[])


if __name__ == '__main__':
    unittest.main()
