import importlib
import unittest


class ChannelGateTests(unittest.TestCase):
    def test_missing_source_route_or_channel_is_a_publication_failure(self):
        module = importlib.import_module('cloud.check_channels')
        self.assertTrue(hasattr(module, 'require_complete'))
        self.assertEqual(module.require_complete({'rows':[{'status':'displayed'}]})['displayed'],1)
        for status in ('missing_page','missing_source_href'):
            with self.assertRaises(ValueError):
                module.require_complete({'rows':[{'status':'displayed'},{'status':status}]})
        with self.assertRaises(ValueError):
            module.require_complete({'rows':[]})

    def test_resolved_upstream_target_missing_from_catalog_is_not_success(self):
        module = importlib.import_module('cloud.check_channels')
        with self.assertRaisesRegex(ValueError,'upstream'):
            module.require_complete({'rows':[{'status':'displayed'}],
                                     'upstream':[{'resource_id':'588','missing_catalog_targets':['https://example.test/missing']}]})


if __name__ == '__main__':unittest.main()
