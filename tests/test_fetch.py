import contextlib
import copy
import datetime as dt
import io
import os
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from ausmacro import fetch, registry, validate
from ausmacro.registry import Source
from ausmacro.sources import forecasts, pages

PAGES = Path(__file__).parent / "fixtures" / "pages"
FORECASTS = Path(__file__).parent / "fixtures" / "forecasts"
DATA = fetch.DATA_ROOT


def abs_rows(*periods, unit="PCT", key="1"):
    return {"labels": {}, "rows": [{"FREQ": "Q", "MEASURE": key, "TIME_PERIOD": p, "OBS_VALUE": 1.5,
                                    "UNIT_MEASURE": unit, "UNIT_MULT": "0"} for p in periods]}


def rba(**observations):
    return {sid: {"units": "Per cent", "frequency": "Daily", "observations": obs} for sid, obs in observations.items()}


def http_error(code):
    return urllib.error.HTTPError("https://example.org/t", code, "reason", {}, None)


class ValidateTests(unittest.TestCase):
    def test_well_formed_content_passes(self):
        validate.check("abs_data", {"key": "1"}, abs_rows("2026-Q1", "2026-Q2"), abs_rows("2026-Q1"))
        validate.check("rba_table", {}, rba(A={"2026-01-02": 3.6}), None)

    def test_a_requested_code_missing_from_the_response_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "missing"):
            validate.check("abs_data", {"key": "1+2"}, abs_rows("2026-Q1"), None)

    def test_a_period_that_does_not_fit_the_frequency_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "frequency"):
            validate.check("abs_data", {}, abs_rows("2026-03"), None)

    def test_a_value_that_is_not_a_number_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "malformed"):
            validate.check("rba_table", {}, rba(A={"2026-01-02": None}), None)

    def test_a_change_of_unit_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "unit"):
            validate.check("abs_data", {}, abs_rows("2026-Q1", unit="AUD"), abs_rows("2026-Q1"))

    def test_a_series_that_disappears_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "no longer published"):
            validate.check("rba_table", {}, rba(A={"2026-01-02": 1.0}), rba(A={"2026-01-02": 1.0}, B={"2026-01-02": 2.0}))

    def test_a_series_that_ends_earlier_than_before_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "now ends"):
            validate.check("abs_data", {}, abs_rows("2026-Q1"), abs_rows("2026-Q1", "2026-Q2"))

    def test_an_index_given_a_new_base_year_passes(self):
        def index(units, **obs):
            return {"A": {"units": units, "frequency": "Monthly", "observations": obs}}
        old = index("Index, 2024/25=100", **{"2027-03-31": 112.0})
        validate.check("rba_table", {}, index("Index, 2025/26=100", **{"2027-03-31": 101.0, "2027-04-30": 102.0}), old)
        with self.assertRaisesRegex(validate.SchemaError, "unit"):
            validate.check("rba_table", {}, index("Per cent", **{"2027-04-30": 1.0}), old)

    def test_revised_values_pass(self):
        old = rba(A={"2026-01-02": 1.0})
        validate.check("rba_table", {}, rba(A={"2026-01-02": 1.1}), old)


