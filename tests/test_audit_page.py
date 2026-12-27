"""Browser faults found in the audit of the page: what each needs from the markup, the charts, the stylesheet and the
page script. The script tests run assets/report.js under node in the suite's stand-in for the browser, and are
skipped where node is not installed."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ausmacro import charts, compare, registry, report
from ausmacro.data import Data, Series
from ausmacro.report import ASSETS

CSS = re.sub(r"/\*.*?\*/", "", (ASSETS / "report.css").read_text(), flags=re.S)
SCRIPT = (ASSETS / "report.js").read_text()
HARNESS = Path(__file__).parent / "fixtures" / "r2page" / "dom_harness.js"
NODE = shutil.which("node")


def media(query: str) -> str:
    """The rules inside every block for this media query; an empty query gives the rules outside every media block."""
    blocks = re.findall(r"@media ([^{]+)\{((?:[^{}]*\{[^{}]*\})*)\s*\}", CSS)
    if not query:
        return re.sub(r"@media [^{]+\{(?:[^{}]*\{[^{}]*\})*\s*\}", "", CSS)
    return "".join(body for q, body in blocks if q.strip() == query)


def declared(rules: str, selector: str) -> dict[str, str]:
    """Every property the rules set for exactly this selector, a later rule winning."""
    out = {}
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", rules):
        if selector in [s.strip() for s in re.split(r",(?![^(]*\))", selectors)]:
            out.update(d.split(":", 1) for d in body.strip().split(";") if ":" in d)
    return {k.strip(): v.strip() for k, v in out.items()}


def px(value: str) -> float:
    return float(value.removesuffix("px"))


class ForecastTableTests(unittest.TestCase):
    def test_each_figure_carries_the_period_it_is_for(self):
        rows = [["cpi", "2026-Q2", 3.9], ["cpi", "2027-Q2", 3.7], ["wpi", "2026-Q2", 3.2]]
        html = report.forecast_table(rows, {"cpi": "CPI", "wpi": "WPI"}, {"2026-Q2"})
        self.assertEqual(re.findall(r'<td data-p="([^"]*)">([^<]*)</td>', html),
                         [("Jun 2026 (outcome)", "3.9"), ("Jun 2027", "3.7"), ("Jun 2026 (outcome)", "3.2")])
        # one shaded figure in a column of forecasts is named an outcome too, as phones show no other key to the shading
        part = report.forecast_table(rows, {"cpi": "CPI", "wpi": "WPI"}, set(), shaded=[["cpi", "2026-Q2"]])
        self.assertIn('<td class="out" data-p="Jun 2026 (outcome)">3.9<', part)
        self.assertIn('<td data-p="Jun 2026">3.2<', part)
        years = report.forecast_table([["cpi", "2026-27", 3.5]], {"cpi": "CPI"}, set())
        self.assertIn('<td data-p="2026-27">3.5</td>', years)

    def test_phones_print_the_period_above_each_figure(self):
        phone = media("(max-width:639.98px)")
        self.assertEqual(declared(phone, ".fc td[data-p]::before")["content"], "attr(data-p)")
        # a shaded cell's hidden "(outcome)" would then be read out twice
        self.assertEqual(declared(phone, ".fc td.out .vh")["display"], "none")
        # the headings are then hidden from sight only, so a screen reader still has them
        thead = declared(phone, ".fc thead")
        self.assertEqual(thead["clip-path"], "inset(50%)")
        self.assertNotEqual(thead.get("display"), "none")

    def test_a_wide_table_scrolls_in_its_own_box(self):
        self.assertEqual(declared(media(""), ".sbwrap:has(table.fc)").get("overflow-x"), "auto")


class StylesheetTests(unittest.TestCase):
    def test_eleven_tabs_fit_the_bar_from_920px(self):
        names, count = 674, 11           # the eleven tab names' own width in Chrome with the page's font, px
        bar = 920 - 2 * 20 - 17          # the narrowest desktop window, less the page's margins and a scrollbar
        base, wide = media(""), media("(min-width:920px)")
        link = {**declared(base, "nav.tabs a"), **declared(wide, "nav.tabs a")}
        row = {**declared(base, ".tabsin"), **declared(wide, ".tabsin")}
        side = px(link["padding"].split()[1])
        self.assertLessEqual(names + side * (2 * count - 1) + px(row["gap"]) * (count - 1)
                             + px(row.get("padding-left", "0px")), bar)

    def test_the_tooltip_is_narrower_than_a_chart(self):
        self.assertEqual(declared(media(""), "#tip")["max-width"], "min(320px,calc(100vw - 16px))")

    def test_a_verdict_badge_is_as_wide_as_its_words(self):
        self.assertEqual(declared(media(""), ".verdict").get("width"), "fit-content")

    def test_colours_that_carry_meaning_are_printed(self):
        for selector in (".legend i", ".cmp i", ".fc td.out"):
            with self.subTest(selector=selector):
                self.assertEqual(declared(media("print"), selector).get("print-color-adjust"), "exact")

    def test_compare_prints_only_a_chart_the_reader_has_drawn(self):
        self.assertEqual(declared(media("print"), "#compare:not(:has(.cmpsvg))").get("display"), "none")
        for part in (".cmp-pick", ".cmp-range", ".cmp-help"):
            with self.subTest(part=part):
                self.assertEqual(declared(media("print"), part).get("display"), "none")
                # of two rules of equal weight the browser takes the later, so the print rule must come last
                self.assertEqual(declared(CSS, part).get("display"), "none")


class BarChartTests(unittest.TestCase):
    """Goods balances, $ billion, as on the desktop chart: a tall bar, a sliver and a labelled last bar."""

    def bars(self, *values):
        data = {f"{2024 + i // 12}-{i % 12 + 1:02d}": v for i, v in enumerate(values)}
        svg = charts.vbar_chart_d("c", data, -20, 20, 5, "--c", {}, {"2024-02", list(data)[-1]},
                                  fmt=lambda v: f"${v:.1f}b")
        self.assertIn(f'viewBox="0 0 {charts.W} ', svg)
        boxes = [dict(re.findall(r'([\w-]+)="([^"]*)"', r)) for r in re.findall(r"<rect [^>]*>", svg)]
        return svg, [b for b in boxes if b["class"] == "bar"], [b for b in boxes if b["class"] == "hit"]

    def test_the_last_bars_label_sits_beside_it_inside_the_chart(self):
        for last in (1.5, -12.5):
            with self.subTest(last=last):
                svg, bars, _ = self.bars(*[14.0] * 32 + [last])
                beside = re.findall(r'<text class="vallab" x="([\d.]+)"[^>]*>([^<]*)<', svg)
                self.assertEqual(len(beside), 1, "the last bar's label is centred above it")
                x, text = beside[0]
                self.assertGreater(float(x), float(bars[-1]["x"]) + float(bars[-1]["width"]))
                self.assertLessEqual(float(x) + len(text) * 12 * 0.6, charts.W)  # 12px figures, 0.6 em each
                self.assertEqual(svg.count('class="vallab mid"'), 1)  # any other label stays centred on its bar

    def test_every_bar_has_a_full_height_hover_area(self):
        _, bars, hits = self.bars(2.8, 0.1, 1.5)
        self.assertEqual([b.get("data-i") for b in bars], ["0", "1", "2"])
        self.assertEqual([(h["data-i"], h["data-tip"]) for h in hits], [(b["data-i"], b["data-tip"]) for b in bars])
        self.assertEqual({float(h["height"]) for h in hits}, {charts.H - charts.MT - charts.MB})


class CompareWithoutScriptTests(unittest.TestCase):
    def test_the_notice_claims_only_the_main_indicators(self):
        s = Series("wpi", "WPI", {"2026-Q2": 3.2, "2026-Q3": 3.5}, "%", "quarterly", "abs_wpi", "pp", 1)
        html, _ = compare.body(Data(raw={}, manifest={}, registry=registry.load(), series={"wpi": s}), report.label)
        self.assertIn("<noscript><p>The comparison chart needs JavaScript. The main indicators are charted, with data "
                      "tables, in their own sections.</p></noscript>", html)

    def test_controls_that_need_the_script_are_hidden_without_it(self):
        for part in (".cmp-pick", ".cmp-range", ".cmp-fig"):
            with self.subTest(part=part):
                self.assertEqual(declared(media(""), f"html:not(.tabbed) {part}").get("display"), "none")


@unittest.skipUnless(NODE, "needs node")
class ScriptTests(unittest.TestCase):
    def run_page(self, setup: str = "", probe: str = "null", **scenario):
        """Run the page script with setup before it, in the same scope, and return the value of probe afterwards."""
        with tempfile.NamedTemporaryFile("w", suffix=".js") as f:
            f.write(f"{setup}\n{SCRIPT}\nprocess.on('exit',()=>console.log('\\n'+JSON.stringify({probe})));")
            f.flush()
            out = subprocess.run([NODE, str(HARNESS), f.name, json.dumps(scenario)],
                                 capture_output=True, text=True, timeout=60, check=True).stdout
        result, probed = out.splitlines()
        self.assertIsNone(json.loads(result)["error"])
        return json.loads(probed)

    def time_labels(self, periods: dict, setup: str = "") -> list[str]:
        s = Series("s", "S", periods, "%", "monthly", "abs_labour_force", "pp", 1)
        data = compare.payload(Data(raw={}, manifest={}, registry=registry.load(), series={"s": s}), report.label)
        return self.run_page(setup, compare=data, probe="""document.getElementById('cmp').querySelector('.cmp-plot')
            .children[0].children[1].children.filter(x=>x.className==='xtick'||x.attrs.class==='xtick')
            .map(x=>x.textContent)""")

    def test_a_short_time_axis_is_labelled_with_months(self):
        year = {f"2026-{m:02d}": 4.0 + m / 10 for m in range(1, 13)}
        self.assertEqual(self.time_labels(year), ["Mar 2026", "Jun 2026", "Sep 2026", "Dec 2026"])

    def test_dates_on_a_narrow_chart_are_thinned_until_they_fit(self):
        narrow = """Object.defineProperty(document.getElementById('cmp').querySelector('.cmp-plot'),'clientWidth',{value:248});"""
        year = {f"2026-{m:02d}": 4.0 + m / 10 for m in range(1, 13)}
        self.assertEqual(self.time_labels(year, narrow), ["Jun 2026", "Dec 2026"])

    def test_a_long_time_axis_is_labelled_with_years(self):
        years = {f"{y}-{m:02d}": 4.0 + m / 10 for y in (2024, 2025, 2026) for m in range(1, 13)}
        self.assertEqual(self.time_labels(years), ["2025", "2026"])

    def tooltip(self, pointer: int) -> dict:
        """The tooltip after the mouse moves to this x in a window 1000 px wide."""
        setup = """const tipBox=document.getElementById('tip'),svg=document.createElement('svg'),
            hit=document.createElement('rect'),fig=document.createElement('figure');
            Object.defineProperty(tipBox,'offsetWidth',{value:320});fig.dataset.src='ABS, a long title';
            hit.dataset.tip='Oct 2026: 4.9%';svg.closest=()=>fig;svg._qa['[data-tip]']=[hit];
            document._qa['svg.chart']=[svg];"""
        return self.run_page(setup, f"""(hit.dispatch('pointermove',{{pointerType:'mouse',clientX:{pointer},clientY:300}}),
            {{left:tipBox.style.left,text:tipBox.textContent}})""")

    def test_the_tooltip_goes_left_of_a_pointer_near_the_right_edge(self):
        self.assertEqual(self.tooltip(200)["left"], "214px")
        self.assertEqual(self.tooltip(900)["left"], f"{900 - 320 - 14}px")

    def test_the_mouse_tooltip_leaves_the_source_to_the_section(self):
        self.assertEqual(self.tooltip(200)["text"], "Oct 2026: 4.9%")

    # one term and its definition; the stand-in has no popovers, so the page's own fallback opens it
    DEFINITION = """const term=document.createElement('button'),pop=document.createElement('div');pop.id='g-x';
        term.setAttribute('aria-controls','g-x');document._qa['button.term']=[term];
        const byIdBefore=document.getElementById;document.getElementById=id=>id==='g-x'?pop:byIdBefore(id);
        const click=()=>term.dispatch('click',{preventDefault(){},stopPropagation(){}});"""

    def test_a_long_definition_fits_between_the_tab_bar_and_the_bottom(self):
        setup = self.DEFINITION + """innerHeight=568;let scrolled=0;scrollBy=o=>{scrolled=o.top};
            Object.defineProperty(document.querySelector('nav.tabs'),'offsetHeight',{value:48});
            term.getBoundingClientRect=()=>({left:20,top:270,bottom:299,height:29});
            Object.defineProperty(pop,'offsetHeight',{get:()=>Math.min(900,parseFloat(pop.style.maxHeight)||544)});"""
        got = self.run_page(setup, "(click(),{term:270-scrolled,bottom:parseFloat(pop.style.top)+pop.offsetHeight-scrolled})",
                            panels=["summary"])
        self.assertGreaterEqual(got["term"], 48)
        self.assertLessEqual(got["bottom"], 568)

    def test_a_definition_closes_when_the_section_changes(self):
        setup = self.DEFINITION + """const heard={};addEventListener=(t,f)=>{(heard[t]=heard[t]||[]).push(f)};"""
        got = self.run_page(setup, """(click(),{before:pop.classList.contains('open'),
            after:(heard.popstate.forEach(f=>f()),pop.classList.contains('open')),expanded:term.getAttribute('aria-expanded')})""",
                            panels=["summary", "labour"])
        self.assertEqual(got, {"before": True, "after": False, "expanded": "false"})


if __name__ == "__main__":
    unittest.main()
