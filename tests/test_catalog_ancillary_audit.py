"""Inspect generated controls against frozen canonical records, not totals."""
import unittest
from minecraft.catalog.ancillary import compile_payloads
from minecraft.catalog.delivery import load_policy


class AncillaryAuditTests(unittest.TestCase):
    def control(self):
        return compile_payloads({'resources.json':{'fabric':{'loader':[
            {'version':'1.0','url':'https://example.test/a.jar'}]}}},
            {'fabric':{'label':'Fabric'}},load_policy())['resources.json']['fabric']['loader'][0]['catalog_control']

    def test_compiled_control_requires_literal_dom_target_even_with_matching_data_id(self):
        from minecraft.catalog.audit import audit_controls
        from minecraft.catalog.render import render_control
        control=self.control();html=render_control(control)
        self.assertTrue(audit_controls(html,[control])['success'])
        self.assertFalse(audit_controls(html.replace('a.jar','evil.jar'),[control])['success'])
        self.assertFalse(audit_controls('',[control])['success'])

    def test_button_counter_cannot_be_removed_to_bypass_key_validation(self):
        from minecraft.catalog.audit import audit_controls
        from minecraft.catalog.render import render_control
        from bs4 import BeautifulSoup
        control=self.control();tree=BeautifulSoup(render_control(control),'html.parser')
        tree.select_one('.dlc').decompose()
        self.assertFalse(audit_controls(str(tree),[control])['success'])

    def test_extra_control_with_a_forged_identity_cannot_pass_site_audit(self):
        from minecraft.catalog.acceptance import audit_owned_controls
        from minecraft.catalog.render import render_control
        control=self.control();text=render_control(control)
        self.assertTrue(audit_owned_controls(text,[control])['success'])
        self.assertFalse(audit_owned_controls(text+text,[control])['success'])
        self.assertFalse(audit_owned_controls(text.replace(control['presentation_id'],'forged'),[control])['success'])

    def test_noncounted_control_cannot_gain_a_counter_during_rendering(self):
        from minecraft.catalog.audit import audit_controls
        from minecraft.catalog.render import render_control
        control=self.control();control['counted']=False
        text=render_control(control)
        self.assertNotIn('data-k=',text)
        self.assertTrue(audit_controls(text,[control])['success'])

    def test_same_id_href_and_counter_cannot_hide_wrong_real_tab_ancestry(self):
        from minecraft.catalog.audit import audit_controls
        from minecraft.catalog.render import render_control
        from minecraft.md import tabs
        from minecraft.ore.render import _markdown
        control=self.control();control['dom_tabs']=['Fabric 正式来源']
        correct=_markdown().convert(tabs([('Fabric 正式来源',render_control(control))]))
        self.assertTrue(audit_controls(correct,[control])['success'])
        wrong=correct.replace('Fabric 正式来源','错误来源')
        self.assertFalse(audit_controls(wrong,[control])['success'])

    def test_real_server_source_and_launcher_project_contexts_are_verified(self):
        from minecraft.catalog.acceptance import audit_projection_ancestry
        from minecraft.catalog.audit import audit_controls
        from minecraft.catalog.render import render_control
        from minecraft.md import tabs
        from minecraft.ore.render import _markdown
        server={**self.control(),'source_id':'papermc','namespace':'server.json','owner':['paper','1.0','release']}
        payload={'server.json':{},'launchers-effective.json':{'data':{}}}
        expected=audit_projection_ancestry([server],payload)
        right=_markdown().convert(tabs([('PaperMC 官方',render_control(server))]))
        self.assertTrue(audit_controls(right,expected)['success'])
        self.assertFalse(audit_controls(right.replace('PaperMC 官方','Purpur 官方'),expected)['success'])
        launcher={**self.control(),'namespace':'launchers.json','owner':['WindowsLauncher','one']}
        payload={'launchers-effective.json':{'data':{'WindowsLauncher':[
            {'abbr':'One','title':'One launcher','catalog_control':launcher}]}}}
        expected=audit_projection_ancestry([launcher],payload)
        right=_markdown().convert(tabs([('Windows',tabs([('One',render_control(launcher))]))]))
        self.assertTrue(audit_controls(right,expected)['success'])
        self.assertFalse(audit_controls(right.replace('Windows','Android'),expected)['success'])

    def test_all_server_builds_keep_the_real_channel_tab_owner(self):
        from minecraft.catalog.acceptance import audit_projection_ancestry
        from minecraft.catalog.audit import audit_controls
        from minecraft.server import core_page
        from minecraft.ore.render import _markdown
        payload=compile_payloads({'server.json':{'cores':{'paper':{'name':'Paper','versions':[
            {'v':'1.0','channel':'release','offers':[{'source':'papermc','url':'https://example.test/r.jar'}],
             'all_builds':{'papermc':[['old','https://example.test/old.jar']]}},
            {'v':'1.1','channel':'beta','offers':[{'source':'papermc','url':'https://example.test/b.jar'}]}]}}}},
            {'papermc':{'label':'PaperMC 官方'}},load_policy())
        controls=payload['ancillary-catalog.json']['controls']
        expected=audit_projection_ancestry(controls,payload)
        cores=payload['server.json']['cores']
        right=_markdown().convert(core_page('paper',cores,cores))
        report=audit_controls(right,expected)
        self.assertTrue(report['success'],report)
        self.assertFalse(audit_controls(right.replace('正式版 · 1','错放渠道 · 1'),expected)['success'])

    def test_launcher_ancestry_matches_formatted_label_but_rejects_another_project(self):
        import os
        from unittest.mock import patch
        from minecraft.catalog.acceptance import audit_projection_ancestry
        from minecraft.catalog.audit import audit_controls
        from minecraft.launchers import launcher_section
        from minecraft.ore.render import _markdown
        from scripts.markdown_style import normalize_page
        payload=compile_payloads({'launchers.json':{'data':{'WindowsLauncher':[
            {'abbr':'Minecraft Launcher (旧版)','title':'Minecraft Launcher',
             'download':'https://example.test/old.exe'}]}}},
            {'mcisee':{'label':'MCiSEE'}},load_policy())
        controls=payload['ancillary-catalog.json']['controls']
        expected=audit_projection_ancestry(controls,payload)
        with patch.dict(os.environ,{'MINECRAFT_CATALOG':'frozen-fixture'}),patch(
                'minecraft.model.loads',return_value=payload['launchers-effective.json']):
            source=launcher_section('java')
        normalized=normalize_page(source,'java/index.md')
        right=_markdown().convert(normalize_page(normalized,'java/index.md'))
        self.assertIn('Minecraft Launcher（旧版）',right)
        self.assertEqual(normalized,normalize_page(normalized,'java/index.md'))
        report=audit_controls(right,expected)
        self.assertTrue(report['success'],report)
        self.assertFalse(audit_controls(right.replace('（旧版）','（新版）'),expected)['success'])
        self.assertFalse(audit_controls(right.replace('Windows','Android'),expected)['success'])


if __name__=='__main__':unittest.main()
