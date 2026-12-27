"""The report's sentences, tables and leads on small synthetic Data objects whose figures are typed here, so every
expected word and number is worked out by hand from the inputs."""
import datetime as dt
import re
import sys
import unittest
from pathlib import Path

from ausmacro import data, registry, report
from ausmacro.data import Data, Release, Series

sys.path.insert(0, str(Path(__file__).parent))
from test_page_commodities import commodity_data  # noqa: E402  the RBA's December 2026 release and table I2


def monthly(start: str, values: list[float]) -> dict[str, float]:
    out, p = {}, start
    for v in values:
        out[p] = v
        p = data.shift(p, 1)
    return out


def S(key, values, unit="%", basis="level", source="abs_labour_force", change="pp", decimals=1, name=None):
    return Series(key, name or key, values, unit, basis, source, change, decimals)


class ReportWordingTests(unittest.TestCase):
    def test_growth_text(self):
        s = S("gdp_q", {"2026-Q2": 0.5, "2026-Q3": -0.3}, basis="quarterly % change, chain volume measures",
              name="Gross domestic product")
        self.assertEqual(report.growth_text(s), "gross domestic product fell 0.3% in the September quarter 2026")
        s.values["2026-Q3"] = 0.04
        self.assertEqual(report.growth_text(s), "gross domestic product was unchanged in the September quarter 2026")

    def test_balance_text(self):
        s = S("goods_balance", {"2026-09": 2775.0, "2026-10": 1538.0}, unit="$m", change="abs", decimals=0,
              name="Balance on goods")
        self.assertEqual(report.balance_text(s), "the balance on goods was a surplus of $1.5 billion in October 2026, "
                                                 "smaller than the $2.8 billion surplus in September")
        s.values["2026-10"] = -500.0
        self.assertIn("deficit of $500 million in October 2026, after a surplus of $2.8 billion", report.balance_text(s))

    def test_forecast_table_columns_line_up_with_headings(self):
        rows = [["cpi", "2028-Q4", 2.4], ["cpi", "2026-Q4", 4.5], ["cpi", "2027-Q4", 2.7], ["gdp", "2026-Q4", 1.6]]
        html = report.forecast_table(rows, {"cpi": "CPI", "gdp": "GDP"}, {"2026-Q4"})
        heads = re.findall(r"<th>([^<]*)</th>", html.split("<tbody>")[0])
        self.assertEqual(heads, ["", "Dec 2026 quarter (outcome)", "Dec 2027 quarter", "Dec 2028 quarter"])
        cells = re.findall(r"<tr><th>CPI</th>(.*?)</tr>", html)[0]
        self.assertEqual(re.findall(r"<td[^>]*>([^<]*)</td>", cells), ["4.5", "2.7", "2.4"])
        self.assertEqual(re.findall(r"<td[^>]*>([^<]*)</td>", re.findall(r"<tr><th>GDP</th>(.*?)</tr>", html)[0]),
                         ["1.6", "", ""])

    def test_window_is_the_last_n_years(self):
        s = S("x", monthly("2023-01", [1.0] * 47))  # Jan 2023 to Nov 2026
        self.assertEqual(report.window(s, 3)[0], "2023-12")
        self.assertEqual(len(report.window(s, 3)), 36)

    def sampling_data(self, lo, hi, to_period="November 2026", change=17900.0):
        employed = S("employed", {"2026-10": 14713172.0, "2026-11": 14731068.0}, unit="persons")
        m = {"to_period": to_period, "confidence_level": 0.95,
             "movements": {"employment": {"change": change, "lower": lo, "upper": hi}}}
        return Data(raw={"abs_lf_methodology": m}, manifest={}, registry={}, series={"employed": employed})

    def test_sampling(self):
        unclear = report.sampling(self.sampling_data(-48300.0, 84100.0))
        self.assertIn("95% confidence interval", unclear)
        self.assertIn("from a fall of 48,300 to a rise of 84,100", unclear)
        self.assertIn("can't tell whether employment really changed", unclear)
        clear = report.sampling(self.sampling_data(10000.0, 30000.0, change=20000.0))
        self.assertIn("larger than sampling error alone would explain", clear)
        self.assertEqual(report.sampling(self.sampling_data(-1.0, 1.0, to_period="October 2026")), "")

    def policy_data(self, changes, tm_values, schedule=("2026-09-29", "2026-11-03", "2026-12-08")):
        reg = registry.load()
        series = {
            "cpi_m_999902": S("cpi_m_999902", tm_values, source="abs_cpi_monthly_sa", name="Trimmed Mean"),
            "mortgage_rate_outstanding": S("mortgage_rate_outstanding", {"2026-10": 6.0, "2026-11": 6.2},
                                           source="rba_housing_rates", name="Lending rate", decimals=2),
            "credit_housing": S("credit_housing", {"2026-10": 6.0, "2026-11": 6.1}, source="rba_credit",
                                name="Housing"),
            "credit_business": S("credit_business", {"2026-10": 6.0, "2026-11": 6.1}, source="rba_credit",
                                 name="Business"),
            "new_loans_q": S("new_loans_q", {"2026-Q2": -5.7, "2026-Q3": -15.5}, source="abs_housing_lending",
                             basis="quarterly % change in value", name="New housing loan commitments"),
        }
        months = list(monthly("2025-12", [0.0] * 13))
        series["cash_rate"] = S("cash_rate", data.step_series(changes, months), source="rba_cash_rate", decimals=2)
        raw = {"rba_cash_rate": {"changes": changes, "latest": {"cash_rate_target": changes[-1][2],
                                                               "effective_date": changes[-1][0],
                                                               "media_release_number": "2026-33"}},
               "rba_board_schedule": [{"decision_date": x} for x in schedule],
               "rba_statement": {"title": "Statement by the Monetary Policy Board: Monetary Policy Decision",
                                 "date": schedule[-1], "number": "2026-33", "url": "https://www.rba.gov.au/x"}}
        return Data(raw=raw, manifest={}, registry=reg, series=series)

    def test_policy_sentences(self):
        # Decisions take effect the day after they are announced; the announcement date comes from the statement.
        changes = [["2025-12-10", 0.0, 3.6], ["2026-09-30", 0.25, 4.6], ["2026-11-04", 0.25, 4.85],
                   ["2026-12-09", 0.0, 4.85]]
        lede = report.policy(self.policy_data(changes, {"2026-09": 3.6, "2026-10": 3.8})).lead
        self.assertIn("On 8 December 2026 the Monetary Policy Board left the cash rate target at 4.85%", lede)
        self.assertIn("It has raised the rate twice in 2026", lede)
        # 4.85 - 3.8
        self.assertIn("1.05 percentage points above annual trimmed mean inflation of 3.8% in October 2026", lede)
        cut = self.policy_data(changes[:-1] + [["2026-12-09", -0.25, 4.6]], {"2026-09": 3.6, "2026-10": 5.0})
        lede = report.policy(cut).lead
        self.assertIn("On 8 December 2026 the Monetary Policy Board lowered the cash rate target to 4.60%", lede)
        self.assertIn("It has raised the rate twice and lowered it once in 2026", lede)
        # 4.60 - 5.0
        self.assertIn("0.40 percentage points below annual trimmed mean inflation of 5.0% in October 2026", lede)
        rise = self.policy_data(changes[:-1] + [["2026-12-09", 0.25, 5.1]], {"2026-09": 3.6, "2026-10": 3.8})
        self.assertIn("raised the cash rate target to 5.10%", report.policy(rise).lead)
        self.assertIn("It has raised the rate three times in 2026", report.policy(rise).lead)

    def test_upcoming_includes_today_and_the_next_meeting(self):
        reg = registry.load()
        rel = Release("abs_cpi_release", "Consumer Price Index, Australia", "https://www.abs.gov.au/x", "2026-10",
                      "October 2026", "2026-11-25", "2027-01-06", "Consumer Price Index, Australia, November 2026",
                      None)
        board = [{"decision_date": x} for x in ("2026-12-08", "2027-02-03", "2027-03-31")]
        cash = {"changes": [["2026-12-09", 0.0, 4.85]], "latest": {"cash_rate_target": 4.85,
                                                                    "effective_date": "2026-12-09"}}
        d = Data(raw={"rba_board_schedule": board, "rba_cash_rate": cash,
                      "rba_statement": {"title": "Statement by the Monetary Policy Board: x"}},
                 manifest={}, registry=reg, releases={"abs_cpi_release": rel})
        p = report.upcoming(d, dt.date(2027, 1, 6))
        self.assertIn("Consumer Price Index, Australia, November 2026 on Wednesday 6 January 2027", p.lead)
        self.assertIn("decision is due on Wednesday 3 February 2027", p.lead)
        self.assertIn("Wednesday 3 February 2027", p.body)
        self.assertNotIn("31 March 2027", p.body)
        self.assertNotIn("8 December 2026", p.body)
        # the day after the release it is no longer upcoming
        self.assertNotIn("6 January 2027", report.upcoming(d, dt.date(2027, 1, 7)).body)

    def test_summary_focus_and_earlier_periods(self):
        reg = registry.load()
        calm = S("wpi", monthly("2025-01", [3.0, 3.1] * 11), source="abs_wpi", name="Wage Price Index")
        jump = S("unemployment_rate", monthly("2025-01", [4.0, 4.1] * 11 + [5.0]), name="Unemployment rate")
        d = Data(raw={}, manifest={}, registry=reg, series={"wpi": calm, "unemployment_rate": jump})
        body = report.summary(d, [], ["wpi", "unemployment_rate"]).body
        self.assertIn('<h2 class="q">The unemployment rate</h2>', body)
        self.assertIn('<td class="scmp">Oct 2026: 4.1%, Nov 2025: 4.0%</td>', body)
        self.assertIn('<td class="scmp">Sep 2026: 3.0%, Oct 2025: 3.1%</td>', body)

    def test_commodity_change_words(self):
        s = S("icp_m_AI_SDR", {"2026-11": -3.4, "2026-12": -1.2})
        self.assertEqual(report._change(s, "2026-12"), "fell 1.2%")
        self.assertEqual(report._change(S("x", {"a": 0.6}), "a"), "rose 0.6%")

    def test_commodity_export_share_is_a_percentage(self):
        d = commodity_data()
        for key, name, before, now in (("exports_1000", "Total goods", 40000.0, 50000.0),
                                       ("exports_1400", "Metal ores and minerals", 12000.0, 13000.0),
                                       ("exports_1450", "Coal, coke and briquettes", 6000.0, 5000.0)):
            d.series[key] = Series(key, name, {"2025-10": before, "2026-10": now}, "$m", "$ million",
                                   "abs_commodity_exports", "pct", 0)
        text = re.sub(r"<[^>]+>", " ", report.commodities(d).lead)
        # (13,000 + 5,000) / 50,000 = 36%; 13,000 against 12,000 a year earlier is 8.3% more
        self.assertIn("The two commodity export groups tracked here made up 36% of Australia's goods exports in "
                      "October 2026", text)
        self.assertIn("the largest commodity export in October 2026 was metal ores and minerals, worth $13.0 billion, "
                      "8.3% more than a year earlier", text.replace("The largest", "the largest"))


if __name__ == "__main__":
    unittest.main()
