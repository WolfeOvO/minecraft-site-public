"""Revision hashing must not copy the whole potentially large platform tree."""
import hashlib
import unittest
from unittest.mock import patch

from minecraft.catalog.compile import canonical, revision_for, semantic


class CatalogRevisionMemoryTests(unittest.TestCase):
    def test_many_nested_records_use_bounded_encoder_calls(self):
        from minecraft.catalog import compile as compiler
        versions = [{'v': str(i), 'offers': [{'url': 'https://example.test/' + str(j),
                     'size': j, 'captured_at': 'ignored'} for j in range(8)]}
                    for i in range(40)]
        document = {'device': 'android', 'versions': versions, 'revision': 'ignore'}
        expected = hashlib.sha256(canonical(semantic({k: v for k, v in document.items()
                                                     if k != 'revision'})).encode()).hexdigest()
        with patch.object(compiler, 'canonical', wraps=canonical) as encoder:
            self.assertEqual(revision_for(document), expected)
        self.assertLess(encoder.call_count, 3 * len(versions))

    def test_revision_matches_legacy_bytes_without_full_deepcopy(self):
        document = {'revision': 'old', 'generated_at': 'ignored',
                    'device': 'android', 'unicode': '中文',
                    'versions': [{'v': '1.2', 'n': 1.25, 'nullable': None,
                                  'true': True, 'zero': 0, 'negative': -1,
                                  'offers': [{'url': 'https://example.test/a?a=1&b=2',
                                              'fetched_at': 'ignored', 'revision': 'nested retained'}]}]}
        legacy = hashlib.sha256(canonical(semantic({k: v for k, v in document.items()
                                                     if k != 'revision'})).encode()).hexdigest()
        with patch('minecraft.catalog.compile.deepcopy', side_effect=AssertionError('full copy')):
            self.assertEqual(revision_for(document), legacy)
        with patch('minecraft.catalog.compile.semantic', side_effect=AssertionError('full semantic tree')):
            self.assertEqual(revision_for(document), legacy)
        self.assertEqual(document['revision'], 'old')
        self.assertIn('generated_at', document)


if __name__ == '__main__':
    unittest.main()
