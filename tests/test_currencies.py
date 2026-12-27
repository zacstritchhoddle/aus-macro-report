"""The Australian dollar against major currencies, on made-up daily rates whose changes are worked out by hand."""
import html
import re
import unittest

from ausmacro import data, registry, report, sentences as say

CODES = {"FXRUSD": "USD", "FXRCR": "CNY", "FXRJY": "JPY", "FXREUR": "EUR", "FXRUKPS": "GBP", "FXRTWI": "Index"}
DAYS = ("2025-12-24", "2026-11-24", "2026-12-23", "2026-12-24")


def table(**rates):
    raw = {sid: {"title": "A$1", "units": CODES[sid], "type": "Indicative", "observations": {d: v for d, v in zip(DAYS, values) if v is not None}}
           for sid, values in rates.items()}
    return data.Data(raw={"rba_exchange_rates": raw}, manifest={}, registry=registry.load())


FULL = dict(FXRUSD=(0.60, 0.70, 0.62, 0.63), FXRCR=(4.0, 5.0, 4.4, 4.4), FXRJY=(100.0, 100.0, 90.0, 100.0),
            FXREUR=(0.5, 0.5, 0.5, 0.6), FXRUKPS=(0.5, 0.5, 0.5, 0.4), FXRTWI=(60.0, 60.0, 60.0, 63.0))


def rows(page):
    return [[re.sub("<[^>]+>", "", c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r)]
            for r in re.findall(r"<tr>(.*?)</tr>", page)]


class CurrencyTableTests(unittest.TestCase):
    def test_each_currency_has_its_rate_and_its_change_over_a_month_and_a_year(self):
        self.assertEqual(rows(report.currencies(table(**FULL))), [
            ["Currency", "1 AUD buys", "Past month", "Past year"],
            ["US dollar USD", "0.63", "−10.0%", "+5.0%"],
            ["Chinese yuan CNY", "4.40", "−12.0%", "+10.0%"],
            ["Japanese yen JPY", "100.00", "0.0%", "0.0%"],
            ["Euro EUR", "0.60", "+20.0%", "+20.0%"],
            ["British pound GBP", "0.40", "−20.0%", "−20.0%"]])

    def test_the_sentence_reads_the_index_against_trading_partners(self):
        self.assertIn("Against the currencies of Australia's main trading partners, the Australian dollar rose 5.0% over "
                      "the year to 24 December 2026.", html.unescape(report.currencies(table(**FULL))))
        for change, said in ((-2.34, "fell 2.3%"), (0.04, "was unchanged")):
            self.assertIn(said + " over the year to 24 December 2026", say.dollar_overall(change, "2026-12-24"))

    def test_a_currency_without_a_rate_on_the_latest_day_is_left_out(self):
        late = {**FULL, "FXRJY": (100.0, 100.0, 90.0, None)}
        self.assertNotIn("Japanese yen", report.currencies(table(**late)))

    def test_a_missing_earlier_rate_leaves_its_change_blank(self):
        short = {**FULL, "FXRUSD": (None, 0.70, 0.62, 0.63)}
        self.assertIn(["US dollar USD", "0.63", "−10.0%", ""], rows(report.currencies(table(**short))))

    def test_nothing_is_shown_without_the_rates(self):
        self.assertEqual(report.currencies(data.Data(raw={}, manifest={}, registry=registry.load())), "")

    def test_a_weekend_a_month_or_a_year_ago_takes_the_last_rate_before_it(self):
        s = {"2026-02-27": 1.0, "2026-03-31": 2.0}
        self.assertEqual(report.rate_ago(s, 1), 1.0)  # 31 February does not exist: the last rate up to 28 February
        self.assertIsNone(report.rate_ago({"2026-01-02": 1.0, "2026-03-31": 2.0}, 1))  # weeks too old to stand for it


class IndicatorLabelTests(unittest.TestCase):
    def test_the_earlier_figure_says_which_period_it_is_from(self):
        d = data.Data(raw={}, manifest={}, registry=registry.load())
        for keys, said in ((("2026-09", "2026-10"), "Previous month"), (("2026-Q2", "2026-Q3"), "Previous quarter"),
                           (("2026-11-30", "2026-12-24"), "End of previous month")):
            s = data.Series("x", "X", dict(zip(keys, (1.0, 2.0))), "%", "b", "abs_labour_force", "pp", 1)
            self.assertIn(f'data-l="{said}"', report.indicator(d, s))


if __name__ == "__main__":
    unittest.main()
