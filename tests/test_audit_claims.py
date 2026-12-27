"""The claims check on real official sentences that it once got wrong: true ones called wrong, wrong ones called a
match, and data lines about something else. Most are word for word from the RBA, Treasury or the ABS; the figures are
typed here, so the cases hold whatever the fetched data show."""
import unittest

from ausmacro import data, verdict
from tests.test_r2verdict_regressions import (BAND_TEXT, CPI, CPI_REL, LF_REL, NA_REL, NOT_JUDGED, QTR, WPI_REL, S,
                                              check, cpi, gdp, icp, kind, make, monthly, rel, trimmed, ur, wpi)

# The unemployment rate as stored: up over 2026, down in the latest month.
UR = [4.1, 4.3, 4.3, 4.3, 4.4, 4.4, 4.5, 4.5, 4.7, 4.86, 4.83]
LOANS = "New loan commitments (value, total dwellings excluding refinancing)"
LEND_REL = rel("abs_lending_release", "2026-Q3", "2026-11-11")
ITGS_REL = rel("abs_itgs_release", "2026-10", "2026-12-03")
BOP_REL = rel("abs_bop_release", "2026-Q3", "2026-12-01")


def gdp_year(q2=1.991, q3=1.909):
    return S("gdp_y", {"2026-Q1": 2.2, "2026-Q2": q2, "2026-Q3": q3}, "abs_national_accounts",
             "Gross domestic product", "year-ended % change, chain volume measures, seasonally adjusted")


def cash():
    return S("cash_rate", monthly("2026-07", [4.35, 4.35, 4.60, 4.60, 4.85, 4.85]), "rba_cash_rate_target",
             "Cash Rate Target", "per cent, end of month", decimals=2)


def money(key, values, name, release_source):
    return S(key, values, release_source, name, "current prices, seasonally adjusted", "$m", "abs", 0)


def goods(values=None):
    return money("goods_balance", values or {"2026-08": 3100.0, "2026-09": 2775.0, "2026-10": 1538.0},
                 "Balance on goods", "abs_goods_trade")


def account():
    return money("current_account", {"2026-Q1": -30000.0, "2026-Q2": -32828.0, "2026-Q3": -37728.0},
                 "Current account", "abs_current_account")


class Cases(unittest.TestCase):
    def setUp(self):
        self.d = make(cpi([4.3, 4.9]), trimmed([3.6, 3.8]), ur(UR), wpi(3.2, 3.5), gdp(0.518, 0.337), gdp_year(),
                      cash(), goods(), account(),
                      S("real_wpi", {"2026-Q2": -0.77, "2026-Q3": -0.48}, "abs_wpi", "Real wages",
                        "year-ended % change, seasonally adjusted, quarterly"),
                      S("business_investment_q", {"2026-Q2": 6.6, "2026-Q3": -0.2}, "abs_business_investment",
                        "Total private business investment", QTR),
                      releases=[CPI_REL, LF_REL, WPI_REL, NA_REL, LEND_REL, ITGS_REL, BOP_REL])

    def verdicts(self, *cases):
        """Each case: section, sentence, the kinds of verdict it may have (None is no data line), and a date."""
        for section, text, expected, *date in cases:
            with self.subTest(text=text):
                got = kind(text, self.d, section, *(date or ["2026-12-20"]))
                self.assertIn(got, expected if isinstance(expected, tuple) else (expected,))


