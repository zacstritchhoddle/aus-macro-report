"""Sentences an official release or statement prints, set against small synthetic series typed here, with the verdict
the figures call for. Each case was wrong before the rules it names were fixed: a qualified name taken for another
indicator, an index's figure read as a change in its rate, a pace word or a comparison read as a move, a named
period or a span judged on the latest move, an RBA series judged on months after the document, and quotes filed or
dated wrongly. None of them reads data/, so they hold whatever the fetched data show."""
import unittest

from ausmacro import data, explain, quotes, registry, verdict
from ausmacro.data import Data, Release, Series

REG = registry.load()
BAND_TEXT = "The Board's goal is to keep inflation within the 2\u20133 per cent target range."
NOT_JUDGED = (None, "context", "forecast")


def monthly(start, values):
    out, p = {}, start
    for v in values:
        out[p] = v
        p = data.shift(p, 1)
    return out


def S(key, values, source, name=None, basis="level", unit="%", change="pp", decimals=1):
    return Series(key, name or key, dict(values), unit, basis, source, change, decimals)


def rel(sid, period, date):
    return Release(sid, sid, "https://x", period, period, date, None, None, None)


def make(*series, releases=(), raw=None):
    d = Data(raw={"rba_statement": {"paragraphs": [BAND_TEXT]}, **(raw or {})}, manifest={}, registry=REG)
    d.series = {s.key: s for s in series}
    d.releases = {r.source: r for r in releases}
    return d


def check(text, d, section, date="2026-12-08", publisher="RBA", period=None):
    return verdict.check(quotes.Quote(text, publisher, "doc", date, "u", None, period), d, section)


def kind(*args, **kw):
    v = check(*args, **kw)
    return v.kind if v else None


# Series as the report builds them, with the figures each case needs.
CPI = "year-ended % change, original, monthly"
YEAR_Q = "year-ended % change, seasonally adjusted, quarterly"
QTR = "quarterly % change, chain volume measures, seasonally adjusted"


def cpi(tail):
    return S("cpi_m_10001", monthly("2026-01", [3.0, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.8] + tail), "abs_cpi_monthly",
             "All groups CPI", CPI)


def trimmed(tail):
    return S("cpi_m_999902", monthly("2026-01", [2.8, 2.9, 3.0, 3.1, 3.2, 3.3, 3.4, 3.5] + tail), "abs_cpi_monthly_sa",
             "Trimmed Mean", "year-ended % change, seasonally adjusted, monthly")


def wpi(q2, q3):
    return S("wpi", {"2026-Q1": 3.3, "2026-Q2": q2, "2026-Q3": q3}, "abs_wpi", "Wage Price Index", YEAR_Q)


def gdp(q2, q3):
    return S("gdp_q", {"2026-Q1": 0.26, "2026-Q2": q2, "2026-Q3": q3}, "abs_national_accounts",
             "Gross domestic product", QTR)


def ur(values):
    return S("unemployment_rate", monthly("2026-01", values), "abs_labour_force", "Unemployment rate",
             "seasonally adjusted, monthly")


CPI_REL = rel("abs_cpi_release", "2026-10", "2026-11-25")
LF_REL = rel("abs_lf_release", "2026-11", "2026-12-17")
WPI_REL = rel("abs_wpi_release", "2026-Q3", "2026-11-18")
NA_REL = rel("abs_na_release", "2026-Q3", "2026-12-02")
UR_2026 = [4.3, 4.3, 4.4, 4.3, 4.4, 4.4, 4.5, 4.67, 4.74, 4.86, 4.83]


