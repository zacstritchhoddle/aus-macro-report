"""The monthly cash rate target when the RBA's daily table F1 runs behind the table of decisions, and when F1's last
day in a month is the month's last business day."""
import datetime as dt
import unittest

from ausmacro import data, registry

# [date the change took effect, change, level], as the RBA's table of decisions gives them
CHANGES = [["2026-09-30", 0.25, 4.6], ["2026-11-04", 0.25, 4.85], ["2026-12-09", 0.0, 4.85]]


def cash(changes):
    last = changes[-1]
    return {"changes": [list(c) for c in changes],
            "latest": {"cash_rate_target": last[2], "change": last[1], "effective_date": last[0],
                       "media_release_number": "2027-05", "media_release_url": "https://www.rba.gov.au/x.html"}}


def weekdays(first: str, last: str, level: float) -> dict[str, float]:
    out, day = {}, dt.date.fromisoformat(first)
    while day.isoformat() <= last:
        if day.weekday() < 5:
            out[day.isoformat()] = level
        day += dt.timedelta(days=1)
    return out


def series(changes, observations, published=None):
    f1 = {"title": "Cash Rate Target", "units": "Per cent", "frequency": "Daily", "observations": observations}
    if published:
        f1["publication_date"] = published
    d = data.Data(raw={"rba_cash_rate": cash(changes), "rba_cash_rate_target": {"FIRMMCRTD": f1}}, manifest={},
                  registry=registry.load())
    data._cash_rate(d)
    return d["cash_rate"]


class DecisionAheadOfF1Tests(unittest.TestCase):
    """A raise announced on 9 February 2027, in force from 10 February: the table of decisions has it, F1 does not."""

    RAISE = CHANGES + [["2027-02-10", 0.25, 5.1]]

    def test_f1_to_a_day_before_the_change_in_the_same_month(self):
        s = series(self.RAISE, weekdays("2026-12-01", "2027-02-08", 4.85))
        self.assertEqual(s.values["2027-02"], 5.1)
        self.assertEqual(s.values["2027-01"], 4.85)
        self.assertEqual(s.notes, {"2027-02": "from the table of decisions, in force from 10 February"})

    def test_f1_to_the_month_before_the_change(self):
        # 29 January 2027 is a Friday, the last business day of January
        s = series(self.RAISE, weekdays("2026-12-01", "2027-01-29", 4.85))
        self.assertEqual(s.values["2027-01"], 4.85)
        self.assertEqual(s.values["2027-02"], 5.1)
        self.assertEqual(s.notes, {"2027-02": "from the table of decisions, in force from 10 February"})

    def test_a_cut_after_f1_ends(self):
        s = series(CHANGES + [["2027-02-10", -0.25, 4.6]], weekdays("2026-12-01", "2027-02-08", 4.85))
        self.assertEqual(s.values["2027-02"], 4.6)
        self.assertEqual(s.latest, "2027-02")

    def test_a_hold_after_f1_ends_keeps_f1_and_names_the_table_for_later_months(self):
        s = series(CHANGES + [["2027-02-04", 0.0, 4.85]], weekdays("2026-12-01", "2026-12-17", 4.85))
        self.assertEqual(s.values["2026-12"], 4.85)
        self.assertEqual(s.values["2027-02"], 4.85)
        self.assertEqual(s.notes, {"2026-12": "to 17 December", "2027-01": "from the table of decisions",
                                   "2027-02": "from the table of decisions"})

    def test_a_hold_in_f1s_month_keeps_the_unfinished_month_note(self):
        s = series(CHANGES, weekdays("2026-12-01", "2026-12-08", 4.85))
        self.assertEqual(s.values["2026-12"], 4.85)
        self.assertEqual(s.notes, {"2026-12": "to 8 December"})

    def test_f1_that_already_shows_the_change_is_used_as_is(self):
        obs = weekdays("2026-12-01", "2027-02-09", 4.85) | weekdays("2027-02-10", "2027-02-11", 5.1)
        s = series(self.RAISE, obs)
        self.assertEqual(s.values["2027-02"], 5.1)
        self.assertEqual(s.notes, {"2027-02": "to 11 February"})


class FinishedMonthTests(unittest.TestCase):
    ONE = [["2026-09-30", 0.25, 4.6]]

    def test_month_ending_on_a_weekend_is_finished_on_its_last_friday(self):
        # 31 October 2026 is a Saturday; 30 October a Friday
        self.assertEqual(series(self.ONE, weekdays("2026-10-01", "2026-10-30", 4.6)).notes, {})

    def test_month_short_of_its_last_weekday_is_noted(self):
        self.assertEqual(series(self.ONE, weekdays("2026-10-01", "2026-10-29", 4.6)).notes,
                         {"2026-10": "to 29 October"})

    def test_month_ending_on_a_holiday_is_finished_when_f1_was_published_after_it(self):
        # F1 has no observation on Good Friday, 29 March 2024; published on 2 April it covers all of March
        changes = [["2023-11-08", 0.25, 4.35]]
        obs = weekdays("2024-03-01", "2024-03-28", 4.35)
        self.assertEqual(series(changes, obs, published="2024-04-02").notes, {})
        self.assertEqual(series(changes, obs, published="2024-03-28").notes, {"2024-03": "to 28 March"})


if __name__ == "__main__":
    unittest.main()
