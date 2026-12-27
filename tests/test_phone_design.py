"""Design rules for small screens: nothing runs past the edge, controls are big enough for a thumb, and a chart's scale
reads as one set of numbers."""
import re
import unittest

from ausmacro import charts, charts_m, report
from ausmacro.report import ASSETS

CSS = re.sub(r"/\*.*?\*/", "", (ASSETS / "report.css").read_text(), flags=re.S)


def rules(width: int, selector: str) -> str:
    """The declarations report.css gives a selector at a window width, in the order they apply."""
    found, pos = [], 0
    while (m := re.compile(r"\s*([^{}]+)\{").match(CSS, pos)) or CSS[pos:].strip():
        if not m:
            pos += 1
            continue
        head, start, depth, end = m.group(1).strip(), m.end(), 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(CSS[end], 0)
            end += 1
        body = CSS[start:end - 1]
        if head.startswith("@media"):
            low, high = re.search(r"min-width:([\d.]+)", head), re.search(r"max-width:([\d.]+)", head)
            if (low or high) and "print" not in head and (not low or width >= float(low[1])) \
                    and (not high or width <= float(high[1])):
                found += [b for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", body) if selector in map(str.strip, s.split(","))]
        elif selector in map(str.strip, head.split(",")):
            found.append(body)
        pos = end
    return ";".join(found)


def last(width: int, selector: str, name: str) -> str | None:
    values = re.findall(rf"(?:^|;)\s*{name}:([^;]+)", rules(width, selector))
    return values[-1].strip() if values else None


def ticks_of(svg: str) -> list[str]:
    return re.findall(r'class="ytick"[^>]*>([^<]+)<', svg)


def both(series, lo, hi, step):
    s = [{"name": "a", "col": "--c", "data": series}]
    return (charts.line_chart_d("c", s, lo, hi, step, {}), charts_m.line_chart_m("c", s, lo, hi, step, {}))


class SmallScreenTests(unittest.TestCase):
    def test_the_forecast_table_is_stacked_until_every_column_fits(self):
        self.assertEqual(last(639, "table.fc", "display"), "block")
        self.assertIsNone(last(640, "table.fc", "display"))

    def test_the_source_list_never_asks_for_more_than_the_screen(self):
        self.assertIn("min(260px,100%)", last(280, ".srclist", "grid-template-columns"))

    def test_a_long_amount_on_an_indicator_card_can_wrap(self):
        self.assertEqual(last(520, ".sb td.sv", "white-space"), "normal")

    def test_compare_controls_suit_a_thumb(self):
        # Safari on an iPhone zooms the whole page in when a control with text under 16px is tapped
        self.assertEqual(last(390, ".cmp-search", "font-size"), "16px")
        for control in (".cmp-choose", ".cmp-drop", ".cmp-search", ".cmp-topics button", ".cmp-opt", ".cmp-range button"):
            self.assertEqual(last(390, control, "min-height"), "44px", control)


class ScaleTests(unittest.TestCase):
    def test_every_figure_on_a_scale_has_the_same_decimals(self):
        for svg in both({"2026-10": 0.67, "2026-11": 0.7}, 0.66, 0.72, 0.02):
            self.assertEqual(ticks_of(svg), ["0.66", "0.68", "0.70", "0.72"])

    def test_thousands_are_marked_as_they_are_beside_the_line(self):
        for svg in both({"2026-10": 13000.0, "2026-11": 14000.0}, 5000, 15000, 5000):
            self.assertEqual(ticks_of(svg), ["5,000", "10,000", "15,000"])

    def test_a_phone_scale_starts_and_ends_on_a_labelled_line(self):
        svg = both({"2026-10": 3000.0, "2026-11": 17000.0}, 2500, 17500, 2500)[1]
        self.assertEqual(ticks_of(svg), ["0", "5,000", "10,000", "15,000", "20,000"])

    def test_a_long_figure_on_the_scale_stays_inside_the_chart(self):
        for svg in both({"2026-10": 13000.0, "2026-11": 14000.0}, 5000, 15000, 5000):
            right = float(re.search(r'class="ytick" x="([\d.]+)"', svg)[1])
            size = 11 if "chart-m" not in svg else charts_m.FT
            self.assertGreaterEqual(right - charts_m.tw("15,000", size), 0)


class ForecastHeadingTests(unittest.TestCase):
    def test_a_year_or_a_month_and_year_stays_on_one_line(self):
        self.assertIn('<th><span class="nb">2026-27</span></th>', report.forecast_table([("a", "2026-27", 3.5)], {"a": "A"}, set()))
        self.assertIn('<th><span class="nb">Dec 2026</span> quarter (outcome)</th>',
                      report.forecast_table([("a", "2026-Q4", 3.5)], {"a": "A"}, {"2026-Q4"}))


if __name__ == "__main__":
    unittest.main()
