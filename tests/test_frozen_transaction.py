"""A frozen rebuild does not pretend to have refreshed any source."""
import unittest
from unittest.mock import patch


class FrozenTransactionTests(unittest.TestCase):
    def test_frozen_restores_and_validates_without_source_repairs(self):
        from cloud import runtime
        with patch.object(runtime, 'setup') as setup, patch.object(runtime, 'refresh') as refresh, \
                patch.object(runtime, 'validate_relation_inputs', create=True) as validate:
            runtime.run_transaction('snapshot.tar.gz', 'frozen')
            setup.assert_called_once_with('snapshot.tar.gz')
            refresh.assert_not_called()
            validate.assert_called_once_with()

    def test_offline_still_runs_the_original_integrity_refresh(self):
        from cloud import runtime
        with patch.object(runtime, 'setup') as setup, patch.object(runtime, 'refresh') as refresh:
            runtime.run_transaction('snapshot.tar.gz', 'offline')
            setup.assert_called_once_with('snapshot.tar.gz')
            refresh.assert_called_once_with('offline')


if __name__ == '__main__':
    unittest.main()