class WrongSeries(unittest.TestCase):
    """A name qualified as another measure or another economy is not the indicator the report has."""

    def setUp(self):
        self.cpi = make(cpi([5.2, 4.9]), releases=[CPI_REL])

    def test_inflation_expectations_are_not_cpi(self):
        self.assertIn(kind("Some measures of inflation expectations have risen.", self.cpi, "inflation"), NOT_JUDGED)

    def test_inflation_abroad_is_not_cpi(self):
        self.assertIn(kind("Inflation in many advanced economies has risen.", self.cpi, "inflation"), NOT_JUDGED)

    def test_services_inflation_is_not_headline(self):
        d = make(cpi([4.3, 4.9]), releases=[CPI_REL])
        self.assertIn(kind("Services inflation has eased.", d, "inflation"), NOT_JUDGED)

    def test_inflationary_pressures_are_not_cpi(self):
        d = make(cpi([4.3, 4.9]), releases=[CPI_REL])
        self.assertIn(kind("Inflationary pressures have eased.", d, "inflation"), NOT_JUDGED)

    def test_the_monthly_cpi_indicator_is_still_the_cpi(self):
        d = make(cpi([4.3, 4.9]), releases=[CPI_REL])
        v = check("The monthly CPI indicator rose 4.9 per cent over the year to October.", d, "inflation")
        self.assertEqual((v.kind, v.series), ("consistent", "cpi_m_10001"))

    def test_unit_labour_costs_are_not_the_wpi(self):
        d = make(wpi(3.2, 3.5), releases=[WPI_REL])
        self.assertIn(kind("Growth in unit labour costs has slowed.", d, "labour"), NOT_JUDGED)

    def test_youth_unemployment_rate_is_not_the_headline_rate(self):
        d = make(ur(UR_2026), releases=[LF_REL])
        self.assertIn(kind("The youth unemployment rate rose.", d, "labour", "2026-12-17", "ABS", "2026-11"),
                      NOT_JUDGED)

    def test_gdp_per_capita_is_not_gdp(self):
        d = make(gdp(0.52, 0.34), releases=[NA_REL])
        self.assertIn(kind("GDP per capita fell in the September quarter.", d, "activity", "2026-12-02", "ABS",
                           "2026-Q3"), NOT_JUDGED)

    def test_trading_partner_growth_is_not_australian_gdp(self):
        d = make(gdp(0.52, 0.34), releases=[NA_REL])
        self.assertIn(kind("Economic growth in Australia's major trading partners has picked up.", d, "external"),
                      NOT_JUDGED)

    def test_lf_monthly_hours_are_not_na_quarterly_hours(self):
        hours = S("hours_q", {"2026-Q2": 0.3, "2026-Q3": 0.4}, "abs_national_accounts", "Hours worked",
                  "quarterly % change, seasonally adjusted")
        d = make(hours, releases=[LF_REL, NA_REL])
        text = ("In November 2026, monthly hours worked in all jobs decreased by 4.8 million hours to 1,997 million "
                "hours in seasonally adjusted terms.")
        self.assertIn(kind(text, d, "labour", "2026-12-17", "ABS", "2026-11"), NOT_JUDGED)

    def test_a_contribution_to_gdp_growth_is_not_gdp(self):
        # The first sentence of the real ABS commentary item: private investment rose while GDP fell.
        d = make(gdp(0.52, -0.1), releases=[NA_REL])
        v = check("Private investment rose 3.9%, contributing 0.8ppt to GDP growth.", d, "activity", "2026-12-02",
                  "ABS", "2026-Q3")
        self.assertFalse(v and v.series == "gdp_q")

    def test_debt_as_a_share_of_gdp_is_not_gdp(self):
        d = make(gdp(0.52, 0.34))
        v = check("Gross debt is expected to be $1,026 billion (33.2 per cent of GDP) by the end of 2026\u201327.", d,
                  "activity", "2026-12-11", "Treasury")
        self.assertIsNone(v)

    def test_nominal_gdp_is_not_real_gdp(self):
        d = make(gdp(0.52, 0.34), releases=[NA_REL])
        self.assertIn(kind("In nominal terms, GDP fell 2.1%.", d, "activity", "2026-12-02", "ABS", "2026-Q3"),
                      NOT_JUDGED)
        self.assertIn(kind("Nominal GDP fell.", d, "activity", "2026-12-02", "ABS", "2026-Q3"), NOT_JUDGED)

    def test_the_gdp_deflator_is_not_gdp(self):
        d = make(gdp(0.52, 0.34), releases=[NA_REL])
        self.assertIn(kind("The GDP implicit price deflator fell.", d, "activity", "2026-12-02", "ABS", "2026-Q3"),
                      NOT_JUDGED)

    def test_nominal_wages_are_the_wage_price_index(self):
        d = make(wpi(3.6, 3.5), releases=[WPI_REL])
        v = check("Nominal wages grew 3.5% over the year to the September quarter 2026.", d, "labour", "2026-11-18",
                  "ABS", "2026-Q3")
        self.assertEqual((v.kind, v.series), ("consistent", "wpi"))

    def test_housing_loan_commitments_are_the_loan_series(self):
        loans = S("new_loans_q", {"2026-Q2": -5.7, "2026-Q3": -15.5}, "abs_housing_lending",
                  "New loan commitments (total dwellings excluding refinancing)",
                  "quarterly % change in value, seasonally adjusted")
        d = make(loans, releases=[rel("abs_lending_release", "2026-Q3", "2026-11-11")])
        v = check("The value of new housing loan commitments fell 15.5% in the September quarter.", d, "policy",
                  "2026-11-11", "ABS", "2026-Q3")
        self.assertEqual((v.kind, v.series), ("consistent", "new_loans_q"))


