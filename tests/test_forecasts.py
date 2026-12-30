"""Forecast parser tests. The fixtures are trimmed copies of official downloads made on 18 December 2026:
Treasury's MYEFO 2026-27 Part 1 and Budget 2026-27 Budget Paper No. 1 (text extracted with pypdf, pages joined by
forecasts.PAGE_BREAK lines as fetch._pdf_text joins them; test_forecasts_pipeline checks the two forms parse the
same), the MYEFO and Budget index pages, and the RBA Statement on Monetary Policy for November 2026 (Outlook chapter
and RSS feed). Expected values are as the documents print them."""
import re
import time
import unittest
from pathlib import Path

from ausmacro.sources import forecasts

FIXTURES = Path(__file__).parent / "fixtures" / "forecasts"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def shift_fiscal_years(text: str, years: int) -> str:
    def shift(m: re.Match) -> str:
        start = int(m[1]) + years
        return f"{start}{m[2]}{(start + 1) % 100:02d}"
    return re.sub(r"\b(20\d{2})([-\u2013])(\d{2})\b", shift, text)


MYEFO_ECONOMIC = {
    ("real_gdp", "2025-26"): 2.3, ("real_gdp", "2026-27"): 1.5, ("real_gdp", "2027-28"): 1.75,
    ("real_gdp", "2028-29"): 2.5, ("real_gdp", "2029-30"): 2.5,
    ("employment", "2025-26"): 1.1, ("employment", "2026-27"): 1.25, ("employment", "2027-28"): 1.25,
    ("employment", "2028-29"): 1.75, ("employment", "2029-30"): 2.0,
    ("unemployment_rate", "2025-26"): 4.5, ("unemployment_rate", "2026-27"): 5.0,
    ("unemployment_rate", "2027-28"): 5.25, ("unemployment_rate", "2028-29"): 5.0,
    ("unemployment_rate", "2029-30"): 4.5,
    ("cpi", "2025-26"): 3.9, ("cpi", "2026-27"): 3.5, ("cpi", "2027-28"): 2.5, ("cpi", "2028-29"): 2.5,
    ("cpi", "2029-30"): 2.5,
    ("wpi", "2025-26"): 3.2, ("wpi", "2026-27"): 3.5, ("wpi", "2027-28"): 3.25, ("wpi", "2028-29"): 3.0,
    ("wpi", "2029-30"): 3.25,
    ("nominal_gdp", "2025-26"): 5.4, ("nominal_gdp", "2026-27"): 5.0, ("nominal_gdp", "2027-28"): 2.75,
    ("nominal_gdp", "2028-29"): 4.75, ("nominal_gdp", "2029-30"): 5.25,
}

BP1_ECONOMIC = {
    ("real_gdp", "2024-25"): 1.3, ("real_gdp", "2025-26"): 2.25, ("real_gdp", "2026-27"): 1.75,
    ("real_gdp", "2027-28"): 2.25, ("real_gdp", "2028-29"): 2.5, ("real_gdp", "2029-30"): 2.5,
    ("employment", "2024-25"): 2.1, ("employment", "2025-26"): 1.5, ("employment", "2026-27"): 1.5,
    ("employment", "2027-28"): 1.75, ("employment", "2028-29"): 1.75, ("employment", "2029-30"): 1.75,
    ("unemployment_rate", "2024-25"): 4.2, ("unemployment_rate", "2025-26"): 4.25,
    ("unemployment_rate", "2026-27"): 4.5, ("unemployment_rate", "2027-28"): 4.5,
    ("unemployment_rate", "2028-29"): 4.5, ("unemployment_rate", "2029-30"): 4.25,
    ("cpi", "2024-25"): 2.1, ("cpi", "2025-26"): 5.0, ("cpi", "2026-27"): 2.5, ("cpi", "2027-28"): 2.5,
    ("cpi", "2028-29"): 2.5, ("cpi", "2029-30"): 2.5,
    ("wpi", "2024-25"): 3.4, ("wpi", "2025-26"): 3.25, ("wpi", "2026-27"): 3.5, ("wpi", "2027-28"): 3.5,
    ("wpi", "2028-29"): 3.5, ("wpi", "2029-30"): 3.75,
    ("nominal_gdp", "2024-25"): 3.6, ("nominal_gdp", "2025-26"): 6.75, ("nominal_gdp", "2026-27"): 4.25,
    ("nominal_gdp", "2027-28"): 2.75, ("nominal_gdp", "2028-29"): 4.75, ("nominal_gdp", "2029-30"): 5.25,
}


