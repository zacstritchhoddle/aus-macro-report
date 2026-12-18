"""Tests for the official page parsers. The fixtures in tests/fixtures/pages are fragments cut from pages downloaded
on 18 December 2026, and the expected values are the ones those pages show. Tests named for a changed page alter a
fixture in memory to stand in for a later release."""
import unittest
from pathlib import Path

from ausmacro.sources import pages

FIXTURES = Path(__file__).parent / "fixtures" / "pages"
RBA_CASH_RATE_URL = "https://www.rba.gov.au/statistics/cash-rate/"
ABS_CALENDAR_URL = "https://www.abs.gov.au/release-calendar/future-releases"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class CashRateTests(unittest.TestCase):
    def setUp(self):
        self.html = fixture("rba_cash_rate.html")

    def test_changes_oldest_first_including_unchanged_decisions(self):
        self.assertEqual(pages.cash_rate_changes(self.html), [
            ("1990-11-07", 0.0, 13.0),
            ("1990-12-18", -1.0, 12.0),
            ("2025-12-10", 0.0, 3.6),
            ("2026-09-30", 0.25, 4.6),
            ("2026-11-04", 0.25, 4.85),
            ("2026-12-09", 0.0, 4.85),
        ])

    def test_rows_given_as_ranges_are_left_out(self):
        dates = [d for d, _, _ in pages.cash_rate_changes(self.html)]
        self.assertNotIn("1990-04-04", dates)
        self.assertNotIn("1990-01-23", dates)

    def test_latest_decision(self):
        self.assertEqual(pages.latest_policy_decision(self.html, RBA_CASH_RATE_URL), {
            "effective_date": "2026-12-09",
            "change": 0.0,
            "cash_rate_target": 4.85,
            "media_release_url": "https://www.rba.gov.au/media-releases/2026/mr-26-33.html",
            "media_release_number": "2026-33",
            "minutes_url": None,
        })

    def test_minutes_link_is_read_once_published(self):
        html = self.html.replace('<!--<a aria-label="Minutes', '<a aria-label="Minutes', 1).replace(
            "Minutes</a>-->", "Minutes</a>", 1)
        decision = pages.latest_policy_decision(html, RBA_CASH_RATE_URL)
        self.assertEqual(decision["minutes_url"],
                         "https://www.rba.gov.au/monetary-policy/rba-board-minutes/2026/2026-12-08.html")

    def test_changed_page_with_a_new_decision_row(self):
        new_row = ('<tr>\n<th scope="row">10 Feb 2027</th>\n<td>&minus;0.25</td>\n<td>4.60</td>\n'
                   '<td class="links"><a aria-label="Media Release 2027-04: Statement by the Monetary Policy Board" '
                   'href="/media-releases/2027/mr-27-04.html">Statement</a></td>\n</tr>\n')
        html = self.html.replace("<!-- year 2026 -->", "<!-- year 2027 -->\n" + new_row, 1)
        decision = pages.latest_policy_decision(html, RBA_CASH_RATE_URL)
        self.assertEqual(decision["effective_date"], "2027-02-10")
        self.assertEqual(decision["change"], -0.25)
        self.assertEqual(decision["cash_rate_target"], 4.6)
        self.assertEqual(decision["media_release_url"], "https://www.rba.gov.au/media-releases/2027/mr-27-04.html")
        self.assertEqual(pages.cash_rate_changes(html)[-1], ("2027-02-10", -0.25, 4.6))

    def test_missing_statement_link_is_an_error(self):
        html = self.html.replace("/media-releases/2026/mr-26-33.html", "", 1).replace(
            'aria-label="Media Release 2026-33: Statement by the Monetary Policy Board" href=""', "", 1)
        html = html.replace(">Statement</a>", "></a>", 1)
        with self.assertRaisesRegex(ValueError, "no media release link"):
            pages.latest_policy_decision(html, RBA_CASH_RATE_URL)

    def test_page_without_the_table_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "Effective Date"):
            pages.cash_rate_changes("<html><body><p>Moved</p></body></html>")


