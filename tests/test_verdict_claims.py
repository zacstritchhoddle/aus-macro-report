"""Tests of how a quoted sentence is set against the data, on small synthetic series, so they hold whatever the
fetched data show. Each case is a sentence an official release or statement could print, with the verdict the
figures beside it call for."""
import unittest

from ausmacro import story, verdict
from ausmacro.data import Data, Release, Series
from ausmacro.quotes import Quote
from ausmacro.registry import Source

BAND_TEXT = "The Board's goal is to keep inflation within the 2–3 per cent target range."


def make(series, registry=None, releases=None):
    """A Data object holding only the given series, with an RBA statement that states the target band."""
    d = Data(raw={"rba_statement": {"paragraphs": [BAND_TEXT]}}, manifest={}, registry=registry or {})
    d.series = {s.key: s for s in series}
    d.releases = releases or {}
    return d


def pct(key, values, source="test", basis="year-ended % change, monthly"):
    return Series(key, key, values, "%", basis, source)


def check(text, d, section=None, date="2026-12-19", publisher="ABS", period=None):
    q = Quote(text, publisher, "doc", date, "u", None, **({"period": period} if period else {}))
    return verdict.check(q, d, section)


class IndexSubjectTests(unittest.TestCase):
    """'The CPI rose 4.9%' says the index went up 4.9%, whatever annual inflation did the month before."""

    def setUp(self):
        self.d = make([pct("cpi_m_10001", {"2026-08": 5.0, "2026-09": 5.2, "2026-10": 4.9}),
                       pct("wpi", {"2026-Q1": 3.6, "2026-Q2": 3.8, "2026-Q3": 3.5}, basis="year-ended % change")])

    def test_cpi_rose_with_its_latest_figure_matches_when_annual_inflation_fell(self):
        v = check("In the 12 months to October 2026: The Consumer Price Index (CPI) rose 4.9%, down from 5.2% in the "
                  "12 months to September 2026.", self.d, "inflation")
        self.assertEqual(v.kind, "consistent")

    def test_cpi_fell_beside_a_positive_annual_figure_does_not_match(self):
        self.assertEqual(check("The CPI fell 4.9% over the year.", self.d, "inflation").kind, "inconsistent")

    def test_wpi_rose_with_its_latest_figure_matches_when_wage_growth_fell(self):
        v = check("The WPI rose 3.5% over the twelve months to the September quarter 2026.", self.d, "labour")
        self.assertEqual(v.kind, "consistent")

    def test_cpi_inflation_is_read_as_the_rate(self):
        self.assertEqual(check("CPI inflation fell in October.", self.d, "inflation").kind, "consistent")
        self.assertEqual(check("CPI inflation rose in October.", self.d, "inflation").kind, "inconsistent")


class PaceOfGrowthTests(unittest.TestCase):
    """'Slowed' and 'picked up' are about the change in a growth rate, 'grew' and 'fell' about its sign."""

    def setUp(self):
        self.d = make([pct("gdp_q", {"2026-Q1": 0.4, "2026-Q2": 0.518, "2026-Q3": 0.337},
                           basis="quarterly % change")])

    def test_slowed_matches_a_lower_positive_rate(self):
        self.assertEqual(check("GDP growth slowed to 0.3 per cent in the September quarter.", self.d,
                               "activity").kind, "consistent")
        self.assertEqual(check("GDP growth slowed in the September quarter.", self.d, "activity").kind,
                         "consistent")

    def test_picked_up_does_not_match_a_lower_rate(self):
        self.assertEqual(check("Economic growth picked up in the September quarter.", self.d, "activity").kind,
                         "inconsistent")

    def test_grew_is_still_read_on_the_sign(self):
        self.assertEqual(check("GDP grew 0.3 per cent in the September quarter.", self.d, "activity").kind,
                         "consistent")


