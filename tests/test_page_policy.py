"""The policy section's decision date, statement and real cash rate, and the cash rate series, on small made-up
inputs whose answers are known; and, with the fetched data, the RBA's table of decisions against its table F1."""
import copy
import datetime as dt
import re
import unittest
from html import unescape

from ausmacro import data, quotes, registry, report

HAVE_DATA = (data.DATA_ROOT / "manifest.json").exists()

# The last decisions as the RBA's cash rate page gives them: [date the change took effect, change, level].
CHANGES = [["2026-09-30", 0.25, 4.6], ["2026-11-04", 0.25, 4.85], ["2026-12-09", 0.0, 4.85]]
SCHEDULE = [{"decision_date": d} for d in ("2026-09-29", "2026-11-03", "2026-12-08", "2027-02-09")]


def cash(changes=CHANGES, number="2026-33"):
    last = changes[-1]
    return {"changes": copy.deepcopy(changes),
            "latest": {"cash_rate_target": last[2], "change": last[1], "effective_date": last[0],
                       "media_release_number": number,
                       "media_release_url": f"https://www.rba.gov.au/media-releases/{number[:4]}/mr-{number[2:]}.html"}}


def statement(date="2026-12-08", number="2026-33"):
    return {"date": date, "number": number, "title": "Statement by the Monetary Policy Board: Monetary Policy Decision",
            "url": f"https://www.rba.gov.au/media-releases/{number[:4]}/mr-{number[2:]}.html", "paragraphs": [],
            "sections": [{"heading": None, "paragraphs": [
                "The Board decided to leave the cash rate target unchanged and monetary policy remains restrictive."]}]}


def blank(**raw) -> data.Data:
    return data.Data(raw=raw, manifest={}, registry=registry.load())


class DecisionDateTests(unittest.TestCase):
    def test_statement_on_the_latest_decision_gives_its_date(self):
        d = blank(rba_cash_rate=cash(), rba_statement=statement(), rba_board_schedule=SCHEDULE)
        self.assertEqual(report.decision(d), ("2026-12-08", True))

    def test_without_a_statement_the_date_is_the_scheduled_decision_not_the_effective_date(self):
        d = blank(rba_cash_rate=cash(), rba_board_schedule=SCHEDULE)
        self.assertEqual(report.decision(d), ("2026-12-08", False))

    def test_statement_on_an_earlier_decision_is_not_the_latest(self):
        d = blank(rba_cash_rate=cash(), rba_statement=statement("2026-11-03", "2026-30"), rba_board_schedule=SCHEDULE)
        self.assertEqual(report.decision(d), ("2026-12-08", False))

    def test_the_latest_meeting_before_the_change_took_effect_when_a_row_is_missing(self):
        # the table skips November; the December decision took effect on 9 December, so it was decided on the 8th
        changes = [["2026-09-30", 0.25, 4.6], ["2026-12-09", 0.25, 4.85]]
        d = blank(rba_cash_rate=cash(changes), rba_board_schedule=SCHEDULE)
        self.assertEqual(report.decision(d), ("2026-12-08", False))

    def test_an_unnumbered_statement_counts_only_on_the_meeting_day(self):
        c = cash()
        c["latest"]["media_release_number"] = None
        st = statement("2026-11-03")
        st.pop("number")
        d = blank(rba_cash_rate=c, rba_statement=st, rba_board_schedule=SCHEDULE)
        self.assertEqual(report.decision(d), ("2026-12-08", False))
        d.raw["rba_statement"] = dict(st, date="2026-12-08")
        self.assertEqual(report.decision(d), ("2026-12-08", True))

    def test_unknown_decision_date(self):
        d = blank(rba_cash_rate=cash(), rba_board_schedule=[])
        self.assertEqual(report.decision(d), (None, False))


