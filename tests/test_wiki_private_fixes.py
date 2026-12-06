"""Fixes template controls are not prose; untracked fixes retain descriptions."""
import importlib.util
from pathlib import Path
import sys,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
spec=importlib.util.spec_from_file_location('wiki_content_test',ROOT/'scripts/wiki_content.py')
assert spec is not None and spec.loader is not None
wc=importlib.util.module_from_spec(spec);spec.loader.exec_module(wc)


class WikiPrivateFixesTests(unittest.TestCase):
    def test_23w51b_private_fix_retains_real_description_without_fake_bug_id(self):
        source="""'''23w51b'''是[[Java版1.20.5]]的第2个快照。
== 修复 ==
{{fixes|fixedin=23w51b|showdesc=1
|;priv
|1.|看到正在睡觉、游泳或死亡的玩家的名称标签时游戏会崩溃。
}}</onlyinclude>
== 参考 ==
{{Reflist}}"""
        parsed=wc.parse(source)
        self.assertEqual(parsed['blocks'],[
            {'kind':'h2','text':'修复'},
            {'kind':'bold','text':'未公开漏洞'},
            {'kind':'li','text':'看到正在睡觉、游泳或死亡的玩家的名称标签时游戏会崩溃。'}])
        self.assertNotIn('MC-1',str(parsed))

    def test_aliases_and_unsortable_rows_are_paired_like_mediawiki_module(self):
        blocks=wc._parse_fixes('{{fixes|fixedin=1.0|project=MCPE|;previous|42|公开描述|;private|1.|第一条|2.|第二条}}')
        self.assertEqual(blocks,[{'kind':'bold','text':'上个开发版本的漏洞'},
            {'kind':'li','text':'MCPE-42 — 公开描述'},
            {'kind':'bold','text':'未公开漏洞'},
            {'kind':'li','text':'第一条'},{'kind':'li','text':'第二条'}])

    def test_known_bug_ids_and_trailing_issue_still_survive(self):
        blocks=wc._parse_fixes('{{fixes|fixedin=1.0|;dev|300362|已公开描述|MC-300363}}')
        self.assertIn({'kind':'li','text':'MC-300362 — 已公开描述'},blocks)
        self.assertIn({'kind':'li','text':'MC-300363'},blocks)


if __name__=='__main__':unittest.main()
