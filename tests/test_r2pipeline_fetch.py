"""The fetch step's checks against saved data when a source's query is edited or a response gains an attribute
column, its checks that a glossary or explainer page is the expected document, the page-and-tests gate that holds
back new content which breaks the page, the manifest written with each source, the raw bytes kept for a refused
source, and the Statement on Monetary Policy's fallback from its feed to its index page. Inputs are small synthetic
responses; expected values are written out by hand."""
import copy
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ausmacro import data, fetch, glossary, registry, report, validate
from ausmacro.registry import Source

FORECASTS = Path(__file__).parent / "fixtures" / "forecasts"
NOW = lambda: dt.datetime(2026, 12, 18, 6, tzinfo=dt.timezone.utc)  # noqa: E731


def abs_rows(series, periods=("2026-Q2", "2026-Q3"), extra=None):
    """ABS Data API content: one row per period for each series, a series given as {dimension: code}."""
    rows = [{**codes, "FREQ": "Q", "TIME_PERIOD": p, "OBS_VALUE": 1.5, "UNIT_MEASURE": "PCT", "UNIT_MULT": "0",
             **(extra or {})} for codes in series for p in periods]
    return {"labels": {}, "rows": rows}


DIMS = ["MEASURE", "REGION", "FREQ"]


def rba(**observations):
    return {sid: {"units": "Per cent", "frequency": "Daily", "observations": obs} for sid, obs in observations.items()}


class EditedQueryTests(unittest.TestCase):
    """Saved content is compared with a new response only on the series that the current query still asks for, so
    an edit to a key or series list in config/sources.toml never freezes the source."""

    def test_a_code_added_to_the_key_is_accepted(self):
        old = abs_rows([{"MEASURE": "1", "REGION": "1"}])
        new = abs_rows([{"MEASURE": "1", "REGION": "1"}, {"MEASURE": "2", "REGION": "1"}])
        validate.check("abs_data", {"dataflow": "T", "key": "1+2.1.Q"}, new, old, dimensions=DIMS,
                       saved_options={"dataflow": "T", "key": "1.1.Q"})
        # Without the saved query too (a manifest written before queries were recorded).
        validate.check("abs_data", {"dataflow": "T", "key": "1+2.1.Q"}, new, old, dimensions=DIMS)

    def test_a_region_dropped_from_the_key_is_accepted(self):
        old = abs_rows([{"MEASURE": "1", "REGION": "1"}, {"MEASURE": "1", "REGION": "2"}])
        new = abs_rows([{"MEASURE": "1", "REGION": "1"}])
        validate.check("abs_data", {"key": "1.1.Q"}, new, old, dimensions=DIMS,
                       saved_options={"key": "1.1+2.Q"})

    def test_a_series_the_key_still_asks_for_must_still_be_published(self):
        old = abs_rows([{"MEASURE": "1", "REGION": "1"}, {"MEASURE": "1", "REGION": "2"}])
        new = abs_rows([{"MEASURE": "1", "REGION": "1"}])
        # REGION 2 is still asked for (the key is not edited) but missing: the request check refuses it.
        with self.assertRaisesRegex(validate.SchemaError, "REGION codes missing from the response: 2"):
            validate.check("abs_data", {"key": "1.1+2.Q"}, new, old, dimensions=DIMS)
        # With a wildcard REGION, the drift check is what refuses it.
        with self.assertRaisesRegex(validate.SchemaError, "'REGION': '2'.*no longer published"):
            validate.check("abs_data", {"key": "1..Q"}, new, old, dimensions=DIMS)

    def test_a_series_that_ends_earlier_is_still_refused_after_a_key_edit(self):
        old = abs_rows([{"MEASURE": "1", "REGION": "1"}], periods=("2026-Q2", "2026-Q3"))
        new = abs_rows([{"MEASURE": "1", "REGION": "1"}, {"MEASURE": "2", "REGION": "1"}], periods=("2026-Q2",))
        with self.assertRaisesRegex(validate.SchemaError, "now ends at 2026-Q2, before 2026-Q3"):
            validate.check("abs_data", {"key": "1+2.1.Q"}, new, old, dimensions=DIMS,
                           saved_options={"key": "1.1.Q"})

    def test_another_dataflow_or_structure_of_key_is_not_compared(self):
        old = abs_rows([{"MEASURE": "1", "REGION": "1"}], periods=("2026-Q2", "2026-Q3"))
        new = abs_rows([{"MEASURE": "5", "REGION": "1"}], periods=("2026-Q2",))
        validate.check("abs_data", {"dataflow": "U", "key": "5.1.Q"}, new, old, dimensions=DIMS,
                       saved_options={"dataflow": "T", "key": "1.1.Q"})
        validate.check("abs_data", {"dataflow": "T", "key": "5.1.Q"}, new, old, dimensions=DIMS,
                       saved_options={"dataflow": "T", "key": "1.1.7.Q"})

    def test_an_rba_series_dropped_from_the_list_is_accepted_but_a_listed_one_must_stay(self):
        old = rba(A={"2026-01-02": 1.0}, B={"2026-01-02": 2.0})
        validate.check("rba_table", {"series": ["A"]}, rba(A={"2026-01-02": 1.0}), old)
        with self.assertRaisesRegex(validate.SchemaError, "B is no longer published"):
            validate.check("rba_table", {"series": ["A", "B"]}, rba(A={"2026-01-02": 1.0}), old)
        validate.check("rba_table", {"series_match": "A"}, rba(A={"2026-01-02": 1.0}), old)

    def test_a_workbook_series_id_edit_is_accepted(self):
        old = {"url": "u", "series_id": "A1", "values": {"2026-Q2": 1.0, "2026-Q3": 1.1}}
        new = {"url": "u", "series_id": "B2", "values": {"2026-Q2": 5.0}}
        validate.check("abs_table", {"series_id": "B2"}, new, old)
        with self.assertRaisesRegex(validate.SchemaError, "now ends"):
            validate.check("abs_table", {"series_id": "A1"}, {**new, "series_id": "A1"}, old)


