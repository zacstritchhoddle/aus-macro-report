"""Labels, signs, chart ticks and the summary, on small made-up inputs with known answers."""
import re
import unittest

from ausmacro import charts, data, registry, report

HAVE_DATA = (data.DATA_ROOT / "manifest.json").exists()


def blank(**raw) -> data.Data:
    return data.Data(raw=raw, manifest={}, registry=registry.load())


def quarters(values):
    return {f"{2024 + i // 4}-Q{i % 4 + 1}": v for i, v in enumerate(values)}


class TickTests(unittest.TestCase):
    def test_ticks_have_no_float_noise_and_use_the_minus_sign(self):
        for values in ([-0.4, 0.1], [-0.9, 0.1]):
            lo, hi, step = report.axis(values)
            svg = charts.line_chart("x", [{"name": "a", "col": "--c", "data": {"2020-01": values[0], "2020-02": values[1]}}],
                                    lo, hi, step, {})
            ticks = re.findall(r'class="ytick"[^>]*>([^<]*)<', svg)
            self.assertTrue(ticks)
            for t in ticks:
                self.assertNotIn("e-", t)
                self.assertNotIn("-", t)  # a hyphen; negatives take the minus sign, as on the phone chart
            self.assertIn("0.0", ticks)


class TimeLabelTests(unittest.TestCase):
    def test_a_span_with_fewer_than_two_januaries_is_labelled_by_month(self):
        keys = [data.shift("2025-04", i) for i in range(19)]
        self.assertEqual(report.year_labels(keys), {"2025-07": "Jul 2025", "2026-01": "Jan 2026", "2026-07": "Jul 2026"})
        self.assertEqual(report.year_labels([data.shift("2024-04", i) for i in range(31)]),
                         {"2025-01": "2025", "2026-01": "2026"})


class SignTests(unittest.TestCase):
    def test_a_bar_that_rounds_to_zero_has_no_sign(self):
        d = blank()
        d.series["g"] = data.Series("g", "Gross domestic product", quarters([0.5, 0.3, 0.2, -0.04]), "%",
                                    "quarterly % change", "abs_national_accounts")
        svg = report.bars(d, "c", "g", "Growth", "Change")
        self.assertIn(">0.0%<", svg)
        self.assertNotIn("−0.0%", svg)

    def test_a_balance_that_rounds_to_zero_is_in_balance(self):
        s = data.Series("b", "Balance on goods", {"2026-09": 1200.0, "2026-10": 0.3}, "$m", "monthly", "abs_goods_trade",
                        "abs", 0)
        self.assertEqual(report.amount(s, 0.3), "in balance")
        self.assertEqual(report.amount(s, -1200.0), "$1.2 billion deficit")


