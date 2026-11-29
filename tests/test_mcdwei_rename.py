"""MCDownload refresh respects an existing explicit collector rename."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('mcdwei_rename_fixture', ROOT / 'collectors/scripts/mcdwei.py')


class MCDWeiRenameTests(unittest.TestCase):
    def test_explicit_renamed_source_record_does_not_create_a_second_owner(self):
        module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(module)
        document = {'device': 'android', 'versions': [{'v': '26.66.1',
            'meta': {'renamed_from': '26.66'}, 'sources': [], 'offers': []}]}
        snapshot = {'catalogs': {'mcbe': {'data': {'versions': [
            {'version': '26.66', 'archs': ['arm64-v8a'], 'beta': False}]}}}}
        offer = {'source': 'mcdwei', 'url': 'https://example.test/exact.apk', 'arch': 'arm64-v8a'}
        with patch.object(module, 'validate_snapshot'), patch.object(module, 'record_from_row',
                return_value=({'version': '26.66'}, [offer])):
            result, stats = module.apply_snapshot(document, snapshot, 'android')
        self.assertEqual([v['v'] for v in result['versions']], ['26.66.1'])
        self.assertEqual(result['versions'][0]['offers'], [offer])
        self.assertEqual(stats['new_versions'], 0)
        self.assertEqual(document['versions'][0]['offers'], [])


if __name__ == '__main__':
    unittest.main()
