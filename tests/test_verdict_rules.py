"""How a quoted sentence is set against the data: which way a claim says an indicator moved, a stated figure, the
inflation target band, forecasts and budget sentences, on a small synthetic Data object whose series are typed here."""
import datetime as dt
import unittest

from ausmacro import data, quotes, registry, verdict
from ausmacro.data import Data, Release, Series


def monthly(start: str, values: list[float]) -> dict[str, float]:
    out, p = {}, start
    for v in values:
        out[p] = v
        p = data.shift(p, 1)
    return out


def S(key, values, unit="%", basis="level", source="abs_labour_force", change="pp", decimals=1, name=None):
    return Series(key, name or key, values, unit, basis, source, change, decimals)


class VerdictTests(unittest.TestCase):
    def setUp(self):
        reg = registry.load()
        ur = S("unemployment_rate", monthly("2026-01", [4.3, 4.4, 4.4, 4.5, 4.5, 4.6, 4.6, 4.7, 4.7, 4.9, 4.8]),
               name="Unemployment rate", source="abs_labour_force")
        cpi = S("cpi_m_10001", monthly("2026-01", [3.0, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.8, 4.3, 4.9]),
                name="All groups CPI", source="abs_cpi_monthly")
        inv = S("business_investment_q", {"2026-Q2": 1.0, "2026-Q3": -1.2}, basis="quarterly % change",
                name="Total private business investment", source="abs_business_investment")
        cpi_rel = Release("abs_cpi_release", "CPI", "https://x", "2026-10", "October 2026", "2026-11-25", None, None,
                          None)
        lf_rel = Release("abs_lf_release", "LF", "https://x", "2026-11", "November 2026", "2026-12-17", None, None,
                         None)
        raw = {"rba_statement": {"paragraphs": ["Inflation is above the 2\u20133 per cent target band."]}}
        self.d = Data(raw=raw, manifest={}, registry=reg, series={s.key: s for s in (ur, cpi, inv)},
                      releases={"abs_cpi_release": cpi_rel, "abs_lf_release": lf_rel})

    def q(self, text, date="2026-12-18"):
        return quotes.Quote(text, "RBA", "Statement", date, "https://x")

    def test_direction_claims(self):
        self.assertEqual(verdict.check(self.q("The unemployment rate fell in November."), self.d).kind, "consistent")
        self.assertEqual(verdict.check(self.q("The unemployment rate rose in November."), self.d).kind,
                         "inconsistent")
        self.assertEqual(verdict.claimed_direction("employment fell"), -1)

    def test_a_stated_figure_with_the_wrong_direction_is_inconsistent(self):
        self.assertEqual(verdict.check(self.q("The unemployment rate rose to 4.8 per cent."), self.d).kind,
                         "inconsistent")
        self.assertEqual(verdict.check(self.q("The unemployment rate fell to 4.8 per cent."), self.d).kind,
                         "consistent")
        self.assertEqual(verdict.check(self.q("The unemployment rate fell to 4.9 per cent."), self.d).kind, "context")

    def test_elevated_inflation(self):
        v = verdict.check(self.q("Inflation remains elevated."), self.d)
        self.assertEqual(v.kind, "consistent")
        self.assertIn("above the 2 to 3% target band", v.text)

    def test_growth_words(self):
        self.assertIn("fell 1.2% in the September quarter 2026",
                      verdict.latest_text(self.d["business_investment_q"], "growth"))

    def test_period_end(self):
        self.assertEqual(verdict.period_end("2026-Q3"), dt.date(2026, 9, 30))
        self.assertEqual(verdict.period_end("2026-Q4"), dt.date(2026, 12, 31))
        self.assertEqual(verdict.period_end("2026-12"), dt.date(2026, 12, 31))
        self.assertEqual(verdict.period_end("2027-02"), dt.date(2027, 2, 28))
        self.assertEqual(verdict.period_end("2026-12-17"), dt.date(2026, 12, 17))

    def test_a_release_quoting_itself_is_not_followed_by_since_then(self):
        q = quotes.Quote("The CPI rose 4.9% in the 12 months to October.", "ABS", "CPI", "2026-11-25", "https://x")
        v = verdict.check(q, self.d)
        self.assertEqual(v.kind, "consistent")
        self.assertNotIn("The latest figure", v.text)

    def test_forecasts_and_budget_sentences_are_not_judged(self):
        self.assertEqual(verdict.check(self.q("Inflation is expected to decline."), self.d).kind, "forecast")
        self.assertIsNone(verdict.check(self.q("The unemployment rate fell."), self.d, "budget"))



