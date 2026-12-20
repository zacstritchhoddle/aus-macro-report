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
            self.assertIn("0", ticks)


class SignTests(unittest.TestCase):
    def test_a_bar_that_rounds_to_zero_has_no_sign(self):
        d = blank()
        d.series["g"] = data.Series("g", "Gross domestic product", quarters([0.5, 0.3, 0.2, -0.04]), "%",
                                    "quarterly % change", "abs_national_accounts")
        svg = report.bars(d, "c", "g")
        self.assertIn(">0.0%<", svg)
        self.assertNotIn("−0.0%", svg)

    def test_a_balance_that_rounds_to_zero_is_in_balance(self):
        s = data.Series("b", "Balance on goods", {"2026-09": 1200.0, "2026-10": 0.3}, "$m", "monthly", "abs_goods_trade",
                        "abs", 0)
        self.assertEqual(report.balance_text(s), "the balance on goods was in balance in October 2026, after a surplus "
                                                 "of $1.2 billion in September")
        self.assertEqual(report.amount(s, 0.3), "in balance")
        self.assertEqual(report.amount(s, -1200.0), "$1.2 billion deficit")


class SummaryTests(unittest.TestCase):
    def test_what_changed_takes_one_sentence_without_markup(self):
        lead = report.lead("The balance on goods was a surplus of $1.5 billion in October 2026.",
                           more=("The current account was a deficit of $37.7 billion.",))
        self.assertEqual(report.first_sentence(lead), "The balance on goods was a surplus of $1.5 billion in October 2026.")

    def test_key_indicators_state_what_each_measures(self):
        d = blank()
        d.series["w"] = data.Series("w", "Wage Price Index", quarters([3.4, 3.3, 3.2, 3.5]), "%",
                                    "year-ended % change, seasonally adjusted, quarterly", "abs_wpi")
        d.series["q"] = data.Series("q", "Gross domestic product", quarters([0.5, 0.4, 0.5, 0.3]), "%",
                                    "quarterly % change, seasonally adjusted", "abs_national_accounts")
        html = report.summary(d, [], ["w", "q"]).body
        self.assertIn("<th>Measure</th>", html)
        self.assertIn('<th>Wage Price Index</th><td class="sm">Year-ended % change, seasonally adjusted, quarterly</td>',
                      html)
        self.assertIn('<th>Gross domestic product</th><td class="sm">Quarterly % change, seasonally adjusted</td>', html)

    def test_key_indicators_note_an_unfinished_month(self):
        d = blank()
        d.series["c"] = data.Series("c", "Cash Rate Target", {f"2026-{m:02d}": 4.6 for m in range(1, 13)}, "%",
                                    "per cent, end of month", "rba_cash_rate_target", "pp", 2, {"2026-12": "to 17 December"})
        self.assertIn('<td class="sper">Dec 2026 (to 17 December)</td>', report.summary(d, [], ["c"]).body)


class LabelTests(unittest.TestCase):
    def test_credit_keeps_the_rbas_qualifier(self):
        s = data.Series("credit_business", "Business including select financial businesses", {"2026-10": 11.0}, "%",
                        "12-month ended growth, seasonally adjusted, monthly", "rba_credit")
        self.assertEqual(report.label(s), "Business credit (including select financial businesses)")
        self.assertEqual(report.phrase(s), "12-month ended growth in business credit (including select financial businesses)")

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

    def test_derived_wage_series_is_named_for_its_calculation(self):
        self.assertEqual(report.mid_name("Wage Price Index deflated by the All groups CPI"),
                         "the Wage Price Index deflated by the All groups CPI")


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


if __name__ == "__main__":
    unittest.main()
