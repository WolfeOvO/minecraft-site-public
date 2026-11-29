"""Stable visitor targets are compiled before rendering restricted source nodes."""
from copy import deepcopy
from pathlib import Path
import importlib
import json
import tempfile
import unittest


class CatalogTargetTests(unittest.TestCase):
    def test_mcappx_node_compiles_to_exact_landing_and_preserves_raw_key(self):
        api=importlib.import_module('minecraft.catalog.targets')
        original={'v':'1.20.0.1','device':'windows','meta':{},'offers':[
            {'source':'mcappx','url':'https://dl.mcappx.com/example','arch':'x64',
             'source_ref':{'raw_version':'1.20.0.1','page':'https://www.mcappx.com/bedrock/1.20/1.20.0.1/'}}]}
        frozen=deepcopy(original)
        result=api.resolve_targets(original,{})
        self.assertEqual(original,frozen)
        self.assertEqual(result['offers'][0]['catalog_target'],'https://www.mcappx.com/bedrock/1.20/1.20.0.1/')
        self.assertEqual(result['offers'][0]['url'],'https://dl.mcappx.com/example')

    def test_unknown_node_is_explicitly_unresolved_not_direct(self):
        api=importlib.import_module('minecraft.catalog.targets')
        version={'v':'1.0','device':'windows','offers':[{'source':'mcappx','url':'https://dl.mcappx.com/unknown'}]}
        result=api.resolve_targets(version,{})
        self.assertFalse(result['offers'][0]['catalog_visible'])
        self.assertEqual(result['offers'][0]['catalog_status'],'unresolved')

    def test_regional_mcdwei_nodes_are_excluded_by_named_policy(self):
        api=importlib.import_module('minecraft.catalog.targets')
        version={'v':'1.0','device':'windows','offers':[{'source':'mcdwei','url':'https://dl.mcappx.com/jp',
            'upstream':{'item':{'type':'mcappx-jp'}}}]}
        result=api.resolve_targets(version,{})
        self.assertFalse(result['offers'][0]['catalog_visible'])
        self.assertEqual(result['offers'][0]['catalog_policy'],'exclude_regional_mcappx_node')

    def test_catalog_compilation_retains_explicit_target_disposition(self):
        from minecraft.catalog.compile import compile_document
        from minecraft.catalog.presentation import plan_version
        api=importlib.import_module('minecraft.catalog.targets')
        version={'v':'1.0','device':'windows','offers':[{'source':'mcappx','url':'https://dl.mcappx.com/unknown'}]}
        resolved=api.resolve_targets(version,{})
        result=compile_document({'device':'windows','versions':[resolved]}, {'mcappx':{'label':'MCAPPX'}})
        offer=result['versions'][0]['offers'][0]
        self.assertFalse(offer['catalog_visible'])
        self.assertEqual(offer['catalog_status'],'unresolved')
        plan=plan_version(result['versions'][0],result['source_registry'])
        self.assertEqual(plan['entries'],[])
        self.assertEqual(len(plan['excluded']),1)


if __name__=='__main__':unittest.main()
