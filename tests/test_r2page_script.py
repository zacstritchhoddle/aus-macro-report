"""The page script, run under node with a small stand-in for the browser (tests/fixtures/r2page/dom_harness.js):
a malformed address still opens the page and its Compare panel; an indicator with no figure in the range shown
stays in the readout and says so; and the Compare panel prints money in the same words as the rest of the page.
Skipped where node is not installed."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from ausmacro import compare, registry, report, story
from ausmacro.data import Data, Series
from ausmacro.report import ASSETS

HARNESS = Path(__file__).parent / "fixtures" / "r2page" / "dom_harness.js"
NODE = shutil.which("node")


def run(scenario: dict) -> dict:
    out = subprocess.run([NODE, str(HARNESS), str(ASSETS / "report.js"), json.dumps(scenario)],
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def monthly(key, start, values, unit="%", source="abs_labour_force", decimals=1):
    y, m = map(int, start.split("-"))
    keys = [f"{y + (m - 1 + i) // 12}-{(m - 1 + i) % 12 + 1:02d}" for i in range(len(values))]
    return Series(key, key.title(), dict(zip(keys, values)), unit, "seasonally adjusted, monthly", source, "pp", decimals)


def payload(*series) -> dict:
    return compare.payload(Data(raw={}, manifest={}, registry=registry.load(), series={s.key: s for s in series}),
                           report.label)


class MoneyWordsTests(unittest.TestCase):
    def test_a_value_that_rounds_to_a_thousand_million_is_carried_as_a_thousand(self):
        money = Series("m", "m", {}, "$m", "monthly", "abs_goods_trade", "abs", 0)
        for v in (999.6, 999.7, -999.7):
            with self.subTest(value=v):
                self.assertEqual(abs(compare.rounded(money, v)), 1000)
                self.assertEqual(story.money(compare.rounded(money, v)), story.money(v))


@unittest.skipUnless(NODE, "needs node")
class ScriptTests(unittest.TestCase):
    def test_a_malformed_address_still_opens_the_page(self):
        out = run({"hash": "#%E0%A4%A", "panels": ["summary", "compare"]})
        self.assertIsNone(out["error"])
        self.assertEqual(out["shown"], ["summary"])  # the first section, as for an address with no section
        self.assertIn("getElementById:cmp", out["calls"])  # the Compare panel's script ran after the router

    def test_an_address_naming_something_outside_the_sections_opens_the_first_section(self):
        self.assertEqual(run({"hash": "#tip", "panels": ["summary", "compare"]})["shown"], ["summary"])

    def test_the_scale_has_room_for_its_labels(self):
        """In the report's typeface at 14px a digit is 9.1px wide and a per cent sign 13.7px, as browsers measure them."""
        out = run({"compare": payload(monthly("rate", "2025-01", [2.0 + i / 4 for i in range(24)])), "picks": ["rate"]})
        self.assertTrue(out["ticks"])
        for text, right in out["ticks"]:
            self.assertGreaterEqual(right, 9.1 * sum(c.isdigit() for c in text) + 13.7 * text.count("%"), text)

    def test_an_indicator_with_no_figure_in_the_range_stays_in_the_readout(self):
        recent = monthly("recent", "2025-01", [3.0 + i / 10 for i in range(22)])
        old = monthly("old", "2010-01", [1.0 + i / 10 for i in range(24)])
        out = run({"compare": payload(recent, old), "picks": ["recent", "old"]})
        self.assertIsNone(out["error"])
        self.assertEqual([r[1:] for r in out["readout"]],
                         [["5.1%", "Recent, Oct 2026"], ["No figure in this range", "Old"]])
        self.assertEqual(len(out["sources"]), 2)

    def picker(self, **scenario):
        rate, pay = monthly("unemployment_rate", "2026-01", [4.0, 4.1]), monthly("wpi", "2026-01", [3.0, 3.1], source="abs_wpi")
        fuel = monthly("cpi_m_40081", "2026-01", [9.0, 9.1], source="abs_cpi_monthly")
        out = run({"compare": payload(rate, pay, fuel), **scenario})
        self.assertIsNone(out["error"])
        return out

    def test_a_search_finds_an_indicator_by_an_everyday_word(self):
        self.assertEqual(self.picker(search="Petrol")["options"], ["Automotive fuel prices"])

    def test_a_search_with_no_match_says_so(self):
        out = self.picker(search="zebra")
        self.assertEqual(out["options"], [])
        self.assertIn("Nothing matches", out["list"])

    def test_the_picker_opens_on_the_topic_of_the_indicator_shown(self):
        self.assertEqual(self.picker(open=0)["options"], ["Unemployment_Rate", "Wage growth"])

    def test_an_indicator_already_on_the_chart_cannot_be_picked_twice(self):
        self.assertEqual(self.picker(picks=["wpi", "unemployment_rate"], open=0)["taken"], ["Unemployment_Rate"])

    def test_removing_an_indicator_takes_it_off_the_chart(self):
        out = self.picker(picks=["wpi", "unemployment_rate"], remove=0)
        self.assertEqual([r[2] for r in out["readout"]], ["Unemployment_Rate, Feb 2026"])

    def test_the_panel_prints_money_as_the_page_does(self):
        trade = monthly("goods", "2026-01", [1500.0, 999.7], unit="$m", source="abs_goods_trade", decimals=0)
        out = run({"compare": payload(trade), "picks": ["goods"]})
        self.assertIsNone(out["error"])
        self.assertEqual(out["readout"][0][1], story.money(999.7))  # "$1.0 billion"


if __name__ == "__main__":
    unittest.main()
