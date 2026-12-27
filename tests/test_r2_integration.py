"""Where the round's separate fixes meet: the forecast table's shaded cells as the fetcher stores them, a source held
back from publishing, a note on the latest period in a verdict's data line, and a Treasury document with no outcome
columns read."""
import datetime as dt
import unittest

from ausmacro import report, validate, verdict
from ausmacro.data import Series
from tests.test_fetch import treasury
from tests.test_page_outlook import made_up, text


class StoredShadingTests(unittest.TestCase):
    def test_a_shaded_cpi_cell_in_a_partly_shaded_column_is_not_a_forecast(self):
        d = made_up()
        smp = d.raw["rba_smp"]
        # As fetch._rba_smp stores them: the column 2026-Q4 is not wholly shaded, so it is not in actual_periods,
        # but its CPI cell is shaded (published), so the lead must start from 2027-Q4.
        smp["actual_periods"] = []
        smp["actual_cells"] = [["cpi", "2026-Q2"], ["cpi", "2026-Q4"]]
        smp["values"].insert(2, ["cpi", "2027-Q4", 3.0])
        lead = text(report.outlook(d, dt.date(2026, 12, 21)).lead)
        self.assertIn("inflation of 3.0% in the December quarter 2027, easing to 2.4% by the December quarter 2028", lead)


class HeldBackNoteTests(unittest.TestCase):
    def test_held_back_content_is_said_to_have_failed_the_checks(self):
        d = made_up()
        d.raw["rba_smp"]["issue"] = "2026-11"
        d.manifest["rba_smp"] = {"checked_at": "2026-12-21T00:17:00Z", "last_ok_at": "2026-12-20T21:25:00Z",
                                 "last_error": "HeldBack: new content was not published because with it the build "
                                               "failed"}
        notes = report.read_notes(d, ["rba_smp"], dt.date(2026, 12, 21))
        self.assertEqual(notes, ["New figures from RBA, Statement on Monetary Policy forecasts failed our checks on 21 "
                                 "December 2026. This page uses the copy read on 21 December 2026."])


class LatestPeriodNoteTests(unittest.TestCase):
    def test_the_data_line_carries_the_latest_periods_note(self):
        s = Series("cash_rate", "Cash Rate Target", {"2027-01": 4.85, "2027-02": 5.10}, "%", "end of month",
                   "rba_cash_rate_target", notes={"2027-02": "from the table of decisions, in force from 10 February"})
        line = verdict.latest_text(s, "level")
        self.assertTrue(line.endswith("(from the table of decisions, in force from 10 February)"), line)


class TreasuryOutcomeTests(unittest.TestCase):
    def test_a_document_with_no_outcome_years_read_is_refused(self):
        with self.assertRaisesRegex(validate.SchemaError, "no outcome years"):
            validate.check("treasury_index", {}, {**treasury(), "outcome_years": []}, None)


if __name__ == "__main__":
    unittest.main()
