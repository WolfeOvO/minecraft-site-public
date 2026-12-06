"""Repeated directory facts reuse bytes, without trusting changed inputs."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog import render, store


class CatalogFactsRenderCacheTests(unittest.TestCase):
    def test_shared_directory_is_read_and_rendered_once(self):
        url = 'https://example.test/share'
        files = [{'relative_path': '目录/Minecraft [1.0].apk', 'size': 123,
                  'modified': '2026-01-01', 'created': '2025-01-01'}]
        reference = {'payload': 'download_file_metadata.json', 'url': url}
        fact = {'item': {'name': 'Archive', 'type': 'folder'}, 'files_ref': reference}
        entry = {'source_id': 'spectro', 'file_facts': [fact]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store.write_snapshot(root, {}, payloads={
                'download_file_metadata.json': {'entries': {url: {'files': files}}}})
            inline = render._facts({'source_id': 'spectro', 'file_facts': [
                {'item': fact['item'], 'files': files}]})
            original = store.CatalogStore.file_facts
            calls = []
            def read(instance, ref):
                calls.append(ref)
                return original(instance, ref)
            with patch.dict(os.environ, {'MINECRAFT_CATALOG': str(root)}), \
                    patch.object(store.CatalogStore, 'file_facts', read):
                self.assertEqual(render._facts(entry), inline)
                self.assertEqual(render._facts(entry), inline)
                self.assertEqual(render._facts(entry), inline)
            self.assertEqual(len(calls), 1)

    def test_changed_directory_payload_cannot_reuse_rendered_bytes(self):
        url = 'https://example.test/share'
        entry = {'source_id': 'spectro', 'file_facts': [
            {'files_ref': {'payload': 'download_file_metadata.json', 'url': url}}]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store.write_snapshot(root, {}, payloads={'download_file_metadata.json': {
                'entries': {url: {'files': [{'name': 'old.apk', 'size': 123}]}}}})
            with patch.dict(os.environ, {'MINECRAFT_CATALOG': str(root)}):
                self.assertIn('old.apk', render._facts(entry))
                path = root / 'payloads/download_file_metadata.json'
                path.write_bytes(path.read_bytes().replace(b'old.apk', b'new.apk'))
                with self.assertRaisesRegex(ValueError, 'differs'):
                    render._facts(entry)

    def test_distinct_snapshots_do_not_share_directory_output(self):
        url = 'https://example.test/share'
        entry = {'source_id': 'spectro', 'file_facts': [
            {'files_ref': {'payload': 'download_file_metadata.json', 'url': url}}]}
        with tempfile.TemporaryDirectory() as folder:
            roots = [Path(folder) / name for name in ('one', 'two')]
            for root, name in zip(roots, ('one.apk', 'two.apk')):
                store.write_snapshot(root, {}, payloads={'download_file_metadata.json': {
                    'entries': {url: {'files': [{'name': name, 'size': 123}]}}}})
            for root, wanted in ((roots[0], 'one.apk'), (roots[1], 'two.apk'),
                                 (roots[0], 'one.apk')):
                with patch.dict(os.environ, {'MINECRAFT_CATALOG': str(root)}):
                    self.assertIn(wanted, render._facts(entry))


if __name__ == '__main__':
    unittest.main()
