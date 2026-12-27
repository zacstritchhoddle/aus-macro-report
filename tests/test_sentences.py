"""The report's main sentences and chart titles on small made-up series, so every expected word and number is worked
out by hand from the inputs."""
import unittest

from ausmacro import data, sentences as say
from ausmacro.data import Series


def months(*values, end="2026-10"):
    return {data.shift(end, i - len(values) + 1): v for i, v in enumerate(values)}


def quarters(*values, end="2026-Q3"):
    return months(*values, end=end)


def rate(values, decimals=1, key="x"):
    return Series(key, "Official name", values, "%", "b", "abs_labour_force", "pp", decimals)


def money(values):
    return Series("m", "Balance", values, "$m", "b", "abs_goods_trade", "abs", 0)


def index(values):
    return Series("i", "Index", values, "index", "b", "abs_national_accounts", "pct", 1)


class RateTests(unittest.TestCase):
    """A rate set against the month before and a year earlier."""

    def said(self, year_ago, before, now, **kw):
        return say.rate("Inflation", rate(months(year_ago, *[9.9] * 10, before, now)), **kw)

    def test_a_rise_on_both(self):
        self.assertEqual(self.said(3.8, 4.3, 4.9),
                         "Inflation rose to 4.9% in October 2026, from 4.3% in September and 3.8% a year earlier.")

    def test_a_year_earlier_that_moved_the_other_way_gets_its_own_sentence(self):
        # 'fell to 5.3%, from 5.6% in September and 5.1% a year earlier' would say it fell from 5.1% to 5.3%.
        self.assertEqual(self.said(5.1, 5.6, 5.3), "Inflation fell to 5.3% in October 2026, from 5.6% in September. "
                                                   "A year earlier it was 5.1%.")

    def test_a_move_back_to_the_rate_a_year_earlier(self):
        self.assertEqual(self.said(4.9, 4.3, 4.9), "Inflation rose to 4.9% in October 2026, from 4.3% in September. "
                                                   "A year earlier it was also 4.9%.")

    def test_no_change_is_judged_on_the_figures_shown(self):
        self.assertEqual(self.said(3.0, 2.46, 2.54),
                         "Inflation was unchanged at 2.5% in October 2026, compared with 3.0% a year earlier.")
        self.assertEqual(self.said(2.5, 2.5, 2.5),
                         "Inflation was unchanged at 2.5% in October 2026, the same as a year earlier.")

    def test_a_first_value_and_a_missing_year_ago_leave_their_clauses_out(self):
        self.assertEqual(say.rate("Inflation", rate(months(4.9))), "Inflation was 4.9% in October 2026.")
        self.assertEqual(say.rate("Inflation", rate(months(4.3, 4.9))),
                         "Inflation rose to 4.9% in October 2026, from 4.3% in September.")

    def test_a_january_names_the_earlier_year(self):
        self.assertEqual(say.rate("Inflation", rate(months(4.3, 4.9, end="2027-01"))),
                         "Inflation rose to 4.9% in January 2027, from 4.3% in December 2026.")

    def test_a_move_within_sampling_error_is_little_changed(self):
        self.assertEqual(self.said(4.3, 4.9, 4.8, interval=(-0.2, 0.2)),
                         "Inflation was 4.8% in October 2026, little changed from 4.9% in September and up from 4.3% a "
                         "year earlier.")
        self.assertEqual(self.said(4.3, 4.9, 4.6, interval=(-0.5, -0.1)),
                         "Inflation fell to 4.6% in October 2026, from 4.9% in September. A year earlier it was 4.3%.")

    def test_an_explanation_sits_beside_the_name(self):
        self.assertEqual(say.rate("Inflation", rate(months(4.3, 4.9)), aside="how fast prices rise"),
                         "Inflation, how fast prices rise, rose to 4.9% in October 2026, from 4.3% in September.")


