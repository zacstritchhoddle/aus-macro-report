"""The report's sentences and tables on small made-up inputs whose answers are known: the GDP year's own verb,
balances compared as printed, data text escaped in leads, the In focus choice, forecast tables as printed with
the publisher's shading and notes, the employment sampling sentence at zero, a flat chart's axis, and the policy
explainer's direction."""
import copy
import unittest

from ausmacro import data, registry, report, story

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


class GdpYearTests(unittest.TestCase):
    """The year's figure takes its own verb when it moves the other way from the quarter's."""

    def activity_lead(self, q_last, y_last):
        d = blank()
        na = "abs_national_accounts"
        d.series["gdp_q"] = data.Series("gdp_q", "Gross domestic product", quarters([0.5, 0.4, 0.6, 0.2, 0.5, 0.4, 0.3, q_last]),
                                        "%", "quarterly % change, chain volume measures, seasonally adjusted", na)
        d.series["gdp_y"] = data.Series("gdp_y", "Gross domestic product", quarters([1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 1.4, y_last]),
                                        "%", "year-ended % change, chain volume measures, seasonally adjusted", na)
        d.series["gdppc_y"] = data.Series("gdppc_y", "GDP per capita", quarters([0.1] * 8), "%",
                                          "year-ended % change, chain volume measures, seasonally adjusted", na)
        d.series["saving_ratio"] = data.Series("saving_ratio", "Household saving ratio", quarters([5.0] * 8), "%",
                                               "ratio, seasonally adjusted", na)
        d.series["business_investment_q"] = data.Series("business_investment_q", "Private business investment",
                                                        quarters([1.0] * 8), "%",
                                                        "quarterly % change, chain volume measures, seasonally adjusted", na)
        return report.first_sentence(report.activity(d).lead)

    def test_a_fall_in_the_quarter_and_a_rise_over_the_year(self):
        self.assertEqual(self.activity_lead(-0.3, 1.2), "Gross domestic product fell 0.3% in the December quarter "
                                                        "2025, and grew 1.2% over the year.")

    def test_a_rise_in_the_quarter_and_a_fall_over_the_year(self):
        self.assertEqual(self.activity_lead(0.3, -0.8), "Gross domestic product grew 0.3% in the December quarter "
                                                        "2025, and fell 0.8% over the year.")

    def test_falls_in_both(self):
        self.assertEqual(self.activity_lead(-0.3, -0.8), "Gross domestic product fell 0.3% in the December quarter "
                                                         "2025, and 0.8% over the year.")

    def test_no_change_over_the_year(self):
        self.assertEqual(self.activity_lead(0.3, 0.0), "Gross domestic product grew 0.3% in the December quarter "
                                                       "2025, and was unchanged over the year.")


class BalanceAsPrintedTests(unittest.TestCase):
    def test_two_balances_printed_alike_are_not_called_larger_or_smaller(self):
        s = data.Series("b", "Balance on goods", {"2026-09": 2775.0, "2026-10": 2760.0}, "$m", "monthly",
                        "abs_goods_trade", "abs", 0)
        self.assertEqual(report.balance_text(s), "the balance on goods was a surplus of $2.8 billion in October 2026")

    def test_balances_printed_differently_are_compared(self):
        s = data.Series("b", "Balance on goods", {"2026-09": 2775.0, "2026-10": 1500.0}, "$m", "monthly",
                        "abs_goods_trade", "abs", 0)
        self.assertEqual(report.balance_text(s), "the balance on goods was a surplus of $1.5 billion in October 2026, "
                                                 "smaller than the $2.8 billion surplus in September")


class EscapedLeadTests(unittest.TestCase):
    def test_a_series_name_is_text_in_the_lead(self):
        d = blank()
        s = data.Series("x", "Rates <i>a</i> & b", months([4.0, 4.1, 4.2]), "%", "per cent, monthly", "abs_labour_force")
        d.series["x"] = s
        html = report.lead(report.first_move(d, s))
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

    def test_an_explainers_markup_is_kept(self):
        self.assertEqual(report.lead("a < b.", report.Html('<span class="why">“x”</span>')),
                         '<p class="lede">a &lt; b. <span class="why">“x”</span></p>')


