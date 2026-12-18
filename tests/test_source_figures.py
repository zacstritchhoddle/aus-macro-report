"""Two pulls must agree: the values archived from the second pull on 16 December 2026 against the values from
the first pull, which were recorded separately earlier the same day."""
import json
import unittest
from pathlib import Path

from ausmacro import edition

FIRST = json.loads((Path(__file__).parent / "fixtures" / "first_pull_2026-12-16.json").read_text())


class TwoPullTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.ctx = edition.build()

    def test_series_agree_exactly(self):
        for name in ("cpi_m", "cpi_sa", "tm", "wm", "wpi", "unemp", "emppop", "partic"):
            with self.subTest(series=name):
                self.assertEqual(self.ctx[name], FIRST[name])

    def test_point_figures_agree_exactly(self):
        for name, value in FIRST.items():
            if isinstance(value, (int, float)):
                with self.subTest(figure=name):
                    self.assertEqual(self.ctx[name], value)
        self.assertEqual(self.ctx["CAPITALS"], FIRST["CAPITALS"])

    def test_cash_rate_changes_agree(self):
        ours = [[d, lvl] for d, lvl in self.ctx["cash_changes"] if d >= "2023-04-05"]
        first = [c for c in FIRST["cash_changes"] if c[0] > "2023-04-05"]
        self.assertEqual([c for c in ours if c[0] > "2023-04-05"], first)