class RunTests(unittest.TestCase):
    def run_with(self, root, content, raw_root=None, hour=6):
        src = Source(id="t", publisher="P", title="T", kind="rba_table", url="https://example.org/a/t-data.csv?x=1")

        def handler(s, get, f):
            f.get(get, s.url)
            if isinstance(content, Exception):
                raise content
            return content

        with mock.patch.object(fetch.registry, "load", return_value={"t": src}), \
                mock.patch.object(fetch, "handler_for", return_value=handler):
            return fetch.run(root=root, get=lambda url, **kw: b"raw bytes", raw_root=raw_root,
                             now=lambda: dt.datetime(2026, 12, 18, hour, tzinfo=dt.timezone.utc))

    def test_content_that_fails_its_check_keeps_the_last_good_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(self.run_with(root, rba(A={"2026-01-02": 1.0}))["changed"], ["t"])
            result = self.run_with(root, rba(A={"2026-01-02": "n/a"}))
            self.assertIn("SchemaError", result["failed"]["t"])
            self.assertEqual(json.loads((root / "t.json").read_text())["A"]["observations"], {"2026-01-02": 1.0})

    def test_raw_responses_of_changed_sources_are_kept_by_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, raw = Path(tmp) / "data", Path(tmp) / "raw"
            self.run_with(root, rba(A={"2026-01-02": 1.0}), raw)
            self.assertEqual((raw / "2026-12-18" / "t" / "1-t-data.csv").read_bytes(), b"raw bytes")

    def test_manifest_records_each_try_the_last_success_and_the_last_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_with(root, rba(A={"2026-01-02": 1.0}), hour=6)
            entry = json.loads((root / "manifest.json").read_text())["t"]
            self.assertEqual((entry["checked_at"], entry["last_ok_at"], entry["last_error"]),
                             ("2026-12-18T06:00:00Z", "2026-12-18T06:00:00Z", None))
            # An unchanged read an hour later is still a success.
            self.assertEqual(self.run_with(root, rba(A={"2026-01-02": 1.0}), hour=7)["unchanged"], ["t"])
            entry = json.loads((root / "manifest.json").read_text())["t"]
            self.assertEqual((entry["checked_at"], entry["last_ok_at"], entry["retrieved_at"]),
                             ("2026-12-18T07:00:00Z", "2026-12-18T07:00:00Z", "2026-12-18T06:00:00Z"))
            # A failed read: when it was tried and why it failed; the last success and the saved content stay.
            error = OSError("could not open https://example.org/a/t-data.csv?token=ghs_" + "a" * 36)
            self.run_with(root, error, hour=8)
            entry = json.loads((root / "manifest.json").read_text())["t"]
            self.assertEqual((entry["checked_at"], entry["last_ok_at"], entry["retrieved_at"]),
                             ("2026-12-18T08:00:00Z", "2026-12-18T07:00:00Z", "2026-12-18T06:00:00Z"))
            self.assertEqual(entry["last_error"], "OSError: could not open https://example.org/a/t-data.csv")
            self.assertEqual(set(entry) >= {"publisher", "title", "reads", "retrieved_at", "content_sha256"}, True)
            # Recovery clears the error.
            self.run_with(root, rba(A={"2026-01-02": 1.0}), hour=9)
            entry = json.loads((root / "manifest.json").read_text())["t"]
            self.assertEqual((entry["last_ok_at"], entry["last_error"]), ("2026-12-18T09:00:00Z", None))

    def outages_after(self, error, days=1):
        """The sources a run treats as a publisher's outage, when a source read once fails with error days later."""
        read = dt.datetime(2026, 12, 23, 2, tzinfo=dt.timezone.utc)
        src = Source(id="t", publisher="P", title="T", kind="rba_table", url="https://example.org/t")
        answers = [rba(A={"2026-01-02": 1.0}), error]

        def handler(s, get, f):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fetch.registry, "load", return_value={"t": src}), \
                mock.patch.object(fetch, "handler_for", return_value=handler):
            fetch.run(root=Path(tmp), get=lambda url, **kw: b"", now=lambda: read)
            result = fetch.run(root=Path(tmp), get=lambda url, **kw: b"", now=lambda: read + dt.timedelta(days=days))
        self.assertIn("t", result["failed"])  # recorded as not read either way, so the page says so
        return result["outages"]

    def test_a_503_from_a_source_read_recently_is_an_outage(self):
        self.assertEqual(self.outages_after(http_error(503)), ["t"])

    def test_a_503_that_outlasts_the_time_allowed_is_not_an_outage(self):
        self.assertEqual(self.outages_after(http_error(503), days=fetch.OUTAGE_DAYS + 1), [])

    def test_any_other_failure_is_not_an_outage(self):
        for error in (http_error(404), http_error(500), ValueError("no Series ID row in the table")):
            with self.subTest(str(error)):
                self.assertEqual(self.outages_after(error), [])

    def strict_run(self, failed, outages):
        result = {"changed": [], "unchanged": [], "failed": dict.fromkeys(failed, "HTTPError: x"), "outages": outages}
        out = io.StringIO()
        with mock.patch.object(fetch, "run", return_value=result), \
                mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            return fetch.main(["--strict"]), out.getvalue()

    def test_a_strict_run_warns_of_outages_and_fails_only_on_other_failures(self):
        code, out = self.strict_run(["a"], ["a"])
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Source not read: a::", out)
        code, out = self.strict_run(["a", "b"], ["a"])
        self.assertEqual(code, 1)
        self.assertIn("::warning title=Source not read: a::", out)
        self.assertIn("::error title=Source not read: b::", out)

    def test_a_source_that_has_never_been_read_is_recorded_as_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_with(root, ValueError("no Series ID row in the table"))
            entry = json.loads((root / "manifest.json").read_text())["t"]
            self.assertEqual(entry, {"publisher": "P", "title": "T", "checked_at": "2026-12-18T06:00:00Z",
                                     "last_ok_at": None, "last_error": "ValueError: no Series ID row in the table"})
            self.assertFalse((root / "t.json").exists())

    def test_check_times_alone_are_not_a_change_to_publish(self):
        before = {"t": {"title": "T", "checked_at": "a", "last_ok_at": "a", "last_error": None, "content_sha256": "x"}}
        later = {"t": {**before["t"], "checked_at": "b", "last_ok_at": "b"}}
        self.assertTrue(fetch.only_check_times_differ(before, later))
        self.assertFalse(fetch.only_check_times_differ(before, {"t": {**later["t"], "last_error": "OSError: x"}}))
        self.assertFalse(fetch.only_check_times_differ(before, {"t": {**later["t"], "content_sha256": "y"}}))
        self.assertFalse(fetch.only_check_times_differ({}, later))

    def test_command_line_compares_a_manifest_apart_from_check_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = {"title": "T", "checked_at": "a", "last_ok_at": "a", "last_error": None}
            (root / "manifest.json").write_text(json.dumps({"t": {**entry, "checked_at": "b"}}))
            old = root / "old.json"
            with mock.patch.object(fetch, "DATA_ROOT", root):
                old.write_text(json.dumps({"t": entry}))
                self.assertEqual(fetch.main(["--only-check-times-changed", str(old)]), 0)
                old.write_text(json.dumps({"t": {**entry, "last_error": "OSError: x"}}))
                self.assertEqual(fetch.main(["--only-check-times-changed", str(old)]), 1)

    def test_a_read_skipped_by_the_http_session_is_recorded(self):
        from ausmacro.sources import http
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_with(root, http.Skipped("www.rba.gov.au timed out 2 times in this run, so it was not read again"))
            entry = json.loads((root / "manifest.json").read_text())["t"]
            self.assertEqual(entry["last_error"],
                             "Skipped: www.rba.gov.au timed out 2 times in this run, so it was not read again")