@unittest.skipUnless(HAVE_DATA, "needs the fetched data in data/")
class PolicyLeadTests(unittest.TestCase):
    """The lead with the table of decisions and the meeting schedule replaced by the made-up ones above, and the
    fetched statement given the made-up date and number; the other sentences come from the fetched data."""

    def policy(self, changes=CHANGES, number="2026-33", st=("2026-12-08", "2026-33")):
        d = data.load()
        d.raw["rba_cash_rate"] = cash(changes, number)
        d.raw["rba_board_schedule"] = SCHEDULE
        if st:
            d.raw["rba_statement"] = dict(d.raw["rba_statement"], date=st[0], number=st[1])
        else:
            d.raw.pop("rba_statement", None)
        return d, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", report.policy(d).lead))

    @staticmethod
    def statement_quotes(d):
        url = d.raw["rba_statement"]["url"]
        return [q.text for qs in quotes.collect(d).values() for q in qs if q.url == url]

    def test_missing_statement_uses_the_decision_date(self):
        _, lead = self.policy(st=None)
        self.assertIn("On 8 December 2026 the RBA left the cash rate target at 4.85%", lead)
        self.assertNotIn("9 December", lead)

    def test_newer_decision_than_the_statement(self):
        d, lead = self.policy(CHANGES + [["2027-02-10", 0.25, 5.1]], "2027-04")
        self.assertIn("On 9 February 2027 the Monetary Policy Board raised the cash rate target to 5.10%", lead)
        self.assertIn("dated 8 December 2026, is not the statement on this decision", lead)
        said = self.statement_quotes(d)
        self.assertTrue(said)
        html = html_text(report.build(d, now=dt.datetime(2027, 2, 12, 9, tzinfo=report.ZONE)))
        for s in said:  # the statement on the earlier decision is not quoted
            self.assertNotIn(s, html)

    def test_current_statement_is_quoted(self):
        d, lead = self.policy()
        self.assertIn("On 8 December 2026 the Monetary Policy Board left the cash rate target at 4.85%", lead)
        html = html_text(report.build(d, now=dt.datetime(2026, 12, 20, 9, tzinfo=report.ZONE)))
        self.assertTrue(any(s in html for s in self.statement_quotes(d)))


def html_text(html: str) -> str:
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", html)))


class RealCashRateTests(unittest.TestCase):
    """Trimmed mean 3.6% in September and 3.8% in October, published on 25 November; the target was 4.60% then and
    rose to 5.10% from 9 December. The page shows 5.10 - 3.8 = 1.30 points, which is wider than the 1.00 points
    (4.60 - 3.6) on the day before the October figure came out. Month-end rates would compare 0.80 (October) with
    1.00 (September) and call it narrower."""

    def setUp(self):
        changes = [["2026-09-30", 0.25, 4.6], ["2026-11-04", 0.0, 4.6], ["2026-12-09", 0.5, 5.1]]
        f1 = {day: (5.1 if day >= "2026-12-09" else 4.6)
              for day in ("2026-09-30", "2026-10-31", "2026-11-24", "2026-11-25", "2026-12-08", "2026-12-09",
                          "2026-12-17")}
        self.d = blank(rba_cash_rate=cash(changes, "2026-34"),
                       rba_cash_rate_target={"FIRMMCRTD": {"title": "Cash Rate Target", "units": "Per cent",
                                                           "frequency": "Daily", "observations": f1}})
        self.d.series["cpi_m_999902"] = data.Series("cpi_m_999902", "Trimmed Mean", {"2026-09": 3.6, "2026-10": 3.8},
                                                    "%", "year-ended % change, seasonally adjusted, monthly",
                                                    "abs_cpi_monthly_sa")
        self.d.series["cash_rate"] = data.Series("cash_rate", "Cash Rate Target",
                                                 {"2026-09": 4.6, "2026-10": 4.6, "2026-11": 4.6, "2026-12": 5.1},
                                                 "%", "per cent, end of month", "rba_cash_rate_target", "pp", 2)
        self.d.releases["abs_cpi_release"] = data.Release(
            "abs_cpi_release", "Consumer Price Index, Australia", "https://www.abs.gov.au/", "2026-10", "October 2026",
            "2026-11-25", "2027-01-06", None, None)

    def test_direction_is_judged_on_the_gap_the_page_shows(self):
        self.assertEqual(report.real_direction(self.d), 1)

    def test_the_earlier_gap_is_dated(self):
        self.assertEqual(report.real_gap_before(self.d)[0], "2026-11-25")
        self.assertAlmostEqual(report.real_gap_before(self.d)[1], 1.0)

    def test_the_target_on_a_day_is_the_f1_value_of_that_day(self):
        self.assertEqual(report.target_on(self.d, "2026-12-09"), 5.1)  # the rise took effect that day
        self.assertEqual(report.target_on(self.d, "2026-12-08"), 4.6)
        self.assertEqual(report.target_on(self.d, "2026-12-12"), 5.1)  # a Saturday: the business day before
        self.assertIsNone(report.target_on(self.d, "2026-09-29"))  # before F1 and before any decision read
        del self.d.raw["rba_cash_rate_target"]  # without F1, the level the decisions in force set
        self.assertEqual(report.target_on(self.d, "2026-12-08"), 4.6)
        self.assertEqual(report.target_on(self.d, "2026-12-09"), 5.1)

    def test_the_earlier_gap_is_read_the_day_before_the_release(self):
        # released the day the rise took effect: the gap before it is 4.60 - 3.6, not 5.10 - 3.6
        self.d.releases["abs_cpi_release"].release_date = "2026-12-09"
        self.assertEqual(report.real_gap_before(self.d)[0], "2026-12-09")
        self.assertAlmostEqual(report.real_gap_before(self.d)[1], 1.0)

    def test_no_direction_when_the_release_read_is_not_the_latest_figure(self):
        self.d.releases["abs_cpi_release"].period = "2026-09"
        self.assertEqual(report.real_direction(self.d), 0)


