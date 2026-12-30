"""The report carries one name everywhere: AAMR, the Automated Australian Macroeconomic Report."""
import re
import unittest

from ausmacro import data, report

FULL = "Automated Australian Macroeconomic Report"


@unittest.skipUnless((data.DATA_ROOT / "manifest.json").exists(), "needs data/")
class NameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = report.build()

    def part(self, pattern):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.search(pattern, self.page, re.S)[0])).strip()

    def test_the_header_gives_the_short_name_the_full_name_and_the_month(self):
        self.assertRegex(self.part(r"<header.*?</header>"), rf"^AAMR {FULL} \w+ \d{{4}} Updated ")
        self.assertEqual(self.part(r"<h1.*?</h1>"), "AAMR")

    def test_the_footer_the_tab_and_shared_links_give_both_names(self):
        self.assertTrue(self.part(r"<footer.*?</footer>").startswith(f"AAMR {FULL} "))
        self.assertEqual(self.part(r"<title>.*?</title>"), f"AAMR: {FULL}")
        self.assertIn(f'<meta property="og:title" content="AAMR: {FULL}">', self.page)

    def test_search_engines_and_shared_links_are_given_the_reports_own_address(self):
        self.assertIn('<link rel="canonical" href="https://aamr.stritchhoddle.com/">', self.page)
        self.assertIn('<meta property="og:url" content="https://aamr.stritchhoddle.com/">', self.page)

    def test_about_credits_the_author_and_claims_no_endorsement(self):
        about = self.part(r'<section class="panel" id="about".*?</section>')
        self.assertIn(f"AAMR is built by {report.AUTHOR}. It is a personal project, not affiliated with the "
                      "University.", about)

    def test_the_old_name_is_gone(self):
        self.assertNotRegex(self.page, r"(?<!Automated )Australian Macroeconomic Report")


if __name__ == "__main__":
    unittest.main()