class StatementTests(unittest.TestCase):
    def setUp(self):
        self.statement = pages.policy_statement(fixture("rba_mr_26_33.html"))

    def test_heading_details(self):
        self.assertEqual(self.statement["title"], "Statement by the Monetary Policy Board: Monetary Policy Decision")
        self.assertEqual(self.statement["date"], "2026-12-08")
        self.assertEqual(self.statement["number"], "2026-33")
        self.assertEqual(self.statement["url"], "https://www.rba.gov.au/media-releases/2026/mr-26-33.html")

    def test_paragraphs(self):
        paragraphs = self.statement["paragraphs"]
        self.assertEqual(len(paragraphs), 9)
        self.assertEqual(paragraphs[0],
                         "At its meeting today, the Board decided to leave the cash rate target unchanged at 4.85 "
                         "per cent.")
        self.assertEqual(paragraphs[-1], "Today\u2019s policy decision was unanimous.")
        self.assertIn("the top of the 2\u20133 per cent target band in late 2027.", paragraphs[1])
        self.assertTrue(paragraphs[3].startswith("There continue to be heightened uncertainties"))

    def test_sections(self):
        self.assertEqual([(s["heading"], len(s["paragraphs"])) for s in self.statement["sections"]],
                         [(None, 4), ("Decision", 5)])
        self.assertTrue(self.statement["sections"][1]["paragraphs"][0].startswith("Since the previous meeting"))

    def test_related_links_and_contact_details_are_left_out(self):
        text = " ".join(self.statement["paragraphs"])
        for unwanted in ("Media Conference", "Governor Michele Bullock addresses", "Enquiries",
                         "Communications Department", "9551"):
            self.assertNotIn(unwanted, text)

    def test_footnotes_are_left_out(self):
        html = fixture("rba_mr_26_33.html").replace(
            "unchanged at 4.85 per cent.",
            'unchanged at 4.85 per cent.<sup><a href="#fn1">[1]</a></sup>', 1).replace(
            "decision was unanimous.\n</p>",
            'decision was unanimous.\n</p>\n<div class="footnotes"><ol><li id="fn1">A footnote.</li></ol></div>', 1)
        self.assertIn('class="footnotes"', html)
        statement = pages.policy_statement(html)
        self.assertEqual(statement["paragraphs"][0],
                         "At its meeting today, the Board decided to leave the cash rate target unchanged at 4.85 "
                         "per cent.")
        self.assertNotIn("A footnote.", statement["paragraphs"])
        self.assertEqual(len(statement["paragraphs"]), 9)

    def test_page_without_a_body_is_an_error(self):
        html = fixture("rba_mr_26_33.html").replace("rss-mr-content", "other").replace('itemprop="text"', "")
        with self.assertRaisesRegex(ValueError, "no statement body"):
            pages.policy_statement(html)


class BoardMeetingTests(unittest.TestCase):
    def setUp(self):
        self.meetings = pages.board_meetings(fixture("rba_board_schedule.html"))

    def test_every_year_shown(self):
        self.assertEqual(len(self.meetings), 16)
        self.assertEqual(sorted({m["year"] for m in self.meetings}), [2026, 2028])
        self.assertEqual([m["start_date"] for m in self.meetings], sorted(m["start_date"] for m in self.meetings))

    def test_meeting_dates(self):
        self.assertEqual(self.meetings[0], {"year": 2026, "label": "2\u20133 February", "start_date": "2026-02-02",
                                            "end_date": "2026-02-03", "decision_date": "2026-02-03"})
        december = next(m for m in self.meetings if m["start_date"] == "2026-12-07")
        self.assertEqual(december["decision_date"], "2026-12-08")
        self.assertEqual([m["decision_date"] for m in self.meetings if m["year"] == 2028], [
            "2028-02-08", "2028-03-28", "2028-05-02", "2028-06-20", "2028-08-01", "2028-09-19", "2028-11-07",
            "2028-12-12"])

    def test_meeting_across_two_months(self):
        meeting = next(m for m in self.meetings if m["label"] == "31 July\u20131 August")
        self.assertEqual((meeting["start_date"], meeting["end_date"]), ("2028-07-31", "2028-08-01"))

    def test_decision_date_matches_the_statement_for_that_meeting(self):
        statement = pages.policy_statement(fixture("rba_mr_26_33.html"))
        self.assertIn(statement["date"], [m["decision_date"] for m in self.meetings])

    def test_page_without_a_schedule_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "meeting schedule"):
            pages.board_meetings(fixture("rba_cash_rate.html"))