class UnstatedSpanTests(Cases):
    """C1. 'Has risen' covers a time the sentence does not state, so the latest month going the other way does not
    make it wrong."""

    def test_a_move_over_an_unstated_time_is_never_called_wrong(self):
        self.verdicts(
            ("labour", "The unemployment rate has risen a bit more than expected and is projected to rise further.",
             "context"),
            ("labour", "The economy is slowing, housing prices have fallen significantly and the unemployment rate has "
                       "risen.", "context"),
            ("labour", "The unemployment rate has increased but remains low by historical standards, employment has "
                       "continued to grow, the participation rate remains near its record high and wage growth remains "
                       "resilient.", "context"),
            ("labour", "The unemployment rate is rising.", "context"),
            ("labour", "The unemployment rate has been gradually increasing.", "context"),
            ("inflation", "Inflation continues to moderate.", "context"),
            ("policy", "The cash rate target has increased to 4.85 per cent, adding to mortgage costs.", "context",
             "2026-12-11"))

    def test_it_still_matches_when_the_latest_move_agrees(self):
        self.verdicts(("labour", "The unemployment rate has risen a bit more than expected and is projected to rise "
                                 "further.", "consistent", "2026-12-08"),
                      ("inflation", "Inflation has picked up.", "consistent"))

    def test_the_year_before_is_shown_beside_a_latest_move_the_other_way(self):
        values = monthly("2025-11", [4.3, 4.2] + UR)
        d = make(S("unemployment_rate", values, "abs_labour_force", "Unemployment rate",
                   "seasonally adjusted, monthly"), releases=[LF_REL])
        v = check("The unemployment rate has risen.", d, "labour", "2026-12-20")
        self.assertEqual(v.text, "The unemployment rate fell to 4.8% in November 2026, from 4.9% in October. It was "
                                 "4.3% a year earlier.")

    def test_a_past_move_with_no_month_named_is_not_called_wrong_on_the_latest_month(self):
        self.verdicts(("labour", "The unemployment rate rose.", "context"),
                      ("labour", "The unemployment rate rose in November.", "inconsistent"))

    def test_a_move_from_a_named_month_is_judged_from_that_month(self):
        # October to November fell, but January to November rose.
        self.verdicts(
            ("labour", "The unemployment rate has increased from 4.1 per cent in January to 4.8 per cent in November "
                       "2026.", "consistent"),
            ("labour", "The unemployment rate has fallen from 4.1 per cent in January to 4.8 per cent in November "
                       "2026.", "inconsistent"))

    def test_a_month_named_only_as_the_start_is_not_the_month_judged(self):
        text = "The unemployment rate has increased from 4.1 per cent in January."
        v = check(text, self.d, "labour", "2026-12-20")
        self.assertEqual((v.kind, v.text), ("consistent", "The unemployment rate rose to 4.8% in November 2026, from "
                                                          "4.1% in January."))
        self.verdicts(("inflation", "Inflation eased between March and July.", None))

    def test_broadly_steady_is_not_called_wrong_for_a_small_move(self):
        self.verdicts(("labour", "The unemployment rate was broadly stable in November.", "context"),
                      ("labour", "The unemployment rate was unchanged in November.", "inconsistent"))

    def test_the_target_band_is_still_tested(self):
        self.verdicts(("inflation", "Inflation has fallen and is within the target band.", "inconsistent"),
                      ("inflation", "Inflation has eased but remains above target.", ("context", "consistent")))

    def test_a_minority_vote_is_not_called_wrong(self):
        self.verdicts(("policy", "Three members voted to increase the cash rate target.", ("context", None)))


