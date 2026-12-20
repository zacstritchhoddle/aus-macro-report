"""Reading the RBA's Index of Commodity Prices release: which period, measure and currency each stated figure
belongs to, and keeping a stated figure only when the published index levels allow it.

The levels are the RBA's table I2 as saved in tests/fixtures/page; the sentences are written in the release's own
style. Expected changes from the levels are worked out here from those fixture levels."""
import copy
import json
import unittest
from pathlib import Path

from ausmacro import data, registry

FIXTURES = Path(__file__).parent / "fixtures" / "page"
RELEASE = json.loads((FIXTURES / "rba_icp_release_2026-12.json").read_text())
I2 = json.loads((FIXTURES / "rba_commodity_prices_i2_2024-11_to_2026-12.json").read_text())


def jan(*paragraphs):
    return data.icp_release({"title": "Index of Commodity Prices January 2027", "paragraphs": list(paragraphs)})


def dec_data(*paragraphs) -> data.Data:
    release = copy.deepcopy(RELEASE)
    if paragraphs:
        release["paragraphs"] = list(paragraphs)
    d = data.Data(raw={"rba_commodity_prices": copy.deepcopy(I2), "rba_icp_release": release}, manifest={},
                  registry=registry.load())
    data._commodities(d)
    return d


def level(sid: str, day: str) -> float:
    return I2[sid]["observations"][day]


class PeriodTests(unittest.TestCase):
    def test_twelve_months_to_a_month_is_the_year(self):
        got = jan("Over the 12 months to January, the index increased by 9.1 per cent in SDR terms.")
        self.assertEqual(got.figures, {("all", "SDR", "year"): 9.1})

    def test_since_a_month_last_year_is_the_year(self):
        got = jan("Since January last year, the index has risen by 9.1 per cent in SDR terms.")
        self.assertEqual(got.figures, {("all", "SDR", "year"): 9.1})

    def test_year_to_a_month_is_the_year(self):
        got = jan("Over the year to January, the index increased by 9.1 per cent in Australian dollar terms.")
        self.assertEqual(got.figures, {("all", "AD", "year"): 9.1})

    def test_a_month_alone_is_still_that_month(self):
        got = jan("Preliminary estimates for January indicate that the index increased by 0.4 per cent in SDR terms.")
        self.assertEqual(got.figures, {("all", "SDR", "2027-01"): 0.4})


class SubindexTests(unittest.TestCase):
    def test_a_named_subindex_is_not_the_index(self):
        for sentence in ("The bulk commodities index increased by 3.0 per cent in SDR terms in January.",
                         "The base metals index decreased by 2.0 per cent in SDR terms in January.",
                         "The rural index increased by 1.1 per cent in SDR terms in January."):
            with self.subTest(sentence):
                self.assertEqual(jan(sentence).figures, {})

    def test_spot_prices_lead_in_is_the_spot_measure_of_the_whole_index(self):
        got = jan("Using spot prices for the bulk commodities index, the index decreased by 1.3 per cent in January "
                  "in SDR terms, and remains 7.7 per cent higher over the past year.")
        self.assertEqual(got.figures, {("spot", "SDR", "2027-01"): -1.3, ("spot", "SDR", "year"): 7.7})


class MeasureTests(unittest.TestCase):
    def test_spot_applies_from_the_clause_that_names_it_on(self):
        got = jan("The index decreased by 1.3 per cent in SDR terms in January, while using spot prices for the bulk "
                  "commodities index, the index decreased by 1.5 per cent in January.")
        self.assertEqual(got.figures, {("all", "SDR", "2027-01"): -1.3, ("spot", "SDR", "2027-01"): -1.5})

    def test_places_each_figure_is_stated_to(self):
        got = jan("Over the past year, the index has increased by 7 per cent in SDR terms.",
                  "Preliminary estimates for January indicate that the index increased by 0.45 per cent in SDR terms.")
        self.assertEqual(got.decimals, {("all", "SDR", "year"): 0, ("all", "SDR", "2027-01"): 2})


class LevelBoundsTests(unittest.TestCase):
    def test_every_figure_of_the_december_2026_release_is_kept(self):
        d = dec_data()
        self.assertEqual(d["icp_m_AI_SDR"].values["2026-12"], -1.3)
        self.assertEqual(d["icp_m_AI_SDR"].values["2026-11"], -3.5)
        self.assertEqual(d["icp_m_AI_AD"].values["2026-12"], 1.4)
        self.assertEqual(d["icp_y_AI_SDR"].values["2026-12"], 7.5)
        # 109.9 / 102.9 (each within 0.05) is at least 6.70%, so 6.7 is kept only with its own rounding allowed for
        self.assertEqual(d["icp_y_AI_AD"].values["2026-12"], 6.7)
        self.assertEqual(d["icp_m_AIS_SDR"].values["2026-12"], -1.3)
        self.assertEqual(d["icp_y_AIS_SDR"].values["2026-12"], 7.7)
        self.assertEqual(len(d.stated), 7)

    def test_a_monthly_figure_the_levels_refute_keeps_the_calculated_change(self):
        # Levels 108.3 (Nov) and 109.9 (Dec) give a rise of about 1.5%, not 6.7%
        d = dec_data("Preliminary estimates for December indicate that the index decreased by 1.3 per cent in SDR "
                     "terms. In Australian dollar terms, the index increased by 6.7 per cent in December.")
        expected = (level("GRCPAIAD", "2026-12-31") / level("GRCPAIAD", "2026-11-30") - 1) * 100
        self.assertAlmostEqual(d["icp_m_AI_AD"].values["2026-12"], expected, places=9)
        self.assertNotIn(("icp_m_AI_AD", "2026-12"), d.stated)
        self.assertEqual(d["icp_m_AI_SDR"].values["2026-12"], -1.3)

    def test_an_unlabelled_sentence_in_a_past_year_paragraph_is_not_taken_as_the_year(self):
        # The paragraph's last sentence gives December's monthly A$ change; the year's A$ change from the levels is
        # about 6.8%, so 1.4 cannot be it
        d = dec_data("Preliminary estimates for December indicate that the index decreased by 1.3 per cent (on a "
                     "monthly average basis) in SDR terms, after decreasing by 3.5 per cent in November. Over the past "
                     "year, the index has increased by 7.5 per cent in SDR terms. In Australian dollar terms, the "
                     "index increased by 1.4 per cent.")
        expected = (level("GRCPAIAD", "2026-12-31") / level("GRCPAIAD", "2025-12-31") - 1) * 100
        self.assertAlmostEqual(d["icp_y_AI_AD"].values["2026-12"], expected, places=9)
        self.assertNotIn(("icp_y_AI_AD", "2026-12"), d.stated)
        self.assertEqual(d["icp_y_AI_SDR"].values["2026-12"], 7.5)


if __name__ == "__main__":
    unittest.main()