def series(values: dict, measure: str) -> dict[str, float]:
    return {year: v for (m, year), v in values.items() if m == measure}


class NumberTests(unittest.TestCase):
    def test_mixed_fractions_join_a_whole_number_and_the_fraction_after_it(self):
        self.assertEqual(forecasts._parse_values("4.5 5 5 1/4  5 4 1/2", 5), [4.5, 5.0, 5.25, 5.0, 4.5])
        self.assertEqual(forecasts._parse_values("2.1  5     2 1/2 2 1/2 2 1/2 2 1/2", 6),
                         [2.1, 5.0, 2.5, 2.5, 2.5, 2.5])

    def test_a_mixed_fraction_is_never_split_to_make_up_a_missing_cell(self):
        self.assertIsNone(forecasts._parse_values("2 1/2 3", 3))
        self.assertIsNone(forecasts._parse_values("1 1/2 1 1/4", 3))
        self.assertEqual(forecasts._parse_values("1 1/2 1 1/4"), [1.5, 1.25])
        self.assertEqual(forecasts._parse_values("1 -1/2 3/4"), [1.0, -0.5, 0.75])

    def test_cells_keep_their_printed_text(self):
        self.assertEqual(forecasts._parse_cells("1 1/4 -2.5 na"), [(1.25, "1 1/4"), (-2.5, "-2.5"), (None, "na")])

    def test_signs_commas_unicode_fractions_and_missing_cells(self):
        self.assertEqual(forecasts._parse_values("-1 1/2 \u2013\u00bd 1\u00be 1,026.0 \u22120.3 na"),
                         [-1.5, -0.5, 1.75, 1026.0, -0.3, None])

    def test_text_is_not_a_row(self):
        self.assertIsNone(forecasts._parse_values("per cent of GDP"))


class TreasuryMyefoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = fixture("myefo_2026-27_part1_excerpt.txt")
        cls.result = forecasts.treasury_forecasts(cls.text)

    def test_row_labels_as_printed(self):
        self.assertEqual(self.result.labels["cpi"], "Consumer price index")
        self.assertEqual(self.result.labels["gross_debt"], "Gross debt")

    def test_major_economic_parameters(self):
        self.assertEqual(self.result.economic, MYEFO_ECONOMIC)
        self.assertEqual(self.result.outcome_years, ("2025-26",))

    def test_budget_aggregates_take_the_myefo_row(self):
        a = self.result.aggregates
        self.assertEqual(series(a, "underlying_cash_balance_bn"),
                         {"2026-27": -25.1, "2027-28": -34.2, "2028-29": -46.6, "2029-30": -29.8})
        self.assertEqual(series(a, "underlying_cash_balance_pct_gdp"),
                         {"2026-27": -0.8, "2027-28": -1.1, "2028-29": -1.4, "2029-30": -0.9})
        self.assertEqual(series(a, "net_debt_bn"),
                         {"2026-27": 584.5, "2027-28": 646.1, "2028-29": 716.8, "2029-30": 766.7})
        self.assertEqual(series(a, "net_debt_pct_gdp"),
                         {"2026-27": 18.9, "2027-28": 20.4, "2028-29": 21.6, "2029-30": 21.9})
        self.assertEqual(series(a, "gross_debt_bn")["2026-27"], 1026.0)

    def test_part_1_states_no_publication_date(self):
        self.assertIsNone(self.result.published)

    def test_sentences_rejoin_lines_and_drop_furniture_and_tables(self):
        sentences = forecasts.treasury_sentences(self.text)
        self.assertIn("All these factors mean real GDP growth is forecast to slow from 2.3 per cent in 2025\u201326 "
                      "to 1\u00bd per cent in 2026\u201327 and 1\u00be per cent in 2027\u201328.", sentences)
        self.assertIn("Over the medium term, the underlying cash balance is projected to return to surplus in "
                      "2035\u201336.", sentences)
        for s in sentences:
            with self.subTest(sentence=s):
                self.assertNotIn("|", s)
                self.assertNotRegex(s, r"Page \d|Table 1|Real GDP 2\.3|MYEFO -25\.1|Source:|  ")
                self.assertRegex(s, r"[.!?:]$")
        self.assertFalse(any(s.startswith(("Fiscal outlook", "period.")) for s in sentences))


class TreasuryBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = fixture("budget_2026-27_bp1_excerpt.txt")
        cls.result = forecasts.treasury_forecasts(cls.text)

    def test_major_economic_parameters(self):
        self.assertEqual(self.result.economic, BP1_ECONOMIC)
        self.assertEqual(self.result.outcome_years, ("2024-25",))

    def test_budget_aggregates_read_stacked_rows_and_skip_total_and_projection_columns(self):
        a = self.result.aggregates
        self.assertEqual(series(a, "underlying_cash_balance_bn"),
                         {"2024-25": -10.0, "2025-26": -28.3, "2026-27": -31.5, "2027-28": -31.0,
                          "2028-29": -34.4, "2029-30": -25.3})
        self.assertEqual(series(a, "underlying_cash_balance_pct_gdp"),
                         {"2024-25": -0.4, "2025-26": -1.0, "2026-27": -1.0, "2027-28": -1.0,
                          "2028-29": -1.0, "2029-30": -0.7})
        self.assertEqual(series(a, "net_debt_bn"),
                         {"2024-25": 532.3, "2025-26": 556.0, "2026-27": 616.6, "2027-28": 668.8,
                          "2028-29": 725.5, "2029-30": 767.8})
        self.assertEqual(series(a, "net_debt_pct_gdp"),
                         {"2024-25": 19.2, "2025-26": 18.8, "2026-27": 19.9, "2027-28": 21.0,
                          "2028-29": 21.8, "2029-30": 21.9})
        self.assertFalse(any(year == "2036-37" for _, year in a))

    def test_publication_date_from_the_cover(self):
        self.assertEqual(self.result.published, "2026-05-12")

    def test_sentences_skip_cover_and_contents(self):
        sentences = forecasts.treasury_sentences(self.text)
        self.assertEqual(sentences[0], "Gross debt is forecast to peak earlier and lower than at MYEFO.")
        self.assertFalse(any("Circulated by" in s or "...." in s or "Contents" in s for s in sentences))


class TreasuryNextEditionTests(unittest.TestCase):
    def test_shifted_years_extra_row_and_spacing_still_parse(self):
        text = shift_fiscal_years(fixture("myefo_2026-27_part1_excerpt.txt"), 1)
        text = text.replace("Wage price index 3.2 3 1/2 3 1/4  3 3 1/4  ",
                            "Wage price index 3.2  3 1/2   3 1/4  3  3 1/4\n"
                            "Participation rate 67.0 66 3/4 66 1/2  66 1/2 66 1/4  \n"
                            "Real household disposable income 1.1 -1/2 1 1 3/4 2")
        result = forecasts.treasury_forecasts(text)
        self.assertEqual(series(result.economic, "real_gdp"),
                         {"2026-27": 2.3, "2027-28": 1.5, "2028-29": 1.75, "2029-30": 2.5, "2030-31": 2.5})
        self.assertEqual(series(result.economic, "wpi")["2030-31"], 3.25)
        self.assertEqual(series(result.economic, "participation_rate"),
                         {"2026-27": 67.0, "2027-28": 66.75, "2028-29": 66.5, "2029-30": 66.5, "2030-31": 66.25})
        self.assertEqual(series(result.economic, "real_household_disposable_income")["2027-28"], -0.5)
        self.assertEqual(series(result.aggregates, "net_debt_bn")["2030-31"], 766.7)

    def test_missing_tables_raise(self):
        with self.assertRaisesRegex(ValueError, "Major economic parameters"):
            forecasts.treasury_forecasts("Part 1: Overview | Page 1\nNo tables here.\n")
        text = fixture("myefo_2026-27_part1_excerpt.txt").replace("Table 1.2 Budget aggregates", "Table 1.2 Other")
        with self.assertRaisesRegex(ValueError, "Budget aggregates"):
            forecasts.treasury_forecasts(text)