class DifferentMeasureTests(Cases):
    """C4, C6 and N1. Another basis, group or exclusion is not the series, so there is no verdict and no data line."""

    def test_another_basis_has_no_data_line(self):
        self.verdicts(
            ("external", "On an original basis the March month balance on goods was a surplus of $1,241m.", None),
            ("labour", "The trend unemployment rate rose to 4.8%.", None),
            ("labour", "In trend terms, in November 2026: the unemployment rate remained at 4.8%.", None),
            ("labour", "In original terms, the unemployment rate fell to 4.8%.", None),
            ("inflation", "In the month of October, the CPI rose 0.5% in original and 0.7% in seasonally adjusted "
                          "terms.", None))

    def test_the_series_own_basis_is_not_another_measure(self):
        self.verdicts(
            ("inflation", "In original terms, CPI inflation rose to 4.9% in October.", "consistent"),
            ("labour", "In seasonally adjusted terms, in November 2026: the unemployment rate marginally decreased to "
                       "4.8%.", "consistent"))

    def test_growth_below_trend_is_not_the_trend_basis(self):
        self.verdicts(("activity", "With growth below trend, GDP rose 0.3 per cent in the September quarter.",
                       "consistent"))

    def test_an_exclusion_has_no_data_line(self):
        self.verdicts(
            ("inflation", "Abstracting from the impact from fuel prices, headline inflation decreased slightly in "
                          "March.", None, "2026-05-12"),
            ("inflation", "Apart from fuel, inflation fell in October.", None),
            ("inflation", "Inflation fell in October excluding volatile items.", None))

    def test_a_group_has_no_data_line(self):
        self.verdicts(
            ("labour", "The unemployment rate decreased by 0.1ppt to 4.5% for males and increased by 0.2ppt to 4.4% "
                       "for females.", None),
            ("labour", "The unemployment rate among young people fell to 4.8 per cent.", None),
            ("inflation", "Inflation in electricity remains elevated.", None),
            ("inflation", "Annual inflation for Food and non-alcoholic beverages was 3.5% in the 12 months to October "
                          "2026, up from 3.2% in September 2026.", None))

    def test_the_loan_series_own_exclusion_is_not_another_measure(self):
        d = make(S("new_loans_q", {"2026-Q2": -5.7, "2026-Q3": -15.51}, "abs_housing_lending", LOANS,
                   "quarterly % change in value, seasonally adjusted"), releases=[LEND_REL])
        self.assertEqual(kind("The value of new loan commitments excluding refinancing fell 15.5% in the September "
                              "quarter.", d, "policy", "2026-11-11"), "consistent")

    def test_another_economy_has_no_data_line(self):
        self.verdicts(
            ("inflation", "Inflation has been above target for an extended period, with higher global energy prices "
                          "adding renewed inflationary pressure given the United Kingdom is a net importer of energy.",
             None))

    def test_another_span_has_no_data_line(self):
        self.verdicts(
            ("labour", "The seasonally adjusted Wage Price Index (WPI) rose 1.1% in the September quarter 2026.", None),
            ("inflation", "The CPI rose 4.9% in the month of October.", None),
            ("inflation", "Monthly inflation rose by 0.5 per cent in October.", None),
            ("inflation", "Trimmed mean inflation was 1.0 per cent in the September quarter and 3.0 per cent over the "
                          "year, up from 2.7 per cent over the year in the June quarter.", None),
            ("inflation", "Inflation has fallen substantially since the peak in 2022.", None),
            ("activity", "Real GDP grew 1.3 per cent in 2024\u201325, which is weaker than the growth forecast at the "
                         "2024\u201325 Budget (Chart 8.1).", None))

    def test_a_sentence_that_states_nothing_about_the_indicator_has_no_data_line(self):
        self.verdicts(
            ("inflation", "The Board remains resolute in its determination to return inflation to target.", None),
            ("inflation", "Upside risks to inflation have eased a little.", None),
            ("inflation", "Higher inflation and higher interest rates are expected to weigh on real household "
                          "disposable incomes, household consumption and dwelling investment over the forecast "
                          "period.", None),
            ("policy", "Financial conditions are restrictive as a result of the increases in the cash rate target "
                       "since the beginning of the year, and that is weighing on domestic activity.", None),
            ("inflation", "Growth in labour costs remains above the levels consistent with the inflation target.",
             None))

    def test_commodities_other_than_the_index_have_no_data_line(self):
        d = icp()
        for text in ("Increases have been broadly based across the prices of most commodities, with the exception of "
                     "iron ore and gold.", "The rural, non-rural and base metals subindices all decreased in the "
                     "month.", "Coal export prices fell in December."):
            with self.subTest(text=text):
                self.assertIsNone(check(text, d, "commodities", "2026-12-18"))


class ComparisonTests(Cases):
    """C5. A comparison with something other than the indicator's own past is not a move."""

    def test_true_comparisons_and_nouns_have_no_verdict(self):
        self.verdicts(
            ("activity", "The level of real GDP is \u00bd of a per cent lower across both 2026\u201327 and "
                         "2027\u201328 and remains lower by \u00bc per cent across 2028\u201329, compared to the "
                         "forecasts (Chart 2.15).", None),
            ("activity", "Payments-to-GDP are lower than at MYEFO in every year of the medium term and are 0.4 "
                         "percentage points lower in 2035\u201336.", None),
            ("activity", "Payments\u2013to\u2013GDP are lower than at MYEFO in every year of the medium term.", None),
            ("activity", "Gross debt is 7.3 percentage points of GDP lower by 2036\u201337.", None),
            ("labour", "For the upcoming 2026 Annual Wage Review decision, the Government has recommended the Fair "
                       "Work Commission award an economically sustainable real wage increase to Australia\u2019s award "
                       "workers.", None),
            ("activity", "The Australian economy is growing faster than any major advanced economy, has low "
                         "unemployment, solid wage growth, and our public finances are among the strongest in the "
                         "developed world.", None),
            ("activity", "GDP fell short of forecasts in the September quarter.", ("context", None)),
            ("activity", "Business investment remained elevated with an increase in new building construction.",
             ("context", None)),
            ("inflation", "Under these arrangements, the effective tax rate on capital gains would vary depending on an "
                          "individual\u2019s marginal rate, their nominal returns and the inflation rate over the "
                          "period the asset had been held.", None, "2026-05-12"))

    def test_a_comparison_with_a_year_before_shows_that_year(self):
        d = make(S("unemployment_rate", monthly("2025-11", [4.3, 4.2] + UR), "abs_labour_force", "Unemployment rate",
                   "seasonally adjusted, monthly"), wpi(3.2, 3.5), releases=[LF_REL, WPI_REL])
        d.series["wpi"].values.update({"2025-Q3": 3.4})
        d.series["wpi"].values = dict(sorted(d["wpi"].values.items()))
        v = check("The unemployment rate is higher than a year earlier.", d, "labour", "2026-12-20")
        self.assertEqual((v.kind, v.text), ("context", "The unemployment rate was 4.8% in November 2026, up from 4.3% a "
                                                       "year earlier."))
        v = check("Wages growth has softened over the past year.", d, "labour", "2026-12-20")
        self.assertEqual((v.kind, v.text), ("context", "Wages rose 3.5% over the year to the September quarter 2026, up "
                                                       "from 3.4% a year earlier."))

    def test_a_figure_compared_with_the_period_before_is_still_judged(self):
        self.verdicts(("inflation", "Inflation was 4.9 per cent in October, compared with 4.3 per cent in September.",
                       "consistent"))


