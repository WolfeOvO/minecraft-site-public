import importlib
import tempfile
from pathlib import Path
import unittest


class CloudRuntimeTests(unittest.TestCase):
    def test_unapplicable_new_snapshot_keeps_previous_complete_evidence(self):
        import sys
        import importlib.util
        folder=Path(__file__).resolve().parents[1]/'collectors/scripts'
        sys.path.insert(0,str(folder))
        self.addCleanup(lambda:sys.path.remove(str(folder)))
        spec=importlib.util.spec_from_file_location('refresh_under_test',folder/'source_refresh.py')
        assert spec is not None and spec.loader is not None
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'snapshot.json'
            target.write_text('{"complete":"previous"}')
            def reject(snapshot):
                raise ValueError('exact variant mismatch')
            value,state=module.complete_or_previous(target,lambda:{'incomplete':'new'},validate=reject)
            self.assertEqual(value,{'complete':'previous'})
            self.assertFalse(state['refreshed'])
            self.assertEqual(target.read_text(),'{"complete":"previous"}')

    def test_failed_source_stage_restores_data_cache_and_repair_snapshots(self):
        import sys
        runtime = importlib.import_module('cloud.runtime')
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ('data', 'cache', 'repairs'):
                (root / name).mkdir()
                (root / name / 'original').write_text('complete')
            script = root / 'failing.py'
            script.write_text('from pathlib import Path\nimport sys\n' +
                              '\n'.join(f'Path({str(root / n / "original")!r}).write_text("partial")' for n in ('data','cache','repairs')) +
                              '\nsys.exit(1)\n')
            code = runtime.run_source_stage([sys.executable,str(script)],root,root/'log',20)
            self.assertEqual(code,1)
            for name in ('data','cache','repairs'):
                self.assertEqual((root/name/'original').read_text(),'complete')

    def test_safe_unpack_rejects_traversal(self):
        import io
        import tarfile
        runtime = importlib.import_module('cloud.runtime')
        with tempfile.TemporaryDirectory() as d:
            archive = Path(d) / 'bad.tar.gz'
            with tarfile.open(archive, 'w:gz') as t:
                p = tarfile.TarInfo('../escaped')
                p.size = 1
                t.addfile(p, io.BytesIO(b'x'))
            with self.assertRaises(ValueError):
                runtime.unpack(archive, Path(d) / 'out')
            self.assertFalse((Path(d) / 'escaped').exists())

    def test_unknown_mode_cannot_run_or_publish(self):
        runtime = importlib.import_module('cloud.runtime')
        with self.assertRaises(ValueError):
            runtime.stages('unknown')

    def test_hot_schedule_keeps_official_and_fast_sources_without_local_deploy(self):
        runtime = importlib.import_module('cloud.runtime')
        rows = runtime.stages('hot')
        self.assertTrue(any('source_refresh.py' in str(x) for x in rows))
        self.assertTrue(any('release_identity_refresh.py' in str(x) for x in rows))
        self.assertFalse(any('deploy.sh' in str(x) for x in rows))

    def test_public_redaction_precedes_identity_and_source_contract_sealing(self):
        runtime = importlib.import_module('cloud.runtime')
        for mode in ('offline', 'hot', 'full'):
            rows = runtime.stages(mode)
            names = [Path(row[0]).name for row in rows]
            self.assertLess(names.index('public_state.py'), names.index('release_identity_refresh.py'))
            self.assertLess(names.index('release_identity_refresh.py'), names.index('refresh_source_contract.py'))
            if mode != 'offline':
                self.assertLess(names.index('latest_refresh.py'), names.index('public_state.py'))


if __name__ == '__main__':
    unittest.main()