class PairTests(unittest.TestCase):
    def test_two_rates_share_a_verb_only_when_they_move_the_same_way(self):
        said = lambda a, b: say.over_the_year(("goods prices", rate(months(a))), ("services prices", rate(months(b))))
        self.assertEqual(said(5.8, 4.0), "Goods prices rose 5.8% over the year and services prices 4.0%.")
        self.assertEqual(said(-0.3, 4.0), "Goods prices fell 0.3% over the year and services prices rose 4.0%.")
        self.assertEqual(said(0.0, 4.0), "Goods prices were unchanged over the year and services prices rose 4.0%.")

    def test_a_quarter_and_its_year(self):
        said = lambda q, y: say.quarter_and_year("The economy", rate(quarters(q)), rate(quarters(y)))
        p = "in the September quarter 2026"
        self.assertEqual(said(0.3, 1.9), f"The economy grew 0.3% {p} and 1.9% over the year.")
        self.assertEqual(said(-0.3, 1.9), f"The economy shrank 0.3% {p} but grew 1.9% over the year.")
        self.assertEqual(said(0.3, -0.8), f"The economy grew 0.3% {p} but shrank 0.8% over the year.")
        self.assertEqual(said(0.0, 0.5), f"The economy did not grow {p} but grew 0.5% over the year.")
        self.assertEqual(said(0.04, 0.0), f"The economy did not grow {p} or over the year.")
        self.assertEqual(said(0.3, 0.0), f"The economy grew 0.3% {p} but did not grow over the year.")
        self.assertEqual(said(-0.3, -0.8), f"The economy shrank 0.3% {p} and 0.8% over the year.")

    def test_a_sentence_after_the_first_need_not_name_the_quarter_again(self):
        self.assertEqual(say.quarter_and_year("GDP per person", rate(quarters(0.0)), rate(quarters(0.5)), when="the quarter"),
                         "GDP per person did not grow in the quarter but grew 0.5% over the year.")

    def test_a_year_that_ends_in_another_quarter_is_left_out(self):
        self.assertEqual(say.quarter_and_year("The economy", rate(quarters(0.3)), rate(quarters(1.9, end="2026-Q2"))),
                         "The economy grew 0.3% in the September quarter 2026.")


class JobsTests(unittest.TestCase):
    def said(self, change, lower, upper):
        return say.employment({"change": change, "lower": lower, "upper": upper}, 0.95, "2026-11")

    def test_a_change_the_survey_cannot_tell_from_none(self):
        self.assertEqual(self.said(17900, -48300, 84100),
                         "Employment rose by an estimated 17,900 in November 2026, but the survey can't tell whether it "
                         "really changed: the ABS's 95% range runs from a fall of 48,300 to a rise of 84,100.")

    def test_a_bound_of_zero_does_not_rule_out_no_change(self):
        self.assertIn("can't tell whether it really changed: the ABS's 95% range runs from no change to a rise of 60,000",
                      self.said(30000, 20, 60000))

    def test_a_change_clear_of_sampling_error(self):
        self.assertEqual(self.said(-50000, -90000, -10000),
                         "Employment fell by an estimated 50,000 in November 2026. The ABS's 95% range runs from a fall "
                         "of 90,000 to a fall of 10,000.")

    def test_no_change(self):
        self.assertTrue(self.said(0, -30000, 30000).startswith("Employment was unchanged in November 2026, but"))

    def test_wages_are_set_against_prices(self):
        said = lambda w, c, r: say.pay(*(rate(quarters(v)) for v in (w, c, r)))
        p = "over the year to the September quarter 2026"
        self.assertEqual(said(3.5, 4.0, -0.5), f"Wages rose 3.5% {p}, while prices rose 4.0%. After inflation, wages "
                                               "fell 0.5%.")
        self.assertEqual(said(3.5, 3.5, 0.0), f"Wages rose 3.5% {p}, while prices rose 3.5%. After inflation, wages "
                                              "were unchanged.")

    def test_wages_alone_when_prices_are_for_another_quarter(self):
        self.assertEqual(say.pay(rate(quarters(3.5)), rate(quarters(4.0, end="2026-Q2")), rate(quarters(1.0))),
                         "Wages rose 3.5% over the year to the September quarter 2026.")