class EveryFigureTests(Cases):
    """C2. Each figure the sentence gives the indicator must hold before the sentence is said to match."""

    def test_one_wrong_figure_stops_a_match(self):
        self.verdicts(
            ("inflation", "The CPI rose 4.9% in the 12 months to October 2026, up from 1.0% in the 12 months to "
                          "September 2026.", "context"),
            ("inflation", "Inflation was 4.9 per cent in October, down from 6.0 per cent in September.", "context"),
            ("inflation", "Inflation rose from 1.0 to 4.9 per cent in October.", "context"),
            ("activity", "GDP rose 0.3 per cent in the September quarter and 9.9 per cent over the year.", "context"),
            ("inflation", "Inflation was 4.9 per cent in October and the unemployment rate was 7.0 per cent.",
             "context"),
            ("labour", "The unemployment rate fell by 0.9 percentage points in November.", "context"),
            ("labour", "The unemployment rate fell by 0.9 percentage points to 4.8 per cent in November.", "context"),
            ("policy", "The Board decided to increase the cash rate target by 50 basis points to 4.85 per cent.",
             "context", "2026-11-03"),
            ("inflation", "Inflation was at 4.9 per cent, its lowest in a decade.", "context"))

    def test_every_figure_right_is_a_match(self):
        self.verdicts(
            ("inflation", "The CPI rose 4.9% in the 12 months to October 2026, up from 4.3% in the 12 months to "
                          "September 2026.", "consistent"),
            ("inflation", "Inflation rose by 0.6 percentage points to 4.9 per cent in October.", "consistent"),
            ("activity", "GDP rose 0.3 per cent in the September quarter and 1.9 per cent over the year.",
             "consistent"),
            ("inflation", "Inflation was 4.9 per cent in October and the unemployment rate was 4.8 per cent.",
             "consistent"),
            ("policy", "The Board decided to increase the cash rate target by 25 basis points to 4.85 per cent.",
             "consistent", "2026-11-03"))

    def test_a_claim_on_two_measures_is_tested_on_both(self):
        text = "Both headline and underlying inflation rose in October."
        v = check(text, self.d, "inflation", "2026-12-20")
        self.assertEqual((v.kind, v.text), ("consistent", "Inflation rose to 4.9% in October 2026, from 4.3% in "
                                                          "September. Underlying inflation rose to 3.8% in October 2026, "
                                                          "from 3.6% in September."))
        d = make(cpi([5.2, 4.9]), trimmed([3.6, 3.8]), releases=[CPI_REL])
        self.assertEqual(kind(text, d, "inflation", "2026-12-20"), "context")

    def test_what_a_later_clause_states_is_not_called_a_match_untested(self):
        self.verdicts(("inflation", "Trimmed mean inflation also remains elevated and is little changed from the "
                                    "previous month.", "context"),
                      ("inflation", "Inflation was 4.9 per cent in October and is expected to ease to 3 per cent.",
                       "consistent"))

    def test_the_decision_on_the_cash_rate_is_read_from_its_verb(self):
        self.verdicts(
            ("policy", "The Board decided to lower the cash rate target by 25 basis points to 4.85 per cent.",
             "inconsistent", "2026-11-03"),
            ("policy", "The Board decided to leave the cash rate target unchanged at 4.85 per cent.", "consistent",
             "2026-12-08"))

    def test_a_number_of_loans_beside_their_value_keeps_the_match_on_value(self):
        d = make(S("new_loans_q", {"2026-Q2": -5.7, "2026-Q3": -15.51}, "abs_housing_lending", LOANS,
                   "quarterly % change in value, seasonally adjusted"), releases=[LEND_REL])
        text = ("In seasonally adjusted terms: The total number of new loan commitments for dwellings fell 15.0% in the "
                "September quarter 2026 while the value fell {}.")
        v = check(text.format("15.5%"), d, "policy", "2026-11-11", "ABS", "2026-Q3")
        self.assertEqual((v.kind, v.text),
                         ("consistent", "The value of new home loans fell 15.5% in the September quarter 2026."))
        self.assertEqual(kind(text.format("99.0%"), d, "policy", "2026-11-11", "ABS", "2026-Q3"), "context")


