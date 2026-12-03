"""小布侧车直链：有映射的包体走直链，没有的继续给源站入口，坏数据不许写进页面。"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "sync_under_test", ROOT / "collectors" / "scripts" / "sync.py")


def load_module():
    module = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(module)
    return module


PAYLOAD = {"versions": {"stable": [
    {"version": "1.26.62.1", "date": "2026-11-04", "avail": {"v7a": True, "v8a": True},
     "v7aFiles": [{"label": "原版 (APKS)"}, {"label": "去验证版"}],
     "v8aFiles": [{"label": "原版 (APKS)"}, {"label": "去验证版"}]},
    {"version": "1.26.52.3", "date": "2026-09-25", "avail": {"v7a": True},
     "v7aFiles": [{"label": "原版 (APKS)"}, {"label": "去验证版"}]},
], "beta": []}}

MAPPING = {"1.26.62.1": {
    "v7a": {"原版 (APKS)": "https://cdn.example/a.apks", "去验证版": "https://cdn.example/b.apk"},
    "v8a": {"原版 (APKS)": "https://cdn.example/c.apks"},
}}


class XiaobuDirectSidecarTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def _sync(self, mapping):
        with patch.object(self.module, "http_json", lambda *a, **k: PAYLOAD), \
                patch.object(self.module, "load_xiaobu_direct", lambda: mapping):
            return self.module.sync_xiaobu()[1]

    def test_mapped_bundle_becomes_direct_and_keeps_label(self):
        stores = self._sync(MAPPING)
        offers = stores["android"]["26.62.1"]["offers"]
        direct = {o["arch"] + "|" + o["provider"]: o for o in offers if o["kind"] == "direct"}
        self.assertEqual(direct["armeabi-v7a|小布 · 123云盘直链 · 原版 (APKS)"]["url"],
                         "https://cdn.example/a.apks")
        self.assertEqual(direct["arm64-v8a|小布 · 123云盘直链 · 原版 (APKS)"]["url"],
                         "https://cdn.example/c.apks")

    def test_unmapped_bundle_still_goes_to_source_page(self):
        stores = self._sync(MAPPING)
        offers = stores["android"]["26.62.1"]["offers"]
        site = [o for o in offers if o["kind"] == "site"]
        # v8a 的「去验证版」不在侧车里 → 仍然是源站入口
        self.assertEqual([(o["arch"], o["provider"]) for o in site],
                         [("arm64-v8a", "小布 · 去验证版")])
        self.assertTrue(site[0]["url"].startswith("https://mcdl.xbu.hk/#/stable?v=1.26.62.1"))

    def test_version_without_mapping_is_all_site(self):
        stores = self._sync(MAPPING)
        offers = stores["android"]["26.52.3"]["offers"]
        self.assertTrue(offers)
        self.assertEqual({o["kind"] for o in offers}, {"site"})

    def test_empty_mapping_keeps_source_offers(self):
        stores = self._sync({})
        offers = stores["android"]["26.62.1"]["offers"]
        self.assertEqual(len(offers), 4)
        self.assertEqual({o["kind"] for o in offers}, {"site"})

    def test_broken_sidecar_is_ignored_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "xiaobu_direct.json"
            bad.write_text("{not json", encoding="utf-8")
            with patch.object(self.module, "XBU_DIRECT_FILE", bad):
                self.assertEqual(self.module.load_xiaobu_direct(), {})

            bad.write_text(json.dumps({"versions": {"1.26.62.1": {
                "v7a": {"原版 (APKS)": "javascript:alert(1)", "去验证版": "https://ok.example/x"}}}}),
                encoding="utf-8")
            with patch.object(self.module, "XBU_DIRECT_FILE", bad):
                mapping = self.module.load_xiaobu_direct()
        self.assertEqual(mapping, {"1.26.62.1": {"v7a": {"去验证版": "https://ok.example/x"}}})

    def test_missing_sidecar_is_empty(self):
        with patch.object(self.module, "XBU_DIRECT_FILE", Path("/nonexistent/xiaobu_direct.json")):
            self.assertEqual(self.module.load_xiaobu_direct(), {})


if __name__ == "__main__":
    unittest.main()