SDMX = ("DATAFLOW: Dataflow,MEASURE: Measure,REGION: Region,FREQ: Frequency,TIME_PERIOD: Time Period,"
        "OBS_VALUE,UNIT_MEASURE: Unit of Measure,UNIT_MULT: Unit of Multiplier{head}\n{body}")
LINE = "ABS:T(1.0.0): T,{m}: M,1: Australia,Q: Quarterly,{p},{v},PCT: Percent,0: Units{tail}\n"


def sdmx(measures, periods=("2026-Q2", "2026-Q3"), attribute=False):
    body = "".join(LINE.format(m=m, p=p, v=1.5, tail=",A: note" if attribute else "") for m in measures for p in periods)
    return SDMX.format(head=",COMMENT_OBS: Comment" if attribute else "", body=body).encode()


class FetchRunQueryTests(unittest.TestCase):
    def run_source(self, root, key, body):
        src = Source(id="x", publisher="ABS", title="X", kind="abs_data", url="", extra={"dataflow": "T", "key": key})
        with mock.patch.object(fetch.registry, "load", return_value={"x": src}):
            return fetch.run(root=root, get=lambda url, **kw: body, now=NOW)

    def test_editing_the_key_does_not_freeze_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(self.run_source(root, "1.1.Q", sdmx(["1"]))["changed"], ["x"])
            entry = json.loads((root / "manifest.json").read_text())["x"]
            self.assertEqual(entry["query"], {"dataflow": "T", "key": "1.1.Q"})
            result = self.run_source(root, "1+2.1.Q", sdmx(["1", "2"]))
            self.assertEqual((result["changed"], result["failed"]), (["x"], {}))
            self.assertEqual({r["MEASURE"] for r in json.loads((root / "x.json").read_text())["rows"]}, {"1", "2"})
            self.assertEqual(json.loads((root / "manifest.json").read_text())["x"]["query"]["key"], "1+2.1.Q")
            # And back again: the code dropped from the key may disappear.
            result = self.run_source(root, "1.1.Q", sdmx(["1"]))
            self.assertEqual((result["changed"], result["failed"]), (["x"], {}))

    def test_the_saved_query_of_an_older_manifest_is_read_from_the_address(self):
        src = Source(id="x", publisher="ABS", title="X", kind="abs_data", url="", extra={"dataflow": "T", "key": "1"})
        entry = {"reads": [{"url": "https://data.api.abs.gov.au/rest/data/ABS,CPI/3.10001+40055.10.50.M?startPeriod=2024-01"}]}
        self.assertEqual(fetch.saved_query(src, entry), {"dataflow": "CPI", "key": "3.10001+40055.10.50.M"})
        self.assertEqual(fetch.saved_query(src, {"query": {"dataflow": "T", "key": "9"}, **entry}),
                         {"dataflow": "T", "key": "9"})
        self.assertIsNone(fetch.saved_query(Source("r", "RBA", "R", "rba_table", "u"), entry))

    def test_saved_content_is_checked_with_the_query_it_was_read_with(self):
        """The saved-data test uses this: a saved file is not held to a code added to the key since it was read,
        so one failed read in the run that edits the key does not stop every source being published."""
        content = abs_rows([{"MEASURE": "1", "REGION": "1"}])
        edited = Source(id="x", publisher="ABS", title="X", kind="abs_data", url="",
                        extra={"dataflow": "T", "key": "1+2.1.Q"})
        fetch.check_saved(edited, content, {"query": {"dataflow": "T", "key": "1.1.Q"}})
        with self.assertRaisesRegex(validate.SchemaError, "missing"):
            fetch.check_saved(edited, content, {"query": {"dataflow": "T", "key": "1+3.1.Q"}})

    def test_a_new_attribute_column_does_not_freeze_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(self.run_source(root, "1.1.Q", sdmx(["1"]))["changed"], ["x"])
            saved = (root / "x.json").read_text()
            for _ in range(2):
                result = self.run_source(root, "1.1.Q", sdmx(["1"], attribute=True))
                self.assertEqual((result["unchanged"], result["failed"]), (["x"], {}))
            self.assertEqual((root / "x.json").read_text(), saved)

    def test_an_attribute_column_in_saved_rows_is_not_part_of_a_series_identity(self):
        old = abs_rows([{"MEASURE": "1", "REGION": "1"}], extra={"COMMENT_OBS": ""})
        new = abs_rows([{"MEASURE": "1", "REGION": "1"}])
        validate.check("abs_data", {"key": "1.1.Q"}, new, old, dimensions=DIMS)


