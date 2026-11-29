"""Versioned private-fix corrections repair stale cache without touching prose."""
import copy,json,tempfile,unittest
from pathlib import Path


class WikiPrivateRepairTests(unittest.TestCase):
    def test_exact_pinned_section_repairs_stale_doc_and_is_idempotent(self):
        from minecraft.wiki_private_fixes import repair_document
        old={'title':'Java版23w51b','intro':'keep intro','url':'keep URL','fetched':42,
             'blocks':[{'kind':'h2','text':'修复'},{'kind':'bold','text':'priv'},
                       {'kind':'p','text':'Unrelated end'}]}
        frozen=copy.deepcopy(old)
        fixed=repair_document(old)
        self.assertEqual(old,frozen)
        self.assertEqual(fixed['intro'],'keep intro')
        self.assertEqual(fixed['fetched'],42)
        self.assertEqual(fixed['blocks'][-1],old['blocks'][-1])
        self.assertEqual(fixed['blocks'][1],{'kind':'bold','text':'未公开漏洞'})
        self.assertEqual(fixed['blocks'][2],{'kind':'li','text':'看到正在睡觉、游泳或死亡的玩家的名称标签时游戏会崩溃。'})
        self.assertEqual(repair_document(fixed),fixed)

    def test_unknown_section_or_lost_old_issue_fails_closed(self):
        from minecraft.wiki_private_fixes import repair_document
        for doc in ({'title':'Java版unknown','blocks':[{'kind':'bold','text':'priv'}]},
                    {'title':'Java版23w51b','blocks':[{'kind':'bold','text':'priv'},
                        {'kind':'li','text':'MC-999999 — existing protected issue'}]}):
            with self.subTest(doc=doc),self.assertRaises(ValueError):repair_document(doc)

    def test_all_versioned_pages_have_source_identity_and_real_descriptions(self):
        from minecraft.wiki_private_fixes import corrections,repair_document
        pages=corrections()
        self.assertEqual(len(pages),81)
        count=0
        for title,row in pages.items():
            self.assertGreater(row['revid'],0)
            self.assertEqual(len(row['sha256']),64)
            old={'title':title,'blocks':[{'kind':'bold','text':'private'}]}
            result=repair_document(old)
            self.assertFalse(any(b['text'] in ('priv','private') for b in result['blocks']))
            count+=sum(b['kind']=='li' for b in result['blocks'])
        self.assertEqual(count,145)

    def test_unknown_stale_cache_never_silently_empties_all_wiki_content(self):
        from unittest.mock import patch
        from minecraft import wikicontent
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'wiki_content.json'
            path.write_text(json.dumps({'Java版unknown':{'title':'Java版unknown','blocks':[
                {'kind':'bold','text':'priv'}]}}))
            with patch.object(wikicontent,'CONTENT',path),patch.object(wikicontent,'_content_cache',None):
                with self.assertRaises(ValueError):wikicontent._content()


if __name__=='__main__':unittest.main()