class TradeTests(unittest.TestCase):
    def test_the_goods_balance_is_what_was_sold_and_bought(self):
        said = lambda a, b: say.goods_trade(money(months(a, b)))
        self.assertEqual(said(2775, 1538), "Australia sold $1.5 billion more in goods than it bought from overseas in "
                                           "October 2026, down from $2.8 billion in September.")
        self.assertEqual(said(900, -1500), "Australia sold $1.5 billion less in goods than it bought from overseas in "
                                           "October 2026, after a surplus of $900 million in September.")
        self.assertEqual(said(2775, 2760), "Australia sold $2.8 billion more in goods than it bought from overseas in "
                                           "October 2026, the same as in September.")
        self.assertEqual(said(500, 0.2), "Australia's goods exports and imports were equal in October 2026, after a "
                                         "surplus of $500 million in September.")

    def test_the_current_account(self):
        said = lambda a, b: say.current_account(money(quarters(a, b)))
        self.assertEqual(said(-32800, -37728), "The current account deficit was $37.7 billion in the September quarter "
                                               "2026, up from $32.8 billion in the June quarter.")
        self.assertEqual(said(-500, 1000), "The current account surplus was $1.0 billion in the September quarter 2026, "
                                           "after a deficit of $500 million in the June quarter.")
        self.assertEqual(said(0, 0), "The current account was in balance in the September quarter 2026.")

    def test_the_terms_of_trade_are_export_prices_against_import_prices(self):
        self.assertEqual(say.terms_of_trade(index(quarters(99.2, 101.4))),
                         "Export prices rose relative to import prices: the terms of trade index was 101.4 in the "
                         "September quarter 2026, up from 99.2 in the June quarter.")
        self.assertEqual(say.terms_of_trade(index(quarters(99.2, 99.2))),
                         "Export and import prices moved together: the terms of trade index was unchanged at 99.2 in the "
                         "September quarter 2026.")

    def test_the_dollar_leads_with_the_latest_day(self):
        day = Series("d", "AUD/USD", {"2026-12-23": 0.651, "2026-12-24": 0.6512}, "rate", "b", "rba_exchange_rates")
        month = Series("m", "AUD/USD", months(0.70, 0.68, end="2026-11"), "rate", "b", "rba_exchange_rates",
                       decimals=2)
        self.assertEqual(say.dollar(day, month), "The Australian dollar was worth US$0.65 on 24 December 2026. It "
                                                 "averaged US$0.68 in November, down from US$0.70 in October.")


class CommodityTests(unittest.TestCase):
    def test_the_two_currencies_are_in_one_sentence(self):
        said = lambda a, w, note="": say.commodity_prices(rate(months(a)), rate(months(w)), note)
        self.assertEqual(said(1.4, -1.3, " (preliminary estimate)"),
                         "Commodity prices rose 1.4% in Australian dollars in October 2026 (preliminary estimate), but "
                         "fell 1.3% in SDR, a basket of five major currencies.")
        self.assertEqual(said(1.4, 0.9), "Commodity prices rose 1.4% in Australian dollars in October 2026, and 0.9% in "
                                         "SDR, a basket of five major currencies.")
        self.assertEqual(said(0.0, 0.0), "Commodity prices were unchanged in Australian dollars in October 2026, and in "
                                         "SDR, a basket of five major currencies.")

    def test_over_the_year(self):
        self.assertEqual(say.commodity_prices_year(rate(months(6.7)), rate(months(7.5))),
                         "Over the year they rose 6.7% in Australian dollars and 7.5% in SDR.")
        self.assertEqual(say.commodity_prices_year(rate(months(-6.7)), rate(months(7.5))),
                         "Over the year they fell 6.7% in Australian dollars but rose 7.5% in SDR.")

    def test_types_run_from_the_largest_rise_and_an_unchanged_one_reads_as_plural(self):
        types = [("base metals", rate(months(-5.6))), ("bulk commodities", rate(months(0.8))),
                 ("rural commodities", rate(months(0.0)))]
        self.assertEqual(say.commodity_types(types), "In SDR over the month, bulk commodities rose 0.8%, rural "
                                                     "commodities were unchanged and base metals fell 5.6%.")

    def test_the_largest_export_against_a_year_earlier(self):
        def said(before, now):
            s = Series("e", "Metal ores and minerals", months(before, *[1.0] * 11, now), "$m", "b",
                       "abs_commodity_exports", "pct", 0)
            return say.largest_export(s)
        self.assertEqual(said(12000, 13000), "Metal ores and minerals earned $13.0 billion in October 2026, more than any "
                                             "other commodity group and 8.3% more than a year earlier.")
        self.assertEqual(said(13002, 13000), "Metal ores and minerals earned $13.0 billion in October 2026, more than any "
                                             "other commodity group and about the same as a year earlier.")