EXPLAINER = Source(id="rba_explainer_growth", publisher="RBA", title="Explainer: Economic Growth", kind="explainer",
                   url="https://www.rba.gov.au/education/resources/explainers/economic-growth.html")
SENTENCES = ["Economic growth is an increase in the production of goods and services over a period of time."]


class ExpectedDocumentTests(unittest.TestCase):
    def test_a_page_not_found_page_is_not_saved_over_an_explainer(self):
        old = {"title": "Economic Growth", "sentences": SENTENCES}
        not_found = {"title": "Page not found",
                     "sentences": ["The page you requested could not be found on the Reserve Bank of Australia website."]}
        with self.assertRaisesRegex(validate.SchemaError, "'Page not found' is not the explainer's"):
            validate.check("explainer", {}, not_found, old, source=EXPLAINER)
        with self.assertRaisesRegex(validate.SchemaError, "not the explainer's"):
            validate.check("explainer", {}, {**not_found, "title": "Explainers"}, None, source=EXPLAINER)

    def test_the_explainer_itself_is_accepted(self):
        old = {"title": "Economic Growth", "sentences": SENTENCES}
        validate.check("explainer", {}, {"title": "Economic Growth", "sentences": SENTENCES[:1] * 2}, old,
                       source=EXPLAINER)
        validate.check("explainer", {}, old, None, source=EXPLAINER)
        # A retitled explainer that keeps the registry title's words is still read.
        validate.check("explainer", {}, {**old, "title": "Economic Growth in Australia"}, old, source=EXPLAINER)

    def test_a_shorter_retitle_of_the_explainer_is_accepted(self):
        tot = Source(id="rba_explainer_tot", publisher="RBA", kind="explainer",
                     title="Explainer: Australia and the Global Economy, Terms of Trade",
                     url="https://www.rba.gov.au/education/resources/explainers/australia-and-the-global-economy.html")
        sentences = ["The terms of trade is the ratio of export prices to import prices.",
                     "A rise in the terms of trade means that a given volume of exports buys more imports."]
        old = {"title": "Australia and the Global Economy \u2013 The Terms of Trade Boom", "sentences": sentences}
        validate.check("explainer", {}, {"title": "The Terms of Trade", "sentences": sentences}, old, source=tot)
        # One word of the old title is enough only when the page keeps the sentences saved before.
        validate.check("explainer", {}, {"title": "Terms", "sentences": sentences}, old, source=tot)
        for title in ("Page not found", "Explainers", "Terms"):
            with self.subTest(title=title), self.assertRaisesRegex(validate.SchemaError, "not the explainer's"):
                validate.check("explainer", {}, {"title": title, "sentences": [
                    "The page you requested could not be found on the Reserve Bank of Australia website."]}, old,
                               source=tot)

    def test_a_glossary_must_hold_every_entry_the_page_quotes_from_it(self):
        src = registry.load()["abs_cpi_glossary"]
        needed = [t.entry for t in glossary.terms() if t.source == src.id]
        self.assertEqual(needed, ["consumer price index (cpi)"])
        entry = {"term": "Consumer price index (CPI)", "definition": "A measure of household inflation."}
        validate.check("glossary", {}, {"url": "u", "entries": {"consumer price index (cpi)": entry}}, None,
                       source=src)
        renamed = {"url": "u", "entries": {"consumer price index": entry}}
        with self.assertRaisesRegex(validate.SchemaError, "no entry 'consumer price index \\(cpi\\)'"):
            validate.check("glossary", {}, renamed, None, source=src)


