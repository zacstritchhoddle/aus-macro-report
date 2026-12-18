import unittest

from ausmacro import fetch, glossary, registry


class RegistryTests(unittest.TestCase):
    def test_every_source_has_a_handler_and_a_secure_address(self):
        for sid, s in registry.load().items():
            self.assertIsNotNone(fetch.handler_for(s), sid)
            self.assertTrue(s.url.startswith("https://"), sid)

    def test_every_term_names_a_registered_glossary(self):
        sources = registry.load()
        for t in glossary.terms():
            self.assertIn(t.source, sources, t.id)
            self.assertEqual(sources[t.source].kind, "glossary", t.id)


if __name__ == "__main__":
    unittest.main()
