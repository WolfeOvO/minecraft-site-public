"""Release-group union renders each download target once (WOLFE-70)."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.views import CompiledReleaseView, attach_views, merge_member_presentation


def _document(offers):
    doc = compile_document({'device': 'android', 'versions': [
        {'v': name, 'device': 'android', 'channel': 'release', 'offers': rows}
        for name, rows in offers]}, {'alpha': {'label': 'Alpha'}, 'beta': {'label': 'Beta'}})
    for version in doc['versions']:
        version['presentation'] = plan_version(version, doc['source_registry'])
    return doc


def _group(doc, members):
    ids = [v['version_id'] for v in doc['versions']]
    for version in doc['versions']:
        version['catalog_view'] = {'member_ids': ids, 'meta': {'display_name': '1.0'},
                                   'released': '', 'group_id': 'verified:1.0',
                                   'representative': '1.0'}
    assert sorted(ids) == sorted(v['version_id'] for v in doc['versions'] if v['v'] in members)


class GroupControlDedupTests(unittest.TestCase):
    def test_one_target_repeated_by_members_renders_once_with_every_owner(self):
        doc = _document([
            ('1.0', [{'source': 'alpha', 'url': 'https://example.test/a.apk'},
                     {'source': 'beta', 'url': 'https://example.test/b.apk'}]),
            ('1.0.1', [{'source': 'alpha', 'url': 'https://example.test/a.apk'}])])
        _group(doc, ('1.0', '1.0.1'))
        merged = merge_member_presentation(doc['versions'])
        self.assertEqual([row['href'] for row in merged],
                         ['https://example.test/a.apk', 'https://example.test/b.apk'])
        owners = {row['href']: row['offer_ids'] for row in merged}
        every = {o['offer_id'] for v in doc['versions'] for o in v['offers']}
        self.assertEqual({ident for ids in owners.values() for ident in ids}, every)
        self.assertEqual(len(owners['https://example.test/a.apk']), 2)

    def test_same_target_under_another_architecture_branch_stays_a_separate_control(self):
        doc = _document([
            ('1.0', [{'source': 'alpha', 'url': 'https://example.test/a.apk', 'arch': 'arm64'}]),
            ('1.0.1', [{'source': 'alpha', 'url': 'https://example.test/a.apk', 'arch': 'x86'}])])
        merged = merge_member_presentation(doc['versions'])
        self.assertEqual(len(merged), 2)
        self.assertEqual({row['path'][1] for row in merged}, {'arm64', 'x86'})

    def test_merging_never_mutates_the_member_records(self):
        doc = _document([
            ('1.0', [{'source': 'alpha', 'url': 'https://example.test/a.apk'}]),
            ('1.0.1', [{'source': 'alpha', 'url': 'https://example.test/a.apk'}])])
        frozen = deepcopy([v['presentation'] for v in doc['versions']])
        merge_member_presentation(doc['versions'])
        self.assertEqual([v['presentation'] for v in doc['versions']], frozen)

    def test_attached_view_carries_the_deduplicated_union(self):
        doc = _document([
            ('1.0', [{'source': 'alpha', 'url': 'https://example.test/a.apk'}]),
            ('1.0.1', [{'source': 'alpha', 'url': 'https://example.test/a.apk'}])])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'release_relations.json').write_text(json.dumps({'groups': [{
                'id': 'verified:1.0', 'platform': 'android', 'status': 'verified_same_release',
                'members': ['1.0', '1.0.1'], 'representative': '1.0', 'display_name': '1.0',
                'evidence': [{'type': 'fixture'}]}]}))
            attach_views(doc, root)
        for version in doc['versions']:
            entries = version['catalog_view']['presentation']['entries']
            self.assertEqual(len(entries), 1)
            self.assertEqual(len(entries[0]['offer_ids']), 2)
        self.assertEqual(len(CompiledReleaseView('android', doc['versions'])
                             .detail(doc['versions'][0])['presentation']['entries']), 1)


if __name__ == '__main__':
    unittest.main()
