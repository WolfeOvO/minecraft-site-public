import importlib
import tempfile
from pathlib import Path
import unittest


class CloudOutputTests(unittest.TestCase):
    def test_static_output_is_inseparable_from_fail_closed_edge(self):
        module = importlib.import_module('cloud.publish')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            (source / 'index.html').write_text('<article>real output</article>')
            worker = root / 'worker.mjs'
            worker.write_text('export default { fetch(){ return new Response("deny", {status:403}) }}')
            target = root / 'output'
            manifest = module.prepare(source, target, worker)
            self.assertEqual((target / 'index.html').read_bytes(), (source / 'index.html').read_bytes())
            self.assertEqual((target / '_worker.js').read_bytes(), worker.read_bytes())
            self.assertIn('"exclude": []', (target / '_routes.json').read_text())
            self.assertIn('private, no-store', (target / '_headers').read_text())
            self.assertEqual(manifest['static_files'], 1)

    def test_output_refuses_worker_or_routes_from_untrusted_source(self):
        module = importlib.import_module('cloud.publish')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            (source / '_worker.js').write_text('untrusted')
            worker = root / 'worker.mjs'
            worker.write_text('trusted')
            with self.assertRaises(ValueError):
                module.prepare(source, root / 'target', worker)


if __name__ == '__main__':
    unittest.main()
