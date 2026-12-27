"""The report's tables on small made-up inputs whose answers are known: data text escaped in leads, forecast tables as
printed with the publisher's shading and notes, and a flat chart's axis."""
import copy
import unittest

from ausmacro import data, registry, report, sentences as say

CHANGES = [["2026-09-30", 0.25, 4.6], ["2026-11-04", 0.25, 4.85], ["2026-12-09", 0.0, 4.85]]


def blank(**raw) -> data.Data:
    return data.Data(raw=raw, manifest={}, registry=registry.load())


def quarters(values, start=2024):
    return {f"{start + i // 4}-Q{i % 4 + 1}": v for i, v in enumerate(values)}


def months(values, start=2025):
    return {f"{start + i // 12}-{i % 12 + 1:02d}": v for i, v in enumerate(values)}


def cash(changes=CHANGES):
    last = changes[-1]
    return {"changes": copy.deepcopy(changes),
            "latest": {"cash_rate_target": last[2], "change": last[1], "effective_date": last[0],
                       "media_release_number": None, "media_release_url": None}}


class EscapedLeadTests(unittest.TestCase):
    def test_a_series_name_is_text_in_the_lead(self):
        d = blank()
        s = data.Series("x", "Rates <i>a</i> & b", months([4.0, 4.1, 4.2]), "%", "per cent, monthly", "abs_labour_force")
        d.series["x"] = s
        html = report.lead(say.rate(s.name, s))
        self.assertIn("Rates &lt;i&gt;a&lt;/i&gt; &amp; b rose", html)
        self.assertNotIn("<i>", html)

    def test_a_next_release_title_is_text_in_the_upcoming_lead(self):
        d = blank(rba_cash_rate=cash())
        d.releases["abs_cpi_release"] = data.Release(
            "abs_cpi_release", "Consumer Price Index, Australia", "https://www.abs.gov.au/", "2026-10", "October 2026",
            "2026-11-25", "2027-01-06", "Consumer Price Index <b>November</b> & more", None)
        html = report.upcoming(d, report.dt.date(2026, 12, 21)).lead
        self.assertIn("Consumer Price Index &lt;b&gt;November&lt;/b&gt; &amp; more", html)
        self.assertNotIn("<b>", html)

SMP_NOTES = ["Percentage change through the four quarters to quarter shown, unless otherwise specified",
             "(b) Forecasts are rounded to the first decimal point. Shading indicates historical data."]


def smp(**extra):
    out = {"issue": "2026-11", "url": "https://www.rba.gov.au/publications/smp/2026/nov/outlook.html",
           "labels": {"cpi": "Consumer Price Index", "wpi": "Wage Price Index"}, "notes": SMP_NOTES,
           "actual_periods": ["2026-Q2"],
           "values": [["wpi", "2026-Q2", 3.2], ["wpi", "2026-Q4", 3.0], ["wpi", "2027-Q2", 12.0],
                      ["cpi", "2026-Q2", 3.9], ["cpi", "2026-Q4", 4.5], ["cpi", "2027-Q2", 3.7]]}
    out.update(extra)
    return out