def icp():
    """The RBA's index and rural subindex, with levels, monthly and annual changes: the rural subindex fell over the
    month and rose over the year."""
    def lv(key, values):
        return S(key, values, "rba_commodity_prices", key, "index, SDR terms, monthly", "index", "pct")
    out = [lv("icp_AI_SDR", {"2025-12": 102.9, "2026-11": 112.1, "2026-12": 110.7}),
           S("icp_m_AI_SDR", {"2026-11": -3.5, "2026-12": (110.7 / 112.1 - 1) * 100}, "rba_commodity_prices",
             "Commodity prices, SDR", "monthly % change, SDR terms, monthly"),
           S("icp_y_AI_SDR", {"2026-11": 6.0, "2026-12": (110.7 / 102.9 - 1) * 100}, "rba_commodity_prices",
             "Commodity prices, SDR", "year-ended % change, SDR terms, monthly"),
           S("icp_m_RC_SDR", {"2026-11": -1.2, "2026-12": -0.4}, "rba_commodity_prices", "Rural commodity prices, SDR",
             "monthly % change, SDR terms, monthly"),
           S("icp_y_RC_SDR", {"2026-11": 18.5, "2026-12": 20.4}, "rba_commodity_prices", "Rural commodity prices, SDR",
             "year-ended % change, SDR terms, monthly"),
           S("exports_1450", {"2025-10": 5366.0, "2026-09": 6525.0, "2026-10": 6718.0}, "abs_commodity_exports",
             "Coal, coke and briquettes", "$ million, monthly", "$m", "pct", 0)]
    return make(*out)


class Commodities(unittest.TestCase):
    def test_coal_over_the_year_is_not_the_index(self):
        v = check("Over the past year coal prices have fallen sharply.", icp(), "commodities", "2026-12-18")
        self.assertIn(v.kind if v else None, NOT_JUDGED)
        self.assertNotEqual(v and v.series, "icp_y_AI_SDR")

    def test_a_subindex_over_the_past_year_is_its_annual_change(self):
        # The rural subindex fell 0.4% in December and rose 20.4% over the year.
        v = check("Over the past year, the rural subindex has increased.", icp(), "commodities", "2026-12-18")
        self.assertEqual((v.kind, v.series), ("consistent", "icp_y_RC_SDR"))

    def test_the_index_in_the_month_stays_monthly(self):
        v = check("The rural subindex decreased in the month.", icp(), "commodities", "2026-12-18")
        self.assertEqual((v.kind, v.series), ("consistent", "icp_m_RC_SDR"))


