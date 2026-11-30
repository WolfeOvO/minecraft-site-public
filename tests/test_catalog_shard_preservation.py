"""Independent semantic comparisons must reject equal-count content loss."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.compile import compile_document
from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.json_spool import JsonSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import write_snapshot


class PreservationTests(unittest.TestCase):
    def snapshots(self, root, *, change=None):
        row = {'v': '1.20.0.01', 'device': 'android', 'channel': 'release',
               'offers': [{'source': 'fixture', 'url': 'https://example.test/a.apk?x=1&x=2',
                           'count_key': '0123456789abcdef', 'unknown': {'keep': True}}],
               'meta': {'aliases': ['1.20.0'], 'literal': 'github 1.20.0'},
               'unknown_legal': {'integer': 2**80, 'float': 1.0}}
        document = compile_document({'device': 'android', 'versions': [row],
                                     'unknown_header': {'keep': '原文'}}, {'fixture': {'label': 'Fixture'}})
        payloads = {'wiki_content.json': {'A.B/?x=1&x=2': {'intro': '原始正文', 'blocks': [
                        {'kind': 'p', 'text': 'github 1.20.0'}]},
                    'empty': [], 'literal': {'01': 2**80, 'float': 1.0}},
                    'compatibility.json': {'schema_version': 1, 'routes': {'route': {'ids': ['old']}}},
                    'update_names.json': {'bedrock': {'1.20': '足迹与故事'}}}
        expected = deepcopy(document);actual_payloads = deepcopy(payloads)
        if change is not None:change(document, actual_payloads)
        write_snapshot(root/'old', {'android': expected}, payloads=payloads)
        with RecordSpool(root/'state.sqlite') as spool:
            spool.put('platform-meta', 'android', {k: v for k, v in document.items()
                      if k not in ('versions', 'revision', 'schema_version', 'catalog_kind')})
            for item in document['versions']:spool.put('platform:android', item['version_id'], item)
            writer = SnapshotWriter(root/'new', spool, target_bytes=256, hard_bytes=65536)
            writer.write_platform('android')
            for name, value in actual_payloads.items():
                if name == 'update_names.json':writer.write_small_payload(name, value)
                elif name == 'compatibility.json':
                    writer.write_payload_records(name, iter(value['routes'].items()),
                        metadata={'schema_version': 1}, root_key='routes')
                else:
                    path = root/name;path.write_text(json.dumps(value, ensure_ascii=False))
                    tree = JsonSpool(spool);node = tree.import_file(name, path)
                    writer.write_tree_payload(name, tree, node, leaf_bytes=96)
            writer.commit()

    def test_all_fields_and_all_declared_payload_layouts_match(self):
        from cloud.catalog_preservation import compare_catalogs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);self.snapshots(root)
            result = compare_catalogs(root/'old', root/'new', output=root/'comparison')
            self.assertTrue(result['success'], result)
            self.assertEqual(result['platforms']['android']['count'], 1)
            self.assertEqual(set(result['payloads']), {'wiki_content.json', 'compatibility.json', 'update_names.json'})
            self.assertTrue(all(r['success'] for r in result['payloads'].values()))
            self.assertEqual(json.loads((root/'comparison/summary.json').read_text()), result)

    def test_single_record_field_changes_fail_even_with_equal_counts(self):
        from cloud.catalog_preservation import compare_catalogs
        for path, replacement in (
                (('offers', 0, 'url'), 'https://example.test/a.apk?x=2&x=1'),
                (('offers', 0, 'count_key'), 'fedcba9876543210'),
                (('offers', 0, 'evidence_refs'), ['evidence:changed']),
                (('meta', 'literal'), 'github 1.20.1'),
                (('unknown_legal', 'integer'), 2**80 + 1),
                (('unknown_legal', 'float'), 1)):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                def change(document, payloads):
                    target = document['versions'][0]
                    for key in path[:-1]:target = target[key]
                    target[path[-1]] = replacement
                self.snapshots(root, change=change)
                result = compare_catalogs(root/'old', root/'new', output=root/'comparison',
                                          payloads=(), verify=False)
                self.assertFalse(result['success'])
                self.assertEqual(result['platforms']['android']['different'], 1)
                self.assertEqual(result['platforms']['android']['missing'], 0)
                self.assertEqual(result['platforms']['android']['extra'], 0)

    def test_payload_array_order_types_and_unknown_keys_are_identity(self):
        from cloud.catalog_preservation import compare_catalogs
        changes = (
            lambda p: p['wiki_content.json'].update(empty=[None]),
            lambda p: p['wiki_content.json']['literal'].update(float=1),
            lambda p: p['wiki_content.json']['literal'].update(unknown='new'),
            lambda p: p['compatibility.json']['routes']['route'].update(ids=['old', 'second']),
            lambda p: p['wiki_content.json']['A.B/?x=1&x=2'].update(intro='changed'),
        )
        for change in changes:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as folder:
                root = Path(folder);self.snapshots(root, change=lambda d, p: change(p))
                result = compare_catalogs(root/'old', root/'new', output=root/'comparison', platforms=())
                self.assertFalse(result['success'])
                self.assertTrue(any(not r['success'] for r in result['payloads'].values()))

    def test_wrong_extra_or_missing_shared_namespace_cannot_be_silently_skipped(self):
        from cloud.catalog_preservation import compare_catalogs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);self.snapshots(root)
            with self.assertRaisesRegex(ValueError, 'absent'):
                compare_catalogs(root/'old', root/'new', output=root/'comparison',
                                  platforms=(), payloads=('does-not-exist.json',))

    def test_nonfirst_part_damage_fails_before_semantic_success(self):
        from cloud.catalog_preservation import compare_catalogs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);self.snapshots(root)
            paths = sorted((root/'new/payloads/wiki_content').glob('part-*.json'))
            self.assertGreater(len(paths), 1)
            path = paths[-1];body = path.read_bytes();path.write_bytes(body.replace(b'github', b'Github'))
            # Ensure the fixture changes bytes even if this part owns a different leaf.
            if path.read_bytes() == body:path.write_bytes(body[:-2]+b' \n')
            with self.assertRaises(ValueError):
                compare_catalogs(root/'old', root/'new', output=root/'comparison')


if __name__ == '__main__':
    unittest.main()
