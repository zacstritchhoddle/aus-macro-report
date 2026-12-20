"""The Upcoming section and the notes on source reads and dates, on small made-up inputs with known answers."""
import datetime as dt
import re
import unittest

from ausmacro import data, registry, report

CHANGES = [["2026-11-04", 0.25, 4.85], ["2026-12-09", 0.0, 4.85]]
SCHEDULE = [{"decision_date": d} for d in ("2026-11-03", "2026-12-08", "2027-02-09")]
WEEKDAYS = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]


def text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def made_up(changes=CHANGES) -> data.Data:
    raw = {
        "rba_cash_rate": {"changes": changes, "latest": {"cash_rate_target": changes[-1][2],
                                                          "effective_date": changes[-1][0],
                                                          "media_release_number": "2026-33"}},
        "rba_board_schedule": SCHEDULE,
        "rba_exchange_rates": {"FXRUSD": {"frequency": "Daily", "observations": {k: 0.65 for k in WEEKDAYS}}},
        "rba_cash_rate_target": {"FIRMMCRTD": {"frequency": "Daily", "observations": {k: 4.85 for k in WEEKDAYS}}},
        "rba_credit": {"DGFACH12": {"frequency": "Monthly", "observations": {"2026-10-31": 6.7}}},
    }
    d = data.Data(raw=raw, manifest={}, registry=registry.load())
    d.releases["abs_cpi_release"] = data.Release(
        "abs_cpi_release", "Consumer Price Index, Australia", "https://www.abs.gov.au/cpi", "2026-10", "October 2026",
        "2026-11-25", "2027-01-06", "Consumer Price Index, Australia, November 2026", None)
    d.releases["abs_lf_release"] = data.Release(
        "abs_lf_release", "Labour Force, Australia", "https://www.abs.gov.au/lf", "2026-11", "November 2026",
        "2026-12-17", "2027-01-21", "Labour Force, Australia, December 2026", None)
    return d


class UpcomingTests(unittest.TestCase):
    def test_lead_makes_no_claim_about_what_updates_the_report_first(self):
        lead = text(report.upcoming(made_up(), dt.date(2026, 12, 20)).lead)
        self.assertNotIn("will update this report", lead)
        self.assertIn("The next scheduled release among the ABS publications this report uses is Consumer Price "
                      "Index, Australia, November 2026 on Wednesday 6 January 2027.", lead)
        self.assertIn("decision is due on Tuesday 9 February 2027", lead)

    def test_lead_says_the_daily_tables_change_between_releases(self):
        lead = text(report.upcoming(made_up(), dt.date(2026, 12, 20)).lead)
        self.assertIn("Figures from the RBA's daily tables F1 and F11.1, which have an observation for each business "
                      "day, can change on any business day, and those from its monthly table D1 when each month's "
                      "figure is published, so the page can change before then.", lead)

    def test_a_decision_already_in_the_table_is_not_upcoming_on_its_own_day(self):
        changes = CHANGES[:1] + [["2026-12-09", 0.0, 4.85]]
        body = text(report.upcoming(made_up(changes), dt.date(2026, 12, 8)).body)
        self.assertNotIn("Tuesday 8 December 2026", body)
        self.assertIn("Tuesday 9 February 2027", body)

    def test_a_decision_not_yet_in_the_table_is_still_upcoming_on_its_day(self):
        changes = [["2026-09-30", 0.25, 4.6], ["2026-11-04", 0.25, 4.85]]
        body = text(report.upcoming(made_up(changes), dt.date(2026, 12, 8)).body)
        self.assertIn("Tuesday 8 December 2026", body)


