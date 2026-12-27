"""Chart end labels never overprint, on the desktop and the phone charts; and each key indicator card places every
cell in its own area, as report.css lays the cards out."""
import itertools
import re
import unittest

from ausmacro import charts, charts_m, data, registry, report
from ausmacro.report import ASSETS

FE = 12                       # the desktop end label's size (text.endlab in report.css, 12px), in viewBox units
DESKTOP_GAP = FE + 2
PHONE_GAP = charts_m.FV + 2


def labels(svg: str) -> list[float]:
    return [float(y) for y in re.findall(r'class="endlab" x="[\d.]+" y="([\d.-]+)"', svg)]


def svgs(chart: str) -> dict[str, str]:
    return {cls: re.search(rf'<svg class="chart {cls}".*?</svg>', chart, re.S).group(0) for cls in ("chart-d", "chart-m")}


def lines(ends: list[float]) -> list[dict]:
    """Four indicators whose latest values are close together, as in the commodity subindex chart."""
    return [{"name": f"s{i}", "col": "--c", "data": {"2026-10": 3.0, "2026-11": 4.0, "2026-12": e}}
            for i, e in enumerate(ends)]


class EndLabelTests(unittest.TestCase):
    def chart(self, ends):
        lo, hi, step = report.axis([3.0] + ends)
        return svgs(charts.line_chart("c", lines(ends), lo, hi, step, {}))

    def assert_apart(self, ys, gap):
        for a, b in itertools.combinations(sorted(ys), 2):
            self.assertGreaterEqual(b - a, gap - 1e-6, ys)

    def test_close_end_values_get_labels_that_do_not_overlap(self):
        for ends in ([5.6, 4.5, 4.4, 4.3], [110.7, 109.9], [68.0, 67.18, 67.0]):
            with self.subTest(ends=ends):
                s = self.chart(ends)
                self.assertEqual(len(labels(s["chart-d"])), len(ends))
                self.assert_apart(labels(s["chart-d"]), DESKTOP_GAP)
                self.assert_apart(labels(s["chart-m"]), PHONE_GAP)

    def test_labels_stay_inside_the_chart(self):
        s = self.chart([0.0, 0.01, 0.02, 0.03])  # crowded at the bottom of the scale
        for cls, top, bottom in (("chart-d", FE, charts.H - charts.MB + 4), ("chart-m", charts_m.FV, 222 - 32 + 5)):
            ys = labels(s[cls])
            self.assertGreaterEqual(min(ys), top - 1e-6, (cls, ys))
            self.assertLessEqual(max(ys), bottom + 1e-6, (cls, ys))

    def test_a_label_with_room_stays_beside_its_point(self):
        s = self.chart([10.0, 3.0])
        d = s["chart-d"]
        dots = [float(y) for y in re.findall(r'<circle class="dot" cx="[\d.]+" cy="([\d.]+)"', d)]
        for got, want in zip(sorted(labels(d)), sorted(y + 4 for y in dots)):
            self.assertAlmostEqual(got, want, delta=0.11)

    def test_spread_keeps_order_and_centre(self):
        self.assertEqual(charts_m.spread([100.0, 101.0, 102.0], 14), [87.0, 101.0, 115.0])
        self.assertEqual(charts_m.spread([50.0, 10.0], 14), [50.0, 10.0])


def css_rules(css: str) -> list[tuple[str, str]]:
    """(selector, declarations) for each rule, inside media blocks too, in source order."""
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(sel.strip(), decl) for sel, decl in re.findall(r"([^{}@]+)\{([^{}]*)\}", body)]


class KeyIndicatorCardTests(unittest.TestCase):
    """Each cell's grid area is the area of the last rule that matches it, among the rules of equal weight the card
    layout uses (.sb td.<class> and .sb td:nth-of-type(n)), as the browser's cascade picks it."""

    def test_every_cell_has_its_own_area_and_the_value_is_the_value(self):
        d = data.Data(raw={}, manifest={}, registry=registry.load())
        d.series["w"] = data.Series("w", "Wage Price Index", {"2026-Q2": 3.2, "2026-Q3": 3.5}, "%",
                                    "year-ended % change, seasonally adjusted, quarterly", "abs_wpi")
        row = re.search(r"<tbody><tr>(.*?)</tr>", report.summary(d, [], ["w"]).body).group(1)
        cells = [(m.group(1) or "") for m in re.finditer(r'<td(?: class="([^"]*)")?[^>]*>', row)]
        self.assertEqual(len(cells), 4)
        css = (ASSETS / "report.css").read_text()
        areas = re.search(r'\.sb tr\{[^}]*grid-template-areas:([^;}]*)', css).group(1)
        allowed = re.findall(r'"(\w+)"', areas)
        placed = []
        for i, cls in enumerate(cells, start=1):
            area = None
            for sel, decl in css_rules(css):
                m = re.search(r"grid-area:(\w+)", decl)
                if not m:
                    continue
                for s in sel.split(","):
                    s = s.strip()
                    if (cls and s == f".sb td.{cls}") or s == f".sb td:nth-of-type({i})":
                        area = m.group(1)
            placed.append(area)
        self.assertNotIn(None, placed, (cells, placed))
        self.assertEqual(len(set(placed)), len(placed), (cells, placed))
        self.assertTrue(set(placed) <= set(allowed), (placed, allowed))
        self.assertEqual(placed[cells.index("sv")], "val")


if __name__ == "__main__":
    unittest.main()
