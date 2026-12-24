"""What a claim is about, how long a time it covers and whether it is denied, each read before the claim is judged.
Most sentences are the RBA's own, from its policy statements since 2024; each was once given a wrong verdict. When the
rules can't settle a claim, the figures are shown beside it without a verdict."""
import unittest

from ausmacro import data
from tests.test_r2verdict_regressions import (CPI_REL, LF_REL, NA_REL, NOT_JUDGED, WPI_REL, S, check, cpi, gdp, kind,
                                              make, rel, trimmed, ur, wpi)

# Unemployment is up over the year and down in the latest month; headline inflation rose, above the band.
UR = [4.3, 4.3, 4.4, 4.3, 4.4, 4.4, 4.5, 4.5, 4.7, 4.9, 4.8]


class Cases(unittest.TestCase):
    def setUp(self):
        self.d = make(cpi([4.3, 4.9]), trimmed([3.6, 3.8]), ur(UR), wpi(3.6, 3.5), gdp(0.52, 0.34),
                      S("cash_rate", {"2026-10": 4.60, "2026-11": 4.85}, "rba_cash_rate_target", "Cash Rate Target",
                        "end of month", decimals=2),
                      releases=[CPI_REL, LF_REL, WPI_REL, NA_REL])

    def not_judged(self, *cases):
        for section, text in cases:
            with self.subTest(text=text):
                self.assertIn(kind(text, self.d, section, "2026-12-19"), NOT_JUDGED)

    def judged(self, *cases):
        for section, text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(kind(text, self.d, section, "2026-12-19"), expected)


class LongerSpanTests(Cases):
    def test_a_move_over_a_longer_span_is_not_judged_on_the_latest_month_or_quarter(self):
        self.not_judged(
            ("labour", "The unemployment rate has risen gradually over the past year and employment growth has slowed."),
            ("labour", "The unemployment rate rose over the year to November."),
            ("labour", "Looking through quarterly volatility, wages growth has softened over the past year or so."),
            ("labour", "Growth in the Wage Price Index has risen from its trough."),
            ("inflation", "Inflation eased materially in the second half of 2025."),
            ("inflation", "Inflation has eased over the past six months."),
            ("inflation", "Inflation fell through 2025."),
            ("inflation", "Inflation has eased in recent weeks."),
            ("policy", "With the cash rate 50 basis points lower than five months ago, the Board judged that it could "
                       "wait."),
            ("activity", "GDP growth picked up over the year to the September quarter."))

    def test_a_figure_that_is_itself_over_the_year_is_still_judged(self):
        self.judged(("labour", "The WPI rose 3.5% over the year to the September quarter 2026.", "consistent"),
                    ("inflation", "Inflation was 4.9 per cent over the year to October.", "consistent"),
                    ("inflation", "Inflation fell to 4.9 per cent over the year to October.", "inconsistent"))


class DeniedClaimTests(Cases):
    def test_a_denied_claim_is_not_judged_as_if_it_were_made(self):
        self.not_judged(
            ("inflation", "Inflation did not rise in October."), ("inflation", "Inflation didn\u2019t fall in October."),
            ("inflation", "Inflation is no longer elevated."), ("inflation", "Inflation is not yet within the target band."),
            ("inflation", "Inflation has never fallen to 4.9 per cent."),
            ("inflation", "The Board remains focused on ensuring that inflation does not become embedded once the "
                          "impulse from higher oil prices has passed through."))

    def test_a_denial_in_another_clause_does_not_stop_the_claim(self):
        self.judged(("inflation", "Growth was not strong, but inflation rose in October.", "consistent"))


class RemainedTests(Cases):
    def test_remained_with_a_description_is_not_a_claim_of_no_change(self):
        self.judged(("inflation", "Underlying inflation has remained too high.", "consistent"))
        self.not_judged(("labour", "The unemployment rate has remained low."),
                        ("activity", "Growth in GDP has remained below potential."),
                        ("activity", "GDP growth remained strong."),
                        ("labour", "The unemployment rate remained higher in regional areas."))

    def test_remained_at_a_figure_or_steady_is_a_claim_of_no_change(self):
        self.judged(("labour", "The unemployment rate remained at 4.8 per cent in November.", "inconsistent"),
                    ("labour", "The unemployment rate remained broadly steady in November.", "inconsistent"))


