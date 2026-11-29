"""MC38 runtime isolation keeps the fleet's shared API port unchanged."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Mc38RuntimeTests(unittest.TestCase):
    def api(self):
        spec = importlib.util.spec_from_file_location(
            'mc38_github_api', ROOT / 'services/github_api/server.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_dedicated_api_port_does_not_change_shared_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.api().PORT, 8932)
        with patch.dict(os.environ, {'GH_PROXY_PORT': '8942'}, clear=True):
            self.assertEqual(self.api().PORT, 8942)

    def test_service_uses_loopback_and_explicit_host_identity(self):
        body = (ROOT / 'deploy/server-hosted/minecraft-local-static.service').read_text()
        self.assertIn('Environment=MC_RELAY_PORT=8897', body)
        self.assertIn('Environment=MC_RELAY_HOSTING=mc38-local-publication', body)
        self.assertIn('User=hermes', body)
        build = (ROOT / 'deploy/server-hosted/minecraft-build@.service').read_text()
        for text in ('ConditionHost=ser263687748747', 'MC_SERVER_BUILD=mc38',
                     'Delegate=yes', 'KillMode=control-group',
                     '/data/minecraft-server/runs/%i/source'):
            self.assertIn(text, build)


if __name__ == '__main__':
    unittest.main()
