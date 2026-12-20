"""The forecast section's leads and notes, on made-up parsed forecasts carrying the notes the publishers print
under their tables (the wording is Treasury's MYEFO 2026-27 Table 1.1 note a) and the caption of the RBA's November
2026 Table 3.1, from tests/fixtures/forecasts)."""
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


class OutlookLeadTests(unittest.TestCase):
    def test_leads_state_the_basis_from_the_notes_and_no_fixed_word(self):
        lead = text(report.outlook(made_up()).lead)
        self.assertIn("The RBA's November 2026 forecasts for the Consumer Price Index are 4.5% for the December "
                      "quarter 2026 and 2.4% for the December quarter 2028 (percentage change through the four "
                      "quarters to quarter shown, unless otherwise specified).", lead)
        self.assertIn("forecasts the consumer price index at 3.5% (through-the-year growth to the June quarter) and "
                      "the unemployment rate at 5% (the rate for the June quarter) for 2026-27.", lead)
        self.assertNotIn("annual", lead)

    def test_notes_are_printed_under_the_tables(self):
        body = text(report.outlook(made_up()).body)
        self.assertIn(TREASURY_NOTE, body)
        self.assertIn(SMP_NOTE, body)
        self.assertNotIn("as published", body)

    def test_without_notes_the_page_says_so(self):
        p = report.outlook(made_up(notes=False))
        self.assertEqual(text(p.body).count("The notes to this table could not be read"), 2)
        # Without the notes, a forecast's basis is not guessed, and the lead says it is not known rather than
        # leaving a growth rate to read as a level.
        self.assertEqual(text(p.lead).count("(on a basis the notes read here do not state)"), 3)

    def test_with_empty_notes_the_page_says_so(self):
        d = made_up(notes=False)
        d.raw["rba_smp"]["notes"] = []
        self.assertEqual(text(report.outlook(d).body).count("The notes to this table could not be read"), 2)

    def test_each_value_is_paired_with_its_own_year(self):
        # no unemployment forecast for 2026-27: both figures are for the first year that has both
        lead = text(report.outlook(made_up(ur_years=("2025-26", "2027-28"))).lead)
        self.assertIn("the consumer price index at 2.5% (through-the-year growth to the June quarter) and the "
                      "unemployment rate at 5.25% (the rate for the June quarter) for 2027-28", lead)
        # no year with both: each figure names its own year
        d = made_up(ur_years=("2025-26", "2027-28"))
        d.raw["treasury_myefo"]["economic"] = [r for r in d.raw["treasury_myefo"]["economic"]
                                               if not (r[0] == "cpi" and r[1] == "2027-28")]
        lead = text(report.outlook(d).lead)
        self.assertIn("the consumer price index at 3.5% (through-the-year growth to the June quarter) for 2026-27 and "
                      "the unemployment rate at 5.25% (the rate for the June quarter) for 2027-28", lead)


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