class WhatTheClaimIsAboutTests(Cases):
    def test_a_claim_about_the_risks_to_or_a_change_in_an_indicator_is_not_a_claim_about_it(self):
        self.not_judged(("inflation", "Upside risks to inflation have eased a little."),
                        ("inflation", "Risks to inflation have increased."),
                        ("inflation", "The increase in inflation has slowed."),
                        ("inflation", "Progress on underlying inflation has slowed."),
                        ("labour", "The rise in the unemployment rate has slowed."),
                        ("policy", "Prior increases in the cash rate target have slowed the economy."))

    def test_a_component_a_place_or_a_group_is_not_the_national_figure(self):
        self.not_judged(("inflation", "Goods price inflation has increased, driven by fuel."),
                        ("inflation", "House price inflation has eased."),
                        ("inflation", "Inflation excluding fuel fell."),
                        ("inflation", "US inflation has risen."), ("inflation", "Canadian inflation has fallen."),
                        ("inflation", "In the United States, inflation has fallen but remains above target."),
                        ("labour", "Victoria\u2019s unemployment rate fell."),
                        ("labour", "The unemployment rate in Victoria fell."),
                        ("labour", "The unemployment rate for women fell."))

    def test_a_place_that_opens_another_clause_does_not_stop_a_claim_about_australia(self):
        self.judged(("inflation", "In Australia, inflation rose in October.", "consistent"),
                    ("inflation", "Oil prices rose overseas, and inflation rose in October.", "consistent"))


class CommodityPricesTests(unittest.TestCase):
    def setUp(self):
        self.d = make(S("icp_m_AI_SDR", {"2026-05": 1.2, "2026-06": -0.3}, "rba_commodity_prices", "Commodity prices",
                        "monthly % change, SDR terms", change="pp"))

    def test_commodity_prices_in_general_are_not_the_index_in_its_latest_month(self):
        text = ("Oil prices have eased, although energy and most related commodity prices are higher.")
        self.assertIn(kind(text, self.d, "commodities", "2026-06-16"), NOT_JUDGED)

    def test_the_index_by_name_is_still_judged(self):
        self.assertEqual(kind("The Index of Commodity Prices fell in June.", self.d, "commodities", "2026-06-30"),
                         "consistent")


class ComparedWithAForecastTests(Cases):
    def test_an_outcome_set_against_a_forecast_is_not_a_forecast(self):
        for text, expected in (
                ("The unemployment rate fell to 4.8 per cent in the month of November, in line with the November "
                 "forecasts.", "consistent"),
                ("The unemployment rate was lower than the RBA's November forecasts.", "context")):
            with self.subTest(text=text):
                v = check(text, self.d, "labour", "2026-12-19")
                self.assertEqual(v.kind, expected)
                self.assertNotIn("The forecast in this sentence", v.text)

    def test_a_forecast_beside_a_comparison_is_still_a_forecast(self):
        for text in ("Inflation this far from target is expected to ease.",
                     "Inflation is projected to be lower than the November forecasts."):
            with self.subTest(text=text):
                self.assertEqual(kind(text, self.d, "inflation", "2026-12-19"), "forecast")


class RevisedDataTests(unittest.TestCase):
    def test_a_stated_figure_that_still_holds_is_not_contradicted_by_a_later_revision_of_the_one_before(self):
        # The RBA, 30 September 2025: July was published as 4.2 and has since been revised to 4.271.
        rate = S("unemployment_rate", {"2025-06": 4.3, "2025-07": 4.271, "2025-08": 4.234, "2025-09": 4.4},
                 "abs_labour_force", "Unemployment rate", "seasonally adjusted, monthly")
        d = make(rate, releases=[rel("abs_lf_release", "2025-09", "2025-10-16")])
        text = "The unemployment rate was unchanged at 4.2 per cent in August."
        self.assertIn(kind(text, d, "labour", "2025-09-30"), NOT_JUDGED)


if __name__ == "__main__":
    unittest.main()
