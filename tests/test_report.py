"""Tests for the report's wording and layout helpers, and a build of the whole page from the fetched data when the
data folder is present (it is in the scheduled workflow, after the fetch)."""
import re
import unittest

from ausmacro import data, glossary, quotes, report, story, verdict

HAVE_DATA = (data.DATA_ROOT / "manifest.json").exists()


class HelperTests(unittest.TestCase):
    def test_figures_reads_decimals_and_fractions(self):
        self.assertEqual(verdict.figures("rose 4.9 per cent, then 3¼ per cent"), [(4.9, 1), (3.25, 2)])
        self.assertEqual(verdict.figures("no figures here"), [])

    def test_size_ranks_a_move_against_the_series_own_moves(self):
        steps = [0.1, -0.1, 0.2, -0.1, 0.1, 0.3, -0.2, 0.1, 0.1, -0.1]
        values, v = {}, 4.0
        for i, step in enumerate(steps + [0.0]):
            values[f"2025-{i + 1:02d}"] = round(v, 1)
            v += step
        s = data.Series("x", "x", values, "%", "monthly", "test")
        last = list(values)
        s.values[last[-1]] = s.values[last[-2]] + 0.5
        self.assertEqual(story.size(s, last[-2], last[-1]), "large")
        s.values[last[-1]] = s.values[last[-2]] + 0.1
        self.assertEqual(story.size(s, last[-2], last[-1]), "small")
        s.values[last[-1]] = s.values[last[-2]] + 0.2
        self.assertEqual(story.size(s, last[-2], last[-1]), "moderate")

    def test_short_prints_a_forecast_as_published(self):
        self.assertEqual([report.short(v) for v in (2.75, 3.5, 4.0)], ["2.75", "3.5", "4"])

    def test_axis_covers_the_values_in_at_most_five_steps(self):
        for values, band in (([1.9, 4.9], (2, 3)), ([-37728, 1538], None), ([0.68, 0.71], None)):
            lo, hi, step = report.axis(values, band)
            self.assertLessEqual(lo, min(values))
            self.assertGreaterEqual(hi, max(values))
            self.assertLessEqual(round((hi - lo) / step), 5)

    def test_period_names(self):
        self.assertEqual(story.period("2026-10"), "October 2026")
        self.assertEqual(story.period("2026-Q3"), "the September quarter 2026")
        self.assertEqual(story.period("2026-12-17"), "17 December 2026")

    def test_mid_sentence_names(self):
        self.assertEqual(story.mid("Unemployment rate"), "the unemployment rate")
        self.assertEqual(story.mid("Wage Price Index"), "the Wage Price Index")


@unittest.skipUnless(HAVE_DATA, "no fetched data")
class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = data.load()
        cls.html = report.build(cls.d)

    def test_every_term_has_a_definition_from_its_publisher(self):
        defs = glossary.definitions(self.d.raw, self.d.registry)
        self.assertEqual(set(defs), {t.id for t in glossary.terms()})
        for k, v in defs.items():
            self.assertTrue(v.text.strip(), k)
            self.assertTrue(v.url.startswith("https://"), k)

    def test_every_quote_is_cited_and_dated(self):
        for section, items in quotes.collect(self.d).items():
            for q in items:
                self.assertTrue(q.url.startswith("https://"), q.text)
                self.assertTrue(q.document, q.text)
                self.assertTrue(q.date, q.text)

    def test_every_section_is_on_the_page(self):
        ids = ["summary", "inflation", "labour", "activity", "external", "policy", "outlook", "upcoming", "about"]
        if "rba_commodity_prices" in self.d.raw:
            ids.append("commodities")
        for pid in ids:
            self.assertIn(f'id="{pid}"', self.html)

    def test_current_account_matches_the_release_table(self):
        """The API series against the same series in the release's own workbook (ABS Table 4, seasonally adjusted)."""
        table = self.d.raw["abs_bop_table4"]["values"]
        api = self.d["current_account"].values
        if max(table) != max(api):
            self.skipTest("the workbook and the Data API are on different releases, as on a release day")
        shared = sorted(set(table) & set(api))
        self.assertTrue(shared)
        for p in shared:
            self.assertAlmostEqual(api[p], table[p], places=0, msg=p)

    def test_no_missing_values_reach_the_page(self):
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", self.html, flags=re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        for bad in ("None", "nan", "{", "}"):
            self.assertNotIn(bad, text.split(), bad)


if __name__ == "__main__":
    unittest.main()