class RealWageTests(unittest.TestCase):
    def setUp(self):
        self.d = make([pct("real_wpi", {"2026-Q2": -0.769, "2026-Q3": -0.481},
                           basis="year-ended % change, Wage Price Index deflated by the CPI")])

    def test_real_wages_fell_matches_a_negative_rate_that_rose(self):
        v = check("Real wages fell over the year to the September quarter.", self.d, "labour")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("fell 0.5% over the year", v.text)

    def test_real_wages_rose_does_not_match_a_negative_rate(self):
        self.assertEqual(check("Real wages rose over the year.", self.d, "labour").kind, "inconsistent")


class TargetBandTests(unittest.TestCase):
    """The '3 per cent' of a '2–3 per cent target' is not a statement of where inflation is."""

    def data(self, headline, trimmed=3.8):
        return make([pct("cpi_m_10001", {"2026-09": 4.3, "2026-10": headline}),
                     pct("cpi_m_999902", {"2026-09": 3.6, "2026-10": trimmed})])

    def test_ranges_and_target_figures_are_not_stated_figures(self):
        self.assertEqual(verdict.figures("within the 2–3 per cent target range"), [])
        self.assertEqual(verdict.figures("between 2 and 3 per cent"), [])
        self.assertEqual(verdict.figures("towards the 2.5 per cent target"), [])
        self.assertEqual(verdict.figures("rose from 4.3 to 4.9 per cent"), [(4.9, 1)])
        self.assertEqual(verdict.figures("increased by 0.1 to 4.9 per cent"), [(4.9, 1)])
        self.assertEqual(verdict.figures("was 3.4 per cent, above the 2–3 per cent target"), [(3.4, 1)])

    def test_within_the_band_does_not_match_inflation_above_it(self):
        v = check("Inflation is within the 2–3 per cent target range.", self.data(3.4), "inflation")
        self.assertEqual(v.kind, "inconsistent")
        self.assertIn("above the 2 to 3% target band", v.text)

    def test_above_the_band_does_not_match_inflation_inside_it(self):
        self.assertEqual(check("Inflation remains above the 2–3 per cent target range.", self.data(3.0),
                               "inflation").kind, "inconsistent")
        self.assertEqual(check("Underlying inflation remains above the 2–3 per cent target range.",
                               self.data(4.9, trimmed=2.6), "inflation").kind, "inconsistent")

    def test_above_the_band_matches_inflation_above_it(self):
        self.assertEqual(check("Inflation remains above the 2–3 per cent target range.", self.data(3.4),
                               "inflation").kind, "consistent")


class CommodityRoundingTests(unittest.TestCase):
    """A change worked out from index levels published to some places can differ from the RBA's own figure only as
    far as the rounding of those levels allows."""

    def data(self, places):
        levels = {"2025-12": 102.9, "2026-11": 112.1, "2026-12": 110.7}
        reg = {"rba_commodity_prices": Source("rba_commodity_prices", "RBA",
                                              "Index of Commodity Prices (Table I2): monthly", "csv", "u")}
        lv = Series("icp_AI_SDR", "Commodity prices, SDR", levels, "index", "index", "rba_commodity_prices", "pct",
                    places)
        annual = (110.7 / 102.9 - 1) * 100  # 7.58%
        y = Series("icp_y_AI_SDR", "Commodity prices, SDR", {"2026-11": 6.0, "2026-12": annual}, "%",
                   "year-ended % change, SDR terms, monthly", "rba_commodity_prices")
        return make([lv, y], registry=reg)

    def test_a_whole_number_outside_the_rounding_is_not_matched(self):
        # 110.7 / 102.9 is a rise of 7.58%; levels within 0.05 of those published give 7.48% to 7.68%.
        v = check("Over the past year, the index has increased by 9 per cent in SDR terms.", self.data(1),
                  "commodities", publisher="RBA")
        self.assertNotEqual(v.kind, "consistent")
        self.assertIn("grew 7.6% over the year to December 2026", v.text)

    def test_a_figure_within_the_rounding_matches_with_the_gap_worked_out(self):
        v = check("Over the past year, the index has increased by 7.5 per cent in SDR terms.", self.data(1),
                  "commodities", publisher="RBA")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("published to one decimal place, is 7.6%, 0.1 percentage points from the release's figure",
                      v.text)

    def test_the_rounding_allowed_follows_the_places_the_levels_are_published_to(self):
        # At two places the levels allow 7.57% to 7.59%, so 7.5 cannot be the same change.
        v = check("Over the past year, the index has increased by 7.5 per cent in SDR terms.", self.data(2),
                  "commodities", publisher="RBA")
        self.assertNotEqual(v.kind, "consistent")
        self.assertIn("grew 7.6% over the year to December 2026", v.text)
        self.assertEqual(check("Over the past year, the index has increased by 7.6 per cent in SDR terms.",
                               self.data(2), "commodities", publisher="RBA").kind, "consistent")


