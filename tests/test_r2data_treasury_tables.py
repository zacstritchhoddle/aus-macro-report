"""Only the Major economic parameters table gives Treasury's economic forecasts. A detailed domestic economy table,
under the caption form Budget Paper No. 1 2026-27 prints ("Table 2.2: Detailed domestic economy forecasts(a)") or
a shorter one, adds no rows and no notes, so no row is shown without the notes that give its basis."""
import unittest
from pathlib import Path

from ausmacro.sources import forecasts

FIXTURES = Path(__file__).parent / "fixtures" / "forecasts"
BP1 = (FIXTURES / "budget_2026-27_bp1_excerpt.txt").read_text(encoding="utf-8")


def with_domestic_table(caption: str) -> str:
    return BP1 + ("\n=== page break ===\n"
                  "Page 44 | Statement 2: Economic Outlook\n"
                  f"{caption}\n"
                  "  Outcomes(b) Forecasts \n"
                  "  2024\u201325 2025\u201326 2026\u201327 2027\u201328 \n"
                  "Real gross domestic product 1.3 2 1/4 1 3/4 2 1/4 \n"
                  "Household consumption 0.8 2 1/2 1 3/4 2 1/4 \n"
                  "Dwelling investment -1.0 4 3 1/2 3 \n"
                  "a) Percentage change on preceding year unless otherwise indicated. \n")


class DomesticTableTests(unittest.TestCase):
    def test_no_rows_or_notes_from_a_domestic_economy_table(self):
        base = forecasts.treasury_forecasts(BP1)
        for caption in ("Table 2.2: Detailed domestic economy forecasts(a)", "Table 2.1: Domestic economy forecasts(a)"):
            with self.subTest(caption=caption):
                got = forecasts.treasury_forecasts(with_domestic_table(caption))
                self.assertFalse(any(item in ("household_consumption", "dwelling_investment")
                                     for item, _ in got.economic))
                self.assertEqual(got.economic, base.economic)
                self.assertEqual(got.rows, base.rows)
                self.assertNotIn("domestic", got.notes)


if __name__ == "__main__":
    unittest.main()