class SummaryTests(unittest.TestCase):
    def test_what_changed_takes_one_sentence_without_markup(self):
        lead = report.lead("The balance on goods was a surplus of $1.5 billion in October 2026.",
                           more=("The current account was a deficit of $37.7 billion.",))
        self.assertEqual(report.first_sentence(lead), "The balance on goods was a surplus of $1.5 billion in October 2026.")

    def test_key_indicators_state_what_each_measures(self):
        d = blank()
        d.series["wpi"] = data.Series("wpi", "Wage Price Index", quarters([3.4, 3.3, 3.2, 3.5]), "%",
                                    "year-ended % change, seasonally adjusted, quarterly", "abs_wpi")
        d.series["gdp_y"] = data.Series("gdp_y", "Gross domestic product", quarters([0.5, 0.4, 0.5, 0.3]), "%",
                                    "quarterly % change, seasonally adjusted", "abs_national_accounts")
        html = report.summary(d, [], ["wpi", "gdp_y"]).body
        self.assertIn('<th>Wage growth <span class="per">over the year</span></th>', html)
        self.assertIn('<th>Economic growth <span class="per">GDP, after inflation, over the year</span></th>', html)

    def test_a_daily_figure_is_set_against_the_month_before_and_the_year_before(self):
        # 24 December 2025 has no figure, so the year-earlier one is the last day before it
        d = blank()
        d.series["aud_usd_daily"] = data.Series(
            "aud_usd_daily", "AUD/USD Exchange Rate", {"2025-12-23": 0.66, "2025-12-27": 0.70, "2026-11-27": 0.68,
                                                      "2026-12-23": 0.71, "2026-12-24": 0.65},
            "US$", "daily", "rba_exchange_rates", "pct", 2)
        self.assertEqual(report.earlier_days(d["aud_usd_daily"]), ("2026-11-27", "2025-12-23"))

    def test_the_surveys_interval_is_used_only_for_the_month_it_is_for(self):
        d = blank(abs_lf_methodology={"to_period": "October 2026", "movements": {
            "unemployment_rate": {"lower": -0.3, "upper": 0.1}}})
        d.series["unemployment_rate"] = data.Series("unemployment_rate", "UR", {"2026-10": 4.9, "2026-11": 4.8}, "%", "",
                                                    "abs_labour_force")
        self.assertIn("fell to 4.8%", report.survey_rate(d, "The unemployment rate", "unemployment_rate"))
        d.raw["abs_lf_methodology"]["to_period"] = "November 2026"
        self.assertIn("little changed from 4.9%", report.survey_rate(d, "The unemployment rate", "unemployment_rate"))

    def test_the_summary_leads_with_the_section_whose_main_figure_moved_most(self):
        d = blank(abs_lf_methodology={"to_period": "November 2026", "movements": {
            "unemployment_rate": {"lower": 0.6, "upper": 1.2}}})
        months = [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)][:23]
        d.series["cpi_m_10001"] = data.Series("cpi_m_10001", "CPI", dict(zip(months, [3.0, 3.1] * 11 + [3.0])), "%", "", "abs_cpi_monthly")
        d.series["unemployment_rate"] = data.Series("unemployment_rate", "UR", dict(zip(months, [4.0, 4.1] * 11 + [5.0])),
                                                    "%", "", "abs_labour_force")
        panels = [report.Panel("inflation", "Inflation", "Inflation", "x"), report.Panel("labour", "Jobs", "Jobs", "x")]
        self.assertEqual(report.headline(d, panels).id, "labour")
        # a change the ABS's survey cannot tell from none does not lead, however large
        d.raw["abs_lf_methodology"]["movements"]["unemployment_rate"]["lower"] = -0.1
        self.assertEqual(report.headline(d, panels).id, "inflation")

    def test_key_indicators_note_an_unfinished_month(self):
        d = blank()
        d.series["c"] = data.Series("c", "Cash Rate Target", {f"2026-{m:02d}": 4.6 for m in range(1, 13)}, "%",
                                    "per cent, end of month", "rba_cash_rate_target", "pp", 2, {"2026-12": "to 17 December"})
        board = report.summary(d, [], ["c"]).body
        # the date sits under the figure, as it does in the two columns beside it
        self.assertRegex(board, r'<td class="sv">[^<]+ <span class="per">Dec 2026 \(to 17 December\)</span></td>')
        self.assertEqual(re.findall(r"<th>([^<]+)</th>", board.split("</thead>")[0]),
                         ["Indicator", "Latest", "Previous", "A year earlier", "Source"])


class BandLabelTests(unittest.TestCase):
    def test_the_shaded_band_is_labelled_with_its_own_name(self):
        lines = [{"name": "x", "col": "--c-infl", "data": {"2026-01": 2.0, "2026-02": 4.0}}]
        svg = charts.line_chart_d("c", lines, 1, 5, 1, {}, band=(2, 3, "Target 2 to 3%"))
        self.assertEqual(re.findall(r'class="bandlab"[^>]*>([^<]*)<', svg), ["Target 2 to 3%"])


