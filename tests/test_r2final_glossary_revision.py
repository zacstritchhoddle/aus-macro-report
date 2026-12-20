"""A genuine revision of a glossary entry must not fail the page's own definition test, which the update job runs
before it publishes new content (fetch --check-page): a test that failed on it would hold the revised glossary back
every hour. The case is a short sentence added to the end of the ABS entry the trimmed mean and weighted median are
defined from, which does not mention either measure: the page's definitions stay as they were, so the test must
still pass."""
import copy
import datetime as dt
import importlib.util
import unittest
from pathlib import Path

from ausmacro import data, glossary, report

HAVE_DATA = (data.DATA_ROOT / "manifest.json").exists()


def page_tests():
    """tests/test_report.py, loaded by its path so that it runs here on other data."""
    spec = importlib.util.spec_from_file_location("page_tests_for_revision",
                                                  Path(__file__).resolve().parent / "test_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(HAVE_DATA, "no fetched data")
class GlossaryRevisionTests(unittest.TestCase):
    def test_a_sentence_added_to_an_entry_does_not_fail_the_definition_test(self):
        d = data.load()
        revised = copy.deepcopy(d)
        terms = [t for t in glossary.terms() if t.mentions]
        self.assertTrue(terms)  # the case needs a term defined from the sentences that mention it
        added = "Both measures are published each month."
        for t in terms:
            entry = revised.raw[t.source]["entries"][t.entry]
            self.assertNotIn(t.mentions.lower(), added.lower())
            entry["definition"] = entry["definition"].rstrip().rstrip(".") + ". " + added
        # The definitions on the page are the same before and after the revision.
        before, after = glossary.definitions(d.raw, d.registry), glossary.definitions(revised.raw, revised.registry)
        for t in terms:
            self.assertEqual(after[t.id].text.replace(glossary.CUT, "").strip(),
                             before[t.id].text.replace(glossary.CUT, "").strip())
        module = page_tests()
        case = module.BuildTests("test_every_term_has_a_whole_definition_from_its_publisher")
        module.BuildTests.d = revised
        module.BuildTests.html = report.build(revised, dt.datetime(2026, 12, 20, 9, tzinfo=report.ZONE))
        outcome = unittest.TestResult()
        case.run(outcome)
        self.assertEqual([str(e[1]).splitlines()[-1] for e in outcome.failures + outcome.errors], [])
        self.assertEqual(outcome.testsRun, 1)


if __name__ == "__main__":
    unittest.main()