class ReleasePeriodTests(unittest.TestCase):
    """A sentence is judged only against data that can be shown to be the ones it speaks of."""

    REG = {"abs_labour_force": Source("abs_labour_force", "ABS", "Labour Force", "abs_data", "u",
                                      {"release": "abs_lf_release"})}

    def data(self, values, page_period, page_date):
        release = Release("abs_lf_release", "Labour Force, Australia", "u", page_period, page_period, page_date,
                          None, None, None)
        s = Series("employment_to_population", "Employment to population ratio", values, "%", "monthly",
                   "abs_labour_force")
        u = Series("unemployment_rate", "Unemployment rate", values, "%", "monthly", "abs_labour_force")
        return make([s, u], registry=self.REG, releases={"abs_lf_release": release})

    def test_a_release_for_a_later_period_than_the_data_is_not_judged(self):
        d = self.data({"2026-09": 63.6, "2026-10": 63.3}, "2026-11", "2026-12-17")
        v = check("In November 2026: the employment-to-population ratio remained at 63.3%.", d, "labour",
                  date="2026-12-17", period="2026-11")
        self.assertEqual(v.kind, "context")
        self.assertIn("reports November 2026, and the data read here run to October 2026", v.text)

    def test_data_newer_than_the_release_page_are_not_used_to_judge_an_earlier_statement(self):
        # The page is still on October; the data run to November, which may have come out after 8 December.
        d = self.data({"2026-09": 4.7, "2026-10": 4.9, "2026-11": 4.8}, "2026-10", "2026-11-19")
        v = check("The unemployment rate has risen.", d, "labour", date="2026-12-08", publisher="RBA")
        self.assertEqual(v.kind, "context")
        self.assertIn("could not be confirmed", v.text)
        self.assertEqual(verdict.as_at(d["unemployment_rate"], d, "2026-12-08")[1], "unknown")

    def test_when_too_little_is_left_the_full_series_is_not_used_silently(self):
        d = self.data({"2026-10": 4.9, "2026-11": 4.8}, "2026-11", "2026-12-17")
        v = check("The unemployment rate has risen.", d, "labour", date="2026-12-08", publisher="RBA")
        self.assertEqual(v.kind, "context")
        self.assertIn("could not be confirmed", v.text)

    def test_a_page_with_no_release_date_cannot_date_the_data(self):
        d = self.data({"2026-09": 4.7, "2026-10": 4.9, "2026-11": 4.8}, "2026-11", None)
        self.assertEqual(verdict.as_at(d["unemployment_rate"], d, "2026-12-08")[1], "unknown")

    def test_when_page_and_data_agree_the_data_as_they_stood_are_used(self):
        d = self.data({"2026-09": 4.7, "2026-10": 4.9, "2026-11": 4.8}, "2026-11", "2026-12-17")
        then, known = verdict.as_at(d["unemployment_rate"], d, "2026-12-08")
        self.assertEqual((then.latest, known), ("2026-10", "then"))
        v = check("The unemployment rate has risen.", d, "labour", date="2026-12-08", publisher="RBA")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("Since then, the unemployment rate", v.text)


    def test_data_behind_their_release_page_do_not_judge_a_later_statement(self):
        # The Data API read failed, so the data stop at October while the page is on November.
        d = self.data({"2026-09": 4.7, "2026-10": 4.9}, "2026-11", "2026-12-17")
        for date in ("2026-12-19", None):
            with self.subTest(date=date):
                self.assertEqual(verdict.as_at(d["unemployment_rate"], d, date)[1], "unknown")
                v = check("The unemployment rate has fallen.", d, "labour", date=date, publisher="RBA")
                self.assertEqual(v.kind, "context")


