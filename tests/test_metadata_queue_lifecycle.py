"""Metadata queue state must survive the GitHub-only source transaction."""
import importlib
import json
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest.mock import patch


class MetadataQueueLifecycleTests(unittest.TestCase):
    def test_retired_archive_cannot_consume_the_active_collection_budget(self):
        import sys
        scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
        with patch.object(sys, 'path', [scripts, *sys.path]):
            history_order = importlib.import_module('metadata_history_queue').history_order
        urls = {
            'https://remycn-my.sharepoint.cn/old.apk': {'source': 'mcarc_static'},
            'https://bbk.endyun.ltd/s/current': {'source': 'mcarc'},
        }
        self.assertEqual(history_order(urls, {}, {}, 1795600000),
                         ['https://bbk.endyun.ltd/s/current'])

    def test_shared_object_still_collects_when_an_active_source_owns_it(self):
        import sys
        scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
        with patch.object(sys, 'path', [scripts, *sys.path]):
            history_order = importlib.import_module('metadata_history_queue').history_order
        url = 'https://remycn-my.sharepoint.cn/shared.apk'
        self.assertEqual(history_order({url: {'source': 'mcarc'}}, {}, {}, 1795600000), [url])

    def test_refresh_preserves_all_owners_and_collects_shared_active_object(self):
        import os
        import sys
        from minecraft import file_metadata
        scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
        sys.path.insert(0, scripts)
        self.addCleanup(lambda: sys.path.remove(scripts))
        module = importlib.import_module('refresh_file_metadata')
        url = 'https://remycn-my.sharepoint.cn/shared.apk'
        archived = {'source': 'mcarc_static', 'url': url, 'scope': 'file', 'kind': 'direct'}
        active = {**archived, 'source': 'mcarc'}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            root = Path(directory)
            for device in module.DEVICES:
                versions = [{'v': '1.0', 'offers': [archived, active]}] if device == 'android' else []
                (root / (device + '.json')).write_text(json.dumps({'device': device, 'versions': versions}))
            before = (root / 'android.json').read_bytes()
            obj = file_metadata.item('shared.apk', size=1234, modified='2026-11-01')
            with patch.object(module, 'fetch', return_value={'item': obj, 'files': [obj], 'complete': True}) as fetch, \
                 patch.object(module.time, 'sleep'):
                result = module.refresh(root, limit=1, budget=30)
            self.assertEqual(result['attempts'], 1)
            fetch.assert_called_once_with(url, '')
            self.assertEqual((root / 'android.json').read_bytes(), before)
            saved = json.loads((root / 'download_file_metadata.json').read_text())['entries'][url]
            self.assertEqual(saved['item']['modified'], '2026-11-01')
            self.assertTrue(saved['network_success'])
        file_metadata.cache.cache_clear()

    def test_refresh_collects_shared_active_directory_after_retired_offer(self):
        import os
        import sys
        from minecraft import file_metadata
        scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
        sys.path.insert(0, scripts)
        self.addCleanup(lambda: sys.path.remove(scripts))
        module = importlib.import_module('refresh_file_metadata')
        url = 'https://pan.quark.cn/s/mcapks-directory'
        archived = {'source': 'mcarc_static', 'url': url, 'scope': 'file', 'kind': 'direct'}
        active_directory = {'source': 'mcapks', 'url': url, 'scope': 'directory',
                            'kind': 'directory', 'provider': '夸克网盘', 'arch': ''}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            root = Path(directory)
            for device in module.DEVICES:
                versions = [{'v': '1.0', 'offers': [archived]}] if device == 'android' else []
                (root / (device + '.json')).write_text(json.dumps({'device': device, 'versions': versions}))
            obj = file_metadata.item('directory', 'folder')
            with patch('minecraft.mcapks_directories.directory_offers', return_value=[active_directory]), \
                 patch.object(module, 'fetch', return_value={'item': obj, 'files': [obj], 'complete': True}) as fetch, \
                 patch.object(module.time, 'sleep'):
                result = module.refresh(root, limit=1, budget=30)
            self.assertEqual(result['attempts'], 1)
            fetch.assert_called_once_with(url, '')
        file_metadata.cache.cache_clear()

    def test_source_state_preserves_only_the_public_metadata_cursor(self):
        from cloud import runtime
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('data', 'cache', 'repairs'):
                (root / name).mkdir()
            cursor = {'schema': 1, 'last_urls': {'mobile': 'https://yun.139.com/shareweb/#/w/i/known'},
                      'last_provider': 'mobile', 'blocked_until': {'onedrive': 1795600000}}
            (root / 'data/download_file_metadata.progress.json').write_text(json.dumps(cursor))
            for name in ('another.progress.json', 'download_file_metadata.status.json',
                         'download_file_metadata.coverage.json'):
                (root / 'data' / name).write_text('{}')
            destination = root / 'state.tar.gz'
            with patch.object(runtime, 'SOURCES', root):
                runtime.pack_state(destination)
            with tarfile.open(destination) as archive:
                self.assertEqual(archive.getnames(), ['data/download_file_metadata.progress.json'])
                stream = archive.extractfile('data/download_file_metadata.progress.json')
                assert stream is not None
                self.assertEqual(json.load(stream), cursor)


if __name__ == '__main__':
    unittest.main()
