"""Each transform is checked against a second, independent calculation in exact decimals."""
import unittest
from decimal import Decimal as D

from ausmacro import transforms


def real_exact(n, p):
    return ((1 + D(str(n)) / 100) / (1 + D(str(p)) / 100) - 1) * 100


class TransformTests(unittest.TestCase):
    def test_real_growth_matches_exact_decimal(self):
        for n, p in ((3.5, 4.0), (4.0, 5.3), (3.4, 2.1), (0, 0), (-1, 2)):
            self.assertAlmostEqual(transforms.real_growth(n, p), float(real_exact(n, p)), places=10)
        self.assertEqual(f"{transforms.real_growth(3.5, 4.0):.1f}", "-0.5")

    def test_implied_population_growth(self):
        self.assertAlmostEqual(transforms.implied_growth_of_divisor(1.9, 0.5), float(real_exact(1.9, 0.5)), places=10)

    def test_runs(self):
        self.assertEqual(transforms.trailing_run([3, 2.7, 2.9, 3.4, 3.5], lambda a, b: b > a), 3)
        self.assertEqual(transforms.trailing_count([1, -1, -2], lambda x: x < 0), 2)
        self.assertEqual(transforms.trailing_count([1, 2], lambda x: x < 0), 0)

    def test_step_series_uses_level_in_force_at_month_end(self):
        s = transforms.step_series([("2026-01-15", 1.0), ("2026-02-28", 2.0), ("2026-03-31", 3.0)],
                                   ["2025-12", "2026-01", "2026-02", "2026-03"])
        self.assertEqual(s, {"2026-01": 1.0, "2026-02": 2.0, "2026-03": 3.0})

    def test_cash_rate_counts(self):
        rows = [("2025-08-13", -0.25, 3.60), ("2026-02-04", 0.25, 3.85), ("2026-06-17", 0.0, 3.85), ("2026-09-30", 0.25, 4.10)]
        self.assertEqual(transforms.changes_in_year(rows, 2026, +1), 2)
        self.assertEqual(transforms.level_before(rows, "2026-01-01"), 3.60)

    def test_last_period_at_or_above(self):
        s = {"q1": 4.0, "q2": 3.6, "q3": 3.7}
        self.assertEqual(transforms.last_period_at_or_above(s, 3.7, "q3"), "q1")
