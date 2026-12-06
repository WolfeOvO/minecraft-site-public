"""A local install must reject loss/corruption before changing current."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class ServerCandidateTests(unittest.TestCase):
    def test_current_route_loss_is_a_failed_compatibility_audit(self):
        from cloud.server_candidate import compare_routes
        previous = {'mc': {'index.html': 'a', 'download/old/index.html': 'b', 'assets/a.css': 'c'},
                    'game': {'index.html': 'd'}, 'svdl': {'index.html': 'e'}}
        candidate = {site: dict(files) for site, files in previous.items()}
        del candidate['mc']['download/old/index.html']
        report = compare_routes(previous, candidate)
        self.assertFalse(report['success'])
        self.assertEqual(report['missing_html'], {'mc': ['download/old/index.html'], 'game': [], 'svdl': []})

    def test_candidate_digest_corruption_does_not_change_current(self):
        from cloud.server_candidate import verify_candidate, promote_candidate
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            candidate = root / 'candidate'
            site = candidate / 'sites/mc'
            site.mkdir(parents=True)
            (site / 'index.html').write_bytes(b'actual')
            (candidate / 'publication.json').write_text(json.dumps({
                'schema': 1, 'contract_version': 2, 'producer_commit': 'a' * 40,
                'producer_run': '1', 'catalog_revision': 'c' * 64,
                'base_publication': 'b' * 40,
                'sites': {'mc': {'index.html': hashlib.sha256(b'expected').hexdigest()}}}))
            publication = root / 'publication'
            publication.mkdir()
            old = root / 'old'
            old.mkdir()
            (publication / 'current').symlink_to(old)
            with self.assertRaises(ValueError):
                verify_candidate(candidate)
            with self.assertRaises(ValueError):
                promote_candidate(candidate, publication)
            self.assertEqual((publication / 'current').resolve(), old)

    def test_self_asserted_transaction_hash_cannot_authorize_promotion(self):
        from cloud.server_candidate import promote_candidate
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            candidate = root / 'candidate'
            site = candidate / 'sites/mc'
            site.mkdir(parents=True)
            (site / 'index.html').write_bytes(b'actual')
            (candidate / 'publication.json').write_text(json.dumps({
                'schema': 1, 'contract_version': 2, 'producer_commit': 'a' * 40,
                'producer_run': '1', 'catalog_revision': 'c' * 64,
                'base_publication': 'b' * 40,
                'sites': {'mc': {'index.html': hashlib.sha256(b'actual').hexdigest()}},
                'transaction_sha256': 'b' * 64, 'compatibility': {'success': True}}))
            publication = root / 'publication'
            publication.mkdir()
            old = root / 'old'
            old.mkdir()
            (publication / 'current').symlink_to(old)
            with self.assertRaises(ValueError):
                promote_candidate(candidate, publication)
            self.assertEqual((publication / 'current').resolve(), old)

    def test_single_site_manifest_is_not_a_complete_candidate(self):
        from cloud.server_candidate import verify_candidate
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            candidate = Path(folder)
            site = candidate / 'sites/mc'
            site.mkdir(parents=True)
            (site / 'index.html').write_bytes(b'actual')
            (candidate / 'publication.json').write_text(json.dumps({
                'schema': 1, 'contract_version': 2, 'producer_commit': 'a' * 40,
                'producer_run': '1', 'catalog_revision': 'c' * 64,
                'base_publication': 'b' * 40,
                'sites': {'mc': {'index.html': hashlib.sha256(b'actual').hexdigest()}},
            }))
            with self.assertRaises(ValueError):
                verify_candidate(candidate)


    def test_stale_previous_manifest_cannot_replace_current_release(self):
        from cloud.server_candidate import compare_routes, promote_candidate
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            candidate = root / 'candidate'
            build = root / 'build'
            build.mkdir()
            (build / 'transaction.json').write_bytes(b'transaction')
            files = {'index.html': hashlib.sha256(b'actual').hexdigest()}
            sites = {site: dict(files) for site in ('mc', 'game', 'svdl')}
            for site in sites:
                site_dir = candidate / 'sites' / site
                site_dir.mkdir(parents=True)
                (site_dir / 'index.html').write_bytes(b'actual')
            prior = root / 'prior.json'
            # A publication-ref commit identifies the static branch, while
            # producer_commit identifies its builder; they are not the same SHA.
            prior.write_text(json.dumps({
                'schema': 1, 'contract_version': 2, 'producer_commit': 'e' * 40,
                'producer_run': '99', 'catalog_revision': 'f' * 64,
                'base_publication': 'd' * 40, 'sites': sites}))
            tx = {'sites': sites, 'commit': 'a' * 40, 'run_id': '123',
                  'base_publication': 'b' * 40, 'catalog_revision': 'c' * 64}
            document = {'schema': 1, 'contract_version': 2,
                        'producer_commit': tx['commit'], 'producer_run': tx['run_id'],
                        'base_publication': tx['base_publication'], 'catalog_revision': tx['catalog_revision'],
                        'sites': sites, 'transaction_sha256': hashlib.sha256(b'transaction').hexdigest(),
                        'previous_manifest_sha256': hashlib.sha256(prior.read_bytes()).hexdigest(),
                        'compatibility': compare_routes(sites, sites)}
            (candidate / 'publication.json').write_text(json.dumps(document))
            publication = root / 'publication'
            publication.mkdir()
            newer = root / 'newer'
            newer.mkdir()
            newer_sites = {site: dict(paths) for site, paths in sites.items()}
            newer_sites['mc']['new-route/index.html'] = 'd' * 64
            (newer / 'publication.json').write_text(json.dumps({'sites': newer_sites}))
            (publication / 'current').symlink_to(newer)
            with patch('cloud.catalog_contract.require_transaction', return_value=tx):
                with self.assertRaises(ValueError):
                    promote_candidate(candidate, publication, build=build, previous=prior)
            self.assertEqual((publication / 'current').resolve(), newer)
            for site in sites:
                site_dir = newer / 'sites' / site
                site_dir.mkdir(parents=True)
                (site_dir / 'index.html').write_bytes(b'actual')
            (newer / 'publication.json').write_bytes(prior.read_bytes())
            with patch('cloud.catalog_contract.require_transaction', return_value=tx):
                target = promote_candidate(candidate, publication, build=build, previous=prior)
            self.assertEqual((publication / 'current').resolve(), target)
            self.assertEqual((publication / 'previous').resolve(), newer)
            # Optional same-filesystem staging must retain the exact contents
            # and permissions while avoiding another complete tree copy.
            (publication / 'current').unlink()
            (publication / 'current').symlink_to(newer)
            with patch('cloud.catalog_contract.require_transaction', return_value=tx):
                target = promote_candidate(candidate, publication, build=build, previous=prior,
                                           hardlink=True)
            self.assertEqual((publication / 'current').resolve(), target)
            self.assertEqual((target / 'sites/mc/index.html').read_bytes(), b'actual')


if __name__ == '__main__':
    unittest.main()
