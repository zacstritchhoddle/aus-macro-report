import unittest

from ausmacro import checks


class CheckTests(unittest.TestCase):
    def test_no_clear_change(self):
        self.assertTrue(checks.no_clear_change(-109500, 22500))
        self.assertTrue(checks.no_clear_change(-0.1, 0.3))
        self.assertFalse(checks.no_clear_change(0.1, 0.5))

    def test_quote_found_ignores_spacing_only(self):
        self.assertTrue(checks.quote_found("a  b", "x a b y"))
        self.assertFalse(checks.quote_found("a c", "x a b y"))

    def test_contrast_known_pairs(self):
        self.assertAlmostEqual(checks.contrast_ratio("#000000", "#ffffff"), 21.0, places=2)
        self.assertAlmostEqual(checks.contrast_ratio("#777777", "#ffffff"), 4.48, places=2)