class IndexReadAsRate(unittest.TestCase):
    """'Wages grew 3.5%' says the index rose 3.5%, whatever the annual rate did; 'fell to 3.8 per cent' is the rate."""

    def test_wages_grew_their_latest_annual_figure(self):
        d = make(wpi(3.6, 3.5), releases=[WPI_REL])
        self.assertEqual(kind("Wages grew 3.5% over the year to the September quarter 2026.", d, "labour",
                              "2026-11-18", "ABS", "2026-Q3"), "consistent")

    def test_real_abs_wpi_commentary(self):
        d = make(wpi(3.6, 3.5), releases=[WPI_REL])
        text = "Seasonally adjusted, wages grew 1.1% in the September quarter 2026 and 3.5% over the year."
        self.assertEqual(kind(text, d, "labour", "2026-11-18", "ABS", "2026-Q3"), "consistent")

    def test_trimmed_mean_rose_its_latest_annual_figure(self):
        d = make(trimmed([3.9, 3.8]), releases=[CPI_REL])
        self.assertEqual(kind("The trimmed mean rose 3.8% over the twelve months to October 2026.", d, "inflation",
                              "2026-11-25", "ABS", "2026-10"), "consistent")

    def test_trimmed_mean_fell_to_its_rate(self):
        d = make(trimmed([3.9, 3.8]), releases=[CPI_REL])
        self.assertEqual(kind("The trimmed mean fell to 3.8 per cent.", d, "inflation"), "consistent")
        self.assertEqual(kind("The trimmed mean measure of inflation eased to 3.8 per cent.", d, "inflation"),
                         "consistent")
        self.assertEqual(kind("The trimmed mean rose to 3.8 per cent.", d, "inflation"), "inconsistent")

    def test_growth_in_wages_is_the_rate(self):
        d = make(wpi(3.6, 3.5), releases=[WPI_REL])
        self.assertEqual(kind("Growth in wages slowed over the year to the September quarter.", d, "labour"),
                         "consistent")
        self.assertIn(kind("Wages rose in the September quarter.", d, "labour"), NOT_JUDGED)


class DirectionWords(unittest.TestCase):
    def test_moderate_as_an_adjective_is_not_a_fall(self):
        d = make(gdp(0.52, 0.34), releases=[NA_REL])
        self.assertIn(kind("Growth in GDP was moderate in the September quarter.", d, "activity"), NOT_JUDGED)

    def test_eased_with_a_figure_is_a_fall_in_the_level(self):
        loans = S("new_loans_q", {"2026-Q1": -1.0, "2026-Q2": -6.0, "2026-Q3": -2.0}, "abs_housing_lending",
                  "New loan commitments", "quarterly % change in value, seasonally adjusted")
        d = make(loans, releases=[rel("abs_lending_release", "2026-Q3", "2026-11-11")])
        self.assertEqual(kind("The value of new loan commitments eased 2.0% in the September quarter.", d, "policy",
                              "2026-11-11", "ABS", "2026-Q3"), "consistent")

    def test_business_investment_eased(self):
        bi = S("business_investment_q", {"2026-Q1": 1.0, "2026-Q2": -1.0, "2026-Q3": -0.2}, "abs_business_investment",
               "Total private business investment", QTR)
        d = make(bi, releases=[NA_REL])
        self.assertEqual(kind("Business investment eased 0.2% in the September quarter.", d, "activity"),
                         "consistent")

    def test_eased_by_points_is_still_the_pace(self):
        # Growth eased from 0.5% to 0.3%: a slower pace, though output still grew.
        d = make(gdp(0.52, 0.34), releases=[NA_REL])
        self.assertEqual(kind("GDP growth eased 0.2 percentage points to 0.3 per cent.", d, "activity"), "consistent")

    def test_higher_than_expected_is_not_a_rise(self):
        d = make(trimmed([3.9, 3.8]), releases=[CPI_REL])
        self.assertIn(kind("Underlying inflation has been higher than expected.", d, "inflation"), NOT_JUDGED)

    def test_a_scenario_is_not_a_claim(self):
        d = make(cpi([5.2, 4.9]), releases=[CPI_REL])
        text = ("The Middle East conflict remains unresolved, and there are scenarios where inflation is higher and "
                "activity lower than forecast.")
        v = check(text, d, "inflation")
        self.assertIn(v.kind, NOT_JUDGED)

    def test_inflation_could_rise_is_not_judged(self):
        d = make(cpi([5.2, 4.9]), releases=[CPI_REL])
        v = check("Inflation could rise further.", d, "inflation")
        self.assertEqual(v.kind, "context")
        self.assertIn("what may happen", v.text)

    def test_the_month_may_is_not_a_possibility(self):
        d = make(ur([4.3, 4.3, 4.4, 4.3, 4.5]), releases=[rel("abs_lf_release", "2026-05", "2026-06-18")])
        self.assertEqual(kind("In May, the unemployment rate rose to 4.5 per cent.", d, "labour", "2026-06-20"),
                         "consistent")

    def test_flat_gdp_that_rounds_to_zero(self):
        d = make(gdp(0.52, 0.04), releases=[NA_REL])
        v = check("GDP was unchanged in the September quarter.", d, "activity", "2026-12-02", "ABS", "2026-Q3")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("was flat in the September quarter 2026", v.text)
        self.assertNotIn("grew 0.0%", v.text)