class ReleaseScheduleTests(unittest.TestCase):
    def setUp(self):
        self.releases = pages.rba_minutes_dates(fixture("rba_schedules.html"))

    def test_minutes_dates(self):
        minutes = [r for r in self.releases if r["title"].startswith("Minutes")]
        self.assertEqual([(r["title"], r["date"], r["time"]) for r in minutes], [
            ("Minutes of Monetary Policy Meeting", "2026-12-22", "11.30 am"),
            ("Minutes of Monetary Policy Meeting", "2027-02-23", "11.30 am"),
        ])
        self.assertEqual(minutes[0]["href"], "/monetary-policy/rba-board-minutes/")

    def test_statistical_releases(self):
        aggregates = [r["date"] for r in self.releases if r["title"] == "Financial Aggregates"]
        self.assertEqual(aggregates, ["2026-12-21", "2027-01-29", "2027-02-26", "2027-03-31"])
        commodity = [r["date"] for r in self.releases if r["title"] == "Index of Commodity Prices"]
        self.assertEqual(commodity, ["2026-12-18", "2027-02-01", "2027-03-01"])

    def test_cells_without_a_date_are_left_out(self):
        self.assertFalse([r for r in self.releases if "Statement on Monetary Policy" in r["title"]])
        self.assertEqual([r["date"] for r in self.releases if r["title"] == "Chart Pack"],
                         ["2027-02-10", "2027-03-24"])

    def test_this_week_table(self):
        week = [(r["title"], r["date"], r["time"]) for r in self.releases if r["table"] == "this_week"]
        self.assertEqual(week, [
            ("Foreign Exchange Transactions and Holdings of Official Reserve Assets - A4", "2026-12-17", "11.30 am"),
            ("RBA Balance Sheet - A1", "2026-12-18", "4.30 pm"),
        ])

    def test_changed_page_with_a_week_across_the_new_year(self):
        html = fixture("rba_schedules.html").replace("Week commencing 14 December 2026",
                                                     "Week commencing 28 December 2026")
        html = html.replace("Thursday, 17 Dec", "Thursday, 31 Dec").replace("Friday, 18 Dec", "Friday, 1 Jan")
        week = [r["date"] for r in pages.rba_minutes_dates(html) if r["table"] == "this_week"]
        self.assertEqual(week, ["2026-12-31", "2027-01-01"])

    def test_redirect_page_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "month columns"):
            pages.rba_minutes_dates(fixture("rba_release_schedule.html"))


