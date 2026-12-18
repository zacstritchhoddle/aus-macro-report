import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ausmacro import fetch, validate
from ausmacro.registry import Source


def abs_rows(*periods, unit="PCT", key="1"):
    return {"labels": {}, "rows": [{"FREQ": "Q", "MEASURE": key, "TIME_PERIOD": p, "OBS_VALUE": 1.5,
                                    "UNIT_MEASURE": unit, "UNIT_MULT": "0"} for p in periods]}


def rba(**observations):
    return {sid: {"units": "Per cent", "frequency": "Daily", "observations": obs} for sid, obs in observations.items()}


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

    def test_revised_values_pass(self):
        old = rba(A={"2026-01-02": 1.0})
        validate.check("rba_table", {}, rba(A={"2026-01-02": 1.1}), old)


class RunTests(unittest.TestCase):
    def run_with(self, root, content, raw_root=None):
        src = Source(id="t", publisher="P", title="T", kind="rba_table", url="https://example.org/a/t-data.csv?x=1")

        def handler(s, get, f):
            f.get(get, s.url)
            return content

        with mock.patch.object(fetch.registry, "load", return_value={"t": src}), \
                mock.patch.object(fetch, "handler_for", return_value=handler):
            return fetch.run(root=root, get=lambda url, **kw: b"raw bytes", raw_root=raw_root,
                             now=lambda: dt.datetime(2026, 12, 18, 6, tzinfo=dt.timezone.utc))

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


if __name__ == "__main__":
    unittest.main()
