"""Keep all navigation facts while giving wide lists independent text groups."""
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from minecraft.ore.version_navigation import _present_browser,group_browser_facts
from minecraft.ore.version_browser_upgrade import group_published_facts


class VersionBrowserFactsTests(unittest.TestCase):
    def test_generated_cards_group_primary_and_secondary_facts_without_losing_content(self):
        soup=BeautifulSoup('<div data-version-grid><a class="ore-version-card" href="/download/android/1-2/">'
            '<span class="ore-version-card-image"><img src="/icon.png" alt="old icon"></span>'
            '<span class="ore-version-card-copy"><span class="ore-version-card-title">1.2 · 独乐不如众乐更新</span>'
            '<span class="ore-version-card-count">41 个版本</span></span></a></div>','html.parser')
        updates={'devices':{'android':{'1.2':{'name':'独乐不如众乐更新'}}}}
        with patch('minecraft.ore.history_media.groups_for',return_value={'1-2':{}}):
            _present_browser(soup,SimpleNamespace(platform='android'),updates)
        card=soup.select_one('.ore-version-card')
        primary=card.select_one('.ore-version-card-primary')
        facts=card.select_one('.ore-version-card-facts')
        self.assertIsNotNone(primary,'Title and count need their own vertically centered group')
        self.assertIsNotNone(facts,'Version range and themes need an independent right-hand group')
        self.assertEqual(primary.get_text('|',strip=True),'1.2 · 独乐不如众乐更新|41 个版本')
        self.assertEqual(facts.get_text('|',strip=True),'大版本：1.2|更新主题：独乐不如众乐更新')
        self.assertEqual(card.select_one('.ore-version-go')['href'],'/download/android/1-2/')
        self.assertEqual(card.img['src'],'/icon.png')
        self.assertEqual(len(card.select('.ore-version-card-count')),1)

    def test_published_upgrade_is_reversible_and_matches_the_renderer(self):
        original='<div class="ore-version-card" id="keep"><span class="ore-version-card-image"><img src="/old.png?x=1&amp;y=2" alt="Old"></span>\n<span class="ore-version-card-copy"><span class="ore-version-card-title">1.2</span> <span class="ore-version-card-count">41 个版本</span>\n<span class="ore-version-card-range">大版本：1.2</span><span class="ore-version-card-themes">更新主题：独乐不如众乐更新</span></span><a class="ore-version-go" href="/download/android/1-2/#old">前往 →</a></div>'
        upgraded=group_published_facts(original)
        self.assertNotEqual(original,upgraded)
        self.assertEqual(group_published_facts(upgraded),upgraded)
        soup=BeautifulSoup(upgraded,'html.parser')
        for wrapper in soup.select('.ore-version-card-primary,.ore-version-card-facts'):wrapper.unwrap()
        self.assertEqual(soup,BeautifulSoup(original,'html.parser'))
        expected=BeautifulSoup(original,'html.parser')
        group_browser_facts(expected,expected.select_one('.ore-version-card'))
        self.assertEqual(BeautifulSoup(upgraded,'html.parser'),expected)

    def test_published_cards_without_optional_facts_are_grouped_once(self):
        original='<div class="ore-version-card"><span class="ore-version-card-copy"><span class="ore-version-card-title">远古版本</span></span></div>'
        upgraded=group_published_facts(original)
        soup=BeautifulSoup(upgraded,'html.parser')
        self.assertEqual(soup.select_one('.ore-version-card-primary').get_text(),'远古版本')
        self.assertIsNone(soup.select_one('.ore-version-card-facts'))
        self.assertEqual(upgraded,group_published_facts(upgraded))

    def test_overlay_preserves_other_files_and_refuses_a_changed_publication(self):
        from scripts.upgrade_version_browser import prepare,promote
        from cloud.seal_catalog import file_map
        with tempfile.TemporaryDirectory()as temp:
            root=Path(temp);publication=root/'publication';old=publication/'releases/old'
            for site in ('mc','game','svdl'):
                directory=old/'sites'/site;directory.mkdir(parents=True)
                (directory/'index.html').write_text('<h1>Original '+site+'</h1>')
            mc=old/'sites/mc';(mc/'assets/ore').mkdir(parents=True)
            (mc/'assets/ore/versions.12345678.css').write_text('old css')
            (mc/'browser.html').write_text('<link href="/assets/ore/versions.12345678.css"><div data-version-browser><div class="ore-version-card"><span class="ore-version-card-copy"><span class="ore-version-card-title">1.2</span><span class="ore-version-card-range">大版本：1.2</span></span><a class="ore-version-go" href="/keep/#anchor">前往 →</a></div></div>')
            manifest={'schema':1,'contract_version':2,'producer_commit':'a'*40,'producer_run':'123',
                'catalog_revision':'b'*64,'base_publication':'c'*40,
                'sites':{site:file_map(old/'sites'/site)for site in ('mc','game','svdl')}}
            (old/'publication.json').write_text(json.dumps(manifest))
            current=publication/'current';current.symlink_to(old)
            output=root/'overlay'
            prepared=prepare(publication,output,'d'*40)
            self.assertEqual(current.resolve(),old)
            self.assertNotIn('ore-version-card-primary',(mc/'browser.html').read_text())
            # An unrelated publication update must stop the stale candidate.
            original=(old/'publication.json').read_bytes()
            (old/'publication.json').write_bytes(original+b'\n')
            with self.assertRaisesRegex(ValueError,'Publication changed'):promote(publication,output)
            self.assertEqual(current.resolve(),old)
            (old/'publication.json').write_bytes(original)
            result=promote(publication,output)
            self.assertEqual(result['phase'],'published-readback-verified')
            after=json.loads((current/'publication.json').read_text())
            self.assertEqual(after['producer_commit'],manifest['producer_commit'])
            self.assertEqual(after['sites']['game'],manifest['sites']['game'])
            self.assertEqual(after['sites']['svdl'],manifest['sites']['svdl'])
            self.assertEqual((mc/'index.html').read_bytes(),(current/'sites/mc/index.html').read_bytes())
            self.assertEqual(after['presentation']['source_commit'],'d'*40)


if __name__=='__main__':unittest.main()
