"""Run-bound profiling receipts must never bless a failed build stage."""
from pathlib import Path
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch


class CatalogProfileTests(unittest.TestCase):
    def test_inventory_counts_named_business_collections_not_top_level_schema_keys(self):
        from cloud.catalog_profile import record_counts
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'server.json'
            path.write_text(json.dumps({'generated':'fixed','cores':{'paper':{
                'versions':[{'offers':[1,2]},{'offers':[3]}]}}}))
            counts=record_counts(path)
            self.assertEqual(counts['cores'],1)
            self.assertEqual(counts['versions'],2)
            self.assertEqual(counts['offers'],3)
            path=path.with_name('render-contract.json')
            path.write_text('{"schema_version":1,"controls":{"a":{}},"routes":{"x":["a"]}}')
            self.assertEqual(record_counts(path),{'controls':1,'routes':1,'route_control_references':1})

    def test_inventory_counts_platform_metadata_and_repair_dispositions(self):
        from cloud.catalog_profile import record_counts
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'android.json'
            path.write_text('{"versions":[{"offers":[{},{}]}],"directories":[]}')
            counts=record_counts(path)
            self.assertEqual(counts['versions'],1)
            self.assertEqual(counts['offers'],2)
            path=path.with_name('repair-report.json')
            path.write_text('{"adapters":{"wiki":{"applied":[{},{}],"rejected":[{}]}}}')
            counts=record_counts(path)
            self.assertEqual(counts['adapters'],1)
            self.assertEqual(counts['disposition_items'],3)

    def test_registered_shared_counts_do_not_confuse_url_keys_with_prefixes(self):
        from cloud.catalog_profile import record_counts
        samples={
            'download_file_metadata.json':({'entries':{'https://t/a.b?a=1&a=2':{'descendant_files':[{},{}]}}},
                                           {'entries':1,'descendants':2}),
            'editorial-content.json':({'routes':{'a':{},'b':{}}},{'routes':2}),
            'ancillary-catalog.json':({'controls':[{},{}]},{'controls':2}),
            'release_relations.json':({'groups':[{'members':['a','b']}]},{'groups':1,'members':2}),
        }
        with tempfile.TemporaryDirectory() as folder:
            for name,(value,expected) in samples.items():
                with self.subTest(name=name):
                    path=Path(folder)/name;path.write_text(json.dumps(value))
                    self.assertEqual(record_counts(path),expected)

    def test_inventory_omits_only_repository_build_outputs_not_upstream_build_named_folders(self):
        from cloud.catalog_profile import inventory_inputs
        with tempfile.TemporaryDirectory() as folder:
            roots=[Path(folder)/n for n in ('source','sources','catalog')]
            for root in roots:root.mkdir()
            for root in roots[:2]:
                (root/'build').mkdir()
                (root/'build/input.json').write_text('{}')
            rows=list(inventory_inputs(*roots))
            self.assertEqual([(r['namespace'],r['file']) for r in rows],[('source-state','build/input.json')])

    def test_inventory_manifest_is_deterministic_and_attaches_business_counts(self):
        from cloud.catalog_profile import inventory_manifest
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            roots=[root/name for name in ('source','sources','catalog')]
            for path in roots:path.mkdir()
            (roots[1]/'android.json').write_text('{"versions":[{"offers":[{},{}]}],"directories":[]}')
            (roots[2]/'android.json').write_text('{"versions":[{"offers":[{}]}],"directories":[]}')
            first=list(inventory_manifest(*roots))
            second=list(inventory_manifest(*roots))
            self.assertEqual(first,second)
            rows={(row['namespace'],row['file']):row for row in first}
            self.assertEqual(rows[('source-state','android.json')]['record_counts'],
                             {'versions':1,'offers':2,'directories':0})
            self.assertEqual(rows[('canonical','android.json')]['record_counts'],
                             {'versions':1,'offers':1,'directories':0})

    def test_inventory_count_policies_cover_heading_and_wiki_namespaces(self):
        from cloud.catalog_profile import record_counts
        samples={
            'markdown-style-headings.json':({'a.md':[{},{}],'b.md':[{}]}, {'routes':2,'headings':3}),
            'pages.json':({'a':{'headings':[{}]}}, {'routes':1,'headings':1}),
            'wiki_content.json':({'Wiki title':{'blocks':[{},{}]}}, {'pages':1,'blocks':2}),
            'wiki_version_images.json':({'pages':{'Wiki title':{}}}, {'pages':1}),
            'compatibility.json':({'routes':{'a':{}}}, {'routes':1}),
        }
        with tempfile.TemporaryDirectory() as folder:
            for name,(value,expected) in samples.items():
                path=Path(folder)/name;path.write_text(json.dumps(value))
                with self.subTest(name=name):self.assertEqual(record_counts(path),expected)

    def test_invalid_json_is_not_silenced_as_missing_count_policy(self):
        from cloud.catalog_profile import inventory_manifest
        with tempfile.TemporaryDirectory() as folder:
            roots=[Path(folder)/n for n in ('source','sources','catalog')]
            for root in roots:root.mkdir()
            (roots[1]/'android.json').write_text('{"versions":[')
            with self.assertRaises(ValueError):list(inventory_manifest(*roots))

    def test_authored_nonstandard_browser_asset_is_inventory_opaque_not_rewritten(self):
        from cloud.catalog_profile import inventory_manifest
        with tempfile.TemporaryDirectory() as folder:
            roots=[Path(folder)/n for n in ('source','sources','catalog')]
            for root in roots:root.mkdir()
            path=roots[0]/'docs/assets/mcdwei/metadata.json'
            path.parent.mkdir(parents=True)
            body=b'{\xe3\x80\x8cname\xe3\x80\x8d:\xe3\x80\x8cvalue\xe3\x80\x8d}'
            path.write_bytes(body)
            rows=list(inventory_manifest(*roots))
            self.assertEqual(rows[0]['layout'],'opaque-preserved')
            self.assertIsNone(rows[0]['record_counts'])
            self.assertEqual(path.read_bytes(),body)

    def test_declared_upstream_stardew_jsonc_cache_is_preserved(self):
        from cloud.catalog_profile import inventory_manifest
        with tempfile.TemporaryDirectory() as folder:
            roots=[Path(folder)/n for n in ('source','sources','catalog')]
            for root in roots:root.mkdir()
            path=roots[1]/'cache/stardew/versions.json'
            path.parent.mkdir(parents=True)
            body=b'{"versions":[] // upstream comment\r\n}'
            path.write_bytes(body)
            row=next(inventory_manifest(*roots))
            self.assertEqual(row['layout'],'opaque-preserved')
            self.assertIsNone(row['record_counts'])
            self.assertEqual(path.read_bytes(),body)

    def test_count_policies_distinguish_historical_platform_file_from_effective_platform(self):
        from cloud.catalog_profile import record_counts
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            samples={
                'catalog/compatibility/android.json':({'pages':[{},{}]}, {'routes':2}),
                'data/mcdwei.json':({'details':{'a':{},'b':{}},'fcl':{'versions':[{}]},'static':{'tools':[{}]}},
                                    {'details':2,'fcl_versions':1,'tools':1}),
                'data/source_contract.json':({'platforms':{'android':{'bindings':[{},{}],'observations':[{}]}}},
                                             {'platforms':1,'bindings':2,'observations':1}),
                'data/resources.json':({'forge':[{},{}],'neoforge':[{}],
                                       'fabric':{'loader':[{}],'installer':[{}]}},
                                       {'forge':2,'neoforge':1,'fabric_loader':1,'fabric_installer':1,
                                        'quilt_loader':0,'quilt_installer':0,'iris':0,'liteloader':0,'optifine':0}),
            }
            for relative,(value,expected) in samples.items():
                path=root/relative;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(json.dumps(value))
                with self.subTest(relative=relative):self.assertEqual(record_counts(path),expected)

    def test_large_repair_snapshots_count_records_not_schema_keys(self):
        from cloud.catalog_profile import record_counts
        cases={
            'cache/mcdl-upstream-20261026.json':({'1':[{},{}],'2':[{}]}, {'resources':3}),
            'cache/mcdwei-v2/snapshot.json.pending.json':({'details':{'a':{},'b':{}}}, {'details':2}),
            'repairs/snapshots/mcapks.json':({'records':[{},{}]}, {'records':2}),
            'repairs/snapshots/static.json':({'pages':[{}],'records':[{},{}]}, {'pages':1,'records':2}),
            'repairs/snapshots/wiki.json':({'entries':[{}],'pages':{'a':{}},'source_inventory':[{},{}]},
                                         {'pages':1,'entries':1,'source_inventory':2,'source_bindings':0}),
            'repairs/snapshots/mobile.json':({'mcdl':[{}],'mcpelife':[{},{}],'mcdl_targets':[{}],
                                             'catpan':{'shares':[{}]}},
                                            {'mcdl_records':1,'mcpelife_records':2,'mcdl_targets':1,'catpan_shares':1}),
        }
        with tempfile.TemporaryDirectory() as folder:
            for relative,(value,expected) in cases.items():
                p=Path(folder)/relative;p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(json.dumps(value))
                with self.subTest(relative=relative):self.assertEqual(record_counts(p),expected)
    def test_profile_failure_is_not_success(self):
        module = importlib.util.find_spec('cloud.catalog_profile')
        self.assertIsNotNone(module, 'Run-bound profiler has not been implemented')
        api = importlib.import_module('cloud.catalog_profile')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / 'receipt.json'
            with patch('cloud.server_stage.run_stage', return_value=124):
                result = api.profile_command(
                    [sys.executable, '-c', 'raise SystemExit(124)'], cwd=root,
                    env=dict(os.environ), output=output, timeout=2,
                    cgroup_root=root / 'delegated',
                    identity={'producer_commit': 'a' * 40, 'source_input_sha256': 'b' * 64})
            self.assertFalse(result['success'])
            self.assertEqual(result['returncode'], 124)
            self.assertEqual(result['identity']['source_input_sha256'], 'b' * 64)
            self.assertEqual(json.loads(output.read_text()), result)

    def test_receipt_binds_source_input_and_outputs(self):
        from cloud.catalog_profile import dependency_identity, reusable_receipt
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source.py'
            source.write_text('value=1')
            output = root / 'page.html'
            output.write_text('before')
            dependency = dependency_identity({'source': source}, {'policy': 'v2'})
            receipt = {'success': True, 'dependency_sha256': dependency,
                       'outputs': [{'path': str(output), 'sha256': __import__('hashlib').sha256(b'before').hexdigest(),
                                    'bytes': 6}]}
            self.assertTrue(reusable_receipt(receipt, dependency))
            source.write_text('value=2')
            self.assertNotEqual(dependency_identity({'source': source}, {'policy': 'v2'}), dependency)
            output.write_text('after!')
            self.assertFalse(reusable_receipt(receipt, dependency))

    def test_inventory_rejects_unclassified_large_file(self):
        from cloud.catalog_profile import inventory_inputs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            roots = [root / name for name in ('source', 'sources', 'catalog')]
            for path in roots:
                path.mkdir()
            (roots[1] / 'unknown.json').write_text('{"data":"' + 'x' * (2 * 1024**2) + '"}')
            with self.assertRaisesRegex(ValueError, 'Unclassified'):
                list(inventory_inputs(*roots))

    def test_inventory_rejects_symlinked_parent_and_counts_each_actual_file(self):
        from cloud.catalog_profile import inventory_inputs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            roots = [root / name for name in ('source', 'sources', 'catalog')]
            for path in roots:
                path.mkdir()
                (path/'settings.json').write_text('{}')
            self.assertEqual(len(list(inventory_inputs(*roots))), 3)
            (roots[1]/'linked').symlink_to(roots[0], target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'Symlink'):
                list(inventory_inputs(*roots))

    def test_inventory_covers_actual_cache_repair_and_embedded_large_inputs(self):
        from cloud.catalog_profile import inventory_inputs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            roots = [root / name for name in ('source', 'sources', 'catalog')]
            paths = [(0,'docs/assets/mcdwei/metadata.json'),
                     (1,'cache/mcdwei-v2/snapshot.json'),
                     (1,'repairs/snapshots/wiki.json')]
            for path in roots:path.mkdir()
            for index, rel in paths:
                target = roots[index]/rel
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text('{"large":"' + 'x'*(2*1024**2) + '"}')
            rows = list(inventory_inputs(*roots))
            self.assertEqual(len(rows),len(paths))
            self.assertTrue(all(row['classified'] for row in rows))

    def test_profile_records_cgroup_metrics_and_execution_failure(self):
        from cloud.catalog_profile import profile_command
        def failed(command, **kwargs):
            kwargs['metrics'].update(tree_peak_rss_kib=1200, cgroup_memory_peak_bytes=4096,
                                     cgroup_swap_peak_bytes=0, read_bytes=100)
            return 1
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch('cloud.server_stage.run_stage', side_effect=failed):
                row = profile_command(['false'], cwd=root, env=dict(os.environ),
                    output=root/'metrics.json', timeout=2, cgroup_root=root,
                    identity={'producer_commit': 'a'*40})
            self.assertFalse(row['success'])
            self.assertEqual(row['metrics']['tree_peak_rss_kib'], 1200)

    def test_child_json_hooks_record_real_file_parses(self):
        from cloud.catalog_profile import instrumented_environment
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'input.json'
            source.write_text('{"literal":"1.20.0.01"}')
            env = instrumented_environment(dict(os.environ), root/'counts', [root])
            code = ('from pathlib import Path; import json; '
                    f'p=Path({str(source)!r}); '
                    'assert json.loads(p.read_text())["literal"]=="1.20.0.01"')
            subprocess.run([sys.executable, '-c', code], env=env, check=True)
            rows = [json.loads(line) for p in (root/'counts').glob('*.jsonl')
                    for line in p.read_text().splitlines()]
            self.assertTrue(any(row['kind']=='parse' and row['count']==1 for row in rows))
            self.assertTrue(any(row['kind']=='open' and row['path']==str(source) for row in rows))

    def test_pathlib_parse_counts_keep_exact_file_identity_across_children(self):
        from cloud.catalog_profile import instrumented_environment
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'input.json'
            source.write_text('{"literal":"1.20.0.01"}')
            env = instrumented_environment(dict(os.environ), root/'counts', [root])
            child = ('from pathlib import Path; import json; '
                     f'p=Path({str(source)!r}); json.loads(p.read_bytes()); '
                     'json.loads(p.read_text())')
            parent = ('import subprocess,sys; '
                      f'subprocess.run([sys.executable,"-c",{child!r}],check=True)')
            subprocess.run([sys.executable,'-c',parent], env=env, check=True)
            rows = [json.loads(line) for p in (root/'counts').glob('*.jsonl')
                    for line in p.read_text().splitlines()]
            count = sum(row['count'] for row in rows if row['kind']=='parse' and row['path']==str(source))
            self.assertEqual(count, 2)


if __name__ == '__main__':
    unittest.main()
