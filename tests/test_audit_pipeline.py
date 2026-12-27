"""Behaviour the December 2026 audit found missing from the fetch step, its shape checks, the publishers' parsers and
the national accounts builder. Inputs are small synthetic responses, or saved excerpts with one thing changed."""
import json
import unittest
from pathlib import Path

from ausmacro import data, registry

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


if __name__ == "__main__":
    unittest.main()
