"""Sealed hashes are necessary, never sufficient, for v2 integrity."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest

from minecraft.catalog.compile import digest
from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore
from test_catalog_shards import version


def seal(path, value):
    body = (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()
    path.write_bytes(body)
    return {'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()}


class ShardIntegrityTests(unittest.TestCase):
    def snapshot(self, root):
        with RecordSpool(root / 'spool.sqlite') as spool:
            for raw in ('1.18.1', '1.19.0'):
                row, registry = version(raw)
                spool.put('platform:android', row['version_id'], row)
            spool.put('platform-meta', 'android', {'device': 'android', 'source_registry': registry})
            writer = SnapshotWriter(root / 'snapshot', spool)
            writer.write_platform('android')
            writer.commit()
        return root / 'snapshot'

    def test_missing_extra_corrupt_and_symlinked_parts_are_rejected(self):
        for mutation in ('missing', 'extra', 'corrupt', 'symlink', 'parent-symlink'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                snapshot = self.snapshot(root)
                part = next(snapshot.rglob('series/*.json'))
                if mutation == 'missing':
                    part.unlink()
                elif mutation == 'extra':
                    (snapshot / 'extra.json').write_text('{}')
                elif mutation == 'corrupt':
                    body = part.read_bytes()
                    part.write_bytes(body.replace(b'1.18.1', b'1.18.2').replace(b'1.19.0', b'1.19.1'))
                elif mutation == 'symlink':
                    outside = root / 'outside.json'
                    part.rename(outside)
                    part.symlink_to(outside)
                else:
                    parent = part.parent
                    outside = root / 'outside'
                    parent.rename(outside)
                    parent.symlink_to(outside, target_is_directory=True)
                with self.assertRaises(ValueError):
                    CatalogStore(snapshot).verify_all()

    def test_lookup_cannot_declare_an_extra_missing_record(self):
        with tempfile.TemporaryDirectory() as folder:
            snapshot = self.snapshot(Path(folder))
            manifest = json.loads((snapshot / 'manifest.json').read_text())
            index_path = snapshot / manifest['platforms']['android']['file']
            index = json.loads(index_path.read_text())
            bucket = index['lookup']['bucket']
            lookup_path = snapshot / bucket['file']
            lookup = json.loads(lookup_path.read_text())
            lookup['entries']['version:' + 'a' * 64] = index['parts'][0]['file']
            bucket.update(seal(lookup_path, lookup))
            manifest['platforms']['android'].update(seal(index_path, index))
            manifest.pop('revision')
            manifest['revision'] = digest(manifest)
            seal(snapshot / 'manifest.json', manifest)
            with self.assertRaisesRegex(ValueError, 'lookup|Lookup'):
                CatalogStore(snapshot).verify_all()

    def test_wrong_series_is_rejected_even_with_reissued_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            snapshot = self.snapshot(Path(folder))
            manifest = json.loads((snapshot / 'manifest.json').read_text())
            index_path = snapshot / manifest['platforms']['android']['file']
            index = json.loads(index_path.read_text())
            descriptor = index['parts'][0]
            part_path = snapshot / descriptor['file']
            part = json.loads(part_path.read_text())
            part['series'] = descriptor['series'] = 'wrong-series'
            descriptor.update(seal(part_path, part))
            manifest['platforms']['android'].update(seal(index_path, index))
            manifest.pop('revision')
            manifest['revision'] = digest(manifest)
            seal(snapshot / 'manifest.json', manifest)
            with self.assertRaisesRegex(ValueError, 'series|Series'):
                CatalogStore(snapshot).verify_all()


if __name__ == '__main__':
    unittest.main()
