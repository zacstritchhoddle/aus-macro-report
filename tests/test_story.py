"""The words the report uses for a change: its direction, its size against the series' own earlier moves, the
comparison with a year earlier, records, the target band and period labels. Small synthetic series whose answers
are worked out by hand in each test."""
import unittest

from ausmacro import data, fmt, story
from ausmacro.data import Series


def monthly(start: str, values: list[float]) -> dict[str, float]:
    out, p = {}, start
    for v in values:
        out[p] = v
        p = data.shift(p, 1)
    return out


def S(key, values, unit="%", basis="level", source="abs_labour_force", change="pp", decimals=1, name=None):
    return Series(key, name or key, values, unit, basis, source, change, decimals)


def quiet(start, steps, last_step, decimals=1):
    """A monthly series with the given moves and then one more."""
    v, values = 5.0, {}
    for i, step in enumerate([0] + steps + [last_step]):
        v = round(v + step, 6)
        values[data.shift(start, i)] = v
    return S("unemployment_rate", values, name="Unemployment rate", decimals=decimals)


class StoryTests(unittest.TestCase):
    def test_direction_and_words(self):
        s = quiet("2025-01", [0.1, -0.2, 0.3, -0.4, 0.5, -0.6, 0.7, -0.8, 0.9, -1.0], -0.1)
        self.assertEqual(story.direction(s, s.previous, s.latest), -1)
        self.assertEqual(story.verb(s, s.previous, s.latest), "edged down")
        self.assertTrue(story.moved(s).startswith("the unemployment rate edged down from"))
        up = quiet("2025-01", [0.1, -0.2, 0.3, -0.4, 0.5, -0.6, 0.7, -0.8, 0.9, -1.0], 0.1)
        self.assertEqual(story.verb(up, up.previous, up.latest), "edged up")

    def test_cut_points(self):
        # Twelve earlier moves of 0.1 to 1.2 as shown. The 25th percentile is 0.3 and the 90th 1.0, so a move of 1.0
        # is moderate, 1.1 large, 0.3 small and 0.4 moderate.
        moves = [0.1, -0.2, 0.3, -0.4, 0.5, -0.6, 0.7, -0.8, 0.9, -1.0, 1.1, -1.2]
        for last, word in ((1.0, "moderate"), (1.1, "large"), (0.3, "small"), (0.4, "moderate"), (-1.1, "large")):
            s = quiet("2025-01", moves, last)
            self.assertEqual(story.size(s, s.previous, s.latest), word, last)

    def test_a_move_between_two_ranks_is_measured_against_the_point_between_them(self):
        # Monthly CPI inflation to October 2026: the 90th percentile of these 16 moves lies midway between the 14th (0.5)
        # and the 15th (0.9), at 0.7, so a move of 0.6, bigger than 87.5 per cent of them, is not large.
        moves = [0.1, 0.2, -0.2, 0.2, -0.2, 0.2, -0.3, 0.3, -0.3, 0.4, -0.4, 0.4, -0.4, 0.5, -0.9, 1.1]
        for last, word in ((0.6, "moderate"), (0.8, "large")):
            s = quiet("2025-01", moves, last)
            self.assertEqual(story.size(s, s.previous, s.latest), word, last)

    def test_over_year(self):
        s = S("x", monthly("2025-10", [3.8] + [4.0] * 12))
        self.assertEqual(story.over_year(s), "up from 3.8% a year earlier")

    def test_highest_since_counts_ties_and_uses_the_frequency(self):
        s = S("x", monthly("2025-01", [5.0] + [4.0] * 13 + [5.0]))
        self.assertEqual(story.highest_since(s), "the highest since January 2025")
        q = S("x", {"2025-Q1": 5.0, "2025-Q2": 4.0, "2025-Q3": 4.1, "2025-Q4": 4.2, "2026-Q1": 4.3, "2026-Q2": 6.0})
        self.assertEqual(story.highest_since(q), "the highest since at least the March quarter 2025")
        m = S("x", monthly("2025-01", [4.0, 4.1, 4.2, 4.3, 4.4, 4.5]))
        self.assertIsNone(story.highest_since(m))

    def test_top_of_the_band_is_within(self):
        self.assertEqual(story.against_band(3.0, (2.0, 3.0)), "within")
        self.assertEqual(story.against_band(3.05, (2.0, 3.0)), "above")
        self.assertEqual(story.against_band(1.99, (2.0, 3.0)), "below")

    def test_quarter_labels(self):
        self.assertEqual(fmt.qlabel("2026-Q3"), "Sep 2026")
        self.assertEqual(fmt.period_full("2026-Q4"), "Dec 2026 quarter")
        self.assertEqual(fmt.period_full("2026-01"), "Jan 2026")


if __name__ == "__main__":
    unittest.main()