class LevelBoundsTests(unittest.TestCase):
    """A change calculated from index levels published to one decimal place could be anything the unrounded levels
    allow: each level within 0.05 of its published value. November 112.1 and December 110.7 allow a December change
    from (110.65 / 112.15 - 1) x 100 = -1.3375% to (110.75 / 112.05 - 1) x 100 = -1.1602%; December a year earlier
    102.9 allows an annual change from 7.4794% to 7.6811%."""

    def data(self, decimals=1, levels=None):
        levels = levels or {"2025-12": 102.9, "2026-11": 112.1, "2026-12": 110.7}
        lv = S("icp_AI_SDR", levels, unit="index", source="rba_commodity_prices", change="pct", decimals=decimals)
        m = S("icp_m_AI_SDR", {"2026-11": -3.5, "2026-12": -1.3}, source="rba_commodity_prices")
        y = S("icp_y_AI_SDR", {"2026-12": 7.5}, source="rba_commodity_prices")
        return Data(raw={}, manifest={}, registry={}, series={x.key: x for x in (lv, m, y)})

    def test_monthly_and_annual_bounds(self):
        d = self.data()
        lo, hi, places = verdict.level_bounds(d["icp_m_AI_SDR"], d, "2026-12")
        self.assertEqual(places, 1)
        self.assertAlmostEqual(lo, -1.3375, places=4)
        self.assertAlmostEqual(hi, -1.1602, places=4)
        lo, hi, _ = verdict.level_bounds(d["icp_y_AI_SDR"], d, "2026-12")
        self.assertAlmostEqual(lo, 7.4794, places=4)
        self.assertAlmostEqual(hi, 7.6811, places=4)

    def test_bounds_follow_the_places_the_levels_are_published_to(self):
        # 110.70 and 112.10 to two places: (110.695 / 112.105 - 1) x 100 to (110.705 / 112.095 - 1) x 100
        d = self.data(2, {"2025-12": 102.9, "2026-11": 112.1, "2026-12": 110.7})
        lo, hi, places = verdict.level_bounds(d["icp_m_AI_SDR"], d, "2026-12")
        self.assertEqual(places, 2)
        self.assertAlmostEqual(lo, -1.2577, places=4)
        self.assertAlmostEqual(hi, -1.2400, places=4)

    def test_not_a_change_from_levels(self):
        d = self.data()
        d.series["icp_m_AI_SDR"] = S("icp_m_AI_SDR", {"2026-12": -1.3}, source="abs_labour_force")
        self.assertIsNone(verdict.level_bounds(d["icp_m_AI_SDR"], d, "2026-12"))


class VintageTests(unittest.TestCase):
    """The release page is still on October (released 19 November) while the data run to November. A document dated
    10 November, before the page's own release, cannot be dated against data the page does not describe."""

    def test_page_behind_the_data_and_document_before_the_page_is_unknown(self):
        reg = {"abs_labour_force": registry.Source("abs_labour_force", "ABS", "Labour Force", "abs_data", "u",
                                                   {"release": "abs_lf_release"})}
        ur = S("unemployment_rate", {"2026-09": 4.7, "2026-10": 4.9, "2026-11": 4.8}, name="Unemployment rate")
        rel = Release("abs_lf_release", "LF", "https://x", "2026-10", "October 2026", "2026-11-19", None, None, None)
        d = Data(raw={}, manifest={}, registry=reg, series={"unemployment_rate": ur},
                 releases={"abs_lf_release": rel})
        then, known = verdict.as_at(ur, d, "2026-11-10")
        self.assertEqual(known, "unknown")
        self.assertEqual(then.latest, "2026-11")

if __name__ == "__main__":
    unittest.main()
