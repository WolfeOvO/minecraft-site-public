"""Historical completeness is data union plus rejection, never page replacement."""
import unittest
from minecraft.catalog.migrate import merge_history
from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.render import render_downloads
from minecraft.catalog.audit import audit_page
from minecraft.ore.render import _markdown


class PublicationRetentionTests(unittest.TestCase):
    def test_old_a_b_and_new_a_c_all_survive_as_owned_controls(self):
        source={'device':'java','versions':[{'v':'1.0','offers':[
            {'source':'known','url':'https://example.test/a.jar'},
            {'source':'known','url':'https://example.test/c.jar'}]}]}
        history={'route':'download/java/1-0/1-0/index.html','sha256':'a'*64,
            'channels':[{'source':'Known','href':'https://example.test/'+name+'.jar',
                'ancestors':['Known'],'count_key':key*16,'label':name}for name,key in [('a','1'),('b','2')]]}
        registry={'known':{'label':'Known'}}
        merged,receipt=merge_history(source,[history],registry)
        self.assertEqual(receipt['unresolved'],[])
        version=compile_document(merged,registry)['versions'][0]
        version['presentation']=plan_version(version,registry)
        text=_markdown().convert(render_downloads(version))
        self.assertTrue(audit_page(text,version)['success'])
        for name in ('a','b','c'):self.assertIn('https://example.test/'+name+'.jar',text)
        self.assertFalse(audit_page(text.replace('https://example.test/b.jar','https://example.test/a.jar'),version)['success'])

    def test_tab_anchor_renumbering_preserves_new_content_and_semantic_old_alias(self):
        """Keep PR #14's intent without reintroducing its retired HTML restore."""
        from minecraft.catalog.compatibility import render_aliases
        from minecraft.catalog.acceptance import audit_compatibility_page
        text='<h1 id="original">Version</h1>'+_markdown().convert(
            '=== "New project"\n\n    New package\n\n=== "Old project"\n\n    Existing package')
        contract={'ids':['original','__tabbed_8_1'],
            'headings':[{'id':'original','level':1,'text':'Version'}],
            'tabs':[{'id':'__tabbed_8_1','path':['Old project']}]}
        result=render_aliases(text,contract)
        self.assertIn('New package',result)
        self.assertIn('Existing package',result)
        self.assertTrue(audit_compatibility_page(result,contract)['success'])

    def test_real_anchor_removal_is_rejected_instead_of_restoring_an_old_page(self):
        from minecraft.catalog.compatibility import render_aliases
        from minecraft.catalog.acceptance import audit_compatibility_page
        contract={'ids':['section-keep'],
            'headings':[{'id':'section-keep','level':2,'text':'Original section'}]}
        changed='<h1>Version</h1><h2 id="section-dropped">Different section</h2>'
        with self.assertRaises(ValueError):render_aliases(changed,contract)
        self.assertFalse(audit_compatibility_page(changed,contract)['success'])


if __name__=='__main__':unittest.main()
