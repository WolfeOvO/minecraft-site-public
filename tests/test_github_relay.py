"""Disposable metadata fixtures for a read-only GitHub-backed backup relay."""
import importlib.util
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class GithubRelayTests(unittest.TestCase):
    def api(self):
        path = ROOT/'services/github_relay/server.py'
        self.assertTrue(path.exists(), 'read-only stateless backup relay missing')
        spec = importlib.util.spec_from_file_location('github_relay_test', path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_literal_routes_cannot_escape_sealed_site_or_expose_controls(self):
        api = self.api()
        files = {'index.html': 'a' * 64,
                 'download/ios/26-x/26-60/index.html': 'b' * 64,
                 'resources/forge/1.20.1/index.html': 'c' * 64}
        self.assertEqual(api.resolve('/', files), ('index.html', None))
        self.assertEqual(api.resolve('/resources/forge/1.20.1/', files),
                         ('resources/forge/1.20.1/index.html', None))
        self.assertEqual(api.resolve('/download/ios/26-x/26-60', files),
                         (None, '/download/ios/26-x/26-60/'))
        for path in ('/../../private', '/%2e%2e/private', '/_worker.js', '/.git/config', '/missing'):
            self.assertEqual(api.resolve(path, files), (None, None))

    def test_remote_file_must_match_publication_sha256(self):
        api = self.api()
        self.assertEqual(api.checked_body(b'actual', hashlib.sha256(b'actual').hexdigest()), b'actual')
        with self.assertRaises(ValueError):
            api.checked_body(b'changed', 'a' * 64)

    def test_private_token_reader_does_not_require_a_static_checkout(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'hosts.yml'
            path.write_text('github.com:\n    oauth_token: synthetic-test-only\n')
            self.assertEqual(api.read_token(path), 'synthetic-test-only')

    def test_sibling_site_is_bound_to_an_explicit_host_and_file_namespace(self):
        api = self.api()
        self.assertEqual(api.site_for_host('game.wolfeovo.top'), 'game')
        self.assertEqual(api.site_for_host('svdl.wolfeovo.top'), 'svdl')
        self.assertEqual(api.site_for_host('mc.wolfe.tw.kg'), 'mc')
        self.assertIsNone(api.site_for_host('unknown.wolfeovo.top'))
        body = b'actual game output'
        state = {'commit': 'a' * 40, 'files': {'index.html': hashlib.sha256(body).hexdigest()}, 'site': 'game'}
        with patch.object(api, 'remote', return_value=body) as remote:
            self.assertEqual(api.content(state, 'index.html'), body)
        self.assertIn('/sites/game/index.html', remote.call_args.args[0])

    def test_local_publication_reads_verified_server_tree(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            body = b'local output'
            site = root / 'sites/mc'
            site.mkdir(parents=True)
            (site / 'index.html').write_bytes(body)
            (root / 'publication.json').write_text(
                '{"schema":1,"producer_commit":"' + 'a' * 40 + '",'
                '"sites":{"mc":{"index.html":"' + hashlib.sha256(body).hexdigest() + '"}}}')
            setattr(api, 'LOCAL_ROOT', root)
            setattr(api, '_state', None)
            state = api.publication('mc')
            self.assertEqual(api.content(state, 'index.html'), body)
            self.assertEqual(state['commit'], 'a' * 40)
            setattr(api, 'LOCAL_ROOT', None)
            setattr(api, '_state', None)

    def test_local_request_pins_immutable_release_across_pointer_swap(self):
        import json
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / 'first', root / 'second'
            for release, body, commit in ((first, b'first release', 'a' * 40),
                                          (second, b'second release', 'b' * 40)):
                (release / 'sites/mc').mkdir(parents=True)
                (release / 'sites/mc/index.html').write_bytes(body)
                (release / 'publication.json').write_text(json.dumps({
                    'schema': 1, 'producer_commit': commit,
                    'sites': {'mc': {'index.html': hashlib.sha256(body).hexdigest()}}}))
            current = root / 'current'
            current.symlink_to(first)
            setattr(api, 'LOCAL_ROOT', current)
            state = api.publication('mc')
            replacement = root / '.next'
            replacement.symlink_to(second)
            replacement.replace(current)
            self.assertEqual(api.content(state, 'index.html'), b'first release')
            self.assertEqual(api.publication('mc')['commit'], 'b' * 40)

    def test_local_response_identifies_local_hosting(self):
        api = self.api()
        headers = {}
        class Handler:
            command = 'HEAD'
            def send_response(self, status):
                self.status = status
            def send_header(self, key, value):
                headers[key] = value
            def end_headers(self):
                pass
        with patch.object(api, 'LOCAL_ROOT', Path('/unused-test-root')):
            api.Handler.send(Handler(), 200)
        self.assertEqual(headers['X-MC-Hosting'], 'server-local-publication')


if __name__ == '__main__':
    unittest.main()
