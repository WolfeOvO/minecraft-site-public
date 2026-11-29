"""Server collectors consume metadata without probing package availability."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('metadata_server_sync', ROOT / 'collectors/scripts/sync_server.py')


class ServerMetadataOnlyTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(self.module)

    def test_official_bds_manifest_does_not_head_packages(self):
        url = 'https://example.test/bedrock-server-1.26.66.1.zip'
        with patch.object(self.module, 'http_json', return_value={'result': {'links': [
            {'downloadType': 'serverBedrockWindows', 'downloadUrl': url}]}}), \
                patch.object(self.module, 'curl_head', side_effect=AssertionError('Package probing is retired')):
            result = self.module.sync_bds()
        offer = result['bds']['1.26.66.1']['offers'][0]
        self.assertEqual(offer['url'], url)
        self.assertIsNone(offer['size'])

    def test_fabric_metadata_does_not_probe_generated_jars(self):
        def response(url, *args, **kwargs):
            if url.endswith('/loader'): return [{'version': '0.18.1', 'stable': True}]
            if url.endswith('/installer'): return [{'version': '1.1.0'}]
            return [{'version': '26.3', 'stable': True}]
        with patch.object(self.module, 'http_json', response), \
                patch.object(self.module, 'curl_head', side_effect=AssertionError('Package probing is retired')):
            result = self.module.sync_fabric()
        offer = result['fabric']['26.3']['offers'][0]
        self.assertEqual(offer['url'], 'https://meta.fabricmc.net/v2/versions/loader/26.3/0.18.1/1.1.0/server/jar')
        self.assertIsNone(offer['size'])


if __name__ == '__main__':
    unittest.main()
