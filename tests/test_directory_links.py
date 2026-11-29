import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    url = 'https://pan.quark.cn/s/example'
    directory = {'branch': '26', 'release': '26.52', 'type': 'IPA(原版)',
                 'offers': [{'source': 'spectro', 'provider': '夸克网盘', 'url': url,
                             'scope': 'directory', 'kind': 'share', 'note': '完整',
                             'password': '', 'access': 'upstream_auth_unknown'}]}
    doc = {'device': 'ios', 'directories': [directory], 'versions': [
        {'v': '26.60', 'device': 'ios', 'channel': 'release', 'meta': {},
         'sources': ['nullatom'], 'offers': [{'source': 'nullatom', 'url': 'https://example.org/old'}]}]}
    folder = {'object_id': 'folder', 'parent_id': '0', 'name': '26(基岩版)',
              'relative_path': '26(基岩版)', 'type': 'folder'}
    file = {'object_id': 'file', 'parent_id': 'folder', 'name': 'Minecraft 26.60.ipa',
            'relative_path': '26(基岩版)/Minecraft 26.60.ipa', 'type': 'file', 'size': 688619015}
    metadata = {url: {'tree_complete': True, 'listing_complete': True,
                      'network_success': True, 'observation_run': 'fixture/epoch1',
                      'pending_folder_ids': [], 'descendant_files': [folder, file]}}
    return doc, metadata


