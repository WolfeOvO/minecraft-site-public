"""小布 BDS 源：只写源站入口、不编造直链，并且与 Mojang 官方条目合并而不是覆盖。"""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "sync_server_under_test", ROOT / "collectors" / "scripts" / "sync_server.py")


def load_module():
    module = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(module)
    return module


class XiaobuBdsSourceTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module()
        self.payload = {"versions": {"bds": {
            "stable": [
                {"version": "1.26.66.1", "avail": {"win": True, "linux": True}},
                {"version": "1.26.65.1", "avail": {"win": True, "linux": False}},
            ],
            "beta": [
                {"version": "1.26.70.26", "avail": {"win": True, "linux": True}},
            ],
        }}}

    def _sync(self):
        with patch.object(self.module, "http_json", lambda *a, **k: self.payload):
            return self.module.sync_xiaobu_bds()

    def test_one_site_entry_per_platform(self):
        stores = self._sync()
        release = stores["bds"]["1.26.66.1"]
        self.assertEqual(sorted(o["variant"] for o in release["offers"]), ["Linux", "Windows"])
        self.assertEqual(len({o["url"] for o in release["offers"]}), 2)
        for offer in release["offers"]:
            self.assertEqual(offer["kind"], "site")
            self.assertEqual(offer["source"], "xiaobu")
            self.assertTrue(offer["url"].startswith(
                "https://mcdl.xbu.hk/#/bds/stable?v=1.26.66.1"))

    def test_platform_without_availability_emits_nothing(self):
        stores = self._sync()
        only_win = stores["bds"]["1.26.65.1"]["offers"]
        self.assertEqual([o["variant"] for o in only_win], ["Windows"])

    def test_beta_bucket_goes_to_preview_core_with_beta_deeplink(self):
        stores = self._sync()
        beta = stores["bds_preview"]["1.26.70.26"]["offers"]
        self.assertEqual(len(beta), 2)
        for offer in beta:
            self.assertIn("/#/bds/beta", offer["url"])
            self.assertIn("?v=1.26.70.26", offer["url"])

    def test_merges_with_mojang_entry_without_dropping_official(self):
        official = {"bds": {"1.26.66.1": {
            "v": "1.26.66.1", "channel": "release", "released": "",
            "offers": [{"source": "bds", "provider": "Mojang 官方下载清单",
                        "url": "https://www.minecraft.net/bedrock-server-1.26.66.1.zip",
                        "kind": "direct", "variant": "Windows", "size": 1,
                        "sha256": "", "note": ""}],
            "sources": ["bds"], "size": 1, "note": "", "variants": ["Windows"]}}}
        merged = self.module.merge_all([official, self._sync()])
        entry = merged["bds"]["1.26.66.1"]
        self.assertEqual(sorted(entry["sources"]), ["bds", "xiaobu"])
        self.assertEqual(len(entry["offers"]), 3)
        self.assertEqual(entry["size"], 1)

    def test_missing_payload_emits_nothing(self):
        with patch.object(self.module, "http_json", lambda *a, **k: {"versions": {}}):
            self.assertEqual(self.module.sync_xiaobu_bds(), {})

    def test_upstream_failure_returns_empty_instead_of_raising(self):
        def boom(*a, **k):
            raise RuntimeError("network down")

        with patch.object(self.module, "http_json", boom):
            self.assertEqual(self.module.sync_xiaobu_bds(), {})


if __name__ == "__main__":
    unittest.main()