"""Behaviour the December 2026 audit found missing from the fetch step, its shape checks, the publishers' parsers and
the national accounts builder. Inputs are small synthetic responses, or saved excerpts with one thing changed."""
import contextlib
import datetime as dt
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from ausmacro import data, fetch, registry, validate
from ausmacro.sources import forecasts, glossary, http

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name):
    return json.loads(fixture_text(name))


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
        others = {"FXRCR": "CNY", "FXRJY": "JPY", "FXREUR": "EUR", "FXRUKPS": "GBP"}  # read with the two tested here
        more = "," + ",".join(others.values())
        csv = "\n".join([f"Title,A$1=USD,TWI{more}", f"Description,AUD/USD Exchange Rate,Trade-weighted Index{more}",
                         "Frequency" + ",Daily" * 6, f'Units,USD,"{index}"{more}', "Series ID,FXRUSD,FXRTWI," + ",".join(others),
                         *(f"{dt.date.fromisoformat(d):%d-%b-%Y},0.66,62.0" + ",1.0" * 4 for d in days)])
        saved = {**rba_table("2024-01-02", last_saved), "FXRTWI": {
            "units": "Index, 2020=100" if "=" in index else "Index", "frequency": "Daily", "observations": {"2024-01-02": 61.0, last_saved: 61.0}},
                 **{sid: {"units": unit, "frequency": "Daily", "observations": {"2024-01-02": 1.0, last_saved: 1.0}}
                    for sid, unit in others.items()}}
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


class MyefoTakenDownTests(unittest.TestCase):
    """budget.gov.au is replaced at each Budget, and answers a page it no longer has with "Page not found" under
    HTTP 200."""

    def failures_after(self, source, myefo_released, budget_released):
        """The failed sources, and the source's manifest entry, when its page is not found on 2 June 2027."""
        page = fixture_text("forecasts/budget_page_not_found_excerpt.html").encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sid, day in (("treasury_myefo", myefo_released), ("treasury_budget", budget_released)):
                (root / f"{sid}.json").write_text(json.dumps({"release_date": day}))
            (root / "manifest.json").write_text(json.dumps({source: {"last_error": "an earlier failure"}}))
            result = fetch.run([source], root, lambda url, accept: page,
                               now=lambda: dt.datetime(2027, 6, 2, tzinfo=dt.timezone.utc))
            self.assertEqual(json.loads((root / f"{source}.json").read_text())["release_date"],
                             {"treasury_myefo": myefo_released, "treasury_budget": budget_released}[source])
            entry = json.loads((root / "manifest.json").read_text())[source]
        return result, entry

    def test_a_myefo_older_than_the_budget_is_unchanged(self):
        result, entry = self.failures_after("treasury_myefo", "2026-12-11", "2027-05-11")
        self.assertEqual((result["failed"], result["unchanged"]), ({}, ["treasury_myefo"]))
        self.assertEqual((entry["last_ok_at"], entry["last_error"]), ("2027-06-02T00:00:00Z", None))

    def test_any_other_page_not_found_is_a_failure_that_says_so(self):
        for source, budget in (("treasury_myefo", "2026-05-12"), ("treasury_budget", "2027-05-11")):
            with self.subTest(source=source):
                result, entry = self.failures_after(source, "2026-12-11", budget)
                self.assertIn("NotPublished", result["failed"].get(source, ""))
                self.assertIn("NotPublished", entry["last_error"])


class SlowResponseTests(unittest.TestCase):
    """http._open against a server on this machine that sends its body in the pieces given, waiting between them."""

    def read(self, pieces, wait, budget):
        length = sum(len(p) for p in pieces)
        with socket.create_server(("127.0.0.1", 0)) as server:
            def answer():
                conn, _ = server.accept()
                with conn, contextlib.suppress(OSError):  # the reader may hang up first
                    conn.recv(4096)
                    conn.sendall(f"HTTP/1.1 200 OK\r\nContent-Length: {length}\r\n\r\n".encode())
                    for piece in pieces:
                        conn.sendall(piece)
                        time.sleep(wait)
            thread = threading.Thread(target=answer)
            thread.start()
            try:
                return http._open(f"http://127.0.0.1:{server.getsockname()[1]}/", "*/*", 1, budget, time.monotonic)
            finally:
                thread.join()

    def test_a_dripping_response_is_given_up_at_the_time_allowed(self):
        started = time.monotonic()
        with self.assertRaises(http.ReadTimeout):
            self.read([b"x"] * 40, wait=0.03, budget=0.2)
        self.assertLess(time.monotonic() - started, 0.8)  # the whole body takes 1.2 s

    def test_a_long_response_in_uneven_pieces_is_read_whole(self):
        pieces = [b"a" * 100_000, b"b" * 7, b"c" * 100_000]
        self.assertEqual(self.read(pieces, wait=0, budget=5), b"".join(pieces))


class MergedForecastCellsTests(unittest.TestCase):
    """Neighbouring forecasts of 1 and 3/4, which the text of a Treasury table gives as "1 3/4"."""

    def test_a_known_row_with_a_cell_too_few_is_refused_by_name(self):
        text = fixture_text("forecasts/myefo_2026-27_part1_excerpt.txt")
        printed = "Employment 1.1 1 1/4 1 1/4 1 3/4  2 "
        self.assertIn(printed, text)
        with self.assertRaisesRegex(ValueError, "row 'Employment' has 4 values for 5 years"):
            forecasts.treasury_forecasts(text.replace(printed, "Employment 1.1 1 3/4 1 1/4 1 1/2 "))


class DefinitionPunctuationTests(unittest.TestCase):
    """An ABS definition is shown as the ABS's own words, so reading it adds no punctuation the page does not have."""

    def definition(self, body):
        return glossary.abs_headings(f"<h2>Glossary</h2><h4>Term</h4>{body}")["term"]["definition"]

    def test_a_list_item_that_ends_in_a_joining_word_gets_no_second_semicolon(self):
        for word in ("plus", "or", "and"):
            with self.subTest(word=word):
                self.assertEqual(
                    self.definition(f"<p>Defined as:</p><ul><li>dwellings; {word}</li><li>equipment.</li></ul>"),
                    f"Defined as: dwellings; {word} equipment")

    def test_an_inline_tag_leaves_no_space_before_a_colon_or_closing_bracket(self):
        self.assertEqual(self.definition("<p>Classes (see <a>weights</a>) derived as <em>follows</em>: all.</p>"),
                         "Classes (see weights) derived as follows: all.")


if __name__ == "__main__":
    unittest.main()
