"""Behaviour the December 2026 audit found missing from the fetch step, its shape checks, the publishers' parsers and
the national accounts builder. Inputs are small synthetic responses, or saved excerpts with one thing changed."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from ausmacro import data, fetch, registry, validate

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_json(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class MissingQuarterTests(unittest.TestCase):
    """A quarter the ABS leaves out of its response."""

    def test_annual_growth_reaches_the_latest_quarter_across_a_missing_one(self):
        whole, gap = self.build(), self.build(without="2026-Q1")
        # From 2025-Q2: each annual figure still compares a quarter with the same quarter a year earlier.
        self.assertEqual(gap["gdp_y"].values, {q: whole["gdp_y"].values[q] for q in ("2026-Q2", "2026-Q3")})
        self.assertEqual(gap["gdp_y"].latest, gap["gdp_q"].latest)
        # The quarter after the gap has no quarterly figure, rather than one that spans two quarters.
        self.assertNotIn("2026-Q2", gap["gdp_q"].values)

    def build(self, without=None):
        raw = {sid: fixture_json(f"r2data/{sid}_2025q2_to_2026q3.json")
               for sid in ("abs_national_accounts", "abs_business_investment")}
        rows = raw["abs_national_accounts"]["rows"]
        raw["abs_national_accounts"]["rows"] = [r for r in rows if r["TIME_PERIOD"] != without]
        d = data.Data(raw=raw, manifest={}, registry=registry.load())
        data._national_accounts(d)
        return d


def rba_table(*days, units="USD"):
    return {"FXRUSD": {"units": units, "frequency": "Daily", "observations": {d: 0.65 for d in days}}}


class LostHistoryTests(unittest.TestCase):
    """A table that still reaches the latest period but has lost its early ones."""

    OLD = rba_table("2024-01-02", "2025-06-30", "2026-12-24")

    def test_a_series_that_begins_later_than_before_is_refused(self):
        with self.assertRaisesRegex(validate.SchemaError, "now begins at 2025-06-30, after 2024-01-02"):
            validate.check("rba_table", {"start": "2024-01-01"}, rba_table("2025-06-30", "2026-12-24"), self.OLD)

    def test_history_before_an_edited_start_may_go(self):
        # The start moved from 2024 to 2025, so only the saved 2025 and 2026 observations are still asked for.
        new = rba_table("2025-06-30", "2026-12-24")
        validate.check("rba_table", {"start": "2025-01-01"}, new, self.OLD)
        with self.assertRaisesRegex(validate.SchemaError, "now begins"):
            validate.check("rba_table", {"start": "2025-01-01"}, rba_table("2026-12-24"), self.OLD)


class RestartedExchangeRateFileTests(unittest.TestCase):
    """The RBA starts a new exchange rate file every few years, holding only the days since it began."""

    def fetch_after(self, last_saved, days, index="Index"):
        """The run's result and the saved days, when the file is read again after the RBA restarts it."""
        csv = "\n".join(["Title,A$1=USD,TWI", "Description,AUD/USD Exchange Rate,Trade-weighted Index",
                         "Frequency,Daily,Daily", f"Units,USD,{index}", "Series ID,FXRUSD,FXRTWI",
                         *(f"{dt.date.fromisoformat(d):%d-%b-%Y},0.66,62.0" for d in days)])
        saved = {**rba_table("2024-01-02", last_saved), "FXRTWI": {
            "units": "Index, 2020=100" if "=" in index else "Index", "frequency": "Daily", "observations": {"2024-01-02": 61.0, last_saved: 61.0}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rba_exchange_rates.json"
            path.write_text(json.dumps(saved))
            result = fetch.run(["rba_exchange_rates"], Path(tmp), lambda url, accept: csv.encode())
            after = json.loads(path.read_text())
        return result, {sid: s["observations"] for sid, s in after.items()}

    def test_the_saved_history_is_kept_ahead_of_the_new_file(self):
        result, after = self.fetch_after("2026-12-31", ["2027-01-04", "2027-01-05"])
        self.assertEqual(result["changed"], ["rba_exchange_rates"], result["failed"])
        self.assertEqual(after["FXRUSD"], {"2024-01-02": 0.65, "2026-12-31": 0.65, "2027-01-04": 0.66,
                                           "2027-01-05": 0.66})
        self.assertEqual(sorted(after["FXRTWI"]), sorted(after["FXRUSD"]))

    def test_a_file_that_leaves_a_gap_or_changes_its_index_base_is_refused(self):
        # Levels on two base years cannot be joined, though a whole series moved to a new base is accepted.
        for last_saved, index in (("2026-12-20", "Index"), ("2026-12-31", "Index, 2027=100")):
            with self.subTest(last_saved=last_saved, index=index):
                result, after = self.fetch_after(last_saved, ["2027-01-04"], index)
                self.assertIn("SchemaError", result["failed"].get("rba_exchange_rates", ""))
                self.assertEqual(max(after["FXRUSD"]), last_saved)


class EmptiedReleaseTests(unittest.TestCase):
    """An ABS release page that still opens, but on which one kind of text can no longer be found."""

    SAVED = {"title": "Labour Force, Australia", "reference_period": "November 2026", "period": "2026-11",
             "frequency": "Monthly", "release_date": "2026-12-17", "next_release_date": None,
             "key_statistics": ["Unemployment rate rose to 4.8%."], "commentary": [{"text": "Employment rose."}]}

    def test_key_statistics_read_before_must_still_be_read(self):
        with self.assertRaisesRegex(validate.SchemaError, "no key statistics"):
            validate.check("abs_release", {}, {**self.SAVED, "key_statistics": []}, self.SAVED)

    def test_commentary_read_before_must_still_be_read(self):
        with self.assertRaisesRegex(validate.SchemaError, "no commentary"):
            validate.check("abs_release", {}, {**self.SAVED, "commentary": []}, self.SAVED)
        # Lending Indicators never has any, so an empty list there is not a loss.
        without = {**self.SAVED, "commentary": []}
        validate.check("abs_release", {}, without, without)


if __name__ == "__main__":
    unittest.main()
