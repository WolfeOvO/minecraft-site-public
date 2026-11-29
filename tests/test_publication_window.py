"""The cutover cannot advance after its window or stay unconfirmed forever."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
import json,tempfile,unittest


class PublicationWindowTests(unittest.TestCase):
    def test_expired_forward_deadline_is_rejected_before_cas(self):
        from cloud.publication_window import require_forward_window
        now=datetime(2026,11,25,tzinfo=timezone.utc)
        require_forward_window({'CATALOG_LATEST_CAS':(now+timedelta(seconds=1)).isoformat()},now=now)
        with self.assertRaises(ValueError):
            require_forward_window({'CATALOG_LATEST_CAS':now.isoformat()},now=now)
        with self.assertRaises(ValueError):require_forward_window({'CATALOG_LATEST_CAS':'invalid'},now=now)
        with self.assertRaises(ValueError):require_forward_window({'CATALOG_LATEST_CAS':'2026-11-25T00:00:00'},now=now)
        require_forward_window({},now=now)  # ordinary non-cutover writers retain their contract

    def test_pending_publication_times_out_into_exact_whole_ref_rollback(self):
        from cloud.publication_window import confirm
        now=datetime(2026,11,25,tzinfo=timezone.utc);calls=[]
        with tempfile.TemporaryDirectory() as folder:
            build=Path(folder)
            (build/'publication-result.json').write_text(json.dumps({'commit':'c'*40,'base_publication':'b'*40,
                'tag':'public-state-456','cas_started_at':(now-timedelta(seconds=900)).isoformat()}))
            with patch('cloud.publication_window.current_ref',return_value='c'*40),\
                 patch('cloud.publication_window.rollback_ref',side_effect=lambda *a:calls.append(a)or 'b'*40),\
                 patch('cloud.publication_window.finalize')as finalize:
                with self.assertRaises(ValueError):confirm('owner/repo',build,now=lambda:now)
            self.assertEqual(calls,[(build.parent,'c'*40,'b'*40)])
            finalize.assert_not_called()
            receipt=json.loads((build/'publication-failure.json').read_text())
            self.assertEqual(receipt['rollback_commit'],'b'*40)
            self.assertFalse((build/'ready.json').exists())

    def test_confirmation_never_rolls_back_another_writer(self):
        from cloud.publication_window import confirm
        now=datetime(2026,11,25,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            build=Path(folder)
            (build/'publication-result.json').write_text(json.dumps({'commit':'c'*40,'base_publication':'b'*40,
                'tag':'public-state-456','cas_started_at':now.isoformat()}))
            with patch('cloud.publication_window.current_ref',return_value='d'*40),\
                 patch('cloud.publication_window.rollback_ref')as rollback:
                with self.assertRaises(ValueError):confirm('owner/repo',build,now=lambda:now)
            rollback.assert_not_called()

    def test_exact_completed_check_runs_real_finalizer_entrypoint(self):
        from cloud.publication_window import confirm
        now=datetime(2026,11,25,tzinfo=timezone.utc)
        checks={'total_count':1,'check_runs':[{'name':'Cloudflare Pages','head_sha':'c'*40,
            'app':{'slug':'cloudflare-workers-and-pages'},'status':'completed','conclusion':'success'}]}
        with tempfile.TemporaryDirectory() as folder:
            build=Path(folder)
            (build/'publication-result.json').write_text(json.dumps({'commit':'c'*40,'base_publication':'b'*40,
                'tag':'public-state-456','cas_started_at':now.isoformat()}))
            with patch('cloud.publication_window.current_ref',return_value='c'*40),\
                 patch('cloud.publication_window.api',return_value=checks),\
                 patch('cloud.publication_window.finalize',return_value={'publication_commit':'c'*40})as finalizer:
                result=confirm('owner/repo',build,now=lambda:now)
            self.assertEqual(result['publication_commit'],'c'*40)
            finalizer.assert_called_once_with('public-state-456',build)

    def test_transient_check_api_failure_does_not_disable_confirmation_timeout(self):
        from cloud.publication_window import confirm
        import subprocess
        start=datetime(2026,11,25,tzinfo=timezone.utc);clock=[start];rollbacks=[]
        with tempfile.TemporaryDirectory() as folder:
            build=Path(folder)
            (build/'publication-result.json').write_text(json.dumps({'commit':'c'*40,'base_publication':'b'*40,
                'tag':'public-state-456','cas_started_at':start.isoformat()}))
            def delay(seconds):clock[0]+=timedelta(seconds=seconds)
            with patch('cloud.publication_window.current_ref',return_value='c'*40),\
                 patch('cloud.publication_window.api',side_effect=subprocess.CalledProcessError(1,['gh','api'])),\
                 patch('cloud.publication_window.rollback_ref',side_effect=lambda *a:rollbacks.append(a)or 'b'*40):
                with self.assertRaises(ValueError):confirm('owner/repo',build,now=lambda:clock[0],sleep=delay)
            self.assertEqual(rollbacks,[(build.parent,'c'*40,'b'*40)])
            self.assertEqual(clock[0],start+timedelta(seconds=900))


if __name__=='__main__':unittest.main()
