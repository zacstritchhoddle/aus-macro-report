"""The fetch step's handlers and run loop on small synthetic responses: revisions are saved, the newest issue and
every requested day are kept, unit columns survive, and a malformed period is refused."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ausmacro import fetch, registry, validate

sys.path.insert(0, str(Path(__file__).parent))
from test_formats import ABS_CSV, RBA_CSV  # noqa: E402


class FetchTests(unittest.TestCase):
    def run_with(self, root, content):
        src = registry.Source(id="t", publisher="P", title="T", kind="rba_table",
                                       url="https://example.org/t.csv")
        with mock.patch.object(fetch.registry, "load", return_value={"t": src}), \
                mock.patch.object(fetch, "handler_for", return_value=lambda s, g, f: content):
            return fetch.run(root=root, get=lambda url, **kw: b"", now=lambda: dt.datetime(2026, 12, 18,
                                                                                            tzinfo=dt.timezone.utc))

    def rba(self, v):
        return {"A": {"units": "Per cent", "frequency": "Daily", "observations": {"2026-01-02": v}}}

    def test_a_revised_value_is_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_with(root, self.rba(1.0))
            self.assertEqual(self.run_with(root, self.rba(1.1))["changed"], ["t"])
            self.assertEqual(json.loads((root / "t.json").read_text())["A"]["observations"]["2026-01-02"], 1.1)
            self.assertEqual(self.run_with(root, self.rba(1.1))["unchanged"], ["t"])

    def test_newest_smp_issue_from_the_index(self):
        html = ('<a href="/publications/smp/2026/nov/">Nov</a><a href="/publications/smp/2027/feb/">Feb</a>'
                '<a href="/publications/smp/2026/aug/">Aug</a>')
        self.assertEqual(fetch._latest_smp_issue(html, "https://www.rba.gov.au/publications/smp/"),
                         "https://www.rba.gov.au/publications/smp/2027/feb/")

    def test_rba_table_keeps_its_start_date(self):
        src = registry.Source("t", "RBA", "T", "rba_table", "https://example.org/f1.csv",
                              {"series": ["FIRMMCRTD"], "start": "2026-01-02"})
        out = fetch._rba_table(src, lambda url, **kw: RBA_CSV, fetch.Fetched())
        self.assertEqual(list(out["FIRMMCRTD"]["observations"]), ["2026-01-02", "2026-01-13"])

    def test_abs_data_keeps_unit_columns(self):
        src = registry.Source("t", "ABS", "T", "abs_data", "https://example.org", {"dataflow": "LF", "key": "M3"})
        out = fetch._abs_data(src, lambda url, **kw: ABS_CSV, fetch.Fetched())
        self.assertEqual({(r["MEASURE"], r["UNIT_MEASURE"], r["UNIT_MULT"]) for r in out["rows"]},
                         {("M13", "PCT", "0"), ("M3", "NUM", "3")})

    def test_month_13_is_not_a_month(self):
        rows = {"labels": {}, "rows": [{"FREQ": "M", "TIME_PERIOD": "2026-13", "OBS_VALUE": "1"}]}
        with self.assertRaisesRegex(validate.SchemaError, "frequency"):
            validate.check("abs_data", {}, rows, None)


if __name__ == "__main__":
    unittest.main()