class LabelTests(unittest.TestCase):
    def test_no_two_series_share_a_name(self):
        self.assertEqual(len(set(report.NAMES.values())), len(report.NAMES))

    def test_a_chart_gives_the_publishers_names_and_a_shared_qualifier_once(self):
        d = blank()
        s = lambda name, basis: data.Series(name, name, {}, "%", basis, "abs_wpi")
        both = [s("A", "quarterly % change, seasonally adjusted"), s("B", "ratio, seasonally adjusted")]
        self.assertEqual(report.official(d, both), "ABS: A and B, seasonally adjusted")
        self.assertEqual(report.official(d, [both[0], s("C, original", "original")]),
                         "ABS: A (seasonally adjusted) and C, original")

    def test_exchange_rate_names_come_from_the_rba_table(self):
        days = {"2026-11-30": 0.68, "2026-12-01": 0.66}
        d = blank(rba_exchange_rates={
            "FXRUSD": {"description": "AUD/USD Exchange Rate; see notes for further detail.", "title": "A$1=USD",
                       "type": "Indicative", "observations": days},
            "FXRTWI": {"description": "Australian Dollar Trade-weighted Index", "title": "Trade-weighted Index May 1970 = 100",
                       "type": "Indicative", "observations": days}})
        for sid, rows in (("abs_goods_trade", "170"), ("abs_current_account", "100")):
            d.raw[sid] = {"labels": {"DATA_ITEM": {rows: "Balance"}, "MEASURE": {"M1": "Current Prices", "1": "Current Prices"},
                                     "TSEST": {"20": "Seasonally Adjusted"}},
                          "rows": [{"DATA_ITEM": rows, "TIME_PERIOD": "2026-Q3" if rows == "100" else "2026-10",
                                    "OBS_VALUE": "1", "UNIT_MULT": "6"}]}
        data._external(d)
        self.assertEqual(d["aud_usd"].name, "AUD/USD Exchange Rate")
        self.assertEqual(d["aud_usd_daily"].name, "AUD/USD Exchange Rate")
        self.assertEqual(d["twi_daily"].name, "Australian Dollar Trade-weighted Index")
        self.assertTrue(d["aud_usd"].basis.startswith("A$1=USD, indicative"))


@unittest.skipUnless(HAVE_DATA, "needs the fetched data in data/")
class NamesFromTheDataTests(unittest.TestCase):
    """Every name below is checked against the label or title the publisher's own data carry, so the test holds
    whatever the data say."""

    @classmethod
    def setUpClass(cls):
        cls.d = data.load()

    def test_housing_loans_are_named_from_the_abs_labels(self):
        lab = self.d.labels["abs_housing_lending"]
        self.assertTrue(self.d["new_loans_q"].name.startswith(next(iter(lab["DATA_ITEM"].values()))))
        self.assertIn(lab["HOUSING_PURPOSE"]["DV5167"].lower(), self.d["new_loans_owner_occupier_q"].name)

    def test_lending_rates_are_named_from_the_rba_title(self):
        title = self.d.raw["rba_housing_rates"]["FLRHOOTA"]["title"]
        self.assertTrue(self.d["mortgage_rate_outstanding"].name.startswith(title.split(";")[0]))
        for part in title.split(";")[1:]:
            self.assertIn(part.strip().lower(), self.d["mortgage_rate_outstanding"].name.lower())

    def test_real_wages_are_named_for_the_calculation(self):
        self.assertIn(self.d["wpi"].name, self.d["real_wpi"].name)
        self.assertIn("deflated", self.d["real_wpi"].name)

    def test_cash_rate_is_named_from_f1(self):
        self.assertEqual(self.d["cash_rate"].name, self.d.raw["rba_cash_rate_target"]["FIRMMCRTD"]["title"])


class EndLabelRoomTests(unittest.TestCase):
    def test_a_long_figure_at_the_end_of_a_line_stays_inside_the_desktop_chart(self):
        from ausmacro import charts
        lines = [{"name": "Index", "col": "--c-infl", "data": {"2026-10": 1100.0, "2026-11": 1328.4}}]
        svg = charts.line_chart_d("c", lines, 1000, 1500, 100, {}, fmt=lambda v: f"{v:,.1f}%")
        x, text = re.search(r'class="endlab" x="([\d.]+)"[^>]*>([^<]+)<', svg).groups()
        self.assertEqual(text, "1,328.4%")
        self.assertLessEqual(float(x) + charts.tw(text, charts.FE), charts.W)


if __name__ == "__main__":
    unittest.main()