class DirectoryLinksTests(unittest.TestCase):
    def api(self):
        path = ROOT / 'minecraft/directory_links.py'
        self.assertTrue(path.exists(), 'directory observation compiler missing')
        spec = importlib.util.spec_from_file_location('directory_links_under_test', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_observed_new_ipa_links_despite_stale_release_list(self):
        api = self.api()
        doc, metadata = fixture()
        before = copy.deepcopy((doc, metadata))
        compiled = api.compile_links('ios', doc, metadata, [])
        self.assertEqual(len(compiled['bindings']), 1)
        self.assertEqual(compiled['bindings'][0]['owner'], '26.60')
        self.assertEqual(compiled['bindings'][0]['offer']['scope'], 'directory')
        self.assertEqual((doc, metadata), before)
        api.attach_links('ios', doc, compiled)
        self.assertEqual(len(doc['versions'][0]['offers']), 2)
        self.assertEqual(doc['versions'][0]['offers'][1]['access'], 'upstream_auth_unknown')
        self.assertEqual(doc['versions'][0]['offers'][1]['directory_match']['package_verified'], False)

    def test_missing_short_card_uses_explicit_platform_internal_relation(self):
        api = self.api()
        doc, metadata = fixture()
        doc['versions'][0]['v'] = '1.26.62.1'
        file = metadata[next(iter(metadata))]['descendant_files'][1]
        file['name'] = 'Minecraft 26.62.ipa'
        file['relative_path'] = '26(基岩版)/' + file['name']
        entries = [
            {'platform': 'ios', 'raw': '26.62', 'key': '26.62', 'role': 'release_name',
             'channel': 'release', 'basis': 'exact_release_table', 'revid': 123,
             'url': 'https://zh.minecraft.wiki/w/test', 'wiki_title': '基岩版26.62'},
            {'platform': 'ios', 'raw': '1.26.62.1', 'key': '26.62.1', 'role': 'internal',
             'channel': 'release', 'basis': 'platform_infobox_internal', 'revid': 123,
             'url': 'https://zh.minecraft.wiki/w/test', 'wiki_title': '基岩版26.62'}]
        compiled = api.compile_links('ios', doc, metadata, entries)
        self.assertEqual([b['owner'] for b in compiled['bindings']], ['1.26.62.1'])
        self.assertEqual(compiled['bindings'][0]['offer']['directory_match']['basis'],
                         'exact_platform_release_internal')
        self.assertEqual(api.compile_links('ios', doc, metadata, [])['bindings'], [])
        entries[1]['platform'] = 'android'
        self.assertEqual(api.compile_links('ios', doc, metadata, entries)['bindings'], [])

    def test_partial_tree_and_wrong_parent_and_unknown_variant_fail_closed(self):
        api = self.api()
        for change in ('partial', 'parent', 'variant', 'preview', 'duplicate', 'wrong_type'):
            with self.subTest(change=change):
                doc, metadata = fixture()
                entry = metadata[next(iter(metadata))]
                if change == 'partial':
                    entry['tree_complete'] = False
                elif change == 'parent':
                    entry['descendant_files'][1]['parent_id'] = 'unknown'
                elif change == 'variant':
                    doc['directories'][0]['offers'][0]['note'] = 'demo'
                elif change == 'preview':
                    doc['versions'][0]['channel'] = 'preview'
                elif change == 'duplicate':
                    entry['descendant_files'].append(dict(entry['descendant_files'][1], size=1))
                else:
                    doc['directories'][0]['type'] = 'APK(修改版)'
                result = api.compile_links('ios', doc, metadata, [])
                self.assertFalse(result['bindings'])
                self.assertTrue(result['observations'])

    def test_does_not_copy_observations_to_other_provider(self):
        api = self.api()
        doc, metadata = fixture()
        doc['directories'][0]['offers'].append(dict(doc['directories'][0]['offers'][0],
                                                   provider='百度网盘', url='https://pan.baidu.com/s/other'))
        result = api.compile_links('ios', doc, metadata, [])
        self.assertEqual(len(result['bindings']), 1)
        self.assertEqual(result['bindings'][0]['offer']['url'], next(iter(metadata)))

    def test_stale_owner_or_tree_binding_is_not_reused(self):
        api = self.api()
        doc, metadata = fixture()
        result = api.compile_links('ios', doc, metadata, [])
        doc['versions'][0]['channel'] = 'preview'
        self.assertEqual(api.attach_links('ios', doc, result), 0)

    def test_replay_is_idempotent_and_semantic_digest_ignores_fetch_clock(self):
        api = self.api()
        doc, metadata = fixture()
        first = api.compile_links('ios', doc, metadata, [])
        metadata[next(iter(metadata))]['fetched_at'] = 999
        second = api.compile_links('ios', doc, metadata, [])
        self.assertEqual(first['semantic_sha256'], second['semantic_sha256'])
        api.attach_links('ios', doc, first)
        projected = copy.deepcopy(doc)
        self.assertEqual(api.attach_links('ios', doc, first), 0)
        self.assertEqual(doc, projected)
        self.assertEqual(len(api.compile_links('ios', doc, metadata, [])['bindings']), 1)

    def test_compile_uses_observed_files_without_modifying_raw_json(self):
        import json
        import tempfile
        from unittest.mock import patch
        from minecraft.catalog.adapters import prepare_platform
        doc, metadata = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            raw = json.dumps(doc)
            (path / 'ios.json').write_text(raw)
            (path / 'download_file_metadata.json').write_text(json.dumps({'entries':metadata}))
            loaded = prepare_platform('ios',doc,path)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            offers = loaded['versions'][0]['offers']
            self.assertTrue(any(o.get('directory_match') for o in offers))
            self.assertEqual((path / 'ios.json').read_text(), raw)

    def test_match_caption_is_visible_but_not_a_file_download_claim(self):
        from unittest.mock import patch
        from minecraft import file_metadata
        doc, metadata = fixture()
        compiled = self.api().compile_links('ios', doc, metadata, [])
        offer = compiled['bindings'][0]['offer']
        with patch.object(file_metadata, 'cache', return_value=metadata):
            facts = file_metadata.visible_facts(offer)
        self.assertIn('本版匹配文件', facts)
        self.assertIn('Minecraft 26.60.ipa', facts)
        self.assertIn('包内版本未验证', facts)

    def test_sibling_ids_are_not_merged_without_platform_proof(self):
        api = self.api()
        doc, metadata = fixture()
        doc['versions'].append(dict(doc['versions'][0], v='1.26.60.4'))
        result = api.compile_links('ios', doc, metadata, [])
        self.assertEqual([b['owner'] for b in result['bindings']], ['26.60'])

    def test_duplicate_internal_owner_and_special_variant_are_not_selected(self):
        api = self.api()
        doc, metadata = fixture()
        doc['versions'][0]['meta'] = {'mcarc_static': {'variant': 'trial'}}
        self.assertEqual(api.compile_links('ios', doc, metadata, [])['bindings'], [])

    def test_android_file_channel_is_derived_from_exact_beta_path(self):
        api = self.api()
        doc, metadata = fixture()
        doc['device'] = 'android'
        doc['versions'][0].update(v='26.60.21', device='android', channel='beta')
        doc['directories'][0].update(branch='26.60', release='', build='26.60.21(+1)', type='APKS(原版)')
        doc['directories'][0]['offers'][0]['note'] = '原版'
        entry = metadata[next(iter(metadata))]
        entry['descendant_files'] = [
            {'object_id': 'folder', 'parent_id': '0', 'name': 'Beta', 'relative_path': 'Beta', 'type': 'folder'},
            {'object_id': 'file', 'parent_id': 'folder', 'name': 'Minecraft 26.60.21 armv8.apks',
             'relative_path': 'Beta/Minecraft 26.60.21 armv8.apks', 'type': 'file'}]
        result = api.compile_links('android', doc, metadata, [])
        self.assertEqual(len(result['bindings']), 1)
        self.assertEqual(result['bindings'][0]['channel'], 'beta')
        self.assertEqual(result['bindings'][0]['offer']['arch'], '')

    def test_source_variant_binding_cannot_silently_change(self):
        api = self.api()
        doc, metadata = fixture()
        url = next(iter(metadata))
        doc['directories'][0]['offers'][0]['source_binding'] = {
            'platform': 'ios', 'url': url, 'branch': '26', 'variant': 'demo'}
        self.assertEqual(api.compile_links('ios', doc, metadata, [])['bindings'], [])


if __name__ == '__main__':
    unittest.main()
