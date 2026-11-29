"""New full generation must never restore a prior output tree."""
from pathlib import Path
import ast
import unittest
ROOT=Path(__file__).resolve().parents[1]


class NoHtmlRestoreTests(unittest.TestCase):
    def test_assembly_cannot_restore_old_html_or_old_search_index(self):
        for name in ('cloud/assemble_publication.py','cloud/full_build.py','cloud/bundle_transaction.py'):
            text=(ROOT/name).read_text()
            self.assertNotIn('preserve(',text,name)
            self.assertNotIn('cloud.retention',text,name)

    def test_full_generator_has_no_previous_html_or_preserve_dependency(self):
        text=(ROOT/'cloud/full_build.py').read_text()
        self.assertNotIn('from cloud.retention import preserve',text)
        self.assertNotIn('preserve(',text)
        tree=ast.parse(text)
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='build')
        self.assertNotIn('previous',[a.arg for a in function.args.args])
        self.assertNotIn('--previous',text)

    def test_retired_repair_implementations_are_not_importable(self):
        for name in ('cloud/retention.py','cloud/reconcile_channels.py','scripts/directory_source_overlay.py',
                     'cloud/page_tag_hotfix.py','cloud/publish_page_tag_hotfix.py','cloud/wiki_content_hotfix.py',
                     '.github/workflows/page-tag-hotfix.yml'):
            self.assertFalse((ROOT/name).exists(),name)


if __name__=='__main__':unittest.main()