class CashRateSeriesTests(unittest.TestCase):
    def build(self, f1_days):
        f1 = {"FIRMMCRTD": {"title": "Cash Rate Target", "units": "Per cent", "frequency": "Daily",
                            "observations": {day: 4.85 for day in f1_days}}}
        d = blank(rba_cash_rate=cash(), rba_cash_rate_target=f1)
        data._cash_rate(d)
        return d["cash_rate"]

    def test_runs_to_the_latest_f1_date_and_notes_an_unfinished_month(self):
        s = self.build(["2026-12-31", "2027-01-13", "2027-01-14"])
        self.assertEqual(s.latest, "2027-01")
        self.assertEqual(s.values["2027-01"], 4.85)
        self.assertEqual(s.notes, {"2027-01": "to 14 January"})
        self.assertEqual(s.name, "Cash Rate Target")
        self.assertEqual(s.values["2026-10"], 4.6)  # before F1 begins, the level the decisions set

    def test_a_finished_month_has_no_note(self):
        self.assertEqual(self.build(["2026-12-30", "2026-12-31"]).notes, {})

    def test_months_f1_covers_take_its_last_observation(self):
        f1 = {"FIRMMCRTD": {"title": "Cash Rate Target", "units": "Per cent", "frequency": "Daily",
                            "observations": {"2026-11-30": 4.85, "2026-12-30": 4.85, "2026-12-31": 4.6}}}
        d = blank(rba_cash_rate=cash(), rba_cash_rate_target=f1)
        data._cash_rate(d)
        self.assertEqual(d["cash_rate"].values["2026-12"], 4.6)
        self.assertEqual(d["cash_rate"].source, "rba_cash_rate_target")


@unittest.skipUnless(HAVE_DATA, "needs the fetched data in data/")
class DecisionsAgreeWithF1Tests(unittest.TestCase):
    """RBA table F1 (the cash rate target on each day) and the RBA's table of decisions are separate sources; every
    day F1 covers must show the level the decisions in force that day set, so every change appears in both on the
    same date."""

    def test_every_f1_day_matches_the_decisions(self):
        d = data.load()
        f1 = d.raw["rba_cash_rate_target"]["FIRMMCRTD"]["observations"]
        changes = d.raw["rba_cash_rate"]["changes"]
        self.assertTrue(f1)
        # When the table of decisions could not be read, its last good copy is kept; F1 days after that read may
        # show a decision the kept copy does not have yet, which is a failed read, not a wrong figure.
        entry = d.manifest.get("rba_cash_rate") or {}
        read = (entry.get("last_ok_at") or entry.get("retrieved_at") or "9999")[:10]
        checked = [day for day in f1 if day <= read]
        self.assertTrue(checked)
        for day in checked:
            value = f1[day]
            levels = [lvl for eff, _, lvl in changes if eff <= day]
            self.assertTrue(levels, day)
            self.assertAlmostEqual(value, levels[-1], places=4, msg=day)

    def test_every_change_in_f1_range_is_on_its_date(self):
        d = data.load()
        f1 = d.raw["rba_cash_rate_target"]["FIRMMCRTD"]["observations"]
        days = sorted(f1)
        for eff, change, level in d.raw["rba_cash_rate"]["changes"]:
            if change and days[0] < eff <= days[-1]:
                on = min(x for x in days if x >= eff)
                before = max(x for x in days if x < eff)
                self.assertAlmostEqual(f1[on], level, places=4, msg=eff)
                self.assertAlmostEqual(f1[before], level - change, places=4, msg=eff)


if __name__ == "__main__":
    unittest.main()
