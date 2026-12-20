"""Treasury and RBA forecast parsing as production runs it: text extracted by fetch._pdf_text from a PDF, table
notes and subtitles kept for the page, rows chosen by label, values kept as printed, and parses that cannot be
settled from the document failing rather than guessing.

The PDFs are built here from text lines (pypdf reads them back), because the container cannot download Treasury's
own PDFs. The Treasury lines come from the fixture excerpts of the official documents and from sentences stored in
data/treasury_budget.json at commit cd8292b (copied to fixtures/forecasts/budget_2026-27_stored_sentences.json).
"""
import json
import re
import textwrap
import unittest
from pathlib import Path

from ausmacro import fetch
from ausmacro.registry import Source
from ausmacro.sources import forecasts

FIXTURES = Path(__file__).parent / "fixtures" / "forecasts"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _escape(text: str) -> bytes:
    raw = text.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def pdf_from_pages(pages: list[list[str]]) -> bytes:
    """A PDF with one page per list, each line set in Helvetica on its own baseline."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    page_ids, heights = [], []
    for lines in pages:
        height = 14 * len(lines) + 40
        stream = b"".join(b"BT /F1 9 Tf 1 0 0 1 20 %d Tm (" % (height - 20 - 14 * i) + _escape(line) + b") Tj ET\n"
                          for i, line in enumerate(lines))
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(add(b"%d" % content))
        heights.append(height)
    kids = add(b"")
    for pid, height in zip(page_ids, heights):
        content = int(objects[pid - 1])
        objects[pid - 1] = (b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 2000 %d] /Contents %d 0 R "
                            b"/Resources << /Font << /F1 %d 0 R >> >> >>" % (kids, height, content, font))
    objects[kids - 1] = (b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % p for p in page_ids)
                         + b"] /Count %d >>" % len(page_ids))
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % kids)
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref)
    return bytes(out)


def fixture_pages(name: str) -> list[list[str]]:
    """A fixture excerpt cut back into its pages of lines."""
    pages = [p.split("\n") for p in fixture(name).split("\n" + forecasts.PAGE_BREAK + "\n")]
    return [[] if p == [""] else p for p in pages]


def production_text(pages: list[list[str]]) -> str:
    return fetch._pdf_text(pdf_from_pages(pages))


def wrap(sentences: list[str], width: int = 95) -> list[str]:
    return [line for s in sentences for line in textwrap.wrap(s, width)]


class PdfTextTests(unittest.TestCase):
    def test_pages_are_joined_with_the_marker_the_parser_splits_on(self):
        text = production_text([["first page"], [], ["third page"]])
        self.assertNotIn("\f", text)
        self.assertEqual(forecasts._pages(text), [["first page"], [], ["third page"]])

    def test_fixture_documents_parse_the_same_after_pdf_extraction(self):
        for name in ("budget_2026-27_bp1_excerpt.txt", "myefo_2026-27_part1_excerpt.txt"):
            with self.subTest(document=name):
                text = production_text(fixture_pages(name))
                self.assertEqual(len(forecasts._pages(text)), len(fixture_pages(name)))
                self.assertEqual(forecasts.treasury_forecasts(text), forecasts.treasury_forecasts(fixture(name)))
                self.assertEqual(forecasts.treasury_sentences(text), forecasts.treasury_sentences(fixture(name)))

    def test_budget_cover_and_contents_are_not_prose_after_pdf_extraction(self):
        text = production_text(fixture_pages("budget_2026-27_bp1_excerpt.txt"))
        sentences = forecasts.treasury_sentences(text)
        self.assertEqual(sentences[0], "Gross debt is forecast to peak earlier and lower than at MYEFO.")
        self.assertEqual(forecasts.treasury_forecasts(text).published, "2026-05-12")

    def test_cover_date_is_read_from_the_cover_only(self):
        cover = ["BUDGET STRATEGY AND OUTLOOK", "BUDGET PAPER NO. 1",
                 "For the information of honourable members on the occasion of the Budget 2026\u201327 12 May 2026"]
        contents = ["Contents", "Statement 1: Budget overview ........................................ 1", "Page iii"]
        body = ["Statement 2: Economic Outlook | Page 41", "Chart 2.1: Headline inflation", "per cent",
                "30 June 2026", "Inflation is forecast to fall."]
        pages = forecasts._pages(production_text([cover, contents, body]))
        self.assertEqual(forecasts._body_start(pages), 2)
        self.assertEqual(forecasts._publication_date(pages, forecasts._body_start(pages)), "2026-05-12")

    def test_a_document_that_opens_on_a_numbered_page_has_no_cover_date(self):
        body = ["Part 1: Overview | Page 3", "Net debt at", "30 June 2026", "is lower than forecast."]
        more = ["Page 4 | Part 1: Overview", "December 2026", "Gross debt is lower."]
        pages = forecasts._pages(production_text([body, more]))
        self.assertEqual(forecasts._body_start(pages), 0)
        self.assertIsNone(forecasts._publication_date(pages, 0))


class FetchTreasuryTests(unittest.TestCase):
    def test_the_treasury_handler_reads_the_pdf_by_page(self):
        index_url = "https://budget.gov.au/content/myefo/index.htm"
        pdf = pdf_from_pages(fixture_pages("myefo_2026-27_part1_excerpt.txt"))
        responses = {index_url: fixture("treasury_myefo_2026-27_index_excerpt.html").encode("utf-8"),
                     "https://budget.gov.au/content/myefo/download/01_Part_1.pdf": pdf}
        src = Source(id="treasury_myefo", publisher="Treasury", title="MYEFO", kind="treasury_index", url=index_url,
                     extra={"document": "part_1", "sentences": True})
        content = fetch._treasury(src, lambda url, accept="*/*": responses[url], fetch.Fetched())
        self.assertEqual(content["release_date"], "2026-12-11")
        self.assertIsNone(content["published"])
        self.assertEqual(content["sentences"],
                         forecasts.treasury_sentences(fixture("myefo_2026-27_part1_excerpt.txt")))
        self.assertIn(["cpi", "2026-27", 3.5], content["economic"])
        # The table notes, rows as printed and the document's name are stored for the page.
        self.assertEqual(content["document"], "myefo")
        self.assertTrue(any("through-the-year growth to the June quarter" in n for n in content["notes"]["economic"]))
        self.assertIn(["cpi", "2026-27", "3 1/2"], content["as_printed"])

    def test_a_document_that_names_itself_otherwise_is_refused(self):
        text = fixture("myefo_2026-27_part1_excerpt.txt")
        with self.assertRaises(ValueError):
            forecasts.treasury_forecasts(text, "budget")

    def test_an_undated_document_is_refused(self):
        index_url = "https://budget.gov.au/content/myefo/index.htm"
        undated = re.sub(r"released on[^<]*", "", fixture("treasury_myefo_2026-27_index_excerpt.html"), flags=re.I)
        self.assertIsNone(forecasts.treasury_release_date(undated))
        responses = {index_url: undated.encode("utf-8"),
                     "https://budget.gov.au/content/myefo/download/01_Part_1.pdf":
                         pdf_from_pages(fixture_pages("myefo_2026-27_part1_excerpt.txt"))}
        src = Source(id="treasury_myefo", publisher="Treasury", title="MYEFO", kind="treasury_index", url=index_url,
                     extra={"document": "part_1", "sentences": False})
        with self.assertRaises(ValueError):
            fetch._treasury(src, lambda url, accept="*/*": responses[url], fetch.Fetched())


class FetchSmpTests(unittest.TestCase):
    def test_rows_are_stored_in_the_order_the_table_prints_them(self):
        feed = fixture("rba_smp_rss.xml")
        issue = forecasts.latest_smp_url(feed)
        outlook = issue.rstrip("/") + "/outlook.html"
        html = fixture("rba_smp_2026-11_outlook_excerpt.html")
        responses = {"https://www.rba.gov.au/rss/rss-cb-smp.xml": feed.encode("utf-8"), outlook: html.encode("utf-8")}
        src = Source(id="rba_smp", publisher="RBA", title="SMP", kind="rba_page",
                     url="https://www.rba.gov.au/publications/smp/",
                     extra={"feed": "https://www.rba.gov.au/rss/rss-cb-smp.xml"})
        content = fetch._rba_smp(src, lambda url, accept="*/*": responses[url], fetch.Fetched())
        printed = list(forecasts.smp_forecasts(html).rows)
        self.assertEqual(list(dict.fromkeys(k for k, _, _ in content["values"])), printed)
        self.assertNotEqual(printed, sorted(printed))  # the published order is not alphabetical
        self.assertTrue(content["notes"])
        self.assertEqual(content["subtitle"], content["notes"][0])


class StoredSentenceTests(unittest.TestCase):
    """The Budget sentences stored before this fix held cover and licence text, a table row, table notes and
    sub-bullet dashes. Here those same sentences are laid out as Budget Paper No. 1 lays them out (cover and licence
    before the first numbered page, notes under a table whose last row has a long label, a note that runs over
    unmarked lines, a source line ending in a colon, dash sub-bullets) and run through production extraction."""

    @classmethod
    def setUpClass(cls):
        cls.stored = json.loads(fixture("budget_2026-27_stored_sentences.json"))
        s = cls.stored
        row, note_a = re.match(r"(.*?-4) (a\) .*)", s["table_row_with_note"]).groups()
        fob, note_i = re.match(r"(.*?terms) (i\) .*)", s["notes_run_together"]).groups()
        cover = ["BUDGET STRATEGY AND OUTLOOK", "BUDGET PAPER NO. 1",
                 "For the information of honourable members", "on the occasion of the Budget 2026\u201327",
                 "12 May 2026"]
        inside = wrap(s["front_matter"])
        overview = (["Statement 1: Budget overview | Page 1"] + wrap(s["prose_kept"][:6])
                    + [line for b in s["dash_bullets"] for line in textwrap.wrap(b, 95)])
        outlook = (["Page 42 | Statement 2: Economic Outlook"] + wrap(s["prose_kept"][6:])
                   + ["Table 2.2: Detailed domestic economy forecasts(a)", "Outcomes(b) Forecasts",
                      "2024\u201325 2025\u201326 2026\u201327 2027\u201328",
                      "Real gross domestic product 1.3 2 1/4 1 3/4 2 1/4", row]
                   + wrap([note_a] + s["notes_after_row"] + s["note_continuation"]) + [fob] + wrap([note_i])
                   + ["Source: ABS Australian National Accounts:", s["source_tail"]]
                   + wrap([s["prose_kept"][0]]))
        cls.text = production_text([cover, inside, ["Contents", "Page iii"], overview, outlook])
        cls.sentences = forecasts.treasury_sentences(cls.text)

    def test_front_matter_is_not_prose(self):
        for s in self.stored["front_matter"]:
            with self.subTest(sentence=s):
                self.assertNotIn(s, self.sentences)
        self.assertFalse(any("CanPrint" in s or "licence" in s for s in self.sentences))

    def test_table_rows_and_notes_are_not_prose(self):
        for s in self.sentences:
            with self.subTest(sentence=s):
                self.assertNotRegex(s, r"^\(?(?:[a-z]|[ivx]{1,4})\)\s|\s[a-z]\) |-2\.5 -1 3/4|\(FOB\)|Spot prices|"
                                       r"gold price|^National Income")

    def test_dash_sub_bullets_lose_the_dash(self):
        for bullet in self.stored["dash_bullets"]:
            with self.subTest(bullet=bullet):
                self.assertIn(bullet[2:], self.sentences)
        self.assertFalse(any(s[:1] in "-\u2013\u2014" for s in self.sentences))

    def test_prose_is_kept_once_each(self):
        for s in self.stored["prose_kept"]:
            with self.subTest(sentence=s):
                self.assertEqual(self.sentences.count(s), 1)
        self.assertEqual(len(self.sentences), len(set(self.sentences)))

    def test_cover_date(self):
        pages = forecasts._pages(self.text)
        self.assertEqual(forecasts._publication_date(pages, forecasts._body_start(pages)), "2026-05-12")


class ProseRowTests(unittest.TestCase):
    def test_a_prose_line_ending_in_one_number_is_not_a_table_row(self):
        self.assertFalse(forecasts._is_table_row("The unemployment rate is forecast to peak at 5 1/4"))
        self.assertTrue(forecasts._is_table_row("Current account balance (per cent of GDP) -2.5 -1 3/4 -2 3/4 -4"))

    def test_a_wrapped_prose_line_after_a_table_is_kept(self):
        page = ["Statement 2: Economic Outlook | Page 45", "Table 2.1: Major economic parameters(a)",
                "2025\u201326 2026\u201327", "Real GDP 2.3 1 1/2",
                "a) Real GDP is percentage change on preceding year.",
                "Growth in the economy is forecast to pick up as the effects of the oil shock ease and the",
                "unemployment rate is forecast to peak at 5 1/4",
                "per cent in 2027\u201328."]
        self.assertEqual(forecasts.treasury_sentences(production_text([page])),
                         ["Growth in the economy is forecast to pick up as the effects of the oil shock ease and the "
                          "unemployment rate is forecast to peak at 5 1/4 per cent in 2027\u201328."])

    def test_a_wrapped_line_holding_one_number_is_prose(self):
        self.assertFalse(forecasts._is_table_row("to 5"))
        page = ["Part 1: Overview | Page 3", "The unemployment rate is forecast to rise", "to 5",
                "per cent by the June quarter of 2027."]
        self.assertEqual(forecasts.treasury_sentences(production_text([page])),
                         ["The unemployment rate is forecast to rise to 5 per cent by the June quarter of 2027."])

    def test_a_sentence_cut_off_without_its_full_stop_is_not_kept(self):
        page = ["Part 1: Overview | Page 3",
                "Growth is forecast to pick up. The outlook for household consumption remains uncertain because"]
        self.assertEqual(forecasts.treasury_sentences(production_text([page])), ["Growth is forecast to pick up."])

    def test_notes_after_a_row_are_not_prose_without_a_caption(self):
        page = ["Page 46 | Statement 2: Economic Outlook", "Current account balance (per cent of GDP) -2.5 -1 3/4 -2 3/4 -4",
                "a) Percentage change on preceding year unless otherwise indicated.",
                "b) Calculated using original data unless otherwise indicated.", "The economy is forecast to grow."]
        self.assertEqual(forecasts.treasury_sentences(production_text([page])), ["The economy is forecast to grow."])

    def test_a_dash_inside_a_sentence_is_not_a_bullet(self):
        page = ["Part 1: Overview | Page 3", "Net debt is lower than at MYEFO in every year of the forward estimates",
                "\u2013 a result of higher receipts."]
        self.assertEqual(forecasts.treasury_sentences(production_text([page])),
                         ["Net debt is lower than at MYEFO in every year of the forward estimates \u2013 a result of "
                          "higher receipts."])


class TreasuryNoteTests(unittest.TestCase):
    def test_economic_table_notes_give_the_basis_of_each_row(self):
        for name in ("budget_2026-27_bp1_excerpt.txt", "myefo_2026-27_part1_excerpt.txt"):
            with self.subTest(document=name):
                notes = forecasts.treasury_forecasts(fixture(name)).notes
                self.assertEqual(notes["economic"][0],
                                 "a) Real GDP and nominal GDP are percentage change on preceding year. Employment, "
                                 "the consumer price index and the wage price index are through-the-year growth to "
                                 "the June quarter. The unemployment rate is the rate for the June quarter.")
                self.assertTrue(notes["economic"][1].startswith("Source: ABS Australian National Accounts"))
                self.assertTrue(notes["economic"][1].endswith("and Treasury."))

    def test_aggregates_notes(self):
        notes = forecasts.treasury_forecasts(fixture("budget_2026-27_bp1_excerpt.txt")).notes["aggregates"]
        self.assertEqual(notes[0], "a) Total is equal to the sum of amounts from 2025\u201326 to 2029\u201330.")
        self.assertEqual(len(notes), 3)
        self.assertTrue(notes[2].endswith("as at the end of the financial year."))

    def test_a_note_running_over_unmarked_lines_and_a_colon(self):
        lines = ["h) Key assumptions were set at the end of April 2026.", "Spot prices are assumed to decline.",
                 "All bulk commodity prices are in free on board (FOB) terms",
                 "i) Net overseas migration is forecast to be 225,000.", "Source: ABS Australian National Accounts:",
                 "National Income, Expenditure and Product and Treasury.", "Growth is forecast to pick up."]
        self.assertEqual(forecasts._note_lines(lines, 0), [
            "h) Key assumptions were set at the end of April 2026. Spot prices are assumed to decline. All bulk "
            "commodity prices are in free on board (FOB) terms",
            "i) Net overseas migration is forecast to be 225,000.",
            "Source: ABS Australian National Accounts: National Income, Expenditure and Product and Treasury."])


class SmpNoteAndOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = forecasts.smp_forecasts(fixture("rba_smp_2026-11_outlook_excerpt.html"))

    def test_subtitle_and_notes(self):
        self.assertEqual(self.result.subtitle,
                         "Percentage change through the four quarters to quarter shown, unless otherwise specified")
        self.assertEqual(self.result.notes, [self.result.subtitle, "(a) Forecasts finalised on 28 October."])

    def test_rows_in_published_order_with_sections(self):
        self.assertEqual(self.result.rows, ("gdp_growth", "household_consumption", "dwelling_investment",
                                            "unemployment_rate", "cpi", "trimmed_mean", "cash_rate"))
        self.assertEqual(self.result.sections["dwelling_investment"], "Activity")
        self.assertEqual(self.result.sections["unemployment_rate"], "Labour market")
        self.assertEqual(self.result.sections["cash_rate"], "Assumptions")

    def test_values_as_printed(self):
        self.assertEqual(self.result.as_printed[("dwelling_investment", "2027-Q4")], "\u22122.8")
        self.assertEqual(self.result.values[("dwelling_investment", "2027-Q4")], -2.8)

    def test_a_repeated_row_label_raises(self):
        html = fixture("rba_smp_2026-11_outlook_excerpt.html").replace(
            "</tbody>", '<tr class="tr-head"><th colspan="7">Year-average</th></tr>'
                        '<tr><th scope="row">Consumer Price Index</th><td>3.0</td><td>4.1</td><td>3.9</td>'
                        "<td>3.0</td><td>2.6</td><td>2.5</td></tr></tbody>")
        with self.assertRaisesRegex(ValueError, "Consumer Price Index' twice"):
            forecasts.smp_forecasts(html)


class TreasuryPrintedTests(unittest.TestCase):
    def test_values_and_row_order_as_printed(self):
        result = forecasts.treasury_forecasts(fixture("myefo_2026-27_part1_excerpt.txt"))
        self.assertEqual(result.as_printed[("employment", "2026-27")], "1 1/4")
        self.assertEqual(result.economic[("employment", "2026-27")], 1.25)
        self.assertEqual(result.as_printed[("gross_debt_bn", "2026-27")], "1,026.0")
        self.assertEqual(result.rows, ("real_gdp", "employment", "unemployment_rate", "cpi", "wpi", "nominal_gdp"))
        self.assertEqual(result.document, "myefo")

    def test_a_repeated_economic_row_raises(self):
        text = fixture("myefo_2026-27_part1_excerpt.txt").replace(
            "Nominal GDP 5.4 5 2 3/4 4 3/4 5 1/4", "Nominal GDP 5.4 5 2 3/4 4 3/4 5 1/4\nReal GDP 2.0 1 1 1 1")
        with self.assertRaisesRegex(ValueError, "'Real GDP' twice"):
            forecasts.treasury_forecasts(text)

    def test_a_repeated_aggregate_row_raises(self):
        text = fixture("myefo_2026-27_part1_excerpt.txt").replace(
            "Net debt(b)", "Net debt(b)\nMYEFO 584.5 18.9 646.1 20.4 716.8 21.6 766.7 21.9")
        with self.assertRaisesRegex(ValueError, "'MYEFO' twice"):
            forecasts.treasury_forecasts(text)


MYEFO_ECONOMIC_TABLE = """Part 1: Overview | Page 4
Table 1.1 Major economic parameters(a)
Outcome Forecasts
2025-26 2026-27 2027-28
Real GDP 2.3 1 1/2 1 3/4
Unemployment rate 4.5 5 5 1/4
Consumer price index 3.9 3 1/2 2 1/2
Wage price index 3.2 3 1/2 3 1/4
a) Real GDP is percentage change on preceding year."""

MYEFO_AGGREGATES = """Mid-Year Economic and Fiscal Outlook 2026\u201327 | Page 5
Table 1.2 Budget aggregates
Estimates
2026-27 2027-28
$b % GDP $b % GDP
Underlying cash balance
Budget -31.5 -1.0 -31.0 -1.0
MYEFO -25.1 -0.8 -34.2 -1.1
Gross debt(a)
Budget 1,051.0 34.0 1,120.0 35.2
MYEFO 1,026.0 33.2 1,115.0 35.1
Net debt(b)
Budget 616.6 19.9 668.8 21.0
MYEFO 584.5 18.9 646.1 20.4
a) Gross debt is the face value of Australian Government Securities."""


class TreasuryRowChoiceTests(unittest.TestCase):
    def test_myefo_aggregates_read_the_myefo_row_wherever_it_sits(self):
        result = forecasts.treasury_forecasts(production_text([MYEFO_ECONOMIC_TABLE.split("\n"),
                                                               MYEFO_AGGREGATES.split("\n")]))
        self.assertEqual(result.document, "myefo")
        self.assertEqual(result.aggregates[("underlying_cash_balance_bn", "2026-27")], -25.1)
        self.assertEqual(result.aggregates[("net_debt_pct_gdp", "2027-28")], 20.4)

    def test_sub_rows_that_do_not_name_the_document_raise(self):
        text = MYEFO_ECONOMIC_TABLE + "\n" + MYEFO_AGGREGATES.replace(
            "Mid-Year Economic and Fiscal Outlook 2026\u201327 | Page 5", "Page 5")
        with self.assertRaisesRegex(ValueError, "names this document"):
            forecasts.treasury_forecasts(text)
        with self.assertRaisesRegex(ValueError, "names this document"):
            forecasts.treasury_forecasts(MYEFO_ECONOMIC_TABLE + "\n" + MYEFO_AGGREGATES.replace("MYEFO ", "PEFO "))

    def test_outcome_column_headed_actual(self):
        text = MYEFO_ECONOMIC_TABLE.replace("Outcome Forecasts", "Actual Forecasts") + "\n" + MYEFO_AGGREGATES
        self.assertEqual(forecasts.treasury_forecasts(text).outcome_years, ("2025-26",))

    def test_two_outcome_columns(self):
        text = (MYEFO_ECONOMIC_TABLE.replace("Outcome Forecasts", "Outcomes Forecasts")
                .replace("Real GDP 2.3 1 1/2", "Real GDP 2.3 1.4").replace("Unemployment rate 4.5 5", "Unemployment rate 4.5 5.1")
                .replace("Consumer price index 3.9 3 1/2", "Consumer price index 3.9 3.2")
                .replace("Wage price index 3.2 3 1/2", "Wage price index 3.2 3.4"))
        self.assertEqual(forecasts.treasury_forecasts(text + "\n" + MYEFO_AGGREGATES).outcome_years,
                         ("2025-26", "2026-27"))

    def test_outcome_columns_that_cannot_be_told_apart_raise(self):
        text = MYEFO_ECONOMIC_TABLE.replace("Real GDP 2.3 1 1/2 1 3/4", "Real GDP 2.3 1.5 1.8")
        text = text.replace("Unemployment rate 4.5 5 5 1/4", "Unemployment rate 4.5 5.0 5.3")
        text = text.replace("Consumer price index 3.9 3 1/2 2 1/2", "Consumer price index 3.9 3.5 2.5")
        text = text.replace("Wage price index 3.2 3 1/2 3 1/4", "Wage price index 3.2 3.5 3.3")
        with self.assertRaisesRegex(ValueError, "outcomes"):
            forecasts.treasury_forecasts(text + "\n" + MYEFO_AGGREGATES)


BUDGET_STACKED = """Statement 1: Overview | Page 8
Table 1.2: Budget aggregates
Actual Estimates Projections
2024-25 2025-26 2026-27 Total(a) 2036-37
$b $b $b $b
Underlying cash balance -10.0 -28.3 -31.5 -59.8
Per cent of GDP -0.4 -1.0 -1.0 0.8
Gross debt(b) 928.6 982.0 1,051.0
Per cent of GDP 33.4 33.1 34.0 27.2
Net debt(c) 532.3 556.0 616.6
Per cent of GDP 19.2 18.8 19.9 15.1
a) Total is equal to the sum of amounts from 2025\u201326 to 2026\u201327."""


class TreasuryColumnTests(unittest.TestCase):
    def parse(self, aggregates: str) -> forecasts.TreasuryForecasts:
        economic = MYEFO_ECONOMIC_TABLE.replace("2025-26 2026-27 2027-28", "2024-25 2025-26 2026-27")
        return forecasts.treasury_forecasts(economic + "\n" + aggregates)

    def test_stacked_rows_with_total_and_projection_columns(self):
        a = self.parse(BUDGET_STACKED).aggregates
        self.assertEqual({y: v for (k, y), v in a.items() if k == "underlying_cash_balance_pct_gdp"},
                         {"2024-25": -0.4, "2025-26": -1.0, "2026-27": -1.0})
        self.assertEqual({y: v for (k, y), v in a.items() if k == "net_debt_bn"},
                         {"2024-25": 532.3, "2025-26": 556.0, "2026-27": 616.6})

    def test_a_blank_year_cell_does_not_shift_values_into_the_wrong_year(self):
        blank = BUDGET_STACKED.replace("Per cent of GDP 19.2 18.8 19.9 15.1", "Per cent of GDP 18.8 19.9 15.1")
        with self.assertRaisesRegex(ValueError, "wrong column"):
            self.parse(blank)

    def test_more_values_than_columns_raise(self):
        extra = BUDGET_STACKED.replace("Net debt(c) 532.3 556.0 616.6", "Net debt(c) 532.3 556.0 616.6 1.0 2.0 3.0")
        with self.assertRaisesRegex(ValueError, "more than the 5 columns"):
            self.parse(extra)


class TreasuryDocumentDateTests(unittest.TestCase):
    def result(self, published):
        return forecasts.TreasuryForecasts(economic={}, aggregates={}, published=published)

    def test_index_page_date_first_then_cover_day(self):
        index = fixture("treasury_myefo_2026-27_index_excerpt.html")
        self.assertEqual(forecasts.treasury_document_date(index, self.result(None)), "2026-12-11")
        self.assertEqual(forecasts.treasury_document_date("<p>Budget</p>", self.result("2026-05-12")), "2026-05-12")

    def test_no_day_raises(self):
        for published in (None, "2026-12"):
            with self.subTest(published=published):
                with self.assertRaisesRegex(ValueError, "no release date"):
                    forecasts.treasury_document_date("<p>MYEFO</p>", self.result(published))


if __name__ == "__main__":
    unittest.main()