class Forecasts(unittest.TestCase):
    def setUp(self):
        self.d = make(ur(UR_2026), gdp(0.52, 0.34), releases=[LF_REL, NA_REL])

    def test_expects_is_a_forecast(self):
        self.assertEqual(kind("The Board expects the unemployment rate to rise to 4.8 per cent.", self.d, "labour",
                              "2026-12-20"), "forecast")

    def test_forecasts_is_a_forecast(self):
        self.assertEqual(kind("Treasury forecasts real GDP growth of 0.3 per cent in the December quarter.", self.d,
                              "activity", "2026-12-11", "Treasury"), "forecast")

    def test_as_expected_is_not_a_forecast(self):
        self.assertEqual(kind("As expected, GDP grew 0.3 per cent in the quarter.", self.d, "activity"), "consistent")


class Periods(unittest.TestCase):
    """A claim about an earlier period is judged on the move into that period; a claim over a span is not judged."""

    def test_named_earlier_quarter(self):
        bi = S("business_investment_q", {"2026-Q1": 1.0, "2026-Q2": -0.2, "2026-Q3": 6.6}, "abs_business_investment",
               "Total private business investment", QTR)
        d = make(bi, releases=[NA_REL])
        v = check("Business investment fell in the June quarter.", d, "activity", "2026-12-11", "Treasury")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("fell 0.2% in the June quarter 2026", v.text)
        self.assertIn("Since then", v.text)
        self.assertEqual(kind("Business investment grew in the June quarter.", d, "activity", "2026-12-11",
                              "Treasury"), "inconsistent")

    def test_terms_of_trade_in_a_named_quarter(self):
        tot = S("tot", {"2026-Q1": 100.8, "2026-Q2": 99.2, "2026-Q3": 101.4}, "abs_national_accounts",
                "Terms of trade", "index, seasonally adjusted, quarterly", "index", "pct")
        d = make(tot, releases=[NA_REL])
        self.assertEqual(kind("The terms of trade fell in the June quarter.", d, "external"), "consistent")

    def test_increases_over_the_year(self):
        cash = S("cash_rate", monthly("2026-07", [4.10, 4.35, 4.35, 4.60, 4.85, 4.85]), "rba_cash_rate_target",
                 "Cash Rate Target", "per cent, end of month", decimals=2)
        v = check("The cash rate target has been increased several times this year.", make(cash), "policy",
                  "2026-12-11", "Treasury")
        self.assertIn(v.kind, NOT_JUDGED)

    def test_a_month_without_its_year(self):
        # Treasury on 11 December: the October Labour Force was the latest out. September rose, October fell.
        d = make(ur([4.3, 4.3, 4.4, 4.3, 4.4, 4.4, 4.5, 4.5, 4.7, 4.6, 4.8]), releases=[LF_REL])
        self.assertEqual(kind("The unemployment rate rose in September.", d, "labour", "2026-12-11", "Treasury"),
                         "consistent")
        self.assertEqual(kind("The unemployment rate fell in September.", d, "labour", "2026-12-11", "Treasury"),
                         "inconsistent")

    def test_a_move_between_two_named_months_is_judged(self):
        d = make(ur([4.1, 4.3, 4.4, 4.3, 4.4, 4.4, 4.5, 4.5, 4.7, 4.9, 4.8]), releases=[LF_REL])
        self.assertEqual(kind("The unemployment rate has already increased from 4.1 per cent in January to 4.9 per "
                              "cent in October 2026.", d, "labour", "2026-12-11", "Treasury"), "consistent")

    def test_a_rise_too_small_to_show_is_not_judged_either_way(self):
        # 4.67 to 4.74 shows as 4.7 both times.
        d = make(ur(UR_2026[:9]), releases=[rel("abs_lf_release", "2026-09", "2026-10-16")])
        self.assertIn(kind("The unemployment rate rose in September.", d, "labour", "2026-10-20", "Treasury"),
                      NOT_JUDGED)

    def test_compared_with_a_year_earlier(self):
        d = make(ur(UR_2026), releases=[LF_REL])
        self.assertIn(kind("The unemployment rate is higher than a year earlier.", d, "labour", "2026-12-20"),
                      ("consistent",) + NOT_JUDGED)


