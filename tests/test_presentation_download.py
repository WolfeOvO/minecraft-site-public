"""Pinned presentation downloads can resume without a fresh page build."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cloud.assemble_publication import fetch


def sha(body):
    return hashlib.sha256(body).hexdigest()


class PresentationDownloadTests(unittest.TestCase):
    def test_completed_pinned_pair_is_reused_without_network(self):
        archive = b'fixed public presentation archive'
        manifest = json.dumps({'sha256': sha(archive), 'files': {}}).encode()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            descriptor = root / 'input.json'
            descriptor.write_text(json.dumps({
                'release': 'fixed-release', 'archive': 'assets.tar.gz',
                'archive_sha256': sha(archive), 'manifest': 'assets.json',
                'manifest_sha256': sha(manifest)}))
            work = root / 'download'
            work.mkdir()
            (work / 'assets.tar.gz').write_bytes(archive)
            (work / 'assets.json').write_bytes(manifest)
            with patch('cloud.assemble_publication.subprocess.run',
                       side_effect=AssertionError('completed input must not redownload')):
                path, metadata = fetch(descriptor, work)
            self.assertEqual(path, work / 'assets.tar.gz')
            self.assertEqual(metadata['sha256'], sha(archive))

    def test_corrupted_existing_archive_is_rejected_without_redownload(self):
        archive = b'fixed public presentation archive'
        manifest = json.dumps({'sha256': sha(archive), 'files': {}}).encode()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            descriptor = root / 'input.json'
            descriptor.write_text(json.dumps({
                'release': 'fixed-release', 'archive': 'assets.tar.gz',
                'archive_sha256': sha(archive), 'manifest': 'assets.json',
                'manifest_sha256': sha(manifest)}))
            work = root / 'download'
            work.mkdir()
            (work / 'assets.tar.gz').write_bytes(b'incomplete download')
            (work / 'assets.json').write_bytes(manifest)
            with patch('cloud.assemble_publication.subprocess.run',
                       side_effect=AssertionError('corruption must fail closed')):
                with self.assertRaisesRegex(ValueError, 'Pinned dependency file differs'):
                    fetch(descriptor, work)

    def test_completed_archive_downloads_only_the_missing_manifest(self):
        archive = b'fixed public presentation archive'
        manifest = json.dumps({'sha256': sha(archive), 'files': {}}).encode()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            descriptor = root / 'input.json'
            descriptor.write_text(json.dumps({
                'release': 'fixed-release', 'archive': 'assets.tar.gz',
                'archive_sha256': sha(archive), 'manifest': 'assets.json',
                'manifest_sha256': sha(manifest)}))
            work = root / 'download'
            work.mkdir()
            (work / 'assets.tar.gz').write_bytes(archive)
            def download(command, **kwargs):
                self.assertEqual(command[command.index('--pattern') + 1], 'assets.json')
                (work / 'assets.json').write_bytes(manifest)
            with patch.dict('os.environ', {'GITHUB_REPOSITORY': 'owner/repo'}), \
                    patch('cloud.assemble_publication.subprocess.run', side_effect=download) as called:
                path, _ = fetch(descriptor, work)
            self.assertEqual(path.read_bytes(), archive)
            self.assertEqual(called.call_count, 1)


if __name__ == '__main__':
    unittest.main()