class ReadOnceTests(unittest.TestCase):
    def test_an_address_is_read_once_per_run_whatever_the_accept_header(self):
        calls = []

        def get(url, accept="*/*"):
            calls.append((url, accept))
            return f"edition {len(calls)}".encode()

        once = fetch._once(get)
        reads = [fetch.Fetched().get(once, "https://example.org/lf") for _ in range(3)]
        self.assertEqual(reads, [b"edition 1"] * 3)
        self.assertEqual(calls, [("https://example.org/lf", "*/*")])
        fetch.Fetched().get(once, "https://example.org/lf", "text/csv")
        self.assertEqual(calls[-1], ("https://example.org/lf", "text/csv"))

    def test_a_failed_address_fails_the_same_way_for_every_source_without_another_read(self):
        calls = []

        def get(url, accept="*/*"):
            calls.append(url)
            raise OSError("connection reset")

        once = fetch._once(get)
        for _ in range(2):
            with self.assertRaisesRegex(OSError, "connection reset"):
                fetch.Fetched().get(once, "https://example.org/lf")
        self.assertEqual(calls, ["https://example.org/lf"])


SDMX_CSV = ("DATAFLOW: Dataflow,MEASURE: Measure,REGION: Region,FREQ: Frequency,TIME_PERIOD: Time Period,"
            "OBS_VALUE,UNIT_MEASURE: Unit of Measure,UNIT_MULT: Unit of Multiplier\n"
            "ABS:T(1.0.0): T,{m}: M,{r}: R,Q: Quarterly,2026-Q3,1.5,PCT: Percent,0: Units\n")