class InterestRateTests(unittest.TestCase):
    RISES = [["2025-12-10", 0.0, 3.6], ["2026-02-04", 0.25, 3.85], ["2026-03-18", 0.25, 4.1], ["2026-12-09", 0.0, 4.1]]

    def test_the_decision_and_the_year_so_far(self):
        self.assertEqual(say.decision(self.RISES, "2026-12-08"), "The RBA kept the cash rate target at 4.10% on 8 "
                                                                 "December 2026.")
        self.assertEqual(say.year_so_far(self.RISES, "2026-12-08"), "It started 2026 at 3.60% and has had two rises "
                                                                    "since.")

    def test_a_cut_and_a_mixed_year(self):
        cut = self.RISES[:-1] + [["2026-12-09", -0.25, 3.85]]
        self.assertEqual(say.decision(cut, "2026-12-08"), "The RBA cut the cash rate target to 3.85% on 8 December 2026.")
        self.assertEqual(say.year_so_far(cut, "2026-12-08"), "It started 2026 at 3.60% and has had two rises and one cut "
                                                             "since.")

    def test_an_unknown_decision_date_gives_the_day_it_took_effect(self):
        self.assertEqual(say.decision(self.RISES, None), "The RBA kept the cash rate target at 4.10% at its latest "
                                                         "decision, in effect from 9 December 2026.")

    def test_a_year_without_a_change_gives_the_last_change(self):
        held = [["2025-08-13", -0.25, 3.6], ["2025-12-10", 0.0, 3.6], ["2026-02-04", 0.0, 3.6]]
        self.assertEqual(say.year_so_far(held, "2026-02-03"), "The last change was a cut of 0.25 percentage points, in "
                                                              "effect from 13 August 2025.")

    def test_the_gap_to_underlying_inflation(self):
        said = lambda target: say.gap_to_inflation(target, rate(months(3.8)))
        self.assertEqual(said(4.85), "The target is 1.05 percentage points above underlying inflation, which was 3.8% in "
                                     "October 2026.")
        self.assertEqual(said(3.6), "The target is 0.20 percentage points below underlying inflation, which was 3.8% in "
                                    "October 2026.")
        self.assertEqual(said(3.8), "The target is the same as underlying inflation in October 2026.")

    def test_slower_growth_in_debt_does_not_read_as_a_fall(self):
        said = lambda a, b: say.debt("Housing debt", rate(months(a, b)))
        self.assertEqual(said(6.7, 6.4), "Housing debt grew 6.4% over the year to October 2026, down from 6.7% over the "
                                         "year to September.")
        self.assertEqual(said(6.4, 6.4), "Housing debt grew 6.4% over the year to October 2026, the same pace as in "
                                         "September.")
        self.assertEqual(said(0.1, -0.2), "Housing debt shrank 0.2% over the year to October 2026.")

    def test_new_home_loans_by_borrower(self):
        said = lambda t, i, o: say.home_loans(*(rate(quarters(v)) for v in (t, i, o)))
        self.assertEqual(said(-15.5, -32.3, -5.3), "The value of new home loans fell 15.5% in the September quarter "
                                                   "2026: loans to investors fell 32.3% and to owner-occupiers 5.3%.")
        self.assertEqual(said(2.0, -1.0, 5.3), "The value of new home loans rose 2.0% in the September quarter 2026: "
                                               "loans to investors fell 1.0% and to owner-occupiers rose 5.3%.")


