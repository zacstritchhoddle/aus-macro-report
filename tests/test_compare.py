import json
import unittest

from ausmacro import compare, report, story
from ausmacro.data import DATA_ROOT, load


@unittest.skipUnless((DATA_ROOT / "manifest.json").exists(), "needs the fetched data in data/")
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

    def test_values_line_up_with_their_periods(self):
        for row in self.p["series"]:
            s = self.d[row["k"]]
            self.assertEqual(row["s"], s.periods[0])
            self.assertEqual(sum(v is not None for v in row["v"]), len(s.values))
            self.assertEqual(row["v"][-1], compare.rounded(s, s.last))

    def test_defaults_and_sources_exist(self):
        keys = {s["k"] for s in self.p["series"]}
        self.assertTrue(set(self.p["default"]) <= keys)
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