class AbsKeyTests(unittest.TestCase):
    """The codes asked for in a key are looked for in the dimension of their position in the key."""

    def rows(self, measure, region):
        return {"labels": {}, "rows": [{"FREQ": "Q", "MEASURE": measure, "REGION": region, "TIME_PERIOD": "2026-Q3",
                                        "OBS_VALUE": 1.5, "UNIT_MEASURE": "PCT", "UNIT_MULT": "0"}]}

    def test_a_code_present_only_in_another_dimension_fails(self):
        # MEASURE 3 and REGION 1 asked for; the response has MEASURE 1 and REGION 3.
        with self.assertRaisesRegex(validate.SchemaError, "MEASURE codes missing.*3"):
            validate.check("abs_data", {"key": "3.1.Q"}, self.rows("1", "3"), None,
                           dimensions=["MEASURE", "REGION", "FREQ"])
        validate.check("abs_data", {"key": "3.1.Q"}, self.rows("3", "1"), None, dimensions=["MEASURE", "REGION", "FREQ"])

    def test_a_key_with_the_wrong_number_of_parts_fails(self):
        with self.assertRaisesRegex(validate.SchemaError, "2 parts but the response has 3 dimensions"):
            validate.check("abs_data", {"key": "3.1"}, self.rows("3", "1"), None, dimensions=["MEASURE", "REGION", "FREQ"])

    def test_the_fetch_reads_the_dimension_order_from_the_response_header(self):
        src = Source(id="x", publisher="ABS", title="X", kind="abs_data", url="", extra={
            "dataflow": "T", "key": "3.1.Q"})
        swapped = SDMX_CSV.format(m="1", r="3").encode()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch.registry, "load", return_value={"x": src}):
            result = fetch.run(root=Path(tmp), get=lambda url, **kw: swapped)
            self.assertIn("MEASURE codes missing from the response: 3", result["failed"]["x"])
            result = fetch.run(root=Path(tmp), get=lambda url, **kw: SDMX_CSV.format(m="3", r="1").encode())
            self.assertEqual(result["changed"], ["x"])


def release():
    return pages.abs_release((PAGES / "abs_cpi_latest.html").read_text(encoding="utf-8"))


def cash_rate():
    html = (PAGES / "rba_cash_rate.html").read_text(encoding="utf-8")
    return json.loads(fetch.canonical({"changes": pages.cash_rate_changes(html),
                                       "latest": pages.latest_policy_decision(html, "https://www.rba.gov.au/")}))


def smp():
    s = forecasts.smp_forecasts((FORECASTS / "rba_smp_2026-11_outlook_excerpt.html").read_text(encoding="utf-8"))
    return json.loads(fetch.canonical({"url": "u", "issue": s.issue, "actual_periods": list(s.actual_periods),
                                       "labels": s.labels, "values": [[k[0], k[1], v] for k, v in s.values.items()]}))


def treasury(date="2026-12-11"):
    return {"pdf_url": "https://budget.gov.au/x.pdf", "release_date": date, "published": None,
            "outcome_years": ["2025-26"],
            "labels": {"cpi": "Consumer price index", "wpi": "Wage price index", "unemployment_rate": "Unemployment rate"},
            "economic": [["cpi", "2026-27", 3.5], ["wpi", "2026-27", 3.25], ["unemployment_rate", "2026-27", 4.5]],
            "aggregates": [["net_debt_bn", "2026-27", 600.0]], "sentences": ["A sentence."]}