class ForecastTableTests(unittest.TestCase):
    def test_figures_print_as_the_publisher_printed_them(self):
        printed = [["wpi", "2027-Q2", "12.0"], ["wpi", "2026-Q4", "3.0"]]
        body = report.outlook(blank(rba_smp=smp(as_printed=printed))).body
        self.assertRegex(body, r"<td[^>]*>12\.0</td>")
        self.assertRegex(body, r"<td[^>]*>3\.0</td>")
        self.assertRegex(body, r"<td[^>]*>4\.5</td>")  # no printed text read: from the value

    def test_treasury_fractions_and_signs_as_printed(self):
        doc = {"economic": [["cpi", "2025-26", 5.0], ["cpi", "2026-27", 3.5], ["unemployment_rate", "2026-27", 4.25]],
               "labels": {"cpi": "Consumer price index", "unemployment_rate": "Unemployment rate",
                          "underlying_cash_balance": "Underlying cash balance"},
               "aggregates": [["underlying_cash_balance_bn", "2026-27", -25.1]],
               "as_printed": [["cpi", "2026-27", "3 1/2"], ["unemployment_rate", "2026-27", "4 1/4"],
                              ["underlying_cash_balance_bn", "2026-27", "-25.1"]],
               "notes": {"economic": ["a) The unemployment rate is the rate for the June quarter."], "aggregates": []},
               "outcome_years": ["2025-26"], "release_date": "2026-05-12", "pdf_url": "https://budget.gov.au/x.pdf"}
        body = report.outlook(blank(treasury_budget=doc)).body
        self.assertRegex(body, r"<td[^>]*>3½</td>")
        self.assertRegex(body, r"<td[^>]*>4¼</td>")
        self.assertRegex(body, r"<td[^>]*>\u221225\.1</td>")

    def test_a_column_is_an_outcome_only_when_every_figure_in_it_is_shaded(self):
        # the RBA shades the CPI's June quarter figure but not the WPI's, which is still a forecast
        panel = report.outlook(blank(rba_smp=smp(shaded=[["cpi", "2026-Q2"]])))
        self.assertNotIn("(outcome)</th>", panel.body)
        self.assertRegex(panel.body, r'<td class="out"[^>]*>3\.9<span class="vh"> \(outcome\)</span></td>')
        self.assertRegex(panel.body, r"<td(?! class)[^>]*>3\.2</td>")

    def test_a_wholly_shaded_column_is_headed_as_an_outcome(self):
        panel = report.outlook(blank(rba_smp=smp(shaded=[["cpi", "2026-Q2"], ["wpi", "2026-Q2"]])))
        self.assertIn('<th><span class="nb">Jun 2026</span> quarter (outcome)</th>', panel.body)
        self.assertNotIn('class="out"', panel.body)

    def test_a_note_on_an_item_the_table_does_not_show_is_left_out(self):
        doc = {"economic": [["cpi", "2025-26", 5.0], ["cpi", "2026-27", 3.5]],
               "labels": {"cpi": "Consumer price index", "gross_debt": "Gross debt", "net_debt": "Net debt"},
               "aggregates": [["gross_debt_bn", "2026-27", 1051.0], ["net_debt_bn", "2026-27", 616.6]],
               "notes": {"economic": ["a) Real GDP and nominal GDP are percentage change on preceding year. "
                                      "Employment, the consumer price index and the wage price index are "
                                      "through-the-year growth to the June quarter.", "Source: ABS and Treasury."],
                         "aggregates": ["a) Total is equal to the sum of amounts from 2025–26 to 2029–30.",
                                        "b) Gross debt measures the face value of Australian Government Securities.",
                                        "c) Net debt is the sum of interest bearing liabilities."]},
               "outcome_years": ["2025-26"], "release_date": "2026-05-12", "pdf_url": "https://budget.gov.au/x.pdf"}
        body = report.outlook(blank(treasury_budget=doc)).body
        self.assertNotIn("Total is equal", body)
        # the economic note's first sentence is on rows not shown, but its second is on the CPI, which is
        for kept in ("b) Gross debt measures", "c) Net debt is the sum", "a) Real GDP and nominal GDP are",
                     "Source: ABS and Treasury."):
            self.assertIn(kept, body)


class FlatChartTests(unittest.TestCase):
    def test_an_axis_for_values_on_one_gridline_has_a_span(self):
        lo, hi, step = report.axis([4.0, 4.0])
        self.assertLess(lo, 4.0)
        self.assertGreater(hi, 4.0)

    def test_a_flat_series_draws(self):
        d = blank()
        d.series["x"] = data.Series("x", "Flat rate", months([4.0] * 12), "%", "per cent, monthly", "abs_labour_force")
        self.assertIn("<svg", report.line(d, "c-x", ["x"], "Flat", "Rate"))


if __name__ == "__main__":
    unittest.main()
