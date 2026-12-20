"""The Compare panel's data: rounding to the digits the report prints, gaps kept in place, the default pair, and
the JSON carried safely in the page. Unit tests use made-up series with values typed here; the tests on the
fetched data check properties that must hold for any data."""
import json
import unittest

from ausmacro import compare, registry, report, story
from ausmacro.data import DATA_ROOT, Data, Series, load

HAVE_DATA = (DATA_ROOT / "manifest.json").exists()


def S(key, values, unit="%", decimals=1, source="abs_labour_force"):
    return Series(key, key, values, unit, "monthly", source, "pp", decimals)


class RoundingTests(unittest.TestCase):
    def test_values_are_rounded_as_printed(self):
        money, people = S("m", {}, "$m", 0), S("p", {}, "persons", 0)
        cases = [
            (money, 12.6, 13), (money, -12.6, -13), (money, 12.4, 12),
            (money, 1234.5, 1200), (money, -37728.0, -37700), (money, 1538.0, 1500),
            (people, 14731068.5, 14730000), (people, 1234.0, 1200), (people, 750049.0, 750000),
            (S("r", {}, "rate", 4), 0.67903, 0.68), (S("u", {}, "%", 1), 4.86222, 4.9),
            (S("c", {}, "%", 2), 4.8549, 4.85),
        ]
        for s, v, expected in cases:
            with self.subTest(unit=s.unit, value=v):
                self.assertEqual(compare.rounded(s, v), expected)

    def test_a_value_just_under_a_billion_prints_the_same_words(self):
        # $999.4 million prints as $999 million and $999.6 million as $1.0 billion, in the panel as on the page
        money = S("m", {}, "$m", 0)
        self.assertEqual(story.money(compare.rounded(money, 999.4)), "$999 million")
        self.assertEqual(story.money(compare.rounded(money, 999.6)), "$1.0 billion")


class PayloadTests(unittest.TestCase):
    def payload(self, *series):
        return compare.payload(Data(raw={}, manifest={}, registry=registry.load(),
                                    series={s.key: s for s in series}), report.label)

    def test_gaps_are_null_and_later_values_keep_their_place(self):
        s = S("unemployment_rate", {"2026-01": 1.0, "2026-03": 3.0, "2026-04": 4.0, "2026-05": 5.0})
        row = self.payload(s)["series"][0]
        self.assertEqual(row["s"], "2026-01")
        self.assertEqual(row["v"], [1.0, None, 3.0, 4.0, 5.0])

    def test_quarterly_gaps(self):
        s = S("wpi", {"2025-Q3": 3.4, "2026-Q1": 3.6, "2026-Q2": 3.5}, source="abs_wpi")
        self.assertEqual(self.payload(s)["series"][0]["v"], [3.4, None, 3.6, 3.5])

    def test_default_pair_is_cpi_against_wages_when_both_are_there(self):
        cpi = S("cpi_q_999901", {"2026-Q2": 3.8, "2026-Q3": 4.0}, source="abs_cpi_quarterly")
        wpi = S("wpi", {"2026-Q2": 3.4, "2026-Q3": 3.5}, source="abs_wpi")
        ur = S("unemployment_rate", {"2026-10": 4.9, "2026-11": 4.8})
        self.assertEqual(self.payload(ur, wpi, cpi)["default"], ["cpi_q_999901", "wpi"])
        self.assertEqual(self.payload(ur, wpi)["default"], ["wpi"])


@unittest.skipUnless(HAVE_DATA, "needs the fetched data in data/")
class CompareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = load()
        cls.p = compare.payload(cls.d, report.label)

    def test_every_indicator_has_its_own_name(self):
        names = [s["n"] for s in self.p["series"]]
        self.assertEqual(len(names), len(set(names)))

    def test_values_print_as_the_report_prints_them(self):
        for s in self.d.series.values():
            for p, v in s.values.items():
                self.assertEqual(story.value(s, compare.rounded(s, v)), story.value(s, v), (s.key, p))

    def test_every_value_is_carried_once_in_its_place(self):
        for row in self.p["series"]:
            s = self.d[row["k"]]
            self.assertEqual(row["s"], s.periods[0])
            self.assertEqual(sum(v is not None for v in row["v"]), len(s.values))
            self.assertEqual(story.value(s, row["v"][-1]), story.value(s, s.last))

    def test_default_pair_and_sources(self):
        if {"cpi_q_999901", "wpi"} <= set(self.d.series):
            self.assertEqual(self.p["default"], ["cpi_q_999901", "wpi"])
        self.assertTrue({s["src"] for s in self.p["series"]} <= set(self.p["sources"]))
        for src in self.p["sources"].values():
            self.assertTrue(src["u"].startswith("https://"))

    def test_page_carries_the_data_safely(self):
        html, _ = compare.body(self.d, report.label)
        blob = html.split('id="cmp-data">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", blob)
        self.assertEqual(json.loads(blob)["limit"], compare.LIMIT)


if __name__ == "__main__":
    unittest.main()