class BalanceFigureTests(Cases):
    """C3. Dollar figures are tested, and the data line shows both periods."""

    def test_a_dollar_figure_must_be_the_balance_or_its_change(self):
        self.verdicts(
            ("external", "The seasonally adjusted balance on goods decreased $1,237m in October.", "consistent"),
            ("external", "The balance on goods decreased $9,999m in October.", "context"),
            ("external", "The current account deficit was $99.9b in the September quarter 2026.", "context"),
            ("external", "The current account deficit widened to $10.0b.", "context"),
            ("external", "The current account balance, seasonally adjusted, fell $4.9b to a deficit of $37.7b.",
             "consistent"),
            ("external", "The current account balance, seasonally adjusted, rose $4.9b to a deficit of $37.7b.",
             "inconsistent"),
            ("external", "The current account deficit rose to $37.7 billion in the September quarter.", "consistent"),
            ("external", "The current account was in surplus in the September quarter.", "inconsistent"))

    def test_the_line_shows_both_periods_as_finely_as_the_sentence(self):
        v = check("The seasonally adjusted balance on goods decreased $1,237m in October.", self.d, "external")
        self.assertEqual(v.text, "The goods trade surplus fell to $1,538 million in October 2026, from $2,775 million "
                                 "in September.")
        v = check("The current account deficit rose to $37.7 billion in the September quarter.", self.d, "external")
        self.assertEqual(v.text, "The current account deficit rose to $37.7 billion in the September quarter 2026, "
                                 "from $32.8 billion in the June quarter.")

    def test_a_change_too_small_for_billions_is_shown_in_millions(self):
        d = make(goods({"2026-08": 3100.0, "2026-09": 1541.0, "2026-10": 1538.0}), releases=[ITGS_REL])
        v = check("The balance on goods fell in October.", d, "external")
        self.assertIn("fell to $1,538 million in October 2026, from $1,541 million", v.text)

    def test_a_balance_that_changed_sign_names_both(self):
        d = make(goods({"2026-08": 3100.0, "2026-09": 1500.0, "2026-10": -600.0}), releases=[ITGS_REL])
        v = check("The balance on goods fell in October.", d, "external")
        self.assertEqual(v.text, "The balance on goods was a deficit of $600 million in October 2026, from a surplus "
                                 "of $1.5 billion in September.")


class AnnualGrowthTests(Cases):
    """C7. Growth over the year is set beside the annual series."""

    def test_annual_growth_reads_the_annual_series(self):
        for text, expected in (("Annual GDP growth eased to 1.9 per cent.", "consistent"),
                               ("Annual GDP growth picked up in the September quarter.", "inconsistent"),
                               ("Through the year, GDP growth slowed.", "consistent"),
                               ("GDP grew 1.9 per cent over the year to the September quarter.", "consistent")):
            with self.subTest(text=text):
                v = check(text, self.d, "activity")
                self.assertEqual((v.kind, v.series), (expected, "gdp_y"))

    def test_quarterly_growth_reads_the_quarterly_series(self):
        v = check("Real GDP rose 0.3 per cent in the quarter and 1.9 per cent over the year.", self.d, "activity")
        self.assertEqual((v.kind, v.series), ("consistent", "gdp_q"))

    def test_a_growth_forecast_is_set_beside_annual_growth(self):
        v = check("Real GDP growth is forecast to slow to less than 2 per cent for the next two years.", self.d,
                  "activity", "2026-12-11", "Treasury")
        self.assertEqual((v.kind, v.text), ("forecast", "The economy rose 1.9% over the year to the September quarter "
                                                        "2026, after 2.0% the quarter before."))

    def test_growth_with_no_span_is_not_called_wrong_when_the_two_series_disagree(self):
        d = make(gdp(0.518, 0.337), gdp_year(1.9, 2.4), releases=[NA_REL])
        self.assertEqual(kind("GDP growth picked up.", d, "activity"), "context")


