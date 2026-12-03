"""Disk records and relation edges cannot silently overwrite identity."""
from pathlib import Path
import importlib.util
import tempfile
import unittest


class RecordSpoolTests(unittest.TestCase):
    def test_compiler_round_trips_object_order_before_business_projection(self):
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            with RecordSpool(Path(folder)/'state.sqlite') as spool:
                row={'details':{'x64':{'n':1},'x86':{'n':2},'arm':{'n':3}},'v':'1.14.1'}
                spool.put('source','one',row)
                self.assertEqual(list(spool.get('source','one')['details']),['x64','x86','arm'])
                self.assertEqual(list(next(spool.iter_items('source'))[1]['details']),['x64','x86','arm'])
                spool.replace('source','one',row)
                self.assertEqual(list(spool.get('source','one')['details']),['x64','x86','arm'])

    def test_disk_records_reject_conflicts_and_preserve_cursor_order(self):
        self.assertIsNotNone(importlib.util.find_spec('minecraft.catalog.spool'),
                             'Disk-backed record spool has not been implemented')
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            with RecordSpool(Path(folder) / 'records.sqlite') as spool:
                spool.put('versions', 'b', {'v': '1.20.0.01', 'n': 2**80})
                spool.put('versions', 'a', {'v': '1.19'})
                self.assertEqual(spool.get('versions', 'b')['v'], '1.20.0.01')
                self.assertEqual([key for key, row in spool.iter_items('versions')], ['a', 'b'])
                with self.assertRaisesRegex(ValueError, 'Duplicate'):
                    spool.put('versions', 'b', {'v': 'changed'})
                spool.add_edge('members', 'a', 'b')
                self.assertEqual(list(spool.iter_targets('members', 'a')), ['b'])
                spool.add_edge('members', 'a', 'missing')
                with self.assertRaisesRegex(ValueError, 'Dangling'):
                    spool.validate_edges('members', 'versions')

    def test_spool_uses_fixed_cache_and_record_byte_budget(self):
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            with RecordSpool(Path(folder)/'bounded.sqlite',cache_kib=1024,max_record_bytes=1024) as spool:
                for index in range(400):
                    spool.put('versions',f'{index:05}',{'ordinal':index,'text':'x'*128})
                self.assertEqual(spool.connection.execute('PRAGMA cache_size').fetchone()[0],-1024)
                self.assertEqual(spool.connection.execute('PRAGMA temp_store').fetchone()[0],1)
                self.assertEqual(spool.count('versions'),400)
                self.assertEqual(sum(1 for _ in spool.iter_items('versions')),400)
                with self.assertRaisesRegex(ValueError,'byte budget'):
                    spool.put('versions','large',{'text':'x'*2048})
                self.assertFalse(spool.contains('versions','large'))

    def test_exception_rolls_back_current_transaction_without_losing_prior_checkpoint(self):
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'records.sqlite'
            with self.assertRaisesRegex(RuntimeError,'abort'):
                with RecordSpool(path) as spool:
                    spool.put('versions','kept',{'v':'1.20.0.01'})
                    spool.checkpoint()
                    spool.put('versions','unfinished',{'v':'2'})
                    raise RuntimeError('abort')
            with RecordSpool(path) as spool:
                self.assertTrue(spool.contains('versions','kept'))
                self.assertFalse(spool.contains('versions','unfinished'))


if __name__ == '__main__':
    unittest.main()
