"""HK-A stage timeouts must kill detached descendants before unlocking."""
from pathlib import Path
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


class ServerStageTests(unittest.TestCase):
    def test_metrics_use_process_group_when_child_has_no_memory_controller(self):
        from cloud.server_stage import _sample_group
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            group = root/'mc-stage-test'
            group.mkdir()
            (group/'cgroup.procs').write_text('')
            (root/'memory.peak').write_text('1048576')
            (root/'memory.swap.peak').write_text('0')
            result = {}
            _sample_group(group,result)
            self.assertIsNone(result['cgroup_memory_peak_bytes'])
            self.assertEqual(result['parent_memory_peak_bytes'],1048576)
            self.assertEqual(result['parent_swap_peak_bytes'],0)
    def test_preflight_rejects_unwritable_delegation(self):
        from cloud.server_stage import require_delegation
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'cgroup.procs').touch()
            (root / 'cgroup.kill').touch()
            with patch('cloud.server_stage.delegated_cgroup', return_value=root):
                with patch('cloud.server_stage.new_stage_group', side_effect=RuntimeError('no delegation')) as create:
                    with self.assertRaisesRegex(RuntimeError, 'no delegation'):
                        require_delegation()
                    create.assert_called_once_with(root)

    def test_missing_delegation_fails_before_starting_process(self):
        from cloud.server_stage import run_stage
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'executed'
            command = [sys.executable, '-c', f'from pathlib import Path; Path({str(marker)!r}).touch()']
            with self.assertRaises(RuntimeError):
                run_stage(command, cwd=folder, env=os.environ.copy(), timeout=2,
                          cgroup_root=Path(folder))
            self.assertFalse(marker.exists())

    @unittest.skipUnless(os.environ.get('MC_CGROUP_INTEGRATION') == '1', 'requires delegated cgroup v2')
    def test_timeout_kills_detached_grandchild(self):
        from cloud.server_stage import run_stage
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as folder:
            ready = Path(folder) / 'ready'
            marker = Path(folder) / 'escaped'
            child = (f'from pathlib import Path; import time; Path({str(ready)!r}).touch(); '
                     f'time.sleep(2); Path({str(marker)!r}).touch()')
            parent = ('import subprocess,sys,time; '
                      f'subprocess.Popen([sys.executable,"-c",{child!r}], start_new_session=True); '
                      'time.sleep(15)')
            code = run_stage([sys.executable, '-c', parent], cwd=folder,
                             env=os.environ.copy(), timeout=1)
            self.assertEqual(code, 124)
            self.assertTrue(ready.exists(), 'detached child did not start')
            time.sleep(2.5)
            self.assertFalse(marker.exists(), 'detached grandchild survived stage timeout')


if __name__ == '__main__':
    unittest.main()