def two_sources():
    return {sid: Source(id=sid, publisher="P", title=sid.upper(), kind="rba_table", url=f"https://example.org/{sid}")
            for sid in ("a", "b")}


class GateTests(unittest.TestCase):
    """New content is kept only if the page builds and the tests pass with it. The content that breaks them is held
    back, one source at a time, and every other source is still saved."""

    def fetch(self, root, contents, gate, **kw):
        handlers = {sid: (lambda c: lambda s, g, f: (f.get(g, s.url), c)[1])(c) for sid, c in contents.items()}
        with mock.patch.object(fetch.registry, "load", return_value=two_sources()), \
                mock.patch.object(fetch, "handler_for", side_effect=lambda s: handlers[s.id]):
            return fetch.run(root=root, get=lambda url, **k: url.encode(), now=NOW, gate=gate, **kw)

    def test_the_source_that_breaks_the_page_is_held_back_and_the_rest_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = {"a": rba(A={"2026-01-02": 1.0}), "b": rba(B={"2026-01-02": 1.0})}
            self.fetch(root, first, gate=None)
            manifest_before = json.loads((root / "manifest.json").read_text())
            calls = []

            def gate():  # fails whenever b's new value is saved
                calls.append(json.loads((root / "b.json").read_text())["B"]["observations"]["2026-01-03"]
                             if "2026-01-03" in (root / "b.json").read_text() else None)
                return "a test failed: FAILED tests/x.py::T::t" if calls[-1] == 9.0 else None

            new = {"a": rba(A={"2026-01-02": 1.0, "2026-01-03": 2.0}), "b": rba(B={"2026-01-02": 1.0, "2026-01-03": 9.0})}
            result = self.fetch(root, new, gate)
            self.assertEqual(result["changed"], ["a"])
            self.assertEqual(result["failed"], {"b": "HeldBack: new content was not published because with it a "
                                                     "test failed: FAILED tests/x.py::T::t"})
            self.assertEqual(json.loads((root / "a.json").read_text()), new["a"])
            self.assertEqual(json.loads((root / "b.json").read_text()), first["b"])
            m = json.loads((root / "manifest.json").read_text())
            # b's manifest entry describes the content kept: its old hash, reads and last success.
            for k in ("content_sha256", "reads", "retrieved_at", "last_ok_at"):
                self.assertEqual(m["b"][k], manifest_before["b"][k], k)
            self.assertEqual(m["b"]["content_sha256"], hashlib.sha256((root / "b.json").read_bytes()).hexdigest())
            self.assertEqual(m["a"]["content_sha256"], hashlib.sha256((root / "a.json").read_bytes()).hexdigest())
            self.assertEqual(m["b"]["checked_at"], "2026-12-18T06:00:00Z")
            # The page then says the latest read of b failed and that it uses the copy read before.
            self.assertEqual(calls, [9.0, None, None, 9.0])

    def test_several_sources_that_break_the_page_among_many_are_each_held_back(self):
        ids = "abcdefg"
        sources = {sid: Source(id=sid, publisher="P", title=sid, kind="rba_table", url=f"https://example.org/{sid}")
                   for sid in ids}

        def go(root, value, gate):
            with mock.patch.object(fetch.registry, "load", return_value=sources), \
                    mock.patch.object(fetch, "handler_for", return_value=lambda s, g, f: rba(A={"2026-01-02": value})):
                return fetch.run(root=root, get=lambda url, **k: b"", now=NOW, gate=gate)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            go(root, 1.0, None)

            def new(sid):
                return json.loads((root / f"{sid}.json").read_text())["A"]["observations"]["2026-01-02"] == 2.0

            def gate():  # c and f break the page alone; d and e only together
                bad = [sid for sid in "cf" if new(sid)] + (["d+e"] if new("d") and new("e") else [])
                return f"a test failed: {bad}" if bad else None

            result = go(root, 2.0, gate)
            self.assertEqual(result["changed"], ["a", "b", "d", "g"])
            self.assertEqual(sorted(result["failed"]), ["c", "e", "f"])
            self.assertIn("a test failed: ['d+e']", result["failed"]["e"])
            self.assertEqual([sid for sid in ids if new(sid)], ["a", "b", "d", "g"])
            self.assertIsNone(gate())  # what was kept passes together

    def test_a_failure_without_any_new_content_holds_nothing_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fetch(root, {"a": rba(A={"2026-01-02": 1.0}), "b": rba(B={"2026-01-02": 1.0})}, gate=None)
            new = {"a": rba(A={"2026-01-02": 2.0}), "b": rba(B={"2026-01-02": 2.0})}
            result = self.fetch(root, new, gate=lambda: "the page could not be built: NameError: x")
            self.assertEqual((result["changed"], result["failed"]), (["a", "b"], {}))
            self.assertEqual(result["gate"], "the page could not be built: NameError: x")
            self.assertEqual(json.loads((root / "b.json").read_text()), new["b"])

    def test_sources_not_checked_in_time_are_held_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fetch(root, {"a": rba(A={"2026-01-02": 1.0}), "b": rba(B={"2026-01-02": 1.0})}, gate=None)
            gates = iter(["fails", None])  # all new content: fails; none: passes; then the time is up
            ticks = iter([0, 10_000, 10_000, 10_000])
            result = self.fetch(root, {"a": rba(A={"2026-01-02": 2.0}), "b": rba(B={"2026-01-02": 2.0})},
                                gate=lambda: next(gates), gate_seconds=60, clock=lambda: next(ticks))
            self.assertEqual(result["changed"], [])
            self.assertIn("no time left", result["failed"]["a"])
            self.assertEqual(json.loads((root / "a.json").read_text()), rba(A={"2026-01-02": 1.0}))

    @unittest.skipUnless((data.DATA_ROOT / "manifest.json").exists(), "no fetched data")
    def test_a_renamed_glossary_entry_never_reaches_the_page(self):
        """The reviewer's case: the ABS renames the heading the page quotes. The shape check now refuses it; and if a
        check let such content through, the gate, building the real page, holds it back."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            shutil.copytree(data.DATA_ROOT, root)
            sid = "abs_cpi_glossary"
            saved = json.loads((root / f"{sid}.json").read_text())
            renamed = copy.deepcopy(saved)
            renamed["entries"]["consumer price index"] = renamed["entries"].pop("consumer price index (cpi)")

            def gate():
                try:
                    report.build(data.load(root), now=dt.datetime(2026, 12, 21, 9, tzinfo=report.ZONE))
                except Exception as exc:
                    return f"the page could not be built: {type(exc).__name__}: {exc}"
                return None

            def go():
                with mock.patch.object(fetch, "handler_for", return_value=lambda s, g, f: renamed):
                    return fetch.run([sid], root=root, get=lambda url, **k: b"", now=NOW, gate=gate)

            result = go()
            self.assertIn("no entry 'consumer price index (cpi)'", result["failed"][sid])
            with mock.patch.object(fetch.validate, "check"):
                result = go()
            self.assertIn("HeldBack", result["failed"][sid])
            self.assertIn("KeyError", result["failed"][sid])
            self.assertEqual(json.loads((root / f"{sid}.json").read_text()), saved)
            self.assertIsNone(gate())

    def test_the_gate_never_runs_past_the_time_it_is_given(self):
        ok = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        now = [100.0]
        given = []

        def run(cmd, timeout=None, **kw):
            given.append(timeout)
            now[0] += 50
            return ok

        with mock.patch.object(fetch.subprocess, "run", side_effect=run):
            self.assertIsNone(fetch.check_page_and_tests(until=180.0, clock=lambda: now[0]))
            self.assertEqual(given, [80.0, 30.0])  # 80 s left for the build, then 30 s for the tests
            self.assertIn("no time left", fetch.check_page_and_tests(until=now[0], clock=lambda: now[0]))
            self.assertEqual(len(given), 2)  # nothing started without time for it
            self.assertIsNone(fetch.check_page_and_tests())
            self.assertEqual(given[2:], [240, 240])

    def test_a_check_that_runs_out_of_time_holds_back_all_new_content(self):
        """The first check, with every source's new content, fails; the time is up before the check without it
        could run, so nothing is known about the new content: it is all held back, never published unchecked."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fetch(root, {"a": rba(A={"2026-01-02": 1.0}), "b": rba(B={"2026-01-02": 1.0})}, gate=None)
            calls = []
            ticks = iter([0, 0, 10_000, 10_000, 10_000])
            result = self.fetch(root, {"a": rba(A={"2026-01-02": 2.0}), "b": rba(B={"2026-01-02": 2.0})},
                                gate=lambda: calls.append(1) or "took longer", gate_seconds=60,
                                clock=lambda: next(ticks))
            self.assertEqual(calls, [1])
            self.assertEqual((result["changed"], sorted(result["failed"])), ([], ["a", "b"]))
            self.assertNotIn("gate", result)
            self.assertEqual(json.loads((root / "a.json").read_text()), rba(A={"2026-01-02": 1.0}))

    def test_the_gate_names_a_failed_subtest(self):
        fail = subprocess.CompletedProcess([], 1, stdout="..F\nSUBFAILED(release='abs_bop_release', series='current_"
                                                          "account') tests/test_x.py::T::t - AssertionError\n", stderr="")
        ok = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with mock.patch.object(fetch.subprocess, "run", side_effect=[ok, fail]):
            self.assertEqual(fetch.check_page_and_tests(), "a test failed: SUBFAILED(release='abs_bop_release', "
                                                           "series='current_account') tests/test_x.py::T::t - "
                                                           "AssertionError")
        with mock.patch.object(fetch.subprocess, "run", side_effect=[ok, subprocess.TimeoutExpired("pytest", 240)]):
            self.assertEqual(fetch.check_page_and_tests(), "the page build or the tests took longer than 240 s")
        broken = subprocess.CompletedProcess([], 1, stdout="", stderr="Traceback\n  ...\nKeyError: 'cpi'\n")
        with mock.patch.object(fetch.subprocess, "run", side_effect=[broken]):
            self.assertEqual(fetch.check_page_and_tests(), "the page could not be built: KeyError: 'cpi'")