class ForecastTests(unittest.TestCase):
    def test_a_path_from_the_first_quarter_to_the_last(self):
        path = lambda *v: list(zip(("2026-Q4", "2027-Q4", "2028-Q4"), v))
        self.assertEqual(say.rba_path("inflation", path(4.5, 2.7, 2.4)),
                         "The RBA forecasts inflation of 4.5% in the December quarter 2026, easing to 2.4% by the "
                         "December quarter 2028.")
        self.assertIn("4.7% in the December quarter 2026, rising to 5.1% by",
                      say.rba_path("an unemployment rate", path(4.7, 5.0, 5.1)))
        self.assertIn("2.5% in the December quarter 2026 and again in the December quarter 2028.",
                      say.rba_path("inflation", path(2.5, 2.4, 2.5)))
        self.assertEqual(say.rba_path("inflation", path(4.5)),
                         "The RBA forecasts inflation of 4.5% in the December quarter 2026.")

    def test_a_second_path_need_not_name_the_rba_again(self):
        self.assertEqual(say.rba_path("an unemployment rate", [("2026-Q4", 4.7)], who="It"),
                         "It forecasts an unemployment rate of 4.7% in the December quarter 2026.")

    def test_treasury_beside_the_rba_for_the_same_quarter(self):
        self.assertEqual(say.treasury_beside_rba("2027-Q2", (3.5, 5.0), (3.7, 4.8)),
                         "For the June quarter 2027, Treasury forecasts inflation of 3.5% and unemployment of 5%. The RBA "
                         "forecasts 3.7% and 4.8%.")
        self.assertEqual(say.treasury_beside_rba("2027-Q2", (3.5, 5.0), None),
                         "For the June quarter 2027, Treasury forecasts inflation of 3.5% and unemployment of 5%.")


class TitleTests(unittest.TestCase):
    def test_a_run_of_quarters_is_counted_on_the_figures_shown(self):
        self.assertEqual(say.growth_title(rate(quarters(-0.1, 0.5, 0.3))), "The economy has grown for two quarters in a row")
        self.assertEqual(say.growth_title(rate(quarters(0.5, 0.04, 0.3))), "The economy grew in the September quarter 2026")
        self.assertEqual(say.growth_title(rate(quarters(0.5, 0.0))), "The economy did not grow in the September quarter 2026")

    def test_a_run_as_long_as_the_data_is_at_least_that_long(self):
        self.assertEqual(say.growth_title(rate(quarters(0.5, 0.3))),
                         "The economy has grown for at least two quarters in a row")

    def test_wages_against_inflation(self):
        said = lambda w, c: say.wages_title(rate(quarters(*w)), rate(quarters(*c)))
        self.assertEqual(said((4.0, 3.2, 3.5), (3.0, 4.0, 4.0)), "Wage growth has been below inflation for two quarters in "
                                                                 "a row")
        self.assertEqual(said((3.0, 3.5), (4.0, 3.5)), "Wage growth matched inflation in the September quarter 2026")
        self.assertEqual(said((3.0, 4.5), (4.0, 3.5)), "Wage growth was above inflation in the September quarter 2026")

    def test_goods_trade(self):
        self.assertEqual(say.trade_title(money(months(-5, 145, 2775, 1538))), "Goods trade has been in surplus for three "
                                                                             "months in a row")
        self.assertEqual(say.trade_title(money(months(5, 0))), "Goods trade was in balance in October 2026")
        self.assertEqual(say.trade_title(money(months(5, -9))), "Goods trade was in deficit in October 2026")

    def test_against_a_year_ago(self):
        self.assertEqual(say.year_ago_title("Unemployment is", rate(months(4.3, *[1.0] * 11, 4.8))),
                         "Unemployment is higher than a year ago")
        self.assertEqual(say.year_ago_title("Unemployment is", rate(months(4.8))), None)

    def test_faster_and_slower_growth(self):
        said = lambda a, b: say.pace_title(("GDP per person", rate(quarters(a))), ("the whole economy", rate(quarters(b))),
                                           "Growth over the year")
        self.assertEqual(said(0.5, 1.9), "GDP per person is growing more slowly than the whole economy")
        self.assertEqual(said(1.9, 1.9), "GDP per person is growing as fast as the whole economy")
        self.assertEqual(said(-0.5, 1.9), "Growth over the year")

    def test_the_cash_rate(self):
        self.assertEqual(say.cash_rate_title(rate(months(3.6, *[4.0] * 11, 4.85), decimals=2)),
                         "The cash rate target is 4.85%, up from 3.60% a year ago")


if __name__ == "__main__":
    unittest.main()