class ForecastTests(Cases):
    """C9. A forecast is about the indicator and a period not yet published."""

    def test_a_forecast_for_a_published_period_shows_the_figure_for_it(self):
        self.d.series["cpi_q_999901"] = S("cpi_q_999901", {"2026-Q1": 4.1, "2026-Q2": 4.0, "2026-Q3": 4.2},
                                          "abs_cpi_quarterly", "All groups CPI, seasonally adjusted", CPI)
        v = check("Higher fuel prices see headline inflation forecast to be 5 per cent through the year to the June "
                  "quarter 2026.", self.d, "inflation", "2026-05-12", "Treasury")
        self.assertEqual((v.kind, v.text), ("context", "Inflation was 4.0% in the June quarter 2026."))

    def test_a_forecast_for_a_later_period_is_a_forecast(self):
        self.verdicts(("inflation", "Headline inflation is forecast to be 3 per cent through the year to the June "
                                    "quarter 2027.", "forecast"),
                      ("inflation", "As a result, the Board judged that there is a material risk that inflation will "
                                    "remain above target for longer than previously anticipated.", "forecast"),
                      ("inflation", "Inflation is forecast to peak in the June quarter 2026 and ease by 2028.",
                       "forecast"))

    def test_intent_and_outlook_are_not_forecasts(self):
        self.verdicts(
            ("policy", "The Board will continue to do what it considers necessary to bring inflation sustainably back "
                       "to target, including increasing the cash rate target further if needed.", None),
            ("inflation", "There are uncertainties about the outlook for domestic economic activity and inflation.",
             None),
            ("inflation", "The inflation outlook has also been revised materially higher in the updated staff "
                          "forecasts.", None))

    def test_a_forecast_of_something_else_does_not_stop_a_claim(self):
        self.verdicts(("inflation", "Growth is expected to slow, but inflation rose in October.", "consistent"))


class TargetBandSourceTests(unittest.TestCase):
    """C8. The band is read from the statement's wording, else from the RBA's glossary."""
    GLOSSARY = {"rba_glossary": {"entries": {"inflation target": {
        "definition": "In Australia, the inflation target is between 2 and 3 per cent."}}}}

    def band(self, text, raw=None):
        return data.target_band(make(raw={"rba_statement": {"paragraphs": [text]}, **(raw or {})}))

    def test_wordings_of_the_statement(self):
        for text in (BAND_TEXT, "inflation is sustainably in the target range of 2\u20133 per cent",
                     "remained within the target band of\u00a02\u20133\u00a0per\ncent."):
            with self.subTest(text=text):
                self.assertEqual(self.band(text), (2.0, 3.0))

    def test_the_glossary_is_read_when_the_statement_gives_no_band(self):
        self.assertEqual(self.band("Inflation remains elevated.", self.GLOSSARY), (2.0, 3.0))

    def test_a_range_not_called_a_target_is_not_the_band(self):
        self.assertIsNone(self.band("Growth is expected to stay in the 1\u20132 per cent range."))


class CommodityReleaseTests(unittest.TestCase):
    """N5 and C16. The wordings of the RBA's February 2024 and December 2024 releases."""

    def figures(self, month, *paragraphs):
        return data.icp_release({"title": f"Index of Commodity Prices {month}", "paragraphs": paragraphs}).figures

    def test_declined_is_a_fall(self):
        got = self.figures("February 2024", "Preliminary estimates for February indicate that the index declined by "
                                            "1.4 per cent (on a monthly average basis) in SDR terms.")
        self.assertEqual(got, {("all", "SDR", "2024-02"): -1.4})

    def test_two_figures_in_a_clause_are_both_read(self):
        got = self.figures("December 2024", "Using spot prices for the bulk commodities, the index increased by 0.4 "
                                            "per cent in December in SDR terms and declined 12.0 per cent over the "
                                            "past year.")
        self.assertEqual(got, {("spot", "SDR", "2024-12"): 0.4, ("spot", "SDR", "year"): -12.0})

    def test_the_middle_east_is_not_a_fall(self):
        got = self.figures("March 2026", "Reflecting the conflict in the Middle East the index gained 2.1 per cent in "
                                         "March in SDR terms.")
        self.assertEqual(got, {("all", "SDR", "2026-03"): 2.1})


