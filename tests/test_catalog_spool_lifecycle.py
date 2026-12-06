"""Reclaim compiler-only state without touching committed snapshot evidence."""
from pathlib import Path
import json
import tempfile
import threading
import unittest

from minecraft.catalog.json_spool import JsonSpool
from minecraft.catalog.spool import RecordSpool


class SpoolLifecycleTests(unittest.TestCase):
    def test_new_spool_uses_incremental_vacuum_and_releases_named_state(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source.json'
            source.write_text(json.dumps({'items': [{'id': i, 'text': 'x' * 300} for i in range(20)]}),
                              encoding='utf-8')
            with RecordSpool(root / 'state.sqlite') as spool:
                self.assertEqual(spool.connection.execute('PRAGMA auto_vacuum').fetchone()[0], 2)
                spool.put('discard', 'one', {'value': 'x' * 100})
                spool.put('retain', 'one', {'value': 'keep'})
                JsonSpool(spool).import_file('discard-tree', source)
                released = spool.release_namespaces(
                    ('discard',), json_namespaces=('discard-tree',), receipt_key='after-shared')
                self.assertEqual(released['records']['discard'], 1)
                self.assertGreater(released['json_nodes'], 0)
                self.assertFalse(spool.contains('discard', 'one'))
                self.assertTrue(spool.contains('retain', 'one'))
                self.assertFalse(JsonSpool(spool).contains('discard-tree'))
                repeated = spool.release_namespaces(
                    ('discard',), json_namespaces=('discard-tree',), receipt_key='after-shared')
                self.assertTrue(repeated['already_released'])
                compacted = spool.compact()
                self.assertEqual(compacted['auto_vacuum'], 2)
                self.assertEqual(spool.count('retain'), 1)

    def test_release_rejects_compilation_checkpoint_namespaces(self):
        with tempfile.TemporaryDirectory() as folder:
            with RecordSpool(Path(folder) / 'state.sqlite') as spool:
                with self.assertRaises(ValueError):
                    spool.release_namespaces(('compilation-complete',), receipt_key='unsafe')
                with self.assertRaises(ValueError):
                    spool.release_namespaces(namespace_prefixes=('cleanup',), receipt_key='unsafe')

    def test_interrupted_release_resumes_from_committed_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.sqlite'
            with RecordSpool(path) as spool:
                spool.put('large', 'a', {'value': 'a' * (6 * 1024**2)})
                spool.put('large', 'b', {'value': 'b' * (6 * 1024**2)})
                original = spool._incremental_vacuum
                calls = 0

                def interrupt_after_first_batch(maximum=None):
                    nonlocal calls
                    calls += 1
                    if calls == 1:
                        raise RuntimeError('injected interruption')
                    return original(maximum)

                spool._incremental_vacuum = interrupt_after_first_batch
                with self.assertRaisesRegex(RuntimeError, 'injected interruption'):
                    spool.release_namespaces(('large',), receipt_key='resumable')
                self.assertEqual(spool.count('large'), 1)
                self.assertTrue(spool.connection.execute(
                    'SELECT 1 FROM cleanup_progress WHERE receipt_key=?', ('resumable',)).fetchone())

            with RecordSpool(path) as spool:
                receipt = spool.release_namespaces(('large',), receipt_key='resumable')
                self.assertEqual(spool.count('large'), 0)
                self.assertEqual(receipt['records']['large'], 2)
                self.assertFalse(spool.connection.execute(
                    'SELECT 1 FROM cleanup_progress WHERE receipt_key=?', ('resumable',)).fetchone())

    def test_two_connections_can_release_same_namespace_concurrently(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.sqlite'
            with RecordSpool(path) as spool:
                spool.put('large', 'a', {'value': 'a' * (9 * 1024**2)})
                spool.put('large', 'b', {'value': 'b' * (9 * 1024**2)})
                spool.checkpoint()

            selected_barrier = threading.Barrier(2)

            class Rows:
                def __init__(self, rows):
                    self.rows = rows

                def __iter__(self):
                    return iter(self.rows)

                def close(self):
                    pass

            class Connection:
                def __init__(self, connection):
                    self.connection = connection

                def __getattr__(self, name):
                    return getattr(self.connection, name)

                def execute(self, sql, parameters=()):
                    cursor = self.connection.execute(sql, parameters)
                    if (sql.startswith('SELECT key,length(CAST(body AS BLOB)) FROM records')
                            and not self.connection.in_transaction):
                        rows = cursor.fetchall()
                        selected_barrier.wait(timeout=15)
                        return Rows(rows)
                    return cursor

            outcomes = []
            failures = []

            def release():
                try:
                    with RecordSpool(path) as spool:
                        spool.connection = Connection(spool.connection)
                        outcomes.append(spool.release_namespaces(('large',), receipt_key='shared'))
                except BaseException as error:
                    failures.append(error)

            workers = [threading.Thread(target=release) for _ in range(2)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=25)
            self.assertFalse(any(worker.is_alive() for worker in workers), 'release workers did not finish')
            self.assertEqual(failures, [])
            self.assertEqual(len(outcomes), 2)
            with RecordSpool(path) as spool:
                self.assertEqual(spool.count('large'), 0)
                self.assertEqual(spool.get('cleanup-state', 'shared')['records']['large'], 2)
                self.assertFalse(spool.connection.execute(
                    'SELECT 1 FROM cleanup_progress WHERE receipt_key=?', ('shared',)).fetchone())

    def test_release_reduces_allocated_file_bytes_and_drains_free_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.sqlite'
            with RecordSpool(path) as spool:
                spool.put('retain', 'one', {'keep': True})
                for number in range(8):
                    spool.put('discard', str(number), {'body': 'x' * (1024**2)})
                spool.checkpoint()
                before = path.stat().st_blocks * 512
                spool.release_namespaces(('discard',), receipt_key='physical')
                self.assertLess(path.stat().st_blocks * 512, before - 4 * 1024**2)
                self.assertEqual(spool.connection.execute('PRAGMA freelist_count').fetchone()[0], 0)
                self.assertEqual(spool.get('retain', 'one'), {'keep': True})

    def test_platform_index_rows_are_reclaimed_only_for_registered_staging_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            with RecordSpool(Path(folder) / 'state.sqlite') as spool:
                spool.connection.execute('CREATE TABLE display_candidates '
                                         '(platform TEXT, owner TEXT, PRIMARY KEY(platform,owner))')
                spool.connection.execute('INSERT INTO display_candidates VALUES (?,?)',
                                         ('android','version:one'))
                spool.connection.execute('INSERT INTO display_candidates VALUES (?,?)',
                                         ('java','version:two'))
                spool.connection.execute('CREATE TABLE shard_offer_ids '
                                         '(namespace TEXT,id TEXT,PRIMARY KEY(namespace,id)) WITHOUT ROWID')
                spool.connection.executemany('INSERT INTO shard_offer_ids VALUES (?,?)',
                                             [('platform:android','offer:a'),('platform:java','offer:j')])
                spool.checkpoint()
                receipt=spool.release_platform_indices('android',receipt_key='android-indices',
                    tables=('display_candidates','shard_offer_ids'))
                self.assertEqual(receipt['rows']['display_candidates'],1)
                self.assertEqual(receipt['rows']['shard_offer_ids'],1)
                self.assertEqual(spool.connection.execute(
                    'SELECT COUNT(*) FROM display_candidates WHERE platform=?',('android',)).fetchone()[0],0)
                self.assertEqual(spool.connection.execute(
                    'SELECT COUNT(*) FROM display_candidates WHERE platform=?',('java',)).fetchone()[0],1)
                self.assertEqual(spool.connection.execute(
                    'SELECT COUNT(*) FROM shard_offer_ids WHERE namespace=?',('platform:java',)).fetchone()[0],1)
                self.assertTrue(spool.release_platform_indices(
                    'android',receipt_key='android-indices',
                    tables=('display_candidates','shard_offer_ids'))['already_released'])
                with self.assertRaisesRegex(ValueError,'not reclaimable'):
                    spool.release_platform_indices('android',receipt_key='unsafe',tables=('shard_assignment',))

    def test_global_staging_tables_are_dropped_only_under_exact_registered_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            with RecordSpool(Path(folder) / 'state.sqlite') as spool:
                spool.connection.execute('CREATE TABLE directory_tree_visit (key TEXT PRIMARY KEY)')
                spool.connection.execute('INSERT INTO directory_tree_visit VALUES (?)',('unreachable',))
                spool.checkpoint()
                released=spool.release_global_indices(('directory_tree_visit',),
                                                       receipt_key='all-platform-evidence')
                self.assertEqual(released['rows']['directory_tree_visit'],1)
                self.assertFalse(spool.connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='directory_tree_visit'").fetchone())
                repeated=spool.release_global_indices(('directory_tree_visit',),
                                                      receipt_key='all-platform-evidence')
                self.assertTrue(repeated['already_released'])
                with self.assertRaisesRegex(ValueError,'not reclaimable'):
                    spool.release_global_indices(('shard_assignment',),receipt_key='unsafe')


if __name__ == '__main__':
    unittest.main()