class ShapeCheckTests(unittest.TestCase):
    """Every kind of source is checked before it is saved, and refused when it has gone backwards."""

    def test_every_handler_has_a_check(self):
        self.assertEqual(set(fetch.HANDLERS), set(validate.CHECKS))

    def test_a_kind_with_no_check_is_refused(self):
        with self.assertRaisesRegex(validate.SchemaError, "no shape check"):
            validate.check("rba_page", {}, cash_rate(), None)

    def test_release_page(self):
        old = release()
        self.assertEqual(old["period"], "2026-10")
        validate.check("abs_release", {}, old, old)
        validate.check("abs_release", {}, {**old, "period": "2026-11"}, old)
        with self.assertRaisesRegex(validate.SchemaError, "2019-01 is before the period 2026-10"):
            validate.check("abs_release", {}, {**old, "period": "2019-01"}, old)
        with self.assertRaisesRegex(validate.SchemaError, "before the period"):
            validate.check("abs_release", {}, {**old, "period": "2026-Q2"}, old)
        with self.assertRaisesRegex(validate.SchemaError, "no title"):
            validate.check("abs_release", {}, {**old, "title": ""}, None)
        with self.assertRaisesRegex(validate.SchemaError, "release date"):
            validate.check("abs_release", {}, {**old, "release_date": "25/11/2026"}, None)

    def test_cash_rate_decisions(self):
        old = cash_rate()
        self.assertEqual(len(old["changes"]), 6)
        validate.check("rba_cash_rate", {}, old, old)
        with self.assertRaisesRegex(validate.SchemaError, "2 rows, fewer than the 6"):
            validate.check("rba_cash_rate", {}, {**old, "changes": old["changes"][-2:]}, old)
        ends_earlier = {**old, "changes": old["changes"][:5] + [["2026-11-20", 0.0, 4.85]]}
        with self.assertRaisesRegex(validate.SchemaError, "latest decision 2026-11-20 is older than"):
            validate.check("rba_cash_rate", {}, ends_earlier, old)
        moved_back = {**old, "latest": {**old["latest"], "effective_date": "2026-11-04"}}
        with self.assertRaisesRegex(validate.SchemaError, "latest decision 2026-11-04 is older than"):
            validate.check("rba_cash_rate", {}, moved_back, old)
        with self.assertRaisesRegex(validate.SchemaError, "no rows"):
            validate.check("rba_cash_rate", {}, {**old, "changes": []}, None)

    def test_policy_statement(self):
        old = pages.policy_statement((PAGES / "rba_mr_26_33.html").read_text(encoding="utf-8"))
        self.assertEqual(old["date"], "2026-12-08")
        validate.check("rba_statement", {}, old, old)
        with self.assertRaisesRegex(validate.SchemaError, "statement date 2026-11-04 is older"):
            validate.check("rba_statement", {}, {**old, "date": "2026-11-04"}, old)
        with self.assertRaisesRegex(validate.SchemaError, "no paragraphs"):
            validate.check("rba_statement", {}, {**old, "paragraphs": []}, None)

    def test_board_schedule(self):
        meetings = pages.board_meetings((PAGES / "rba_board_schedule.html").read_text(encoding="utf-8"))
        validate.check("rba_board_schedule", {}, json.loads(fetch.canonical(meetings)), None)
        with self.assertRaisesRegex(validate.SchemaError, "no meetings"):
            validate.check("rba_board_schedule", {}, [], None)

    def test_statement_on_monetary_policy(self):
        old = smp()
        self.assertEqual(old["issue"], "2026-11")
        validate.check("rba_smp", {}, old, old)
        with self.assertRaisesRegex(validate.SchemaError, "issue 2026-08 is older than the issue 2026-11"):
            validate.check("rba_smp", {}, {**old, "issue": "2026-08"}, old)
        lost = sorted(old["labels"])[0]
        fewer = {**old, "labels": {k: v for k, v in old["labels"].items() if k != lost},
                 "values": [v for v in old["values"] if v[0] != lost]}
        with self.assertRaisesRegex(validate.SchemaError, f"rows no longer read.*{lost}"):
            validate.check("rba_smp", {}, fewer, old)
        # The next issue may drop a row (the page reads only CPI), and the issue after it is then read too.
        validate.check("rba_smp", {}, {**fewer, "issue": "2027-02"}, old)
        validate.check("rba_smp", {}, {**old, "issue": "2027-05"}, {**fewer, "issue": "2027-02"})
        no_cpi = {**old, "issue": "2027-02", "labels": {k: v for k, v in old["labels"].items() if k != "cpi"},
                  "values": [v for v in old["values"] if v[0] != "cpi"]}
        with self.assertRaisesRegex(validate.SchemaError, "no cpi row"):
            validate.check("rba_smp", {}, no_cpi, old)
        with self.assertRaisesRegex(validate.SchemaError, "no values"):
            validate.check("rba_smp", {}, {**old, "values": []}, None)

    def test_treasury_document(self):
        old = treasury()
        validate.check("treasury_index", {"sentences": True}, old, old)
        with self.assertRaisesRegex(validate.SchemaError, "document date 2026-05-12 is older"):
            validate.check("treasury_index", {"sentences": True}, treasury("2026-05-12"), old)
        with self.assertRaisesRegex(validate.SchemaError, "rows no longer read.*wpi"):
            validate.check("treasury_index", {}, {**old, "labels": {k: v for k, v in old["labels"].items() if k != "wpi"},
                                                  "economic": [r for r in old["economic"] if r[0] != "wpi"]}, old)
        # A newer document may drop a row the page does not read, but never one it does.
        newer = treasury("2027-05-11")
        validate.check("treasury_index", {}, {**newer, "labels": {k: v for k, v in newer["labels"].items() if k != "wpi"},
                                              "economic": [r for r in newer["economic"] if r[0] != "wpi"],
                                              "aggregates": [["net_debt_pct_gdp", "2027-28", 20.0]]}, old)
        with self.assertRaisesRegex(validate.SchemaError, "no cpi row"):
            validate.check("treasury_index", {}, {**newer, "labels": {"wpi": "Wage price index",
                                                                      "unemployment_rate": "Unemployment rate"},
                                                  "economic": [r for r in newer["economic"] if r[0] != "cpi"]}, old)
        with self.assertRaisesRegex(validate.SchemaError, "no sentences"):
            validate.check("treasury_index", {"sentences": True}, {**old, "sentences": []}, None)
        fewer = {**old, "aggregates": [["net_debt_pct_gdp", "2026-27", 20.0]]}
        with self.assertRaisesRegex(validate.SchemaError, "budget aggregates no longer read: net_debt_bn"):
            validate.check("treasury_index", {}, fewer, old)

    def test_labour_force_confidence_intervals(self):
        old = {"to_period": "November 2026", "confidence_level": 0.95,
               "movements": {"employment": {"change": 17900.0, "lower": -48300.0, "upper": 84100.0},
                             "unemployment_rate": {"change": -0.1, "lower": -0.3, "upper": 0.1}}}
        validate.check("abs_lf_methodology", {}, old, old)
        validate.check("abs_lf_methodology", {}, {**old, "to_period": "December 2026"}, old)
        # A new edition may drop a movement the page does not read, but never the employment movement.
        validate.check("abs_lf_methodology", {}, {**old, "to_period": "December 2026",
                                                  "movements": {"employment": old["movements"]["employment"]}}, old)
        with self.assertRaisesRegex(validate.SchemaError, "employment movement"):
            validate.check("abs_lf_methodology", {}, {**old, "to_period": "December 2026",
                                                      "movements": {"unemployment_rate": old["movements"]
                                                                    ["unemployment_rate"]}}, old)
        with self.assertRaisesRegex(validate.SchemaError, "movements no longer in the table: unemployment_rate"):
            validate.check("abs_lf_methodology", {}, {**old, "movements": {"employment": old["movements"]
                                                                           ["employment"]}}, old)
        with self.assertRaisesRegex(validate.SchemaError, "to_period October 2026 is before November 2026"):
            validate.check("abs_lf_methodology", {}, {**old, "to_period": "October 2026"}, old)
        with self.assertRaisesRegex(validate.SchemaError, "lacks a change or its interval"):
            bad = {"employment": {"change": 1.0, "lower": None, "upper": 2.0}}
            validate.check("abs_lf_methodology", {}, {**old, "movements": bad}, None)

    def test_commodity_prices_release(self):
        old = {"date": "2026-12-18", "title": "Index of Commodity Prices December 2026", "url": "u",
               "paragraphs": ["Preliminary estimates for December indicate that the index decreased."]}
        validate.check("rba_icp_release", {}, old, old)
        with self.assertRaisesRegex(validate.SchemaError, "release date 2026-11-04 is older"):
            validate.check("rba_icp_release", {}, {**old, "date": "2026-11-04"}, old)

    def test_glossary_and_explainer_must_not_be_empty(self):
        with self.assertRaisesRegex(validate.SchemaError, "no glossary entries"):
            validate.check("glossary", {}, {"url": "u", "entries": {}}, None)
        with self.assertRaisesRegex(validate.SchemaError, "no sentences"):
            validate.check("explainer", {}, {"title": "Economic Growth", "sentences": []}, None)
        validate.check("explainer", {}, {"title": "Economic Growth", "sentences": ["It is measured by GDP."]}, None)

    def test_abs_table_must_not_be_empty(self):
        with self.assertRaisesRegex(validate.SchemaError, "no observations"):
            validate.check("abs_table", {}, {"series_id": "A1", "values": {}}, None)