class TreasuryIndexTests(unittest.TestCase):
    def test_pdf_links_keyed_by_part(self):
        links = forecasts.treasury_pdf_links(fixture("treasury_myefo_2026-27_index_excerpt.html"),
                                             "https://budget.gov.au/content/myefo/index.htm")
        base = "https://budget.gov.au/content/myefo/download/"
        self.assertEqual(links, {
            "full": base + "myefo-2026-27.pdf",
            "preliminaries": base + "00_Preliminaries.pdf",
            "part_1": base + "01_Part_1.pdf",
            "part_2": base + "02_Part_2.pdf",
            "appendix_a": base + "08_App_A.pdf",
            "notes": base + "14_Notes.pdf",
        })

    def test_budget_paper_links(self):
        page = ('<table><tr><th>Budget Paper No. 1: Budget Strategy and Outlook 2027\u201328</th>'
                '<td><a href="download/bp1_2027-28.pdf">PDF</a></td></tr>'
                '<tr><td>Statement 2: Economic Outlook</td>'
                '<td><a href="download/bp1_bs-2.pdf">PDF</a></td></tr></table>')
        self.assertEqual(forecasts.treasury_pdf_links(page, "https://budget.gov.au/content/bp1/index.htm"), {
            "bp1": "https://budget.gov.au/content/bp1/download/bp1_2027-28.pdf",
            "statement_2": "https://budget.gov.au/content/bp1/download/bp1_bs-2.pdf",
        })

    def test_page_without_pdfs_raises(self):
        with self.assertRaisesRegex(ValueError, "no PDF links"):
            forecasts.treasury_pdf_links(fixture("treasury_budget_2026-27_index_excerpt.html"),
                                         "https://budget.gov.au/")

    def test_budget_cover_date_joined_to_one_line(self):
        cover = [["Budget Paper No. 1"], ["For the information of honourable members on the occasion of the "
                                         "Budget 2026\u201327 12 May 2026"]]
        self.assertEqual(forecasts._publication_date(cover, None), "2026-05-12")

    def test_release_date(self):
        self.assertEqual(forecasts.treasury_release_date(fixture("treasury_myefo_2026-27_index_excerpt.html")),
                         "2026-12-11")


class SmpFootnoteSplitTests(unittest.TestCase):
    """The RBA prints a forecast table's footnotes in one paragraph, separated by line breaks."""

    def test_footnotes_separated_by_line_breaks_are_kept_apart(self):
        html = fixture("rba_smp_2026-11_outlook_excerpt.html")
        one = "<p>(a) Forecasts finalised on 28&nbsp;October.</p>"
        self.assertIn(one, html)
        two = ("<p>(a) Forecasts finalised on 28&nbsp;October.<br>(b) Forecasts are rounded to the first decimal "
               "point. Shading indicates historical data.</p>")
        notes = forecasts.smp_forecasts(html.replace(one, two)).notes
        self.assertIn("(a) Forecasts finalised on 28 October.", notes)
        self.assertIn("(b) Forecasts are rounded to the first decimal point. Shading indicates historical data.", notes)

    def test_a_footnote_wrapped_over_source_lines_is_one_note(self):
        parser = forecasts._TableCollector()
        parser.feed("<table><tfoot><tr><td><p>(a) Forecasts finalised on\n   28 October.<br>(b) Forecasts are rounded to"
                    "\n   the first decimal point.</p></td></tr></tfoot></table>")
        self.assertEqual(parser.tables[0]["notes"], ["(a) Forecasts finalised on 28 October.",
                                                     "(b) Forecasts are rounded to the first decimal point."])

    def test_notes_run_together_after_a_full_stop_are_split_at_their_markers(self):
        self.assertEqual(forecasts._split_notes("(a) Forecasts finalised on 28 October.(b) Forecasts are rounded."),
                         ["(a) Forecasts finalised on 28 October.", "(b) Forecasts are rounded."])


class SmpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = fixture("rba_smp_2026-11_outlook_excerpt.html")
        cls.result = forecasts.smp_forecasts(cls.html)

    def test_row_labels_as_printed(self):
        self.assertEqual(self.result.labels["unemployment_rate"], "Unemployment rate (quarterly, %)")
        self.assertEqual(self.result.labels["cash_rate"], "Cash rate (%)")

    def test_forecast_table(self):
        v = self.result.values
        periods = ("2026-Q2", "2026-Q4", "2027-Q2", "2027-Q4", "2028-Q2", "2028-Q4")
        expected = {
            "gdp_growth": (2.1, 1.6, 1.6, 1.3, 1.3, 1.5),
            "household_consumption": (1.8, 1.4, 1.4, 1.8, 1.7, 1.6),
            "dwelling_investment": (5.8, 5.1, 1.3, -2.8, -3.5, -1.8),
            "unemployment_rate": (4.4, 4.7, 4.8, 4.9, 5.0, 5.1),
            "cpi": (3.9, 4.5, 3.7, 2.7, 2.5, 2.4),
            "trimmed_mean": (3.6, 3.6, 3.5, 2.9, 2.5, 2.4),
            "cash_rate": (4.3, 4.7, 4.9, 4.8, 4.8, 4.8),
        }
        self.assertEqual(v, {(item, p): x for item, row in expected.items() for p, x in zip(periods, row)})

    def test_issue_and_historical_periods(self):
        self.assertEqual(self.result.issue, "2026-11")
        self.assertEqual(self.result.actual_periods, ("2026-Q2",))

    def test_next_issue_with_new_quarters_and_extra_row(self):
        html = self.html
        for old, new in (("2028", "2029"), ("2027", "2028"), ("2026", "2027")):
            html = html.replace(old, new)
        html = html.replace("November", "February")
        html = html.replace('<th scope="col">Dec 2029</th>',
                            '<th scope="col">Dec 2029</th><th scope="col">Jun 2030</th>')
        html = html.replace("</tbody>", '<tr><th scope="row">Nominal GDP<sup>(j)</sup></th>'
                                        "<td>4.0</td><td>3.9</td><td>3.8</td><td>3.7</td><td>3.6</td>"
                                        "<td>3.5</td><td>3.4</td></tr></tbody>")
        result = forecasts.smp_forecasts(html)
        self.assertEqual(result.issue, "2027-02")
        self.assertEqual(result.values[("gdp_growth", "2027-Q4")], 1.6)
        self.assertEqual(result.values[("nominal_gdp", "2030-Q2")], 3.4)

    def test_missing_rows_raise(self):
        html = re.sub(r'<tr>\s*<th scope="row">Trimmed mean.*?</tr>', "", self.html, flags=re.S)
        with self.assertRaisesRegex(ValueError, "trimmed_mean"):
            forecasts.smp_forecasts(html)
        with self.assertRaisesRegex(ValueError, "no forecast table"):
            forecasts.smp_forecasts("<html><title>Outlook</title><table><tr><td>1</td></tr></table></html>")


class SmpFeedTests(unittest.TestCase):
    def test_latest_issue_url(self):
        self.assertEqual(forecasts.latest_smp_url(fixture("rba_smp_rss.xml")),
                         "https://www.rba.gov.au/publications/smp/2026/nov/")

    def test_newest_item_wins(self):
        feed = ('<rss><channel>'
                '<item><link>https://www.rba.gov.au/publications/smp/2026/nov/</link>'
                '<pubDate>2026-11-03</pubDate></item>'
                '<item><link>https://www.rba.gov.au/publications/smp/2027/feb/</link>'
                '<pubDate>2027-02-03</pubDate></item>'
                '</channel></rss>')
        self.assertEqual(forecasts.latest_smp_url(feed), "https://www.rba.gov.au/publications/smp/2027/feb/")

    def test_empty_feed_raises(self):
        with self.assertRaisesRegex(ValueError, "no item"):
            forecasts.latest_smp_url("<rss><channel></channel></rss>")


class LongBlankTests(unittest.TestCase):
    def test_a_line_with_a_long_run_of_spaces_is_read_at_once(self):
        """A PDF's layout can turn into runs of spaces. Trying every way to divide one stalls the hourly update."""
        started = time.monotonic()
        self.assertEqual(forecasts._split_row("Real GDP" + " " * 20000 + "2 1/4"), ("Real GDP", "2 1/4"))
        self.assertIsNone(forecasts._split_row("Real GDP" + " " * 20000 + "grew"))
        self.assertLess(time.monotonic() - started, 1)


if __name__ == "__main__":
    unittest.main()