class ReleasePeriods(unittest.TestCase):
    def test_bop_release_reports_its_own_quarters_terms_of_trade(self):
        # The terms of trade are dated by the National Accounts (2 December); the Balance of Payments (1 December)
        # reports the same quarter. Before the fix the data line read 'fell ... Since then, rose'.
        tot = S("tot", {"2026-Q1": 100.8, "2026-Q2": 99.2, "2026-Q3": 101.4}, "abs_national_accounts",
                "Terms of trade", "index, seasonally adjusted, quarterly", "index", "pct")
        d = make(tot, releases=[NA_REL, rel("abs_bop_release", "2026-Q3", "2026-12-01")])
        v = check("The terms of trade rose in the September quarter.", d, "external", "2026-12-01", "ABS",
                  "2026-Q3")
        self.assertIn(v.kind, ("consistent",) + NOT_JUDGED)
        self.assertIn("to 101.4 in the September quarter 2026", v.text)
        self.assertNotIn("Since then", v.text)


class RbaSeries(unittest.TestCase):
    """The cash rate and the commodity index have no release page; a document is judged on the months up to its own."""

    def setUp(self):
        cash = S("cash_rate", monthly("2026-08", [4.35, 4.35, 4.60, 4.85, 4.85]), "rba_cash_rate_target",
                 "Cash Rate Target", "per cent, end of month", decimals=2)
        self.d = make(cash)

    def test_an_older_statement_is_judged_on_its_own_month(self):
        v = check("The cash rate target was increased by 25 basis points to 4.85 per cent.", self.d, "policy",
                  "2026-11-03")
        self.assertEqual(v.kind, "consistent")
        self.assertIn("Since then", v.text)

    def test_a_statement_in_the_latest_month_is_judged_on_it(self):
        self.assertEqual(kind("The Board decided to leave the cash rate target unchanged at 4.85 per cent.", self.d,
                              "policy", "2026-12-08"), "consistent")


class IcpReleasePeriod(unittest.TestCase):
    PAGE = {"title": "Index of Commodity Prices January 2027", "date": "2027-02-03", "url": "u",
            "paragraphs": ["Preliminary estimates for January indicate that the index increased by 2.0 per cent (on a "
                           "monthly average basis) in SDR terms, after decreasing by 1.3 per cent in December."]}

    def test_quotes_carry_the_release_month(self):
        d = icp()
        d.raw["rba_icp_release"] = self.PAGE
        found = quotes.collect(d)["commodities"]
        self.assertTrue(found)
        self.assertEqual({q.period for q in found}, {"2027-01"})

    def test_a_newer_release_is_not_judged_on_older_levels(self):
        d = icp()
        d.raw["rba_icp_release"] = self.PAGE
        q = quotes.collect(d)["commodities"][0]
        v = verdict.check(q, d, "commodities")
        self.assertIn(v.kind, NOT_JUDGED)
        self.assertIn("reports January 2027", v.text)


