"""full 模式必须逐源跑 sync.py，且重阶段预算不能被 600s 掐断后静默沿用旧数据。"""
import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("runtime_under_test", ROOT / "cloud" / "runtime.py")


def load_module():
    module = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(module)
    return module


class SourceStageTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def test_full_mode_runs_sync_once_per_source(self):
        rows = [row for row in self.module.stages("full") if Path(row[0]).name == "sync.py"]
        self.assertGreater(len(rows), 1)
        for row in rows:
            self.assertIn("--only", row)
            self.assertNotIn("all", row)
        requested = {row[row.index("--only") + 1] for row in rows}
        self.assertEqual(requested, set(self.module.SYNC_SOURCES))
        self.assertIn("xiaobu", requested)

    def test_sync_sources_only_name_selectors_the_syncer_accepts(self):
        source = (ROOT / "collectors" / "scripts" / "sync.py").read_text(encoding="utf-8")
        for name in self.module.SYNC_SOURCES:
            self.assertIn(f'only in ("all", "{name}")', source)

    def test_per_source_sync_stage_keeps_the_plain_budget(self):
        self.assertEqual(self.module.stage_budget("sync.py", False, "full", ["--only", "xiaobu"]), 600)

    def test_heavy_aggregate_stages_get_more_than_the_default(self):
        for script in ("sync_server.py", "sync_atomlib.py"):
            self.assertGreater(self.module.stage_budget(script, False, "full"), 600)
            self.assertGreater(self.module.stage_budget(script, False, "hot"), 180)

    def test_light_and_critical_stages_keep_original_budgets(self):
        self.assertEqual(self.module.stage_budget("wiki_dev.py", False, "full"), 600)
        self.assertEqual(self.module.stage_budget("wiki_dev.py", False, "hot"), 180)
        self.assertEqual(self.module.stage_budget("sync_server.py", True, "full"), 900)

    def test_override_is_honoured_and_never_lowers_below_default(self):
        with patch.dict(os.environ, {"HEAVY_STAGE_BUDGET": "2400"}):
            self.assertEqual(self.module.stage_budget("sync_server.py", False, "full"), 2400)
        with patch.dict(os.environ, {"HEAVY_STAGE_BUDGET": "30"}):
            self.assertEqual(self.module.stage_budget("sync_server.py", False, "full"), 600)
        with patch.dict(os.environ, {"HEAVY_STAGE_BUDGET": "nope"}):
            self.assertEqual(self.module.stage_budget("sync_server.py", False, "full"), 1500)


if __name__ == "__main__":
    unittest.main()