class InFocusTests(unittest.TestCase):
    """B's move is the only one the page calls large ("rose sharply"); A's is moderate, but large against A's own
    last 20 moves, so the standardised change alone would headline A."""

    def setUp(self):
        a, v = [], 5.0
        for i in range(50):  # large moves long ago
            v += 1.0 if i % 2 == 0 else -1.0
            a.append(round(v, 1))
        for i in range(20):  # small moves lately
            v += 0.1 if i % 2 == 0 else -0.1
            a.append(round(v, 1))
        a.append(round(v + 0.5, 1))
        b, w = [], 3.0
        for i in range(70):
            w += 0.1 if i % 2 == 0 else -0.1
            b.append(round(w, 1))
        b.append(round(w + 0.3, 1))
        self.d = blank()
        self.d.series["a"] = data.Series("a", "Alpha rate", months(a, 2018), "%", "per cent, monthly", "abs_labour_force")
        self.d.series["b"] = data.Series("b", "Beta rate", months(b, 2018), "%", "per cent, monthly", "abs_labour_force")

    def test_the_inputs_are_as_described(self):
        A, B = self.d["a"], self.d["b"]
        self.assertEqual(story.verb(A, A.previous, A.latest), "rose")
        self.assertEqual(story.verb(B, B.previous, B.latest), "rose sharply")
        self.assertGreater(abs(story.standardised_change(A)), abs(story.standardised_change(B)))

    def test_in_focus_is_the_move_the_page_calls_largest(self):
        body = report.summary(self.d, [], ["a", "b"]).body
        self.assertIn('<h2 class="q">The beta rate</h2>', body)
        self.assertIn("The beta rate rose sharply", body)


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
        self.assertIn("<td>12.0</td>", body)
        self.assertIn("<td>3.0</td>", body)
        self.assertIn("<td>4.5</td>", body)  # no printed text read: from the value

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
        self.assertIn("<td>3 1/2</td>", body)
        self.assertIn("<td>4 1/4</td>", body)
        self.assertIn("<td>\u221225.1</td>", body)

    def test_a_column_is_an_outcome_only_when_every_figure_in_it_is_shaded(self):
        # the RBA shades the CPI's June quarter figure but not the WPI's, which is still a forecast
        panel = report.outlook(blank(rba_smp=smp(shaded=[["cpi", "2026-Q2"]])))
        self.assertNotIn("(outcome)</th>", panel.body)
        self.assertIn('<td class="out">3.9<span class="vh"> (outcome)</span></td>', panel.body)
        self.assertIn("<td>3.2</td>", panel.body)

    def test_a_wholly_shaded_column_is_headed_as_an_outcome(self):
        panel = report.outlook(blank(rba_smp=smp(shaded=[["cpi", "2026-Q2"], ["wpi", "2026-Q2"]])))
        self.assertIn("<th>Jun 2026 quarter (outcome)</th>", panel.body)
        self.assertNotIn('class="out"', panel.body)

    def test_the_lead_leaves_out_the_cpi_figures_that_are_shaded(self):
        lead = report.outlook(blank(rba_smp=smp(shaded=[["cpi", "2026-Q2"], ["cpi", "2026-Q4"]]))).lead
        self.assertIn("are 3.7% for the June quarter 2027 and 3.7% for the June quarter 2027", lead)
        lead = report.outlook(blank(rba_smp=smp())).lead  # without shaded cells, the outcome columns
        self.assertIn("are 4.5% for the December quarter 2026 and 3.7% for the June quarter 2027", lead)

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


