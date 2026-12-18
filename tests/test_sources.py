"""Parser tests. The XML, HTML and RSS snippets are small hand-made samples in the publishers' formats,
not official data."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ausmacro import archive, registry
from ausmacro.sources import abs_api, abs_release, rba

SDMX_SAMPLE = b"""<?xml version="1.0"?>
<message:GenericData xmlns:message="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message"
 xmlns:generic="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic"><message:DataSet>
<generic:Obs><generic:ObsKey><generic:Value id="MEASURE" value="3"/><generic:Value id="TIME_PERIOD" value="2026-10"/></generic:ObsKey><generic:ObsValue value="4.9"/></generic:Obs>
<generic:Obs><generic:ObsKey><generic:Value id="MEASURE" value="3"/><generic:Value id="TIME_PERIOD" value="2026-09"/></generic:ObsKey><generic:ObsValue value="4.3"/></generic:Obs>
</message:DataSet></message:GenericData>"""

CASH_HTML = """<table><tr><th>Effective Date</th><th>Change</th><th>Rate</th></tr>
<tr><th>9 Dec 2026</th><td>0.00</td><td>4.85</td></tr>
<tr><th>4 Nov 2026</th><td>+0.25</td><td>4.85</td></tr></table>"""

RSS = b"""<rss><channel><item><title>Monetary Policy Decision</title><link>https://www.rba.gov.au/x</link>
<pubDate>Mon, 08 Dec 2026 14:30:00 +1100</pubDate></item></channel></rss>"""


class SourceTests(unittest.TestCase):
    def test_parse_sdmx_generic(self):
        rows = abs_api.parse_generic_xml(SDMX_SAMPLE)
        self.assertEqual(rows[0], {"MEASURE": "3", "TIME_PERIOD": "2026-10", "OBS_VALUE": "4.9"})
        self.assertEqual(len(rows), 2)

    def test_query_url_asks_for_all_dimensions_and_encodes_updated_after(self):
        src = registry.load()["abs_cpi_monthly_api"]
        u = abs_api.query_url(src, updated_after="2026-12-16T11:30:00+11:00")
        self.assertIn("dimensionAtObservation=AllDimensions", u)
        self.assertIn("updatedAfter=2026-12-16T11%3A30%3A00%2B11%3A00", u)

    def test_fetch_archives_the_raw_response_unchanged(self):
        root = Path(tempfile.mkdtemp())
        src = registry.load()["abs_cpi_monthly_api"]
        with mock.patch.object(archive, "ARCHIVE_ROOT", root):
            p = abs_api.fetch(src, vintage="2026-11-25", get=lambda url, accept: SDMX_SAMPLE,
                              now=lambda: dt.datetime(2026, 12, 16, 1, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(p.read_bytes(), SDMX_SAMPLE)
        self.assertIn("2026-11-25", str(p))

    def test_release_fact_helpers(self):
        f = abs_release.parse_facts("a=4.9%\nb=-43,500\nc=+0.1\nd=25/11/2026")
        self.assertEqual(abs_release.number(f["a"]), 4.9)
        self.assertEqual(abs_release.number(f["b"]), -43500)
        self.assertEqual(abs_release.number(f["c"]), 0.1)
        self.assertEqual(abs_release.date(f["d"]), dt.date(2026, 11, 25))

    def test_cash_rate_parsers_agree(self):
        html_rows = rba.parse_cash_rate_html(CASH_HTML)
        csv_rows = rba.parse_cash_rate_csv("effective_date,change_percentage_points,cash_rate_target_percent\n"
                                           "2026-12-09,0.00,4.85\n2026-11-04,+0.25,4.85\n")
        self.assertEqual(html_rows, csv_rows)

    def test_rss_and_statement(self):
        self.assertEqual(rba.parse_rss(RSS)[0]["title"], "Monetary Policy Decision")
        self.assertEqual(rba.parse_statement("P1: Hello there.\nD1: More.")["D1"], "More.")