class InterruptedRunTests(unittest.TestCase):
    def test_a_run_stopped_part_way_leaves_each_data_file_with_its_own_manifest_entry(self):
        sources = two_sources()

        def handler(s, g, f):
            if s.id == "b":
                raise KeyboardInterrupt  # the job step is cancelled or times out while b is read
            f.get(g, s.url)
            return rba(A={"2026-01-02": 1.0})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(fetch.registry, "load", return_value=sources), \
                    mock.patch.object(fetch, "handler_for", return_value=handler), \
                    self.assertRaises(KeyboardInterrupt):
                fetch.run(root=root, get=lambda url, **k: b"bytes", now=NOW)
            m = json.loads((root / "manifest.json").read_text())
            self.assertEqual(m["a"]["content_sha256"], hashlib.sha256((root / "a.json").read_bytes()).hexdigest())
            self.assertEqual(m["a"]["reads"], [{"url": "https://example.org/a", "bytes": 5,
                                                "sha256": hashlib.sha256(b"bytes").hexdigest()}])


class RawBytesTests(unittest.TestCase):
    def test_the_bytes_of_a_refused_source_are_kept_under_failed(self):
        src = Source(id="t", publisher="P", title="T", kind="rba_table", url="https://example.org/a/t-data.csv")

        def handler(s, g, f):
            f.get(g, s.url)
            return rba(A={"2026-01-02": "n/a"})

        with tempfile.TemporaryDirectory() as tmp:
            root, raw = Path(tmp) / "data", Path(tmp) / "raw"
            with mock.patch.object(fetch.registry, "load", return_value={"t": src}), \
                    mock.patch.object(fetch, "handler_for", return_value=handler):
                result = fetch.run(root=root, get=lambda url, **k: b"the refused bytes", raw_root=raw, now=NOW)
            self.assertIn("SchemaError", result["failed"]["t"])
            self.assertEqual((raw / "2026-12-18" / "t" / "failed" / "1-t-data.csv").read_bytes(), b"the refused bytes")