class SavedDataTests(unittest.TestCase):
    """Every source's saved content passes its shape check, with the query it was read with, so the checks do not
    refuse the data the report uses. And on each saved time series, as published, the drift check accepts a normal
    update (an older copy without the latest period, as before the latest release) and refuses one that goes back
    (an older copy that reaches further), so it is not vacuous on the data's real shapes."""

    def saved(self):
        if not (DATA / "manifest.json").exists():
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail("data/ is missing in CI")
            self.skipTest("no fetched data")
        manifest = json.loads((DATA / "manifest.json").read_text())
        for src in registry.load().values():
            path = DATA / f"{src.id}.json"
            if path.exists():
                yield src, json.loads(path.read_text()), manifest.get(src.id, {})

    def test_saved_content_passes_its_check(self):
        for src, content, entry in self.saved():
            with self.subTest(src.id):
                fetch.check_saved(src, content, entry)

    @staticmethod
    def shifted(src, content, drop):
        """A copy of the content with each series' latest observation dropped (drop=True), or with one more
        observation after it (drop=False). None for a kind that is not a time series."""
        def periods(values):
            last = max(values)
            if drop:
                return {p: v for p, v in values.items() if p != last} if len(values) > 1 else dict(values)
            return {**values, "9999" + last[4:]: values[last]}

        out = copy.deepcopy(content)
        if src.kind == "abs_data":
            def ident(r):
                return tuple(sorted((k, v) for k, v in r.items() if k not in validate.NOT_DIMENSIONS))

            last = {}
            for r in out["rows"]:
                last[ident(r)] = max(last.get(ident(r), ""), r["TIME_PERIOD"])
            latest = [r for r in out["rows"] if r["TIME_PERIOD"] == last[ident(r)]]
            if drop:
                out["rows"] = [r for r in out["rows"] if r not in latest]
            else:
                out["rows"] += [{**r, "TIME_PERIOD": "9999" + r["TIME_PERIOD"][4:]} for r in latest]
            return out
        if src.kind == "rba_table":
            for s in out.values():
                s["observations"] = periods(s["observations"])
            return out
        if src.kind == "abs_table":
            out["values"] = periods(out["values"])
            return out
        return None

    def test_the_drift_check_on_saved_series(self):
        checked = 0
        for src, content, entry in self.saved():
            older, newer = self.shifted(src, content, True), self.shifted(src, content, False)
            if older is None:
                continue
            with self.subTest(src.id):
                options = {**src.extra, **(fetch.saved_query(src, entry) or {})}
                kind = fetch.handler_name(src)
                validate.check(kind, options, content, older)
                with self.assertRaisesRegex(validate.SchemaError, "now ends at"):
                    validate.check(kind, options, content, newer)
                checked += 1
        self.assertGreater(checked, 10)

if __name__ == "__main__":
    unittest.main()