class ReadNoteTests(unittest.TestCase):
    def test_a_failed_read_is_said_in_the_section_and_in_about(self):
        d = made_up()
        d.manifest["rba_exchange_rates"] = {"retrieved_at": "2026-12-17T06:00:00Z", "checked_at": "2026-12-19T14:17:00Z",
                                            "last_ok_at": "2026-12-18T23:17:00Z", "last_error": "HTTP Error 503"}
        notes = report.read_notes(d, ["rba_exchange_rates"], dt.date(2026, 12, 20))
        # times are UTC in the manifest; the page gives Sydney dates (14:17Z on the 19th is the 20th in Sydney)
        self.assertEqual(notes, ["The latest attempt to read RBA, Exchange Rates, daily (Table F11.1), on 20 December "
                                 "2026, failed, so the page uses the copy read on 19 December 2026."])
        about = text(report.about(d, dt.datetime(2026, 12, 20, 9, tzinfo=report.ZONE)).body)
        self.assertIn(notes[0], about)

    def test_a_failed_treasury_read_is_said_in_the_outlook_section(self):
        d = made_up()
        d.raw["treasury_budget"] = {"release_date": "2026-05-12"}
        d.manifest["treasury_budget"] = {"checked_at": "2027-05-12T09:17:00Z", "last_ok_at": "2026-12-18T05:40:00Z",
                                         "last_error": "ValueError"}
        ids = report.outlook(d).ids
        self.assertIn("treasury_budget", ids)
        notes = report.read_notes(d, ids, dt.date(2027, 5, 13))
        self.assertEqual(len(notes), 1)
        self.assertIn("a newer document there may not be shown", notes[0])
        self.assertNotIn("the page uses the copy", notes[0])

    def test_an_overdue_release_is_said(self):
        notes = report.read_notes(made_up(), ["abs_cpi_release"], dt.date(2027, 1, 7))
        self.assertEqual(notes, ["The ABS scheduled Consumer Price Index, Australia, November 2026 for 6 January "
                                 "2027, but the release page read for this page still shows October 2026."])

    def test_a_release_due_today_is_not_overdue(self):
        self.assertEqual(report.read_notes(made_up(), ["abs_cpi_release"], dt.date(2027, 1, 6)), [])

    def test_no_note_when_the_manifest_has_no_status_and_nothing_is_overdue(self):
        d = made_up()
        d.manifest["rba_exchange_rates"] = {"retrieved_at": "2026-12-18T05:31:54Z"}
        self.assertEqual(report.read_notes(d, ["rba_exchange_rates", "abs_cpi_release"], dt.date(2026, 12, 20)), [])

    def test_section_shows_the_note(self):
        d = made_up()
        d.manifest["rba_exchange_rates"] = {"last_error": "timed out"}
        p = report.Panel("x", "X", "X", "<p class=\"lede\">Lead.</p>", "", ids=["rba_exchange_rates"])
        html = report.render(p, report.glossary.Glossary({}), {}, d, None, "", dt.date(2026, 12, 20))
        self.assertIn("The latest attempt to read RBA, Exchange Rates, daily (Table F11.1), failed, so the page uses "
                      "the last copy saved.", text(html))


class AboutDateTests(unittest.TestCase):
    def test_about_gives_the_publisher_date_or_the_sydney_read_date(self):
        d = made_up()
        d.raw["rba_exchange_rates"]["FXRUSD"]["publication_date"] = "2026-12-18"
        d.raw["abs_cpi_release"] = {}
        d.raw["rba_explainer_inflation"] = {"sentences": []}
        d.manifest["rba_explainer_inflation"] = {"retrieved_at": "2026-12-18T14:30:00Z"}
        about = text(report.about(d, dt.datetime(2026, 12, 20, 9, tzinfo=report.ZONE)).body)
        self.assertIn("Exchange Rates, daily (Table F11.1) , published 18 December 2026", about)
        self.assertIn("released 25 November 2026", about)
        self.assertIn(", read on 19 December 2026", about)  # 14:30 UTC on the 18th is the 19th in Sydney
        self.assertNotIn("content last changed", about)

    def test_cross_check_sources_are_listed_apart(self):
        d = made_up()
        d.raw["abs_bop_table4"] = {"values": {}}
        about = report.about(d, dt.datetime(2026, 12, 20, 9, tzinfo=report.ZONE)).body
        main, _, checks = about.partition("Also read")
        self.assertNotIn("Table 4", main)
        self.assertIn("Table 4", checks)


if __name__ == "__main__":
    unittest.main()
