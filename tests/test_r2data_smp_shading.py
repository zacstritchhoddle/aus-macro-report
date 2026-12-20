"""The RBA's detailed forecast table shades each historical cell ("Shading indicates historical data"). A column
whose cells are only partly shaded holds published data for some rows and forecasts for others, so the shading is
kept cell by cell and a period counts as historical only when every cell in it is shaded.

The page is the November 2026 Statement on Monetary Policy excerpt the workflow saved, whose Jun 2026 column is
shaded throughout; the partly shaded column takes the shading off three of its cells."""
import json
import re
import unittest
from pathlib import Path

from ausmacro import fetch, registry
from ausmacro.sources import forecasts

HTML = (Path(__file__).parent / "fixtures" / "forecasts" / "rba_smp_2026-11_outlook_excerpt.html").read_text(
    encoding="utf-8")
SHADED_ROWS = ("gdp_growth", "household_consumption", "dwelling_investment", "unemployment_rate", "cpi",
               "trimmed_mean", "cash_rate")


def unshade(html: str, *labels: str) -> str:
    """The page with the first (Jun 2026) cell of each named row no longer shaded."""
    for label in labels:
        html, n = re.subn(rf'(<th scope="row">{re.escape(label)}</th>\s*<td) class="highlight"', r"\1", html)
        assert n == 1, label
    return html


PARTLY = unshade(HTML, "Gross domestic product", "Household consumption", "Dwelling investment")


class ShadingTests(unittest.TestCase):
    def test_a_fully_shaded_column_is_historical(self):
        got = forecasts.smp_forecasts(HTML)
        self.assertEqual(got.actual_periods, ("2026-Q2",))
        self.assertEqual(got.actual_cells, tuple((k, "2026-Q2") for k in SHADED_ROWS))

    def test_a_partly_shaded_column_is_not_historical_but_its_shaded_cells_are(self):
        got = forecasts.smp_forecasts(PARTLY)
        self.assertEqual(got.actual_periods, ())
        self.assertEqual(got.actual_cells, tuple((k, "2026-Q2") for k in SHADED_ROWS[3:]))
        self.assertNotIn(("gdp_growth", "2026-Q2"), got.actual_cells)
        self.assertEqual(got.values[("gdp_growth", "2026-Q2")], 2.1)

    def test_the_stored_smp_keeps_the_shaded_cells(self):
        base = "https://www.rba.gov.au/publications/smp/"
        pages = {base + "rss.xml": ("<rss><channel><item><link>https://www.rba.gov.au/publications/smp/2026/nov/"
                                    "</link></item></channel></rss>"),
                 "https://www.rba.gov.au/publications/smp/2026/nov/outlook.html": PARTLY}
        src = registry.Source("rba_smp", "RBA", "SMP", "rba_page", base, {"feed": base + "rss.xml"})
        stored = json.loads(fetch.canonical(fetch._rba_smp(src, lambda url, accept="*/*": pages[url].encode(),
                                                           fetch.Fetched())))
        self.assertEqual(stored["actual_periods"], [])
        self.assertEqual(stored["actual_cells"], [[k, "2026-Q2"] for k in SHADED_ROWS[3:]])


if __name__ == "__main__":
    unittest.main()