class SmpFeedTests(unittest.TestCase):
    """When the feed cannot be read or parsed, the newest issue is found on the index page."""

    def read(self, feed):
        outlook = (FORECASTS / "rba_smp_2026-11_outlook_excerpt.html").read_text(encoding="utf-8")
        index = '<a href="/publications/smp/2026/aug/">Aug</a><a href="/publications/smp/2026/nov/">Nov</a>'
        pages = {"https://www.rba.gov.au/publications/smp/": index.encode(),
                 "https://www.rba.gov.au/publications/smp/2026/nov/outlook.html": outlook.encode()}
        src = registry.load()["rba_smp"]

        def get(url, accept="*/*"):
            if url == src.get("feed"):
                if isinstance(feed, Exception):
                    raise feed
                return feed
            return pages[url]

        return fetch._rba_smp(src, get, fetch.Fetched())

    def test_a_feed_that_fails_or_is_malformed_falls_back_to_the_index(self):
        import urllib.error
        for feed in (urllib.error.HTTPError("https://www.rba.gov.au/rss/rss-cb-smp.xml", 404, "Not Found", {}, None),
                     b"<rss><channel><item><link>", b"<rss><channel></channel></rss>"):
            with self.subTest(feed=repr(feed)[:40]):
                out = self.read(feed)
                self.assertEqual((out["issue"], out["url"]),
                                 ("2026-11", "https://www.rba.gov.au/publications/smp/2026/nov/outlook.html"))


if __name__ == "__main__":
    unittest.main()
