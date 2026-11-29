"""Ready means both targets read back the exact publication, not merely a push."""
from copy import deepcopy
from pathlib import Path
import json,subprocess,tempfile,unittest
from unittest.mock import patch


class PublicationReadinessTests(unittest.TestCase):
    def test_shared_relay_probe_uses_public_siblings_not_a_gate_cookie(self):
        from cloud.finalize_publication import relay_state
        class Response:
            status=200
            headers={'X-MC-Hosting':'github-readonly-relay','X-MC-Publication':'c'*40}
            def __enter__(self):return self
            def __exit__(self,*args):return False
        requested=[]
        class Opener:
            def open(self,request,timeout):
                requested.append(request.full_url)
                return Response()
        with patch('urllib.request.build_opener',return_value=Opener()):result=relay_state()
        self.assertEqual(requested,['https://game.wolfeovo.top/','https://svdl.wolfeovo.top/'])
        self.assertEqual(result['commit'],'c'*40)
        self.assertEqual(len(result['probes']),2)

    def receipt(self):
        commit='c'*40
        return {'commit':commit,'checks':{'total_count':1,'check_runs':[{
            'id':123,'name':'Cloudflare Pages','head_sha':commit,
            'status':'completed','conclusion':'success',
            'app':{'slug':'cloudflare-workers-and-pages'},
            'details_url':'https://dash.cloudflare.com/deployment/exact'}]},
            'relay':{'status':200,'hosting':'github-readonly-relay','commit':commit}}

    def verify(self,row):
        from cloud.finalize_publication import verify_targets
        return verify_targets(row['commit'],row['checks'],row['relay'])

    def test_ready_requires_exact_successful_pages_and_relay_commits(self):
        result=self.verify(self.receipt())
        self.assertEqual(result['pages']['publication_commit'],'c'*40)
        self.assertEqual(result['pages']['check_run_id'],123)
        self.assertEqual(result['relay']['publication_commit'],'c'*40)

    def test_foreign_check_cannot_attest_this_publication(self):
        row=self.receipt();row['checks']['check_runs'][0]['head_sha']='d'*40
        with self.assertRaises(ValueError):self.verify(row)

    def test_pending_failed_or_spoofed_pages_check_cannot_mark_ready(self):
        for change in ({'status':'in_progress','conclusion':None},
                       {'conclusion':'failure'}, {'app':{'slug':'other-app'}}):
            row=self.receipt();row['checks']['check_runs'][0].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):self.verify(row)

    def test_relay_redirect_foreign_commit_or_other_backend_is_not_ready(self):
        for change in ({'status':302},{'commit':'d'*40},{'hosting':'other-backend'}):
            row=self.receipt();row['relay'].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):self.verify(row)

    def test_ambiguous_or_truncated_check_list_is_not_ready(self):
        for mutate in ('duplicate','truncated'):
            row=self.receipt()
            if mutate=='duplicate':
                row['checks']['check_runs'].append(deepcopy(row['checks']['check_runs'][0]))
                row['checks']['total_count']=2
            else:row['checks']['total_count']=2
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):self.verify(row)

    def test_rollback_is_a_real_compare_and_swap_and_never_overwrites_a_newer_writer(self):
        from cloud.finalize_publication import rollback_ref
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);work=root/'work';remote=root/'remote.git'
            subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
            subprocess.run(['git','init','-q',str(work)],check=True)
            def git(*args):
                return subprocess.check_output(['git',*args],cwd=work,text=True).strip()
            git('config','user.name','fixture');git('config','user.email','fixture@example.test')
            git('remote','add','origin',str(remote))
            def commit(body):
                (work/'publication.json').write_text(json.dumps({'fixture':body}))
                git('add','publication.json');git('commit','-qm',body)
                return git('rev-parse','HEAD')
            base=commit('base');candidate=commit('candidate')
            git('push','-q','origin',candidate+':refs/heads/pages-release')
            rollback_ref(work,candidate,base)
            self.assertEqual(git('ls-remote','origin','refs/heads/pages-release').split()[0],base)
            other=commit('other')
            git('push','-q','origin',other+':refs/heads/pages-release')
            with self.assertRaises(ValueError):rollback_ref(work,candidate,base)
            self.assertEqual(git('ls-remote','origin','refs/heads/pages-release').split()[0],other)

    def test_failed_deployment_invokes_rollback_and_cannot_create_ready(self):
        from cloud.finalize_publication import confirm_or_rollback
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);row=self.receipt();row['checks']['check_runs'][0]['conclusion']='failure'
            calls=[]
            def rollback():calls.append('whole-publication');return 'b'*40
            with self.assertRaises(ValueError):
                confirm_or_rollback(row['commit'],row['checks'],row['relay'],root,rollback)
            self.assertEqual(calls,['whole-publication'])
            self.assertEqual(json.loads((root/'publication-failure.json').read_text())['phase'],
                             'publication-ref-restored-deployment-readback-required')
            self.assertFalse((root/'ready.json').exists())

    def test_pending_deployment_does_not_start_rollback(self):
        from cloud.finalize_publication import confirm_or_rollback
        with tempfile.TemporaryDirectory() as folder:
            row=self.receipt();row['checks']['check_runs'][0].update(status='in_progress',conclusion=None)
            with self.assertRaises(ValueError):
                confirm_or_rollback(row['commit'],row['checks'],row['relay'],Path(folder),
                                    lambda:self.fail('Pending check must not rollback'))
            self.assertFalse((Path(folder)/'publication-failure.json').exists())

    def test_failed_rollback_leaves_an_explicit_unresolved_receipt(self):
        from cloud.finalize_publication import confirm_or_rollback
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);row=self.receipt();row['checks']['check_runs'][0]['conclusion']='failure'
            def failed():raise ValueError('Publication changed')
            with self.assertRaises(ValueError):
                confirm_or_rollback(row['commit'],row['checks'],row['relay'],root,failed)
            receipt=json.loads((root/'publication-failure.json').read_text())
            self.assertEqual(receipt['phase'],'rollback-failed-manual-recovery-required')
            self.assertFalse(receipt['ready_written'])

    def test_authentication_required_for_relay_does_not_rollback_a_successful_deployment(self):
        from cloud.finalize_publication import confirm_or_rollback
        with tempfile.TemporaryDirectory() as folder:
            row=self.receipt();row['relay']={'status':302}
            calls=[]
            with self.assertRaises(ValueError):
                confirm_or_rollback(row['commit'],row['checks'],row['relay'],Path(folder),
                                    lambda:calls.append('rollback'))
            self.assertEqual(calls,[])
            self.assertFalse((Path(folder)/'ready.json').exists())

    def test_shallow_finalizer_fetches_the_exact_rollback_commit(self):
        from cloud.finalize_publication import rollback_ref
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);remote=root/'remote.git';work=root/'writer'
            subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
            subprocess.run(['git','init','-q',str(work)],check=True)
            def git(*args):
                return subprocess.check_output(['git',*args],cwd=work,text=True).strip()
            git('config','user.name','fixture');git('config','user.email','fixture@example.test')
            git('remote','add','origin',str(remote))
            base=''
            for name in ('base','candidate'):
                (work/'publication.json').write_text(name);git('add','publication.json');git('commit','-qm',name)
                if name=='base':base=git('rev-parse','HEAD')
            candidate=git('rev-parse','HEAD');git('push','-q','origin','HEAD:refs/heads/pages-release')
            clone=root/'finalizer'
            subprocess.run(['git','clone','-q','--depth=1','--branch','pages-release',remote.as_uri(),str(clone)],check=True)
            missing=subprocess.run(['git','cat-file','-e',base],cwd=clone,capture_output=True)
            self.assertNotEqual(missing.returncode,0)
            rollback_ref(clone,candidate,base)
            actual=subprocess.check_output(['git','ls-remote','origin','refs/heads/pages-release'],cwd=clone,text=True)
            self.assertEqual(actual.split()[0],base)


if __name__=='__main__':unittest.main()