class DataLineTests(Cases):
    """N2, N3 and C12. The line gives the figures and nothing else, in plain words."""

    def line(self, text, section, date="2026-12-20", publisher="RBA"):
        return check(text, self.d, section, date, publisher).text

    def test_labels(self):
        self.assertEqual([verdict.Verdict(k, "").label for k in ("consistent", "inconsistent", "forecast", "context")],
                         ["Matches the data", "The latest data differ", "Forecast", "For context"])

    def test_plain_lines(self):
        for args, expected in (
                (("Inflation rose in October.", "inflation"),
                 "Inflation rose to 4.9% in October 2026, from 4.3% in September."),
                (("Underlying inflation rose in October.", "inflation"),
                 "Underlying inflation rose to 3.8% in October 2026, from 3.6% in September."),
                (("Inflation remains elevated.", "inflation"),
                 "Inflation was 4.9% in October 2026, above the 2 to 3% target band."),
                (("The WPI rose 3.5% over the year.", "labour"),
                 "Wages rose 3.5% over the year to the September quarter 2026, after 3.2% the quarter before."),
                (("GDP rose 0.3 per cent in the September quarter.", "activity"),
                 "The economy rose 0.3% in the September quarter 2026."),
                (("The Board decided to leave the cash rate target unchanged at 4.85 per cent.", "policy"),
                 "The cash rate target was unchanged at 4.85% in December 2026."),
                (("The unemployment rate is expected to rise.", "labour"),
                 "The unemployment rate fell to 4.8% in November 2026, from 4.9% in October."),
                (("Inflation rose in October because of fuel prices.", "inflation"),
                 "Inflation rose to 4.9% in October 2026, from 4.3% in September."),
                (("Inflation could rise further.", "inflation"),
                 "Inflation rose to 4.9% in October 2026, from 4.3% in September.")):
            with self.subTest(text=args[0]):
                self.assertEqual(self.line(*args), expected)

    def test_newer_data_follow_in_a_short_sentence(self):
        self.assertEqual(self.line("The unemployment rate rose in October.", "labour", "2026-12-08"),
                         "The unemployment rate rose to 4.9% in October 2026, from 4.7% in September. The latest figure "
                         "is 4.8%, for November 2026.")

    def test_a_series_with_one_period_gives_its_value_alone(self):
        for s, mode, expected in (
                (ur([4.8]), "level", "the unemployment rate was 4.8% in January 2026"),
                (S("wpi", {"2026-Q3": 3.5}, "abs_wpi", "Wage Price Index", CPI), "index",
                 "wages rose 3.5% over the year to the September quarter 2026"),
                (goods({"2026-10": 1538.0}), "balance", "the balance on goods was a surplus of $1.5 billion in October "
                                                        "2026")):
            with self.subTest(series=s.key):
                self.assertEqual(verdict.latest_text(s, mode), expected)
        d = make(ur([4.8]), releases=[rel("abs_lf_release", "2026-01", "2026-02-19")])
        v = check("The unemployment rate rose to 4.8 per cent in January.", d, "labour", "2026-02-20")
        self.assertEqual((v.kind, v.text), ("context", "The unemployment rate was 4.8% in January 2026."))

    def test_the_rounding_clause_gives_the_direction(self):
        d = icp()
        d.series["icp_m_AI_SDR"].values["2026-12"] = -1.3
        d.calculated[("icp_m_AI_SDR", "2026-12")] = (110.7 / 112.1 - 1) * 100
        v = check("Preliminary estimates for December indicate that the index decreased by 1.3 per cent (on a monthly "
                  "average basis) in SDR terms.", d, "commodities", "2026-12-18")
        self.assertEqual((v.kind, v.text), ("consistent", "Commodity prices in SDR terms fell 1.3% in December 2026 (a "
                                                          "fall of 1.2% on the published index levels)."))


if __name__ == "__main__":
    unittest.main()