class SamplingTests(unittest.TestCase):
    def sentence(self, change, lower, upper):
        d = blank(abs_lf_methodology={"to_period": "November 2026", "confidence_level": 0.95,
                                      "movements": {"employment": {"change": change, "lower": lower, "upper": upper}}})
        d.series["employed"] = data.Series("employed", "Employed total", {"2026-10": 14.7e6, "2026-11": 14.7e6},
                                           "persons", "seasonally adjusted, monthly", "abs_labour_force", "abs", 0)
        return report.sampling(d)

    def test_no_change_is_not_a_fall(self):
        text = self.sentence(0.0, -30000.0, 30000.0)
        self.assertIn("Employment was estimated to be unchanged in November 2026.", text)
        self.assertNotIn("fell by an estimated 0", text)

    def test_a_bound_of_zero_is_no_change_and_does_not_rule_it_out(self):
        text = self.sentence(30000.0, 0.0, 60000.0)
        self.assertIn("runs from no change to a rise of 60,000", text)
        self.assertIn("so the survey can't tell whether employment really changed", text)

    def test_a_clear_rise_is_unchanged(self):
        text = self.sentence(50000.0, 10000.0, 90000.0)
        self.assertIn("Employment rose by an estimated 50,000 in November 2026.", text)
        self.assertIn("runs from a rise of 10,000 to a rise of 90,000, so the change is larger than sampling error", text)


class FlatChartTests(unittest.TestCase):
    def test_an_axis_for_values_on_one_gridline_has_a_span(self):
        lo, hi, step = report.axis([4.0, 4.0])
        self.assertLess(lo, 4.0)
        self.assertGreater(hi, 4.0)

    def test_a_flat_series_draws(self):
        d = blank()
        d.series["x"] = data.Series("x", "Flat rate", months([4.0] * 12), "%", "per cent, monthly", "abs_labour_force")
        self.assertIn("<svg", report.line(d, "c-x", ["x"]))


class PolicyExplainerDirectionTests(unittest.TestCase):
    """Trimmed mean 3.6% in September and 3.8% in October, published on 25 November."""

    def build(self, before, now):
        changes = [["2026-09-30", 0.25, before], ["2026-12-09", round(now - before, 2), now]]
        f1 = {day: (now if day >= "2026-12-09" else before)
              for day in ("2026-09-30", "2026-11-24", "2026-11-25", "2026-12-08", "2026-12-09", "2026-12-17")}
        d = blank(rba_cash_rate=cash(changes),
                  rba_cash_rate_target={"FIRMMCRTD": {"title": "Cash Rate Target", "units": "Per cent",
                                                      "frequency": "Daily", "observations": f1}})
        d.series["cpi_m_999902"] = data.Series("cpi_m_999902", "Trimmed Mean", {"2026-09": 3.6, "2026-10": 3.8}, "%",
                                               "year-ended % change, seasonally adjusted, monthly", "abs_cpi_monthly_sa")
        d.releases["abs_cpi_release"] = data.Release(
            "abs_cpi_release", "Consumer Price Index, Australia", "https://www.abs.gov.au/", "2026-10", "October 2026",
            "2026-11-25", "2027-01-06", None, None)
        return d

    def test_a_held_target_with_higher_inflation_takes_no_sentence_on_lower_rates(self):
        d = self.build(4.85, 4.85)
        self.assertEqual(report.real_direction(d), -1)  # the gap narrowed: 1.25 to 1.05 points
        self.assertEqual(report.policy_direction(d), 0)

    def test_a_cut_that_narrows_the_gap_takes_the_sentence_on_lower_rates(self):
        d = self.build(4.85, 4.60)
        self.assertEqual(report.policy_direction(d), -1)

    def test_a_rise_that_widens_the_gap_reads_as_a_rise(self):
        d = self.build(4.60, 5.10)
        self.assertEqual(report.policy_direction(d), 1)

    def test_a_rise_while_the_gap_narrows_is_not_read_either_way(self):
        d = self.build(4.60, 4.70)  # 1.00 points before, 0.90 now
        self.assertEqual(report.real_direction(d), -1)
        self.assertEqual(report.policy_direction(d), 0)


if __name__ == "__main__":
    unittest.main()
