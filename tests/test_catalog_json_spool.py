"""Nested source collections are disk-indexed, not giant record values."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool


class JsonSpoolTests(unittest.TestCase):
    def test_new_children_preserve_literal_order_sizes_and_atomic_rejection(self):
        from minecraft.catalog.json_spool import JsonSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'input.json'
            path.write_text('{"items":[{"x":1}],"tail":true}')
            with RecordSpool(root/'state.sqlite',max_record_bytes=1024) as spool:
                nodes=JsonSpool(spool);node=nodes.import_file('fixture',path)
                items=nodes.at('fixture',('items',))
                added=nodes.add_child(items,'1',{'text':'中文','unknown':2**80})
                nodes.add_child(node,'https://example.test/a?x=1&x=2',{'kept':True})
                expected={'items':[{'x':1},{'text':'中文','unknown':2**80}],
                          'tail':True,'https://example.test/a?x=1&x=2':{'kept':True}}
                self.assertEqual(nodes.value(added),expected['items'][1])
                self.assertEqual(nodes.value(node),expected)
                self.assertEqual(nodes.byte_size(node),len(json.dumps(expected,ensure_ascii=False,separators=(',',':')).encode()))
                for parent,key,value in ((items,'3',{}),(node,'tail',False),(node,'huge','x'*1100)):
                    with self.subTest(key=key),self.assertRaises(ValueError):
                        nodes.add_child(parent,key,value)
                    self.assertEqual(nodes.value(node),expected)

    def test_record_replacement_updates_ancestor_sizes_and_preserves_order(self):
        from minecraft.catalog.json_spool import JsonSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'input.json'
            path.write_text('{"items":[{"x":1},{"x":2}],"tail":true}')
            with RecordSpool(root/'state.sqlite') as spool:
                nodes=JsonSpool(spool);node=nodes.import_file('fixture',path)
                target=nodes.at('fixture',('items','0'))
                nodes.replace(target,{'x':1,'text':'中文'*100})
                expected={'items':[{'x':1,'text':'中文'*100},{'x':2}],'tail':True}
                self.assertEqual(nodes.value(node),expected)
                self.assertEqual(nodes.byte_size(node),len(json.dumps(expected,ensure_ascii=False,separators=(',',':')).encode()))
                with self.assertRaisesRegex(ValueError,'budget'):nodes.value(node,max_bytes=100)

    def test_point_lookup_cost_does_not_scan_unrelated_sibling_nodes(self):
        from minecraft.catalog.json_spool import JsonSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'input.json'
            path.write_text(json.dumps({'key-'+str(i):i for i in range(3000)}))
            with RecordSpool(root/'state.sqlite') as spool:
                nodes=JsonSpool(spool);node=nodes.import_file('fixture',path)
                steps=[]
                spool.connection.set_progress_handler(lambda:steps.append(1) or 0,1)
                child=nodes.child(node,'key-2999')
                spool.connection.set_progress_handler(None,0)
                self.assertEqual(nodes.value(child),2999)
                self.assertLess(len(steps),100,'Exact child lookup scanned unrelated siblings')

    def test_streamed_digest_matches_legacy_semantics_for_nested_trees(self):
        from minecraft.catalog.json_spool import JsonSpool
        from minecraft.directory_links import digest,CAPTURE_CLOCKS
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'input.json'
            value={'z':[{'n':i,'generated_at':123,'literal':'中文𠀀"\\'} for i in range(200)],
                   'a':{'captured_at':'old','b':True,'n':2**80},'retrieved_at':'clock'}
            path.write_text(json.dumps(value,ensure_ascii=False))
            with RecordSpool(root/'spool.sqlite') as spool:
                nodes=JsonSpool(spool);node=nodes.import_file('fixture',path)
                self.assertEqual(nodes.digest(node,omit_keys=CAPTURE_CLOCKS),digest(value))

    def test_exact_key_paths_and_nested_arrays_are_bounded_and_ordered(self):
        from minecraft.catalog.json_spool import JsonSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            path=root/'input.json'
            key='https://example.test/a.b?x=1&x=2'
            value={'entries':{key:{'unknown':'中文𠀀','files':[{'ordinal':i,'n':2**80} for i in range(200)]}},
                   'empty':{},'array':[],'zero':-0.0}
            path.write_text(json.dumps(value,ensure_ascii=False))
            with RecordSpool(root/'spool.sqlite') as spool:
                document=JsonSpool(spool)
                document.import_file('fixture',path)
                node=document.at('fixture',('entries',key))
                self.assertEqual(document.header(node,exclude=('files',),max_bytes=64),{'unknown':'中文𠀀'})
                with self.assertRaisesRegex(ValueError,'budget'):
                    document.value(node,max_bytes=128)
                rows=document.children(document.child(node,'files'))
                self.assertEqual([document.value(n) for _,n in rows],value['entries'][key]['files'])
                self.assertEqual(document.value(document.at('fixture',('empty',))),{})
                self.assertEqual(document.value(document.at('fixture',('array',))),[])
                self.assertEqual(document.value(document.at('fixture',('zero',))),-0.0)
                with self.assertRaises(KeyError):document.at('fixture',('entries',key+' '))
                with self.assertRaisesRegex(ValueError,'Duplicate'):
                    document.import_file('fixture',path)

    def test_invalid_unselected_data_never_commits_a_partial_namespace(self):
        from minecraft.catalog.json_spool import JsonSpool
        for body in ('{"selected":[],"other":{"x":1,"x":2}}','{"a":[1]} {}','{"n":NaN}','{"x":['):
            with self.subTest(body=body),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);path=root/'input.json';path.write_text(body)
                with RecordSpool(root/'spool.sqlite') as spool:
                    document=JsonSpool(spool)
                    with self.assertRaises(ValueError):document.import_file('fixture',path)
                    with self.assertRaises(KeyError):document.at('fixture')
                    path.write_text('{"correct":true}')
                    document.import_file('fixture',path)
                    self.assertEqual(document.value(document.at('fixture')),{'correct':True})

    def test_backends_preserve_numeric_types_and_object_order(self):
        from minecraft.catalog.json_spool import JsonSpool
        import math
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'input.json'
            path.write_text('{"z":1208925819614629174706176,"a":-0.0,"f":1.25,"b":true,"none":null}')
            with RecordSpool(root/'spool.sqlite') as spool:
                document=JsonSpool(spool)
                for backend in ('python','yajl2_c'):
                    document.import_file(backend,path,backend=backend)
                    row=document.value(document.at(backend))
                    self.assertEqual(list(row),['z','a','f','b','none'])
                    self.assertIs(type(row['z']),int)
                    self.assertEqual(row['z'],2**80)
                    self.assertEqual(math.copysign(1,row['a']),-1)
                    self.assertIs(type(row['b']),bool)


if __name__=='__main__':unittest.main()
