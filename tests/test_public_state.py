"""Synthetic inputs for public metadata export; never real credentials."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PublicStateTests(unittest.TestCase):
    def api(self):
        path = ROOT / 'cloud/public_state.py'
        self.assertTrue(path.exists(), 'public state sanitizer missing')
        spec = importlib.util.spec_from_file_location('public_state_test', path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_ephemeral_redirect_identity_is_redacted_but_resource_survives(self):
        api = self.api()
        url = '//api.mc.minebbs.com/api/v1/redirect?id=48&url=transient-example'
        clean, report = api.sanitize({'raw': {'downloadlinks': [url]}})
        value = clean['raw']['downloadlinks'][0]
        self.assertTrue(value.startswith('redacted:mcdl:48:'))
        self.assertNotIn('transient-example', value)
        self.assertGreater(report['redactions'], 0)

    def test_signed_offer_uses_exact_source_resource_not_forged_file(self):
        api = self.api()
        original = {'source': 'mcdl', 'kind': 'share', 'scope': 'source_entry',
                    'url': 'https://cloud.nyan.run/api/v3/file/source/1/test.ipa?sign=example',
                    'source_identity': {'resource_id': 48, 'raw_version': '1.12.1.1'}}
        clean, _ = api.sanitize({'offers': [original]})
        self.assertEqual(clean['offers'][0]['url'], 'https://mc.minebbs.com/#/resources/48')
        self.assertEqual(clean['offers'][0]['kind'], 'page')
        self.assertIn('signed_url_sha256', clean['offers'][0]['public_redaction'])
        self.assertIn('sign=example', original['url'])

    def test_secrets_are_removed_but_public_share_password_is_preserved(self):
        api = self.api()
        clean, _ = api.sanitize({'access_token': 'private-example', 'password': 'public-share-password',
                                'url': 'https://pan.baidu.com/s/example?pwd=public-share-password'})
        self.assertEqual(clean['access_token'], '')
        self.assertEqual(clean['password'], 'public-share-password')
        self.assertIn('pwd=public-share-password', clean['url'])

    def test_ordinary_manifest_bytes_remain_identical(self):
        api = self.api()
        body = b'{"id": "official", "downloads": {}}\n'
        self.assertEqual(api.sanitize_bytes('cache/mojang-raw/a.json', body)[0], body)

    def test_object_storage_signed_urls_are_not_public_inputs(self):
        api = self.api()
        url = 'https://objects.example.test/game.apk?X-Amz-Credential=synthetic&X-Amz-Signature=example'
        clean, report = api.sanitize({'url': url})
        self.assertTrue(clean['url'].startswith('redacted:signed-url:'))
        self.assertGreater(report['redactions'], 0)
        self.assertNotIn('synthetic', clean['url'])

    def test_invalid_upstream_json_remains_auditable_without_secrets(self):
        api = self.api()
        body = b'{"upstream": "syntax-error", }\n'
        self.assertEqual(api.sanitize_bytes('cache/stardew/versions.json', body)[0], body)

    def test_public_directory_state_keeps_exact_post_redaction_identity_hash(self):
        import hashlib
        import json
        import tempfile
        api = self.api()
        self.assertTrue(hasattr(api, 'sanitize_directory'), 'public state transaction sanitizer missing')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'data').mkdir()
            (root/'data/android.json').write_text(json.dumps({'raw': {
                'url':'https://api.mc.minebbs.com/api/v1/redirect?id=588&url=synthetic'}}))
            api.sanitize_directory(root)
            public_bytes = (root/'data/android.json').read_bytes()
            (root/'data/release_relations.json').write_text(json.dumps({'inputs': {
                'android_sha256':hashlib.sha256(public_bytes).hexdigest()}}))
            api.sanitize_directory(root)
            self.assertEqual((root/'data/android.json').read_bytes(),public_bytes)
            self.assertEqual(json.loads((root/'data/release_relations.json').read_text())['inputs']['android_sha256'],
                             hashlib.sha256(public_bytes).hexdigest())


if __name__ == '__main__':
    unittest.main()
