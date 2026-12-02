"""Opt-in stage order and storage evidence are product code, not shell folklore."""
from pathlib import Path
import tempfile
import unittest

from cloud.catalog_v2_phase import phase_plan, run_phase, storage_state
from minecraft.catalog.bounded_pipeline import V2Compilation
from minecraft.catalog.spool import RecordSpool
import test_catalog_bounded_pipeline as fixtures


class PhaseRunnerTests(unittest.TestCase):
    def test_plan_seals_shared_payloads_before_platforms(self):
        plan = phase_plan(('android', 'stardew'))
        self.assertLess(plan.index('contracts'), plan.index('payloads'))
        self.assertLess(plan.index('derived'), plan.index('write:android'))
        self.assertLess(plan.index('write:stardew'), plan.index('finish'))
        self.assertEqual(plan[-1], 'verify')

    def test_real_dispatch_and_storage_metrics(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data, project = fixtures.BoundedPipelineTests().fixture(root)
            with RecordSpool(root / 'state.sqlite') as spool:
                job = V2Compilation(data, root / 'snapshot', project=project,
                                    platforms=('android',), spool=spool, identity={})
                for phase in phase_plan(job.platforms)[:-1]:
                    run_phase(job, phase)
                result = run_phase(job, 'verify')
                self.assertTrue(result['success'])
                storage = storage_state(spool)
                self.assertEqual(storage['allocated_bytes'], spool.path.stat().st_blocks * 512)
                self.assertEqual(storage['auto_vacuum'], 2)
                self.assertEqual(storage['freelist_count'], 0)
                with self.assertRaisesRegex(ValueError, 'Unregistered'):
                    run_phase(job, 'write:ios')
