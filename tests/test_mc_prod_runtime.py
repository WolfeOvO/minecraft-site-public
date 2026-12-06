"""MC-PROD runtime isolation keeps the fleet's shared API port unchanged."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Mc38RuntimeTests(unittest.TestCase):
    def api(self):
        spec = importlib.util.spec_from_file_location(
            'mc-prod_github_api', ROOT / 'services/github_api/server.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_dedicated_api_port_does_not_change_shared_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.api().PORT, 18932)
        with patch.dict(os.environ, {'GH_PROXY_PORT': '18942'}, clear=True):
            self.assertEqual(self.api().PORT, 18942)

    def test_service_uses_loopback_and_explicit_host_identity(self):
        body = (ROOT / 'deploy/server-hosted/minecraft-local-static.service').read_text()
        self.assertIn('Environment=MC_RELAY_PORT=18897', body)
        self.assertIn('Environment=MC_RELAY_HOSTING=mc-prod-local-publication', body)
        self.assertIn('User=build', body)
        build = (ROOT / 'deploy/server-hosted/minecraft-build@.service').read_text()
        self.assertIn('ConditionHost=<build-host>', build)
        for text in ('MC_SERVER_BUILD=mc-prod',
                     'Delegate=yes', 'KillMode=control-group',
                     '/srv/mc/build-server/runs/%i/source'):
            self.assertIn(text, build)


if __name__ == '__main__':
    unittest.main()
