"""The forecast section's leads and notes, on made-up parsed forecasts carrying the notes the publishers print
under their tables (the wording is Treasury's MYEFO 2026-27 Table 1.1 note a) and the caption of the RBA's November
2026 Table 3.1, from tests/fixtures/forecasts)."""
import datetime as dt
import json
import re
import unittest
from pathlib import Path

from ausmacro import data, registry, report

TREASURY_NOTE = ("a) Real GDP and nominal GDP are percentage change on preceding year. Employment, the consumer price "
                 "index and the wage price index are through-the-year growth to the June quarter. The unemployment "
                 "rate is the rate for the June quarter.")
SMP_NOTE = "Percentage change through the four quarters to quarter shown, unless otherwise specified"


def text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def made_up(notes=True, ur_years=("2025-26", "2026-27", "2027-28")) -> data.Data:
    myefo = {
        "economic": [["cpi", "2025-26", 3.9], ["cpi", "2026-27", 3.5], ["cpi", "2027-28", 2.5]]
                    + [["unemployment_rate", y, v] for y, v in zip(("2025-26", "2026-27", "2027-28"), (4.5, 5.0, 5.25))
                       if y in ur_years],
        "labels": {"cpi": "Consumer price index", "unemployment_rate": "Unemployment rate"},
        "outcome_years": ["2025-26"], "release_date": "2026-12-11", "pdf_url": "https://budget.gov.au/myefo.pdf"}
    smp = {"issue": "2026-11", "actual_periods": ["2026-Q2"], "url": "https://www.rba.gov.au/smp",
           "labels": {"cpi": "Consumer Price Index"},
           "values": [["cpi", "2026-Q2", 3.9], ["cpi", "2026-Q4", 4.5], ["cpi", "2028-Q4", 2.4]]}
    if notes:
        myefo["notes"] = [TREASURY_NOTE]
        smp["notes"] = [SMP_NOTE, "(a) Forecasts finalised on 28 October."]
    return data.Data(raw={"treasury_myefo": myefo, "rba_smp": smp}, manifest={}, registry=registry.load())


class BasisTests(unittest.TestCase):
    def test_basis_of_each_row_from_the_notes(self):
        self.assertEqual(report.basis_note("Consumer price index", [TREASURY_NOTE]),
                         "through-the-year growth to the June quarter")
        self.assertEqual(report.basis_note("Unemployment rate", [TREASURY_NOTE]), "the rate for the June quarter")
        self.assertEqual(report.basis_note("Employment", [TREASURY_NOTE]),
                         "through-the-year growth to the June quarter")
        self.assertEqual(report.basis_note("Consumer Price Index", [SMP_NOTE]),
                         "percentage change through the four quarters to quarter shown, unless otherwise specified")
        self.assertIsNone(report.basis_note("Consumer price index", None))


TODAY = dt.date(2026, 12, 27)


class OutlookLeadTests(unittest.TestCase):
    def lead(self, d, today=TODAY):
        return text(report.outlook(d, today).lead)

    def test_the_rba_path_starts_at_the_first_quarter_still_to_come(self):
        d = made_up()
        d.raw["rba_smp"]["values"].insert(2, ["cpi", "2027-Q2", 3.7])
        self.assertIn("The RBA forecasts inflation of 4.5% in the December quarter 2026, easing to 2.4%", self.lead(d))
        self.assertIn("The RBA forecasts inflation of 3.7% in the June quarter 2027, easing to 2.4%",
                      self.lead(d, dt.date(2027, 1, 1)))

    def test_treasury_and_the_rba_are_set_side_by_side_for_the_same_quarter(self):
        # Treasury's 2026-27 figures are for the June quarter 2027, the quarter that year ends in
        d = made_up()
        smp = d.raw["rba_smp"]
        smp["labels"]["unemployment_rate"] = "Unemployment rate (quarterly, %)"
        smp["values"] += [["cpi", "2027-Q2", 3.7], ["unemployment_rate", "2027-Q2", 4.8]]
        self.assertIn("For the June quarter 2027, Treasury forecasts inflation of 3.5% and unemployment of 5%. The RBA "
                      "forecasts 3.7% and 4.8%.", self.lead(d))

    def test_treasury_figures_are_for_the_first_year_that_has_both(self):
        self.assertIn("For the June quarter 2028, Treasury forecasts inflation of 2.5% and unemployment of 5.25%.",
                      self.lead(made_up(ur_years=("2025-26", "2027-28"))))

    def test_notes_are_printed_under_the_tables(self):
        body = text(report.outlook(made_up()).body)
        self.assertIn(TREASURY_NOTE, body)
        self.assertIn(SMP_NOTE, body)
        self.assertNotIn("as published", body)

    def test_without_notes_the_page_says_so(self):
        p = report.outlook(made_up(notes=False))
        self.assertEqual(text(p.body).count("The notes to this table could not be read"), 2)
        # Without the notes what a figure measures is not known, so the lead makes no sentence of it.
        self.assertEqual(p.lead, "")

    def test_with_empty_notes_the_page_says_so(self):
        d = made_up(notes=False)
        d.raw["rba_smp"]["notes"] = []
        self.assertEqual(text(report.outlook(d).body).count("The notes to this table could not be read"), 2)


class StoredNotesTests(unittest.TestCase):
    """The notes to the RBA's November 2026 forecast table as the fetcher stored them on 21 December 2026: the
    subtitle, then footnotes (a) to (i) run together in one string, then the sources line."""

    STORED = json.loads((Path(__file__).parent / "fixtures" / "forecasts" /
                         "rba_smp_2026-11_notes_as_stored.json").read_text(encoding="utf-8"))

    def test_the_cpi_basis_is_the_tables_subtitle_not_a_footnote(self):
        basis = report.basis_note(self.STORED["labels"]["cpi"], self.STORED["notes"])
        self.assertEqual(basis, "percentage change through the four quarters to quarter shown, unless otherwise "
                                "specified")

    def test_a_note_that_names_a_row_only_as_a_deflator_is_not_its_basis(self):
        notes = ["(i) Real Wage Price Index and non-farm average earnings per hour worked are both deflated by "
                 "Consumer Price Index."]
        self.assertIsNone(report.basis_note("Consumer Price Index", notes))
        self.assertEqual(report.basis_note("Real Wage Price Index", notes), "both deflated by Consumer Price Index")

    def test_treasury_notes_still_give_each_rows_basis(self):
        notes = ["a) Real GDP and nominal GDP are percentage change on preceding year. Employment, the consumer "
                 "price index and the wage price index are through-the-year growth to the June quarter. The "
                 "unemployment rate is the rate for the June quarter."]
        self.assertEqual(report.basis_note("Consumer price index", notes),
                         "through-the-year growth to the June quarter")
        self.assertEqual(report.basis_note("Unemployment rate", notes), "the rate for the June quarter")
        self.assertEqual(report.basis_note("Real GDP", notes), "percentage change on preceding year")


if __name__ == "__main__":
    unittest.main()
