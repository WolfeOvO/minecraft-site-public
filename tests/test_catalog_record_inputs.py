"""Route-owned inputs stay exact without whole-history or Wiki aggregation."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool


class RecordInputTests(unittest.TestCase):
    def test_route_inputs_match_legacy_compilation_with_point_wiki_queries(self):
        from minecraft.catalog.record_inputs import prepare_route_inputs
        from minecraft.catalog.history import load_compatibility,load_editorial
        from minecraft.catalog.editorial import compile_editorial
        from minecraft.wiki_private_fixes import repair_cache
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);root=base/'catalog';data=base/'data'
            (root/'compatibility').mkdir(parents=True);(root/'editorial/android').mkdir(parents=True);data.mkdir()
            route='download/android/1-20/1-20-0/index.html'
            (root/'compatibility/android.json').write_text(json.dumps({'schema_version':1,
                'kind':'historical-route-fragments','platform':'android',
                'pages':[{'route':route,'anchors':['old-anchor'],'sha256':'a'*64}]}))
            prose={'schema_version':1,'route':route,'publication_sha256':'a'*64,
                   'nodes':[{'tag':'p','attrs':{},'children':['literal github 1.20.0']}]}
            (root/'editorial/android/one.json').write_text(json.dumps(prose))
            wiki={'基岩版1.20.0':{'blocks':[],'title':'基岩版1.20.0'},
                  'unrelated':{'blocks':[{'kind':'p','text':'other'}]}}
            (data/'wiki_content.json').write_text(json.dumps(wiki))
            expected={k:compile_editorial(v,repair_cache(wiki)) for k,v in load_editorial(root).items()}
            with RecordSpool(base/'state.sqlite') as spool:
                actual=prepare_route_inputs(root,data,spool,platforms=('android',))
                self.assertEqual(dict(actual['editorial']),expected)
                self.assertEqual(dict(actual['compatibility']),load_compatibility(root,platforms=('android',))['routes'])
                self.assertEqual(actual['editorial'].get('absent'),None)

    def test_duplicate_route_and_unbound_editorial_fail_closed(self):
        from minecraft.catalog.record_inputs import prepare_route_inputs
        for bad in ('duplicate','unbound'):
            with self.subTest(bad=bad),tempfile.TemporaryDirectory() as folder:
                base=Path(folder);root=base/'catalog';data=base/'data'
                (root/'compatibility').mkdir(parents=True);(root/'editorial/android').mkdir(parents=True);data.mkdir()
                (root/'compatibility/android.json').write_text(json.dumps({'schema_version':1,
                    'kind':'historical-route-fragments','platform':'android','pages':[]}))
                row={'route':'download/android/a/index.html','publication_sha256':'a'*64,'nodes':[]}
                if bad=='unbound':row.pop('publication_sha256')
                for name in (('one','two') if bad=='duplicate' else ('one',)):
                    (root/'editorial/android'/(name+'.json')).write_text(json.dumps(row))
                with RecordSpool(base/'state.sqlite') as spool,self.assertRaises(ValueError):
                    prepare_route_inputs(root,data,spool,platforms=('android',))


if __name__=='__main__':unittest.main()
