import importlib
import unittest
from cloud.catalog_contract import REQUIRED_AUDITS


class PublicStateSelectionTests(unittest.TestCase):
    def release(self, tag, published):
        return {'tag_name': tag, 'draft': False, 'published_at': published,
                'assets': [{'name': n, 'state': 'uploaded', 'digest': 'sha256:' + c * 64}
                           for n, c in [('source-state.tar.gz', 'a'), ('live.tar.gz', 'b'),
                                        ('transaction.json', 'c'), ('verification.json', 'd'),
                                        ('catalog-state.tar.gz','e'),('catalog-manifest.json','f'),
                                        ('manifest.json','1'),('auxiliary.tar.gz','2'),('ready.json','3')]
                           +[(n,'4') for n in REQUIRED_AUDITS]]}

    def ready(self,row):
        from cloud.select_state import REQUIRED_ASSETS
        return {'contract_version':2,'success':True,'tag':row['tag_name'],'commit':'a'*40,
                'run_id':'123','catalog_revision':'b'*64,'publication_commit':'c'*40,
                'targets':{name:{'success':True,'publication_commit':'c'*40} for name in ('pages','relay')},
                'assets':{a['name']:a['digest'].removeprefix('sha256:')
                          for a in row['assets'] if a['name'] in REQUIRED_ASSETS}}

    def test_latest_public_state_never_selects_legacy_private_cloud_state(self):
        module = importlib.import_module('cloud.select_state')
        self.assertTrue(hasattr(module, 'select_rows'), 'public state selection seam missing')
        rows = [self.release('cloud-state-older-policy', '2030-01-03'),
                self.release('public-state-current', '2030-01-02')]
        chosen = module.select_rows(rows,self.ready)
        self.assertEqual(chosen['state_tag'], 'public-state-current')
        self.assertEqual(chosen['state_sha256'], 'a' * 64)

    def test_partial_new_release_cannot_replace_complete_public_state(self):
        module = importlib.import_module('cloud.select_state')
        self.assertTrue(hasattr(module, 'select_rows'), 'public state selection seam missing')
        incomplete = self.release('public-state-incomplete', '2030-01-03')
        incomplete['assets'].pop()
        complete = self.release('public-state-complete', '2030-01-02')
        self.assertEqual(module.select_rows([incomplete, complete],self.ready)['state_tag'], 'public-state-complete')

    def test_empty_selection_is_blocked_not_old_bootstrap(self):
        module = importlib.import_module('cloud.select_state')
        self.assertTrue(hasattr(module, 'select_rows'), 'public state selection seam missing')
        with self.assertRaises(ValueError):module.select_rows([])

    def test_sibling_archive_digest_is_carried_with_the_selected_transaction(self):
        module = importlib.import_module('cloud.select_state')
        release = self.release('public-state-complete','2030-01-03')
        chosen = module.select_rows([release],self.ready)
        self.assertEqual(chosen.get('auxiliary_sha256'),'2'*64)

    def test_foreign_ready_receipt_is_rejected(self):
        module=importlib.import_module('cloud.select_state')
        release=self.release('public-state-current','2030-01-03')
        ready=self.ready(release);ready['assets']['source-state.tar.gz']='0'*64
        with self.assertRaises(ValueError):module.select_rows([release],lambda row:ready)

    def test_uploaded_v1_release_without_ready_never_becomes_source(self):
        module=importlib.import_module('cloud.select_state')
        release=self.release('public-state-current','2030-01-03')
        release['assets']=[a for a in release['assets'] if a['name']!='ready.json']
        with self.assertRaises(ValueError):module.select_rows([release],self.ready)

    def test_ready_without_both_exact_deployment_attestations_is_rejected(self):
        module=importlib.import_module('cloud.select_state')
        release=self.release('public-state-current','2030-01-03')
        ready=self.ready(release);ready.pop('targets',None)
        with self.assertRaises(ValueError):module.select_rows([release],lambda row:ready)

    def test_ready_cannot_claim_a_foreign_producer_transaction(self):
        from cloud.select_state import verify_producer
        ready=self.ready(self.release('public-state-current','2030-01-03'))
        tx={'contract_version':2,'success':True,'commit':ready['commit'],'run_id':ready['run_id'],
            'catalog_revision':ready['catalog_revision'],'source_state_sha256':'a'*64,
            'publication_sha256':'b'*64,'catalog_state_sha256':'e'*64,'auxiliary_sha256':'2'*64}
        verify_producer(ready,tx)
        for field,value in (('commit','0'*40),('run_id','999'),('catalog_revision','0'*64),
                            ('source_state_sha256','0'*64),('contract_version',1)):
            foreign={**tx,field:value}
            with self.subTest(field=field),self.assertRaises(ValueError):verify_producer(ready,foreign)


if __name__ == '__main__':
    unittest.main()
