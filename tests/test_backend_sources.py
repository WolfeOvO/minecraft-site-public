"""Verify the copied gate code using only synthetic private configuration."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
import warnings
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class BackendSourceTests(unittest.TestCase):
    def test_source_only_gate_keeps_strict_mc_bindings_and_download_nonce(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'test-config.json'
            path.write_text(json.dumps({'turnstile_secret':'synthetic-only','turnstile_sitekey':'synthetic-only',
                                        'hmac_key':'11'*32,'strict_hosts':['mc.wolfeovo.top','mc.wolfe.tw.kg'],
                                        'cookie_ttl':43200,'verify_hostname':'enforce',
                                        'verify_action':'enforce','verify_cdata':'enforce'}))
            # Preserve the imported production source; its config loader opens
            # this disposable fixture without a context manager.
            with warnings.catch_warnings(), patch.dict(os.environ,{'GATE_CONFIG':str(path)}):
                warnings.simplefilter('ignore', ResourceWarning)
                spec=importlib.util.spec_from_file_location('source_gate_test',ROOT/'services/turnstile/gate.py')
                assert spec and spec.loader
                gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
            host='mc.wolfeovo.top';ip='203.0.113.4';ua='SyntheticFixture/1.0';hid=gate.hid_from(ua)
            token=gate.make_cookie(host,ip,ua,hid=hid)
            self.assertTrue(gate.check_cookie(token,ip,ua,hid,host)[0])
            self.assertFalse(gate.check_cookie(token,ip,ua,hid,'mc.wolfe.tw.kg')[0])
            self.assertFalse(gate.check_cookie(token,'203.0.113.5',ua,hid,host)[0])
            self.assertEqual(gate.ttl_for(host),43200)
            target='https://example.test/package.apk'
            nonce=gate.issue_nonce(ip,ua,hid,host=host,purpose='download',target=target)
            self.assertTrue(gate.consume_nonce(nonce,ip,ua,hid,host=host,purpose='download',target=target)[0])
            self.assertFalse(gate.consume_nonce(nonce,ip,ua,hid,host=host,purpose='download',target=target)[0])

    def test_shipped_backends_compile_without_runtime_secrets(self):
        for path in (ROOT/'services').rglob('*.py'):
            with self.subTest(path=path):
                compile(path.read_bytes(),str(path),'exec')


if __name__ == '__main__':unittest.main()
