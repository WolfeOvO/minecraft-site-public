"""Streaming records retain exact raw keys and numeric JSON semantics."""
from pathlib import Path
import importlib.util
import json
import tempfile
import unittest


class StreamingTests(unittest.TestCase):
    def test_nested_metadata_walks_the_complete_document_without_loading_catalog(self):
        from minecraft.catalog.streaming import read_metadata
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'source.json'
            value={'catalogs':{'mcbe':{'__source':'固定来源','unknown':1,
                                     'data':{'versions':['large'*5000]}}},'trailer':{}}
            path.write_text(json.dumps(value,ensure_ascii=False))
            for backend in ('python','yajl2_c'):
                self.assertEqual(read_metadata(path,('catalogs','mcbe'),exclude=('data',),
                                               max_bytes=64,backend=backend),
                                 {'__source':'固定来源','unknown':1})
            path.write_text('{"catalogs":{"mcbe":{"__source":"fixed","data":{}}},"trailer":{"x":1,"x":2}}')
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                read_metadata(path,('catalogs','mcbe'),exclude=('data',))

    def test_read_metadata_skips_large_collections_but_validates_them(self):
        from minecraft.catalog.streaming import read_metadata
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'source.json'
            path.write_text(json.dumps({'device':'android','unknown_legal':{'a':1},
                                        'versions':[{'text':'x'*10000} for _ in range(10)]}))
            self.assertEqual(read_metadata(path,exclude=('versions',),max_bytes=100),
                             {'device':'android','unknown_legal':{'a':1}})
            path.write_text('{"device":"android","versions":[{"x":1,"x":2}]}')
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                read_metadata(path,exclude=('versions',),max_bytes=100)

    def test_array_records_preserve_literal_keys_unicode_and_numbers(self):
        self.assertIsNotNone(importlib.util.find_spec('minecraft.catalog.streaming'),
                             'Strict streaming reader has not been implemented')
        from minecraft.catalog.streaming import iter_array, iter_object
        obj = {'versions': [{'v': '1.20.0.01 [MCARC trial]', 'n': 2**80,
                             'x': 1.25, 'text': '𠀀\n中文',
                             'url': 'https://example.test/a.b?a=1&a=2'}],
               'entries': {'https://example.test/a.b?a=1&a=2': {'n': 3}}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            path.write_text(json.dumps(obj, ensure_ascii=False))
            self.assertEqual(list(iter_array(path, ('versions',), max_record_bytes=4096)), obj['versions'])
            self.assertEqual(dict(iter_object(path, ('entries',), max_record_bytes=4096)), obj['entries'])

    def test_invalid_unselected_data_and_oversized_records_fail_closed(self):
        from minecraft.catalog.streaming import iter_array
        bodies = [b'{"versions":[{"x":1,"x":2}]}',
                  b'{"versions":[],"unused":{"x":1,"x":2}}',
                  b'{"versions":[1]} {"extra":2}',
                  b'{"versions":[NaN]}', b'{"versions":["\xff"]}',
                  b'{"versions":[', b'{"other":[]}']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            for body in bodies:
                with self.subTest(body=body):
                    path.write_bytes(body)
                    with self.assertRaises(ValueError):
                        list(iter_array(path, ('versions',), max_record_bytes=4096))
            path.write_text(json.dumps({'versions': [{'text': 'x' * 500}]}))
            with self.assertRaisesRegex(ValueError, 'byte budget'):
                list(iter_array(path, ('versions',), max_record_bytes=200))

    def test_normalized_key_collisions_are_never_merged(self):
        from minecraft.catalog.streaming import iter_object
        records = {'a.b/c?x=1&x=2': {'n': -0.0}, 'a.b/c?x=2&x=1': {'n': 2**80}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            path.write_text(json.dumps(records))
            self.assertEqual(dict(iter_object(path)), records)

    def test_validates_both_backends_and_preserves_negative_zero(self):
        import ijson
        import math
        from minecraft.catalog.streaming import iter_array
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            path.write_text('{"versions":[{"n":1208925819614629174706176,"x":-0.0}]}')
            for backend in ('python', 'yajl2_c'):
                with self.subTest(backend=backend):
                    row = next(iter_array(path, ('versions',), backend=backend))
                    self.assertEqual(row['n'], 2**80)
                    self.assertEqual(math.copysign(1, row['x']), -1)

    def test_counts_nested_collections_without_materializing_records(self):
        from minecraft.catalog.streaming import collection_counts
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'source.json'
            path.write_text(json.dumps({'versions':[{'offers':[1,2]},{'offers':[3]}],
                                        'routes':{'https://test/a.b':{'controls':[1,2]}}}))
            counts = collection_counts(path,[('versions',),('versions','*','offers'),('routes',)])
            self.assertEqual(counts,{('versions',):2,('versions','*','offers'):3,('routes',):1})
            path.write_text('{"versions":[],"unused":{"a":1,"a":2}}')
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                collection_counts(path,[('versions',)])

    def test_disposition_count_excludes_adapter_summary_object_keys(self):
        from minecraft.catalog.streaming import collection_counts
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'source.json'
            path.write_text(json.dumps({'adapters':{'wiki':{
                'applied':[{},{}],'rejected':[{}],'counts':{'applied':2,'rejected':1},
                'fingerprint':'not-a-disposition'}}}))
            result=collection_counts(path,[('adapters','*','*')],container_type='array')
            self.assertEqual(result[('adapters','*','*')],3)


if __name__ == '__main__':
    unittest.main()