class CommodityRounding(unittest.TestCase):
    """Levels published to one place allow any change that rounds from them, of either sign or none."""

    def _levels(self, a, b):
        lv = S("icp_AI_SDR", {"2026-10": 115.0, "2026-11": a, "2026-12": b}, "rba_commodity_prices", "icp",
               "index, SDR terms, monthly", "index", "pct")
        m = S("icp_m_AI_SDR", {"2026-11": (a / 115.0 - 1) * 100, "2026-12": (b / a - 1) * 100},
              "rba_commodity_prices", "Commodity prices, SDR", "monthly % change, SDR terms, monthly")
        return make(lv, m)

    def test_unchanged_within_rounding(self):
        d = self._levels(112.1, 112.2)  # (112.15 / 112.15 - 1) = 0: the change can be nil
        self.assertEqual(kind("Preliminary estimates for December indicate that the index was unchanged (on a "
                              "monthly average basis) in SDR terms.", d, "commodities", "2026-12-18"), "consistent")

    def test_small_fall_within_rounding(self):
        d = self._levels(112.1, 112.1)  # the change can be anything from -0.09% to 0.09%
        self.assertEqual(kind("Preliminary estimates for December indicate that the index decreased by 0.1 per cent "
                              "(on a monthly average basis) in SDR terms.", d, "commodities", "2026-12-18"),
                         "consistent")

    def test_a_clear_fall_is_still_not_a_rise(self):
        d = self._levels(112.1, 110.7)
        self.assertEqual(kind("Preliminary estimates for December indicate that the index increased (on a monthly "
                              "average basis) in SDR terms.", d, "commodities", "2026-12-18"), "inconsistent")


class Balances(unittest.TestCase):
    def setUp(self):
        self.rel = rel("abs_bop_release", "2026-Q3", "2026-12-01")

    def ca(self, q2, q3):
        return make(S("current_account", {"2026-Q1": -1000.0, "2026-Q2": q2, "2026-Q3": q3}, "abs_current_account",
                      "Current account", "current prices, seasonally adjusted, quarterly", "$m", "abs", 0),
                    releases=[self.rel])

    def test_a_deficit_named_for_a_surplus_is_wrong(self):
        self.assertEqual(kind("The current account deficit narrowed in the September quarter.", self.ca(2000.0, 5000.0),
                              "external", "2026-12-01", "ABS", "2026-Q3"), "inconsistent")

    def test_a_deficit_that_widened(self):
        self.assertEqual(kind("The current account deficit widened in the September quarter.",
                              self.ca(-32828.0, -37728.0), "external", "2026-12-01", "ABS", "2026-Q3"), "consistent")


class MultiSentence(unittest.TestCase):
    TEXT = ("In November 2026, the employment-to-population ratio remained at 63.3% in seasonally adjusted terms. The "
            "employment-to-population ratio decreased by 0.1pts to 66.6% for males, and increased by 0.1pts to 60.1% "
            "for females.")

    def data(self):
        ep = S("employment_to_population", monthly("2026-09", [63.4, 63.31, 63.32]), "abs_labour_force",
               "Employment to population ratio", "seasonally adjusted, monthly")
        lf = Release("abs_lf_release", "Labour Force, Australia", "https://x", "2026-11", "November 2026",
                     "2026-12-17", None, None, None, [], [{"heading": "Employment", "text": self.TEXT}])
        return make(ep, releases=[lf])

    def test_commentary_is_quoted_a_sentence_at_a_time(self):
        found = [q.text for q in quotes.collect(self.data())["labour"]]
        self.assertIn("In November 2026, the employment-to-population ratio remained at 63.3% in seasonally adjusted "
                      "terms.", found)
        self.assertNotIn(self.TEXT, found)

    def test_a_claim_ends_at_its_full_stop(self):
        self.assertEqual(kind(self.TEXT, self.data(), "labour", "2026-12-17", "ABS", "2026-11"), "consistent")


