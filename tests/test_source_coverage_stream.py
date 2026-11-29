"""Coverage denominators must consume each large platform once, not retain all."""
from copy import deepcopy
import unittest
from minecraft.catalog.acceptance import source_coverage


class Once:
    def __init__(self, rows):
        self.rows = rows
        self.used = False

    def items(self):
        if self.used:
            raise AssertionError('platforms traversed more than once')
        self.used = True
        yield from self.rows

    def values(self):
        raise AssertionError('preloading all platform documents')


class CoverageStreamTests(unittest.TestCase):
    def test_single_pass_keeps_registry_precedence_counts_and_control_deduplication(self):
        rows = [('ios', {'source_registry': {'one': {'label': 'First'}}, 'versions': [
            {'version_id': 'v1', 'offers': [
                {'source_id': 'one', 'catalog_visible': True, 'observation_count': 3},
                {'source_id': 'later', 'catalog_visible': False,
                 'evidence_level': 'legacy_publication_only'}],
             'presentation': {'entries': [{'presentation_id': 'shared', 'source_id': 'one'}]}}]}),
                ('android', {'source_registry': {'one': {'label': 'Final'}, 'later': {'label': 'Later'}}, 'versions': [
            {'version_id': 'v1', 'offers': [{'source_id': 'one', 'catalog_visible': True}],
             'presentation': {'entries': [{'presentation_id': 'shared', 'source_id': 'one'},
                                          {'presentation_id': 'later', 'source_id': 'later'}]}}]})]
        original = deepcopy(rows)
        payloads = {'ancillary-catalog.json': {'controls': [
            {'presentation_id': 'aux', 'source_id': 'one'}]}}
        expected = source_coverage(dict(rows), payloads, {'one', 'later'}, set())
        actual = source_coverage(Once(rows), payloads, {'one', 'later'}, set())
        self.assertEqual(actual, expected)
        by_source = {r['source_id']: r for r in actual['sources']}
        self.assertEqual(by_source['one']['label'], 'Final')
        self.assertEqual(by_source['one']['versions'], 2)
        self.assertEqual(by_source['one']['offers'], 2)
        self.assertEqual(by_source['one']['observations'], 4)
        self.assertEqual(by_source['one']['presentations'], 2)
        self.assertEqual(by_source['later']['excluded_offers'], 1)
        self.assertEqual(by_source['later']['historical_only_offers'], 1)
        self.assertTrue(actual['success'])
        self.assertEqual(rows, original)

    def test_iterable_input_preserves_unregistered_and_missing_visible_failure(self):
        rows = [('ios', {'source_registry': {'one': {'label': 'One'}}, 'versions': [
            {'version_id': 'v', 'offers': [{'source_id': 'foreign', 'catalog_visible': True}],
             'presentation': {'entries': [{'presentation_id': 'id', 'source_id': 'one'}]}}]})]
        expected = source_coverage(dict(rows), {}, set(), set())
        self.assertEqual(source_coverage(iter(rows), {}, set(), set()), expected)
        self.assertFalse(expected['success'])
        self.assertEqual(expected['unregistered_sources'], ['foreign'])


if __name__ == '__main__':
    unittest.main()
