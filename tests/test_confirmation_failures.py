"""Read failures after a CAS cannot silently disarm confirmation ownership."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
import json,subprocess,tempfile,unittest


class ConfirmationFailureTests(unittest.TestCase):
    def pending(self,build,start):
        (build/'publication-result.json').write_text(json.dumps({'commit':'c'*40,
            'base_publication':'b'*40,'tag':'public-state-456','cas_started_at':start.isoformat()}))

    def checks(self):
        return {'total_count':1,'check_runs':[{'name':'Cloudflare Pages','head_sha':'c'*40,
            'app':{'slug':'cloudflare-workers-and-pages'},'status':'completed','conclusion':'success'}]}

    def test_transient_ref_failure_recovers_without_leaving_confirmation(self):
        from cloud.publication_window import confirm
        start=datetime(2026,11,25,tzinfo=timezone.utc);clock=[start];delays=[]
        with tempfile.TemporaryDirectory()as folder:
            build=Path(folder);self.pending(build,start)
            def delay(seconds):delays.append(seconds);clock[0]+=timedelta(seconds=seconds)
            with patch('cloud.publication_window.current_ref',side_effect=[OSError('read failed'),'c'*40]),\
                 patch('cloud.publication_window.api',return_value=self.checks()),\
                 patch('cloud.publication_window.finalize',return_value={'publication_commit':'c'*40}),\
                 patch('cloud.publication_window.rollback_ref')as rollback:
                result=confirm('owner/repo',build,now=lambda:clock[0],sleep=delay)
            self.assertEqual(result['publication_commit'],'c'*40)
            self.assertTrue(delays);rollback.assert_not_called()

    def test_ref_check_completeness_and_finalizer_read_failure_retain_the_deadline(self):
        from cloud.publication_window import confirm
        for failure in ('ref','checks','finalize'):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory()as folder:
                start=datetime(2026,11,25,tzinfo=timezone.utc);clock=[start];build=Path(folder)
                self.pending(build,start);calls=[]
                def delay(seconds):clock[0]+=timedelta(seconds=seconds)
                def ref_read(*args):
                    if failure=='ref':raise OSError('read failed')
                    return 'c'*40
                checks={'total_count':2,'check_runs':[]}if failure=='checks'else self.checks()
                with patch('cloud.publication_window.current_ref',side_effect=ref_read),\
                     patch('cloud.publication_window.api',return_value=checks),\
                     patch('cloud.publication_window.finalize',side_effect=subprocess.CalledProcessError(1,['gh','api'])),\
                     patch('cloud.publication_window.rollback_ref',side_effect=lambda *a:calls.append(a)or 'b'*40):
                    with self.assertRaises(ValueError):
                        confirm('owner/repo',build,now=lambda:clock[0],sleep=delay)
                self.assertEqual(clock[0],start+timedelta(seconds=900))
                self.assertEqual(calls,[(build.parent,'c'*40,'b'*40)])
                self.assertEqual(json.loads((build/'publication-failure.json').read_text())['rollback_commit'],'b'*40)

    def test_ambiguous_push_or_post_push_read_cannot_skip_confirmation(self):
        from cloud.publish_branch import push_and_confirm
        for failure in ('write','read'):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory()as folder:
                build=Path(folder);calls=[]
                def write():
                    calls.append('write')
                    if failure=='write':raise subprocess.CalledProcessError(1,['git','push'])
                def read():
                    calls.append('read')
                    if failure=='read':raise OSError('ls-remote failed after successful CAS')
                def confirm(repo,path):
                    calls.append('confirm');return {'publication_commit':'c'*40}
                with patch('cloud.publication_window.confirm',side_effect=confirm):
                    result=push_and_confirm('owner/repo',build,write,read)
                self.assertEqual(result['publication_commit'],'c'*40)
                self.assertEqual(calls[-1],'confirm')
                self.assertEqual(calls.count('confirm'),1)

    def test_publisher_arms_confirmation_at_the_cas_boundary(self):
        import ast
        root=Path(__file__).resolve().parents[1]
        tree=ast.parse((root/'cloud/publish_branch.py').read_text())
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='main')
        self.assertTrue(any(isinstance(n,ast.Call)and isinstance(n.func,ast.Name)
                            and n.func.id=='push_and_confirm'for n in ast.walk(main)))

    def test_lost_promotion_acknowledgement_does_not_rollback_durable_ready(self):
        from cloud.publication_window import confirm
        start=datetime(2026,11,25,tzinfo=timezone.utc);clock=[start]
        with tempfile.TemporaryDirectory()as folder:
            build=Path(folder);self.pending(build,start)
            (build/'ready.json').write_text('{}')  # Local existence is never trusted.
            def delay(seconds):clock[0]+=timedelta(seconds=seconds)
            with patch('cloud.publication_window.current_ref',return_value='c'*40),\
                 patch('cloud.publication_window.api',return_value=self.checks()),\
                 patch('cloud.publication_window.finalize',side_effect=[
                     subprocess.CalledProcessError(1,['gh','api']),{'publication_commit':'c'*40}]),\
                 patch('cloud.publication_window.rollback_ref')as rollback:
                result=confirm('owner/repo',build,now=lambda:clock[0],sleep=delay)
            self.assertEqual(result['publication_commit'],'c'*40)
            rollback.assert_not_called()

    def test_deadline_checks_existing_remote_attestation_before_rollback(self):
        from cloud.publication_window import confirm
        start=datetime(2026,11,25,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory()as folder:
            build=Path(folder);self.pending(build,start)
            with patch('cloud.publication_window.current_ref',return_value='c'*40),\
                 patch('cloud.publication_window.completed_publication',return_value={'publication_commit':'c'*40}),\
                 patch('cloud.publication_window.rollback_ref')as rollback:
                result=confirm('owner/repo',build,now=lambda:start+timedelta(seconds=900))
            self.assertEqual(result['publication_commit'],'c'*40)
            rollback.assert_not_called()

    def test_lost_ref_read_cannot_undo_an_already_durable_ready_release(self):
        from cloud.publication_window import confirm
        start=datetime(2026,11,25,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory()as folder:
            build=Path(folder);self.pending(build,start)
            with patch('cloud.publication_window.current_ref',side_effect=OSError('ref API unavailable')),\
                 patch('cloud.publication_window.completed_publication',return_value={'publication_commit':'c'*40}),\
                 patch('cloud.publication_window.rollback_ref',return_value='b'*40)as rollback:
                result=confirm('owner/repo',build,now=lambda:start+timedelta(seconds=900))
            self.assertEqual(result['publication_commit'],'c'*40)
            rollback.assert_not_called()


if __name__=='__main__':unittest.main()