class DataLines(unittest.TestCase):
    """The data line names a year-ended series for its annual rate, as the section's lead does."""

    def test_cpi_line_names_annual_inflation(self):
        d = make(cpi([4.3, 4.9]), releases=[CPI_REL])
        v = check("The CPI rose 4.9% over the year.", d, "inflation", "2026-11-25", "ABS", "2026-10")
        self.assertIn("Annual CPI inflation rose", v.text)
        self.assertNotIn("All groups CPI rose", v.text)

    def test_wpi_line_names_annual_growth(self):
        d = make(wpi(3.2, 3.5), releases=[WPI_REL])
        v = check("The WPI rose 3.5% over the twelve months.", d, "labour", "2026-11-18", "ABS", "2026-Q3")
        self.assertIn("Annual growth in the Wage Price Index rose from 3.2%", v.text)


class Filing(unittest.TestCase):
    def test_program_measures_are_not_economic_sentences(self):
        for s in ("From 1 January 2028, liquefied natural gas exporters must hold a licence to export gas and supply "
                  "the equivalent of up to 20 per cent of their export volumes to the domestic market as a key licence "
                  "condition.",
                  "The Government is also replacing the 50 per cent CGT discount with a discount based on inflation "
                  "and a 30 per cent minimum tax on capital gains.",
                  "The WATO will provide an annual tax offset of up to $250 for income earned by Australian workers, "
                  "from the 2027\u201328 income year onwards, paid automatically."):
            self.assertFalse(quotes.economic(s), s)

    def test_budget_totals_stay_economic(self):
        s = ("The Government's decision to deliver net savings and to bank all tax receipt upgrades in the current "
             "financial year means the underlying cash deficit in 2026\u201327 has improved by $6.5 billion compared "
             "to the Budget forecast.")
        self.assertEqual(quotes.section_of(s), "budget")
        self.assertTrue(quotes.economic(s))

    def test_debt_as_a_share_of_gdp_is_budget(self):
        self.assertEqual(quotes.section_of("Gross debt is expected to be $1,026 billion (33.2 per cent of GDP) by the "
                                           "end of 2026\u201327."), "budget")

    def test_newest_treasury_document_is_the_one_released_last(self):
        d = make()
        d.raw["treasury_myefo"] = {"release_date": "2026-12-11", "outcome_years": ["2025-26"], "sentences": ["a"]}
        d.raw["treasury_budget"] = {"release_date": "2027-05-11", "outcome_years": [], "sentences": ["b"]}
        self.assertEqual(quotes.newest_treasury(d, "sentences")[0], "treasury_budget")


class Explainers(unittest.TestCase):
    def page(self, key, sentences):
        d = make()
        d.raw[key] = {"title": "t", "sentences": sentences}
        return d

    def test_a_qualified_name_is_another_indicator(self):
        d = self.page("rba_explainer_unemployment", [
            "A rise in youth unemployment means more young people are looking for work without success.",
            "An increase in cyclical unemployment might suggest the economy is operating below its potential."])
        self.assertIsNone(explain.explain(d, "unemployment_rate", 1))

    def test_slower_growth_is_not_a_fall_in_output(self):
        d = self.page("rba_explainer_growth", [
            "A fall in economic activity usually means that businesses employ fewer workers."])
        self.assertIsNone(explain.explain(d, "gdp_q", -1))

    def test_slower_economic_growth_is_still_quoted(self):
        s = "Slower economic growth usually means that businesses hire fewer new workers."
        d = self.page("rba_explainer_growth", [s])
        self.assertEqual(explain.explain(d, "gdp_q", -1).sentence, s)

    def test_the_indicator_itself_is_still_quoted(self):
        s = "A rise in unemployment means that more people are looking for work without success."
        d = self.page("rba_explainer_unemployment", [s])
        self.assertEqual(explain.explain(d, "unemployment_rate", 1).sentence, s)


if __name__ == "__main__":
    unittest.main()
