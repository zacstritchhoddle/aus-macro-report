"""The commodities section against the RBA's own Index of Commodity Prices release.

The fixtures are the RBA's December 2026 release (tests/fixtures/page/rba_icp_release_2026-12.json) and the matching
months of its table I2 (rba_commodity_prices_i2_2024-11_to_2026-12.json), as the workflow saved them. The expected
figures are the ones the release's sentences state, typed here from the release text.
"""
import copy
import json
import re
import unittest
from pathlib import Path

from ausmacro import compare, data, registry, report

FIXTURES = Path(__file__).parent / "fixtures" / "page"
RELEASE = json.loads((FIXTURES / "rba_icp_release_2026-12.json").read_text())
I2 = json.loads((FIXTURES / "rba_commodity_prices_i2_2024-11_to_2026-12.json").read_text())


def commodity_data(release=RELEASE) -> data.Data:
    raw = {"rba_commodity_prices": copy.deepcopy(I2)}
    if release is not None:
        raw["rba_icp_release"] = copy.deepcopy(release)
    d = data.Data(raw=raw, manifest={}, registry=registry.load())
    data._commodities(d)
    return d


def text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


class ReleaseFiguresTests(unittest.TestCase):
    def test_reads_every_change_the_release_states(self):
        rel = data.icp_release(RELEASE)
        self.assertEqual(rel.month, "2026-12")
        self.assertEqual(rel.figures, {
            ("all", "SDR", "2026-12"): -1.3,   # "the index decreased by 1.3 per cent ... in SDR terms"
            ("all", "SDR", "2026-11"): -3.5,   # "after decreasing by 3.5 per cent in November"
            ("all", "AD", "2026-12"): 1.4,     # "In Australian dollar terms, the index increased by 1.4 per cent"
            ("all", "SDR", "year"): 7.5,       # "Over the past year, the index has increased by 7.5 per cent in SDR"
            ("all", "AD", "year"): 6.7,        # "increased by 6.7 per cent in Australian dollar terms"
            ("spot", "SDR", "2026-12"): -1.3,  # "Using spot prices ... decreased by 1.3 per cent in December"
            ("spot", "SDR", "year"): 7.7,      # "remains 7.7 per cent higher over the past year"
        })
        self.assertEqual(rel.preliminary, {"2026-12"})

    def test_a_figure_stated_twice_differently_is_dropped(self):
        rel = copy.deepcopy(RELEASE)
        rel["paragraphs"].append("Over the past year, the index has increased by 9.9 per cent in SDR terms.")
        self.assertNotIn(("all", "SDR", "year"), data.icp_release(rel).figures)

    def test_a_month_in_the_previous_year_takes_that_year(self):
        rel = {"title": "Index of Commodity Prices January 2027",
               "paragraphs": ["Preliminary estimates for January indicate that the index increased by 0.4 per cent "
                              "in SDR terms, after decreasing by 1.3 per cent in December."]}
        got = data.icp_release(rel)
        self.assertEqual(got.figures, {("all", "SDR", "2027-01"): 0.4, ("all", "SDR", "2026-12"): -1.3})
        self.assertEqual(got.preliminary, {"2027-01"})


class CommodityLeadTests(unittest.TestCase):
    def test_lead_prints_the_release_figures(self):
        # The levels give -1.249 (Dec), -3.445 (Nov), 7.58 (year, SDR) and 6.80 (year, A$), which round to figures
        # the release contradicts: -1.2, -3.4, 7.6 and 6.8.
        lead = text(report.commodities(commodity_data()).lead)
        self.assertIn("rose 1.4% in Australian dollars in December 2026 (preliminary estimate), but fell 1.3% in SDR", lead)
        self.assertIn("rose 6.7% in Australian dollars and 7.5% in SDR", lead)
        self.assertNotIn("1.2%", lead)
        self.assertNotIn("7.6%", lead)

    def test_without_a_release_for_the_month_the_changes_come_from_the_levels(self):
        older = copy.deepcopy(RELEASE)
        older["title"] = "Index of Commodity Prices November 2026"
        lead = text(report.commodities(commodity_data(older)).lead)
        self.assertIn("rose 1.5% in Australian dollars in December 2026, but fell 1.2% in SDR", lead)
        self.assertNotIn("preliminary", lead)

    def test_preliminary_month_is_marked_in_charts(self):
        body = text(report.commodities(commodity_data()).body)
        self.assertIn("December 2026: preliminary estimate", body)   # under the chart's title
        self.assertIn("Dec 2026 (preliminary estimate) 110.7", body)    # its data table
        self.assertIn("Nov 2026 112.1", body)                           # earlier months carry no note


class CommodityCompareTests(unittest.TestCase):
    def test_compare_carries_the_release_figure_and_the_note(self):
        d = commodity_data()
        rows = {r["k"]: r for r in compare.payload(d, report.label)["series"]}
        self.assertEqual(rows["icp_m_AI_AD"]["v"][-1], 1.4)  # the levels give 1.477, shown as 1.5
        self.assertEqual(rows["icp_m_AI_SDR"]["v"][-1], -1.3)
        self.assertEqual(rows["icp_m_AI_SDR"]["v"][-2], -3.5)
        self.assertEqual(rows["icp_y_AI_SDR"]["v"][-1], 7.5)
        self.assertEqual(rows["icp_m_AI_SDR"]["nt"], {"2026-12": "preliminary estimate"})
        self.assertTrue(rows["icp_m_AI_SDR"]["b"].endswith("November 2026 and December 2026 as stated in the RBA's release"))


class ReleaseVerdictTests(unittest.TestCase):
    """The release's own sentences are tested against the changes calculated from the published levels, not against
    the release's figures that the page puts in their place; the verdict shows the figure the page shows."""

    def verdict(self, sentence: str):
        from ausmacro import quotes, verdict
        d = commodity_data()
        q = quotes.Quote(text=sentence, publisher="RBA", document="Index of Commodity Prices", date="2026-12-18",
                         url="")
        return verdict.check(q, d, "commodities")

    def test_a_direction_the_levels_contradict_is_not_matched(self):
        # The levels give -1.249% for December in SDR terms: a fall, not a rise.
        v = self.verdict("Preliminary estimates for December indicate that the index increased by 1.3 per cent in "
                         "SDR terms.")
        self.assertIsNotNone(v)
        self.assertEqual(v.kind, "inconsistent")

    def test_the_release_figure_is_shown_and_the_calculated_change_is_noted(self):
        v = self.verdict("Preliminary estimates for December indicate that the index decreased by 1.3 per cent in "
                         "SDR terms.")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("fell 1.3%", v.text)
        self.assertIn("is 1.2%, 0.1 percentage points from the release's figure", v.text)


if __name__ == "__main__":
    unittest.main()
