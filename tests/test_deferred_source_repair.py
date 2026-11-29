"""Batch source collection must not repeat the complete repair per source."""
import ast
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def sync_function(name):
    tree = ast.parse((ROOT / 'collectors/scripts/sync.py').read_text())
    node = next((node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == name), None)
    if node is None:
        raise AssertionError('Missing sync helper: ' + name)
    namespace = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<sync helper>', 'exec'), namespace)
    return namespace[name]


class DeferredRepairTests(unittest.TestCase):
    def test_fastmirror_refresh_preserves_known_offers_without_package_probes(self):
        retain = sync_function('retain_fastmirror')
        old_offer = {'source': 'fastmirror', 'url': 'https://mirror/26.3.jar', 'size': 123}
        current = {'26.3': {'v': '26.3', 'offers': [
            {'source': 'mojang', 'artifact': 'server', 'size': 123}]}}
        retain.__globals__['add_offer'] = lambda version, offer: version['offers'].append(offer)
        self.assertEqual(retain(current, {'versions': [{'v': '26.3', 'offers': [old_offer]}]}), 1)
        self.assertEqual(current['26.3']['offers'][-1], old_offer)
        self.assertEqual(retain({}, {'versions': [{'v': '26.3', 'offers': [old_offer]}]}), 0)

    def test_mirror_retention_uses_literal_version_not_collector_store_key(self):
        retain = sync_function('retain_fastmirror')
        current = {'mojang:26.3': {'v': '26.3', 'offers': []}}
        old_offer = {'source': 'fastmirror', 'url': 'https://mirror/26.3.jar'}
        retain.__globals__['add_offer'] = lambda version, offer: version['offers'].append(offer)
        self.assertEqual(retain(current, {'versions': [{'v': '26.3', 'offers': [old_offer]}]}), 1)
        self.assertEqual(current['mojang:26.3']['offers'], [old_offer])

    def test_deferred_collection_does_not_run_repair(self):
        finish = sync_function('finish_source_sync')
        calls = []
        with patch.dict(sys.modules, {'source_refresh': SimpleNamespace(
                refresh=lambda *args: calls.append(args))}):
            finish(Path('/isolated'), defer_repair=True)
        self.assertEqual(calls, [])

    def test_standalone_collection_still_runs_repair(self):
        finish = sync_function('finish_source_sync')
        calls = []
        with patch.dict(sys.modules, {'source_refresh': SimpleNamespace(
                refresh=lambda *args: calls.append(args))}):
            finish(Path('/isolated'), defer_repair=False)
        self.assertEqual(calls, [(Path('/isolated'), Path('/isolated/repairs/plan.json'))])

    def test_full_and_hot_plans_defer_per_source_repair(self):
        from cloud.runtime import stages
        for mode in ('full', 'hot'):
            for row in stages(mode):
                if Path(row[0]).name == 'sync.py':
                    self.assertIn('--defer-repair', row)

    def test_failed_source_is_not_reported_as_success(self):
        check = sync_function('require_selected_source')
        with self.assertRaisesRegex(RuntimeError, 'mcappx'):
            check({'source_status': {'mcappx': {'ok': False, 'error': 'missing page'}}}, 'mcappx')
        check({'source_status': {'mcappx': {'ok': True}}}, 'mcappx')
        check({'source_status': {'mcappx': {'ok': False}}}, 'all')


if __name__ == '__main__':
    unittest.main()