class RangeTests(unittest.TestCase):
    def test_a_year_before_to_is_not_the_start_of_a_range(self):
        self.assertEqual(verdict.figures("Trimmed mean inflation fell over 2026 to 3.0 per cent."), [(3.0, 1)])
        self.assertEqual(verdict.figures("Consumption growth is forecast to slow from 2.4 per cent in 2025–26 to "
                                         "1¼ per cent in 2026–27."), [(2.4, 1), (1.25, 2)])

    def test_a_move_to_a_level_is_not_a_range(self):
        self.assertEqual(verdict.figures("The unemployment rate rose 0.1 to 4.9 per cent."), [(4.9, 1)])

    def test_a_range_is_still_not_a_stated_figure(self):
        self.assertEqual(verdict.figures("Inflation is expected to be 2 to 3 per cent."), [])


class BalanceTests(unittest.TestCase):
    def data(self, values):
        return make([Series("current_account", "Current account", values, "$m", "quarterly", "test", "abs", 0)])

    def test_a_deficit_that_increased_is_a_balance_that_fell(self):
        d = self.data({"2026-Q2": -32828.0, "2026-Q3": -37728.0})
        for text in ("The current account deficit increased to $37.7 billion.",
                     "The current account deficit rose to $37.7 billion in the September quarter.",
                     "The current account deficit widened to $37.7 billion."):
            self.assertEqual(check(text, d, "external").kind, "consistent", text)
        self.assertEqual(check("The current account deficit narrowed.", d, "external").kind, "inconsistent")
        self.assertEqual(check("The current account surplus increased.", d, "external").kind, "inconsistent")

    def test_a_balance_of_zero_is_balanced(self):
        v = check("The current account balance was little changed.", self.data({"2026-Q2": -100.0, "2026-Q3": 0.0}),
                  "external")
        self.assertIn("The current account was balanced in the September quarter 2026", v.text)


class StoryWordingTests(unittest.TestCase):
    def test_money_chooses_billions_on_the_rounded_value(self):
        self.assertEqual(story.money(999.6), "$1.0 billion")
        self.assertEqual(story.money(999.4), "$999 million")
        self.assertEqual(story.money(-37728), "$37.7 billion")

    def test_balance_names_a_zero_balance(self):
        self.assertEqual(story.balance(0), "balanced")
        self.assertEqual(story.balance(-0.2), "balanced")
        self.assertEqual(story.balance(1538), "a surplus of $1.5 billion")
        self.assertEqual(story.balance(-37728), "a deficit of $37.7 billion")

    def test_size_ranks_the_move_between_the_values_as_shown(self):
        # Earlier moves, all at one decimal place: five of 0.1, three of 0.2, one each of 0.3 and 0.4.
        steps = [0.1, 0.1, 0.1, 0.2, 0.1, 0.2, 0.3, 0.1, 0.2, 0.4]
        values, v = {}, 4.0
        for i, step in enumerate(steps):
            values[f"2025-{i + 1:02d}"] = round(v, 1)
            v = round(v + step, 1)
        values["2025-11"] = round(v, 1)
        values["2025-12"] = 4.74237
        values["2026-01"] = 4.86222  # shown as 4.7 then 4.9: a move of 0.2, though the unrounded move is 0.12
        s = Series("unemployment_rate", "Unemployment rate", values, "%", "monthly", "test")
        self.assertEqual(story.size(s, "2025-12", "2026-01"), "moderate")
        self.assertEqual(story.moved(s, "2025-12", "2026-01"),
                         "the unemployment rate rose from 4.7% in December 2025 to 4.9% in January 2026")


if __name__ == "__main__":
    unittest.main()
