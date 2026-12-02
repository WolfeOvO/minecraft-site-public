"""Only a verified new run may retire its private rebuildable compiler DB."""
from pathlib import Path
import json
import tempfile
import unittest

from cloud.catalog_v2_phase import retire_spool
from minecraft.catalog.bounded_pipeline import V2Compilation
from minecraft.catalog.spool import RecordSpool
import test_catalog_bounded_pipeline as fixtures


class SpoolRetirementTests(unittest.TestCase):
    def test_verified_run_archives_receipts_before_unlinking_private_spool(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data, project = fixtures.BoundedPipelineTests().fixture(root)
            path = root / 'compiled.sqlite'
            destination = root / 'snapshot'
            with RecordSpool(path) as spool:
                job = V2Compilation(data, destination, project=project, platforms=('android',),
                                    spool=spool, identity={'candidate': 'a' * 64})
                job.initialize(); job.compile_platform('android'); job.compile_shared(); job.prepare_contracts()
                for name in job.source_names:
                    job.write_shared(name)
                job.write_derived(); job.write_platform('android'); result = job.finish()
            receipt = root / 'retirement.json'
            retired = retire_spool(path, destination, receipt, expected_revision=result['revision'])
            self.assertFalse(path.exists())
            self.assertTrue(retired['success'])
            saved = json.loads(receipt.read_text())
            self.assertEqual(saved['compilation_complete']['finished']['revision'], result['revision'])
            self.assertTrue(saved['cleanup_receipts'])
            self.assertTrue(saved['verification']['success'])
            self.assertTrue(retire_spool(path, destination, receipt,
                                        expected_revision=result['revision'])['already_retired'])

    def test_unfinished_spool_is_never_retired(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); path = root / 'compiled.sqlite'
            with RecordSpool(path) as spool:
                spool.put('unfinished', 'one', {'keep': True})
            with self.assertRaises(ValueError):
                retire_spool(path, root / 'absent', root / 'retirement.json', expected_revision='a' * 64)
            self.assertTrue(path.is_file())
            self.assertFalse((root / 'retirement.json').exists())

    def test_failed_receipt_write_leaves_spool_and_is_retryable(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data, project = fixtures.BoundedPipelineTests().fixture(root)
            path = root / 'compiled.sqlite'; destination = root / 'snapshot'
            with RecordSpool(path) as spool:
                job = V2Compilation(data, destination, project=project, platforms=('android',),
                                    spool=spool, identity={})
                job.initialize(); job.compile_platform('android'); job.compile_shared(); job.prepare_contracts()
                for name in job.source_names: job.write_shared(name)
                job.write_derived(); job.write_platform('android'); result = job.finish()
            receipt = root / 'retirement.json'
            with patch('cloud.catalog_v2_phase.os.fsync', side_effect=OSError('injected receipt failure')):
                with self.assertRaisesRegex(OSError, 'injected receipt failure'):
                    retire_spool(path, destination, receipt, expected_revision=result['revision'])
            self.assertTrue(path.is_file())
            self.assertFalse(receipt.exists())
            self.assertTrue(retire_spool(path, destination, receipt,
                                        expected_revision=result['revision'])['success'])

    def test_retirement_rejects_receipt_inside_snapshot_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data, project = fixtures.BoundedPipelineTests().fixture(root)
            path = root / 'compiled.sqlite'; destination = root / 'snapshot'
            with RecordSpool(path) as spool:
                job = V2Compilation(data, destination, project=project, platforms=('android',),
                                    spool=spool, identity={})
                job.initialize(); job.compile_platform('android'); job.compile_shared(); job.prepare_contracts()
                for name in job.source_names: job.write_shared(name)
                job.write_derived(); job.write_platform('android'); result = job.finish()
            receipt = destination / 'retirement.json'
            with self.assertRaisesRegex(ValueError, 'inside the snapshot'):
                retire_spool(path, destination, receipt, expected_revision=result['revision'])
            self.assertTrue(path.is_file())
            self.assertFalse(receipt.exists())

    def test_retirement_requires_existing_receipt_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data, project = fixtures.BoundedPipelineTests().fixture(root)
            path = root / 'compiled.sqlite'; destination = root / 'snapshot'
            with RecordSpool(path) as spool:
                job = V2Compilation(data, destination, project=project, platforms=('android',),
                                    spool=spool, identity={})
                job.initialize(); job.compile_platform('android'); job.compile_shared(); job.prepare_contracts()
                for name in job.source_names: job.write_shared(name)
                job.write_derived(); job.write_platform('android'); result = job.finish()
            receipt = root / 'absent' / 'retirement.json'
            with self.assertRaisesRegex(ValueError, 'receipt directory must already exist'):
                retire_spool(path, destination, receipt, expected_revision=result['revision'])
            self.assertTrue(path.is_file())
            self.assertFalse(receipt.parent.exists())
