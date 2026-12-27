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
    def test_forecast_table_columns_line_up_with_headings(self):
        rows = [["cpi", "2028-Q4", 2.4], ["cpi", "2026-Q4", 4.5], ["cpi", "2027-Q4", 2.7], ["gdp", "2026-Q4", 1.6]]
        html = report.forecast_table(rows, {"cpi": "CPI", "gdp": "GDP"}, {"2026-Q4"})
        heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<th>(.*?)</th>", html.split("<tbody>")[0])]
        self.assertEqual(heads, ["", "Dec 2026 quarter (outcome)", "Dec 2027 quarter", "Dec 2028 quarter"])
        cells = re.findall(r"<tr><th>CPI</th>(.*?)</tr>", html)[0]
        self.assertEqual(re.findall(r"<td[^>]*>([^<]*)</td>", cells), ["4.5", "2.7", "2.4"])
        self.assertEqual(re.findall(r"<td[^>]*>([^<]*)</td>", re.findall(r"<tr><th>GDP</th>(.*?)</tr>", html)[0]),
                         ["1.6", "", ""])

    def test_window_is_the_last_n_years(self):
        s = S("x", monthly("2023-01", [1.0] * 47))  # Jan 2023 to Nov 2026
        self.assertEqual(report.window(s, 3)[0], "2023-12")
        self.assertEqual(len(report.window(s, 3)), 36)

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
        self.assertIn("Next: inflation for November 2026, on Wednesday 6 January 2027.", p.lead)
        self.assertIn("next interest rate decision is on Wednesday 3 February 2027.", p.lead)
        self.assertIn("Wednesday 3 February 2027", p.body)
        self.assertNotIn("31 March 2027", p.body)
        self.assertNotIn("8 December 2026", p.body)
        # the day after the release it is no longer upcoming
        self.assertNotIn("6 January 2027", report.upcoming(d, dt.date(2027, 1, 7)).body)


if __name__ == "__main__":
    unittest.main()