class AbsCalendarTests(unittest.TestCase):
    def test_listed_release(self):
        self.assertEqual(pages.abs_calendar(fixture("abs_calendar.html"), ABS_CALENDAR_URL), [{
            "date": "2026-12-23",
            "time": "11:30am AEDT",
            "datetime_utc": "2026-12-23T00:30:00Z",
            "title": "Microdata: Longitudinal Labour Force",
            "reference_period": "Australia",
            "description": "New in DataLab: Labour force microdata, 1982 to Nov 2026",
            "status": "Updated information",
            "url": None,
        }])

    def test_changed_page_with_a_linked_release(self):
        html = fixture("abs_calendar.html")
        row_start = html.index('<div class="exportable-element-wrapper views-row">')
        row_end = html.index('<div class="rs-product-link-latest"></div></div></div>') + len(
            '<div class="rs-product-link-latest"></div></div></div>')
        row = html[row_start:row_end]
        linked = (row.replace("2026-12-23T00:30:00Z", "2027-01-06T00:30:00Z")
                  .replace("Wednesday 23 December 2026", "Wednesday 6 January 2027")
                  .replace(" | <strong>Updated information</strong>", "")
                  .replace("Microdata: Longitudinal Labour Force", "Consumer Price Index, Australia")
                  .replace(">Australia</span>", ">November 2026</span>")
                  .replace('<div class="rs-product-link-latest"></div>',
                           '<div class="rs-product-link-latest"><a href="/statistics/economy/price-indexes-and-'
                           'inflation/consumer-price-index-australia/latest-release">Latest release</a></div>'))
        releases = pages.abs_calendar(html[:row_end] + linked + html[row_end:], ABS_CALENDAR_URL)
        self.assertEqual(len(releases), 2)
        self.assertEqual(releases[1]["date"], "2027-01-06")
        self.assertEqual(releases[1]["reference_period"], "November 2026")
        self.assertIsNone(releases[1]["status"])
        self.assertEqual(releases[1]["url"], "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/"
                                             "consumer-price-index-australia/latest-release")

    def test_empty_month_returns_no_releases(self):
        html = '<div class="view view-release-calendar"><div class="view-empty">No releases</div></div>'
        self.assertEqual(pages.abs_calendar(html, ABS_CALENDAR_URL), [])

    def test_page_without_a_calendar_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "release calendar"):
            pages.abs_calendar(fixture("abs_cpi_latest.html"), ABS_CALENDAR_URL)


class AbsReleaseTests(unittest.TestCase):
    def test_monthly_release(self):
        release = pages.abs_release(fixture("abs_cpi_latest.html"))
        release.pop("key_statistics")
        release.pop("commentary")
        self.assertEqual(release, {
            "title": "Consumer Price Index, Australia",
            "reference_period": "October 2026",
            "reference_period_text": "October 2026",
            "period": "2026-10",
            "frequency": "monthly",
            "release_date": "2026-11-25",
            "next_release_date": "2027-01-06",
            "next_release_title": "Consumer Price Index, Australia, November 2026",
            "url": "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/consumer-price-index-"
                   "australia/latest-release",
        })

    def test_key_statistics_and_commentary(self):
        page = (
            '<div class="field-key-statistics"><h2>Key statistics</h2><div class="text-formatted">'
            '<p><span>In trend terms, in May 2026:</span></p><ul><li>the unemployment rate remained at 4.1%.</li>'
            '<li>employment rose 0.2%.</li></ul><p>Hours worked fell 0.1%.</p></div></div>'
            '<div class="abs-section"><h2>Main features</h2><div class="abs-text-paragraph"><h3>Employment rose</h3>'
            '<div class="text-formatted"><p>Employment rose by 20,000 people.</p><p>Second paragraph.</p></div></div></div>'
            '<div class="abs-section"><h2>Survey impacts and changes</h2><div class="abs-text-paragraph"><h3>Notice</h3>'
            '<div class="text-formatted"><p>A survey notice.</p></div></div></div>'
            '<div class="abs-section"><h2>Data downloads</h2><div class="abs-text-paragraph"><h3>Tables</h3>'
            '<div class="text-formatted"><p>Table 1.</p></div></div></div>'
        )
        root = pages._parse(page)
        self.assertEqual(pages.abs_key_statistics(root), [
            "In trend terms, in May 2026: the unemployment rate remained at 4.1%.",
            "In trend terms, in May 2026: employment rose 0.2%.",
            "Hours worked fell 0.1%.",
        ])
        self.assertEqual(pages.abs_commentary(root), [
            {"section": "Main features", "heading": "Employment rose", "text": "Employment rose by 20,000 people."},
        ])

    def test_labour_force(self):
        release = pages.abs_release(fixture("abs_lf_latest.html"))
        self.assertEqual((release["title"], release["period"], release["release_date"], release["next_release_date"]),
                         ("Labour Force, Australia", "2026-11", "2026-12-17", "2027-01-21"))

    def test_quarter_named_by_its_last_month(self):
        release = pages.abs_release(fixture("abs_na_latest.html"))
        self.assertEqual(release["title"], "Australian National Accounts: National Income, Expenditure and Product")
        self.assertEqual(release["reference_period_text"], "September 2026")
        self.assertEqual(release["reference_period"], "September quarter 2026")
        self.assertEqual(release["period"], "2026-Q3")
        self.assertEqual(release["frequency"], "quarterly")
        self.assertEqual((release["release_date"], release["next_release_date"]), ("2026-12-02", "2027-03-03"))
        wpi = pages.abs_release(fixture("abs_wpi_latest.html"))
        self.assertEqual((wpi["period"], wpi["release_date"], wpi["next_release_date"]),
                         ("2026-Q3", "2026-11-18", "2027-02-23"))

    def test_quarter_named_as_a_quarter(self):
        release = pages.abs_release(fixture("abs_lending_latest.html"))
        self.assertEqual(release["reference_period_text"], "September Quarter 2026")
        self.assertEqual(release["reference_period"], "September quarter 2026")
        self.assertEqual(release["period"], "2026-Q3")
        self.assertEqual((release["release_date"], release["next_release_date"]), ("2026-11-11", "2027-02-10"))
        self.assertEqual(release["url"], "https://www.abs.gov.au/statistics/economy/finance/lending-indicators/"
                                         "latest-release")

    def test_changed_page_without_future_releases(self):
        html = fixture("abs_cpi_latest.html").replace("future-release", "withdrawn")
        release = pages.abs_release(html)
        self.assertIsNone(release["next_release_date"])
        self.assertEqual(release["period"], "2026-10")

    def test_page_without_a_reference_period_is_an_error(self):
        html = fixture("abs_cpi_latest.html").replace(">Reference period<", "><")
        with self.assertRaisesRegex(ValueError, "reference period"):
            pages.abs_release(html)


class LabourForceReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.reliability = pages.lf_sampling_error(fixture("abs_lf_methodology.html"))

    def test_confidence_intervals(self):
        self.assertEqual(self.reliability["confidence_level"], 0.95)
        self.assertEqual((self.reliability["from_period"], self.reliability["to_period"]),
                         ("September 2026", "October 2026"))
        self.assertEqual(self.reliability["movements"], {
            "employment": {"label": "Total Employment", "change": -43500.0, "lower": -109500.0, "upper": 22500.0,
                           "unit": "persons"},
            "unemployment": {"label": "Total Unemployment", "change": 17800.0, "lower": -19600.0, "upper": 55200.0,
                             "unit": "persons"},
            "unemployment_rate": {"label": "Unemployment rate", "change": 0.1, "lower": -0.1, "upper": 0.3,
                                  "unit": "percentage points"},
            "participation_rate": {"label": "Participation rate", "change": -0.2, "lower": -0.4, "upper": 0.0,
                                   "unit": "percentage points"},
        })

    def test_page_details(self):
        self.assertEqual(self.reliability["caption"], "Table 1: Confidence intervals for seasonally adjusted "
                                                      "movements between September 2026 and October 2026")
        self.assertEqual(self.reliability["basis"], "Table 1 shows the movements in seasonally adjusted series, and "
                                                    "the corresponding confidence intervals for these movements. These "
                                                    "confidence intervals are calculated based off a typical month.")
        self.assertEqual(self.reliability["reference_period"], "October 2026")
        self.assertEqual(self.reliability["url"],
                         "https://www.abs.gov.au/methodologies/labour-force-australia-methodology/oct-2026")
        self.assertEqual(self.reliability["standard_errors_file"],
                         "https://www.abs.gov.au/methodologies/labour-force-australia-methodology/oct-2026/"
                         "Standard%20errors_October_2026.xlsx")

    def test_page_without_the_table_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "confidence interval"):
            pages.lf_sampling_error(fixture("abs_lf_latest.html"))

    def test_table_without_employment_is_an_error(self):
        html = fixture("abs_lf_methodology.html").replace("Total Employment", "Total hours")
        with self.assertRaisesRegex(ValueError, "employment"):
            pages.lf_sampling_error(html)


if __name__ == "__main__":
    unittest.main()
