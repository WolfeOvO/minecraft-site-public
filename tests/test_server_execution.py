"""Server builds are explicit, host-bound and run-private; no CI impersonation."""
from pathlib import Path
import os
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch


class ServerExecutionTests(unittest.TestCase):
    def test_build_stage_persists_opt_in_metrics_before_failure(self):
        from cloud.server_build import run_build_stage
        def fail(command, **kwargs):
            kwargs['metrics'].update(tree_peak_rss_kib=2048, cgroup_memory_peak_bytes=8192)
            return 124
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            with patch('cloud.server_build.run_stage', side_effect=fail):
                with self.assertRaises(subprocess.CalledProcessError):
                    run_build_stage('compile-json', ['fake.py'], run, {}, [], run, timeout=1)
            row = json.loads((run/'stages.json').read_text())[0]
            self.assertFalse(row['success'])
            self.assertEqual(row['metrics']['tree_peak_rss_kib'], 2048)

    def test_timed_out_build_stage_records_failure_before_raising(self):
        from cloud.server_build import run_build_stage
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            receipts = []
            with patch('cloud.server_build.run_stage', return_value=124):
                with self.assertRaises(subprocess.CalledProcessError):
                    run_build_stage('compile-json', ['fake.py'], run, {}, receipts, run, timeout=1)
            self.assertEqual(json.loads((run / 'stages.json').read_text())[0]['returncode'], 124)

    def test_server_guard_refuses_controller_even_with_opt_in(self):
        from cloud.execution import require_build_host
        env = {'MC_SERVER_BUILD': 'mc38',
               'MC_SERVER_RUN_ROOT': '/data/minecraft-server/runs/202611270001'}
        with patch.dict(os.environ, env, clear=True), patch('socket.getfqdn', return_value='WolfeHKServer'):
            with self.assertRaisesRegex(RuntimeError, 'MC38'):
                require_build_host(Path(env['MC_SERVER_RUN_ROOT']) / 'source')

    def test_server_guard_accepts_only_target_run_paths(self):
        from cloud.execution import require_build_host
        run = Path('/data/minecraft-server/runs/202611270001')
        env = {'MC_SERVER_BUILD': 'mc38', 'MC_SERVER_RUN_ROOT': str(run)}
        with patch.dict(os.environ, env, clear=True), patch('socket.getfqdn', return_value='ser263687748747.local'):
            self.assertEqual(require_build_host(run / 'source'), 'mc38')
            self.assertEqual(require_build_host(run / 'source/build/repro/checkout-1'), 'mc38')
            for bad in (Path('/home/hermes/repo'), Path('/data/minecraft-server/source')):
                with self.assertRaises(RuntimeError):
                    require_build_host(bad)
        self.assertNotIn('GITHUB_ACTIONS', env)

    def test_server_guard_refuses_old_host_and_environment_redirection(self):
        from cloud.execution import require_build_host
        run = Path('/data/minecraft-server/runs/20261129011302')
        env = {
            'MC_SERVER_BUILD': 'mc38',
            'MC_SERVER_LABEL': 'mc38',
            'MC_SERVER_HOST': 'ser682912149861.local',
            'MC_SERVER_ROOT': '/data/minecraft-server',
            'MC_SERVER_RUN_ROOT': str(run),
        }
        with patch.dict(os.environ, env, clear=True), patch('socket.getfqdn', return_value='ser682912149861.local'):
            with self.assertRaises(RuntimeError):
                require_build_host(run / 'source')

    def test_archive_digest_is_checked_before_unpack(self):
        from cloud.server_build import verify_input
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'input.tar.gz'
            archive.write_bytes(b'wrong bytes')
            with self.assertRaisesRegex(ValueError, 'digest'):
                verify_input(archive, '0' * 64)


if __name__ == '__main__':
    unittest.main()
