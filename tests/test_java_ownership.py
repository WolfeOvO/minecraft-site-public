import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('java_adapter_under_test', ROOT / 'collectors/scripts/source_repair_java.py')
assert spec is not None and spec.loader is not None
java = importlib.util.module_from_spec(spec)
spec.loader.exec_module(java)


class JavaOwnershipTests(unittest.TestCase):
    def snapshot(self):
        raw = json.dumps({'id': 'official', 'downloads': {}}).encode()
        item = {'id': 'official', 'type': 'release', 'url': 'https://piston-meta.mojang.com/official.json',
                'sha1': hashlib.sha1(raw).hexdigest()}
        return {'manifest': {'versions': [item]}, 'details': {'official': raw}}

    def test_independent_archive_is_unchanged_and_not_required_in_official_manifest(self):
        row = {'v': '2.0-purple', 'sources': ['omniarchive'], 'offers': [
            {'source': 'omniarchive', 'provider': 'Omniarchive', 'url': 'https://archive.org/example.jar'}],
            'meta': {'archive_contract': {'independent_of_mojang_manifest': True}}}
        docs = {'java': {'versions': [row]}}
        original = copy.deepcopy(docs)
        after, report = java.apply(docs, self.snapshot())
        self.assertEqual(after, original)
        self.assertEqual(docs, original)

    def test_missing_mojang_owned_version_is_still_rejected(self):
        docs = {'java': {'versions': [{'v': 'missing-official', 'sources': ['mojang'],
                                      'offers': [{'source': 'mojang', 'provider': 'Mojang'}]}]}}
        with self.assertRaisesRegex(ValueError, 'version absent from snapshot'):
            java.apply(docs, self.snapshot())

    def test_unowned_record_matching_official_id_does_not_acquire_mojang_metadata(self):
        row = {'v': 'official', 'sources': ['omniarchive'], 'offers': [], 'meta': {}}
        after, _ = java.apply({'java': {'versions': [row]}}, self.snapshot())
        self.assertEqual(after['java']['versions'][0], row)


if __name__ == '__main__':
    unittest.main()
