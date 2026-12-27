"""What the page and the workflow do while a publisher is offline and when it returns, and the date the masthead gives
the data. Small made-up inputs with known answers."""
import datetime as dt
import json
import re
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from ausmacro import data, fetch, report
from ausmacro.data import Series
from ausmacro.registry import Source
from tests.test_page_upcoming import made_up, text
from tests.test_r2pipeline_ci import HAVE_TOOLS, ROOT, bash, python_on_path, step_script

OFFLINE = {"checked_at": "2026-12-23T17:16:50Z", "last_ok_at": "2026-12-23T02:20:15Z",
           "last_error": "HTTPError: HTTP Error 503: Service Temporarily Unavailable"}
TODAY = dt.date(2026, 12, 24)
HAVE_DATA = (fetch.DATA_ROOT / "manifest.json").exists()


class OfflineNoteTests(unittest.TestCase):
    def test_a_publisher_that_is_offline_is_said_once_in_plain_words(self):
        d = made_up()
        for sid in ("abs_labour_force", "abs_wpi"):
            d.raw[sid], d.manifest[sid] = {}, dict(OFFLINE)
        self.assertEqual(report.offline_notes(d), [
            "The ABS's online services were offline on 24 December 2026. Anything released since 23 December 2026 may "
            "be missing here."])
        self.assertEqual(report.read_notes(d, ["abs_labour_force", "abs_wpi"], TODAY), [])

    def test_a_publisher_with_a_source_that_was_read_is_only_partly_offline(self):
        d = made_up()
        d.manifest["rba_exchange_rates"] = dict(OFFLINE)
        self.assertTrue(report.offline_notes(d)[0].startswith("The RBA's online services"))  # the rest have no record
        d.manifest["rba_credit"] = dict(OFFLINE, last_error=None)
        self.assertTrue(report.offline_notes(d)[0].startswith("Some of the RBA's online services"))

    @unittest.skipUnless(HAVE_DATA, "needs fetched data")
    def test_every_section_that_prints_a_figure_from_a_failed_source_says_so(self):
        d = data.load()
        for e in d.manifest.values():
            e["last_error"] = None
        shown = {"summary": "abs_cpi_monthly", "compare": "abs_labour_force", "external": "abs_national_accounts",
                 "policy": "abs_cpi_monthly_sa", "inflation": "rba_statement"}
        for sid in shown.values():
            d.manifest[sid]["last_error"] = "ValueError: x"
        page = report.build(d, dt.datetime(2026, 12, 24, 9, tzinfo=report.ZONE))
        for panel, sid in shown.items():
            with self.subTest(panel=panel):
                html = re.search(rf'<section class="panel" id="{panel}".*?(?=<section class="panel"|</main>|<footer)',
                                 page, re.S).group(0)
                notes = " ".join(re.findall(r'<p class="readnote">(.*?)</p>', html))
                self.assertIn(report.esc(d.short(sid)), notes)


class RecoveryTests(unittest.TestCase):
    def test_figures_released_during_an_outage_are_read_and_the_notice_goes_when_the_service_returns(self):
        src = Source(id="rba_exchange_rates", publisher="RBA", title="T", kind="rba_table", url="https://example.org/t")
        down = urllib.error.HTTPError(src.url, 503, "Service Temporarily Unavailable", {}, None)
        table = lambda **obs: {"A": {"units": "Per cent", "frequency": "Daily", "observations": obs}}
        before = table(**{"2026-12-22": 1.0})
        after = table(**{"2026-12-22": 1.0, "2027-01-04": 2.0})
        answers = [before, down, down, after]

        def handler(s, get, f):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fetch.registry, "load", return_value={src.id: src}), \
                mock.patch.object(fetch, "handler_for", return_value=handler):
            root, noted, results = Path(tmp), [], []
            for day in ((2026, 12, 23), (2026, 12, 24), (2027, 1, 3), (2027, 1, 4)):
                results.append(fetch.run(root=root, get=lambda url, **kw: b"",
                                         now=lambda: dt.datetime(*day, 2, tzinfo=dt.timezone.utc)))
                d = made_up()
                d.manifest = json.loads((root / "manifest.json").read_text())
                noted.append(bool(report.offline_notes(d)))
            saved = json.loads((root / f"{src.id}.json").read_text())
        self.assertEqual([r["outages"] for r in results], [[], [src.id], [src.id], []])
        self.assertEqual(noted, [False, True, True, False])
        self.assertEqual((results[-1]["changed"], results[-1]["failed"]), ([src.id], {}))
        self.assertEqual(saved, after)


@unittest.skipUnless(HAVE_TOOLS, "needs bash and git")
class ReportFailedSourcesStepTests(unittest.TestCase):
    def test_the_last_step_fails_the_run_without_calling_an_outage_an_error(self):
        # The fetch step has already annotated each source: a warning for an outage, an error for anything else.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "data").mkdir()
            (tmp / "data" / "manifest.json").write_text(json.dumps(
                {"abs_wpi": OFFLINE, "rba_credit": {"last_error": "KeyError: x"}}))
            p = bash(step_script("Report failed sources"), tmp, python_on_path(tmp))
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("abs_wpi", p.stdout)


class MastheadDateTests(unittest.TestCase):
    def test_the_date_covers_the_rba_tables_and_treasury_documents(self):
        d = made_up()
        self.assertEqual(report.latest_release(d), "2026-12-17")
        d.raw["treasury_myefo"] = {"release_date": "2026-12-18"}
        self.assertEqual(report.latest_release(d), "2026-12-18")
        d.raw["rba_exchange_rates"]["FXRUSD"]["publication_date"] = "2026-12-23"
        self.assertEqual(report.latest_release(d), "2026-12-23")

    def test_a_release_whose_figures_could_not_be_read_does_not_count(self):
        # The release page has moved to November, while the figures, from a service that is offline, are October's.
        d = made_up()
        d.releases = {"abs_cpi_release": data.Release("abs_cpi_release", "CPI", "https://x", "2026-11", "November 2026",
                                                      "2027-01-06", None, None, None)}
        d.raw["rba_statement"] = {"date": "2026-12-08"}
        d.series["cpi"] = Series("cpi", "CPI", {"2026-10": 4.9}, "%", "b", "abs_cpi_monthly")
        self.assertEqual(report.latest_release(d), "2026-12-08")
        d.series["cpi"].values["2026-11"] = 4.7
        self.assertEqual(report.latest_release(d), "2027-01-06")


class ShortLeadTests(unittest.TestCase):
    @unittest.skipUnless(HAVE_DATA, "needs fetched data")
    def test_a_lead_states_the_moves_and_quotes_nobody(self):
        page = report.build(data.load(), dt.datetime(2026, 12, 24, 9, tzinfo=report.ZONE))
        leads = re.findall(r'<p class="(?:lede2?|answer)">.*?</p>', page, re.S)
        self.assertGreater(len(leads), 8)
        self.assertEqual([x for x in leads if "\u201c" in x or "<a " in x], [])


if __name__ == "__main__":
    unittest.main()
