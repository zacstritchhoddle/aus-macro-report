"""Tests on the finished edition page: figures, chart data, writing rules, links, interactions and contrast."""
import html
import json
import os
import re
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

from ausmacro import checks, edition
from ausmacro.fmt import f1, fsign

HERE = Path(__file__).parent
PAGE, CTX = edition.build()


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children, self.text = tag, dict(attrs), parent, [], ""

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def find(self, pred):
        return [n for n in self.walk() if pred(n)]


class Tree(HTMLParser):
    VOID = {"meta", "link", "br", "line", "rect", "circle", "path", "input", "img"}

    def __init__(self, text):
        super().__init__()
        self.root = Node("root", {}, None)
        self.cur = self.root
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in self.VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.text += data


TREE = Tree(PAGE).root
FIGS = TREE.find(lambda n: n.tag == "figure")


def prose_text(with_sources=True):
    t = PAGE if with_sources else re.sub(r'<section class="row srcs".*?</div></div></section>|<div class="gpop".*?</a></div>', " ", PAGE, flags=re.S)
    # charts, scoreboard trends and data tables are checked against their series by their own tests
    t = re.sub(r"<style>.*?</style>|<script>.*?</script>|<div class=\"trend\".*?</dl></div>|<svg.*?</svg>|<details class='tbl'>.*?</details>", " ", t, flags=re.S)
    t = re.sub(r"<blockquote>.*?</blockquote>", " ", t, flags=re.S)
    t = re.sub(r"<head>.*?</head>", " ", t, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t)).split())


def tip_numbers(tip):
    body = tip.split(": ", 1)[1]
    return [float(x.replace("−", "-").replace("+", "")) for x in re.findall(r"[−+-]?\d+(?:\.\d+)?(?=%)", body)]


class FigureTests(unittest.TestCase):
    def test_scoreboard_matches_store(self):
        c = CTX
        rows = TREE.find(lambda n: n.tag == "table" and n.attrs.get("class") == "sb")[0].find(lambda n: n.tag == "tr")[1:]
        got = [(r.find(lambda n: n.tag == "th")[0].text, r.find(lambda n: n.attrs.get("class") == "sv")[0].text) for r in rows]
        want = [("CPI inflation, year-ended", f"{c['CPI_OCT']}%"), ("Trimmed mean inflation, year-ended", f"{c['TM_OCT']}%"),
                ("Unemployment rate", f"{c['ur_now']:.1f}%"), ("Real Wage Price Index growth, year-ended", f"{fsign(c['real_wpi_sep26'])}%"),
                ("Real GDP per capita growth, year-ended", f"{fsign(c['GDPPC_Y'])}%"), ("Cash rate target", f"{c['CASH_NOW']:.2f}%"),
                ("Housing credit growth, year-ended", f"{c['HOUSING_CREDIT']}%"), ("Current account balance", "−$" + f"{abs(c['CA_BN']):.1f}b")]
        self.assertEqual(got, want)
        self.assertEqual([v for _, v in got], ["4.9%", "3.8%", "4.9%", "−0.5%", "+0.5%", "4.85%", "6.7%", "−$37.7b"])
        # the comparison column, against the store
        comp = [r.find(lambda n: n.tag == "td")[2].text for r in rows]
        self.assertEqual(comp[0], "RBA target range 2 to 3%")
        self.assertEqual(comp[2], f"ABS trend estimate {c['UR_TREND']}%")
        self.assertEqual(comp[3], f"WPI {c['WPI_SEP']}%, CPI {f1(c['cpi_sa'][c['wpi_q'][-1]])}%")
        self.assertIn(f"{c['cash_start_2026']:.2f}% at the start of 2026", comp[5])
        self.assertEqual(comp[4], f"Implied population growth about {c['pop_growth']:.1f}%")
        self.assertEqual(comp[6], f"{c['bor']['HOUSING_CREDIT_PY']}% in Oct 2025")
        self.assertEqual(comp[7], "Jun qtr 2026 revised to −$" + f"{abs(c['CA_PREV_BN']):.1f}b")
        # the cash rate period names the date the rate last moved, not the hold
        period = rows[5].find(lambda n: n.tag == "td")[1].text
        self.assertTrue(period.startswith("Effective 4 Nov 2026"), period)

    def test_scoreboard_recent_periods_match_their_series(self):
        """Each card's short table: the same period a year earlier and the latest three, oldest first, from the stored series."""
        import datetime as dt
        from ausmacro.fmt import mlabel, qlabel
        c = CTX
        rows = TREE.find(lambda n: n.tag == "table" and n.attrs.get("class") == "sb")[0].find(lambda n: n.tag == "tr")[1:]
        pct = lambda v: f1(v) + "%"
        bn = lambda v: ("−" if v < 0 else "") + f"${abs(v) / 1000:.1f}b"
        def picks(data, label):
            keys = list(data); back = 4 if "-Q" in keys[-1] else 12
            if back == 4:
                label = lambda k, f=label: f(k).replace(" ", " qtr ", 1)
            return [(label(k), data[k]) for k in [keys[-1 - back]] + keys[-3:]]
        cash = [(dt.date.fromisoformat(d).strftime("%-d %b %Y"), r) for d, r in c["cash_changes"][:-1] if d >= "2026-01-01"]
        want = {"CPI inflation, year-ended": (picks(c["cpi_m"], mlabel), pct, "Year-ended, monthly"),
                "Trimmed mean inflation, year-ended": (picks(c["tm"], qlabel), pct, "Quarterly CPI, year-ended, seasonally adjusted"),
                "Unemployment rate": (picks(c["unemp"], mlabel), pct, "Monthly, seasonally adjusted"),
                "Real Wage Price Index growth, year-ended": (picks(c["real_wpi"], qlabel), lambda v: fsign(v) + "%", "Year-ended, quarterly"),
                "Cash rate target": (cash, lambda v: f"{v:.2f}%", "Changes in 2026, by effective date"),
                "Current account balance": (picks(c["wld"]["ca"], qlabel), bn, "Quarterly, seasonally adjusted"),
                "Real GDP per capita growth, year-ended": ([("Real GDP", c["GDP_Y"]), ("Real GDP per capita", c["GDPPC_Y"]), ("Real NNDI per capita", c["RNNDIPC_Y"])],
                                                           lambda v: fsign(v) + "%", "Year-ended to Sep qtr 2026"),
                "Housing credit growth, year-ended": ([("Housing", c["HOUSING_CREDIT"]), ("Business", c["bor"]["BUSINESS_CREDIT"]), ("Total credit", c["bor"]["TOTAL_CREDIT"])],
                                                      pct, "Year-ended to Oct 2026, by credit aggregate")}
        no_latest = {"Trimmed mean inflation, year-ended", "Real GDP per capita growth, year-ended", "Housing credit growth, year-ended"}
        yago = {"CPI inflation, year-ended", "Trimmed mean inflation, year-ended", "Unemployment rate", "Real Wage Price Index growth, year-ended", "Current account balance"}
        self.assertEqual(len(cash), c["rises_2026"])  # every 2026 change is listed, and each was a rise
        seen = []
        for r in rows:
            name = r.find(lambda n: n.tag == "th")[0].text
            tr = r.find(lambda n: n.attrs.get("class") == "trend")
            if name not in want:
                self.assertEqual(tr, [], name)
                continue
            seen.append(name)
            data, fmt, cap = want[name]
            t0 = tr[0]
            self.assertEqual(t0.find(lambda n: n.attrs.get("class") == "tcap")[0].text, cap, name)
            got = [(d.text, dd.text) for d, dd in zip(t0.find(lambda n: n.tag == "dt"), t0.find(lambda n: n.tag == "dd"))]
            self.assertEqual(got, [(p, fmt(x)) for p, x in data], name)
            classes = [n.attrs.get("class") for n in t0.find(lambda n: n.tag == "div" and "rpr" in n.attrs.get("class", ""))]
            self.assertEqual(classes[-1].endswith(" last"), name not in no_latest, name)
            self.assertEqual("yago" in classes[0], name in yago, name)
            self.assertEqual(sum("last" in x for x in classes[:-1]) + sum("yago" in x for x in classes[1:]), 0, name)
        self.assertEqual(len(seen), 8)
        # the card headline and the table's last row agree where they measure the same thing
        self.assertEqual(want["CPI inflation, year-ended"][0][-1][1], c["CPI_OCT"])
        self.assertEqual(round(want["Unemployment rate"][0][-1][1], 1), round(c["ur_now"], 1))

    def test_executive_summary_is_seven_labelled_points_and_short(self):
        block = re.search(r'<ul class="findings">(.*?)</ul>', PAGE, re.S).group(1)
        items = re.findall(r"<li>(.*?)</li>", block, re.S)
        found = [re.match(r'<strong><a href="#([a-z]+)">(.*?):</a></strong>', li) for li in items]
        labels = [m.group(2) for m in found]
        # in the order of the section pages, each opening its own section
        self.assertEqual(labels, ["External sector", "Activity", "Labour market", "Wages", "Inflation", "Monetary policy", "Outlook"])
        for m in found:
            self.assertIn(f'id="{m.group(1)}"', PAGE)
        for li in items:
            words = html.unescape(re.sub(r"<[^>]+>", "", li)).split()
            self.assertLessEqual(len(words), 36, " ".join(words))
        # the summary comes first, ahead of the In focus question and the indicators
        self.assertLess(PAGE.index("Executive summary"), PAGE.index("In focus"))
        self.assertLess(PAGE.index("In focus"), PAGE.index("Key economic indicators"))

    def test_every_number_in_the_prose_is_accounted_for(self):
        c = CTX
        vals = [c[k] for k in c if k.isupper() and isinstance(c[k], (int, float))]
        vals += list(c["CAPITALS"].values()) + [c["ur_now"], c["ur_year_ago"], c["ur_prev"], c["ep_now"], c["ep_year_ago"],
                 c["real_wpi"][c["wpi_q"][-5]], *[x for x in c["fc"].values()],
                 c["real_wpi_sep26"], c["pop_growth"], c["cash_start_2026"], c["cpi_sa"]["2026-Q3"],
                 c["SMP_UR_DEC26"], c["SMP_CPI_DEC27"], c["SMP_TM_DEC27"]]
        allowed = set()
        for v in vals:
            allowed |= {f"{abs(v):.1f}", f"{abs(v):.2f}", f"{abs(v):,.0f}", f"{abs(v):g}"}
        # dates, ages, the target band and the minus sign forms
        allowed |= {str(y) for y in range(2019, 2029)} | {str(d) for d in range(1, 32)} | {"15", "2", "3"}
        allowed |= {str(len(c["all_claims"]))} | {str(x) for x in c["tally"].values()}
        found = [x.rstrip(",") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", prose_text(with_sources=False))]
        unexplained = sorted({x for x in found if x not in allowed})
        self.assertEqual(unexplained, [])

    def test_derived_values_recomputed_independently(self):
        from decimal import Decimal as D
        c = CTX
        for q in c["wpi_q"]:
            exact = ((1 + D(str(c["wpi"][q])) / 100) / (1 + D(str(c["cpi_sa"][q])) / 100) - 1) * 100
            self.assertAlmostEqual(c["real_wpi"][q], float(exact), places=10)
        self.assertEqual(f"{c['pop_growth']:.1f}", "1.4")
        self.assertEqual(c["tm_rises"], 5)
        self.assertEqual(c["neg_run"], 4)
        self.assertEqual(c["rises_2026"], 5)
        self.assertEqual(round(c["real_cash"]), 1)
        self.assertEqual(c["tm_high_since"], "2024-Q2")


class ChartDataTests(unittest.TestCase):
    def svg(self, label):
        return next(n for n in TREE.find(lambda n: n.tag == "svg") if n.attrs.get("aria-labelledby") == f"{label}-t")

    def tips(self, label):
        return [n.attrs["data-tip"] for n in self.svg(label).walk() if "data-tip" in n.attrs]

    def check_line(self, label, *series, digits=1):
        tips = self.tips(label)
        self.assertEqual(len(tips), len(series[0]))
        for tip, vals in zip(tips, zip(*[list(s.values()) for s in series])):
            self.assertEqual(tip_numbers(tip), [round(v, digits) for v in vals], tip)

    def test_line_charts_match_their_series(self):
        c = CTX
        self.check_line("c1", c["cpi_m"])
        self.check_line("c1q", c["cpi_sa"])
        self.check_line("c3", c["tm"], c["wm"])
        self.check_line("c4n", c["wpi"], {q: c["cpi_sa"][q] for q in c["wpi_q"]})
        for lab, key in (("c5a", "unemp"), ("c5b", "emppop"), ("c5c", "partic")):
            self.check_line(lab, c[key])
            self.check_line(lab + "1", {m: v for m, v in c[key].items() if m >= "2025-10"})
        self.check_line("c7", c["cash_series"], digits=2)

    def test_bar_charts_match_their_values(self):
        c = CTX
        self.assertEqual([tip_numbers(t)[0] for t in self.tips("c4")], [round(v, 1) for v in c["real_wpi"].values()])
        self.assertEqual([tip_numbers(t)[0] for t in self.tips("c2")], [v for _, v in c["measures"]])
        self.assertEqual([tip_numbers(t)[0] for t in self.tips("c6")], [c["GDP_Y"], c["GDPPC_Y"], c["RNNDIPC_Y"]])

    def money(self, label):
        return [float(re.search(r"([−-]?)\$(\d+(?:\.\d+)?)b", t).group(0).replace("−", "-").replace("$", "").replace("b", "")) for t in self.tips(label)]

    def test_new_section_charts_match_their_values(self):
        c = CTX
        self.assertEqual([tip_numbers(t)[0] for t in self.tips("c8")], [c["HOUSING_CREDIT"], c["BUSINESS_CREDIT"], c["TOTAL_CREDIT"]])
        self.assertEqual(self.money("c9"), [round(v / 1000, 1) for v in c["wld"]["goods"].values()])
        self.assertEqual(self.money("c10"), [round(v / 1000, 1) for v in c["wld"]["ca"].values()])
        aud = [float(re.search(r"US\$(\d\.\d+)", t).group(1)) for t in self.tips("c11")]
        from ausmacro import series
        xru, _ = series.csv_series("bis_xru_m")
        self.assertEqual(aud, [round(1 / x, 3) for x in xru.values()])
        self.assertEqual(round(1 / xru["2026-11"], 2), c["AUD_M"])

    def test_world_figures_agree_with_their_releases(self):
        from ausmacro import series
        from ausmacro.sources.abs_release import number
        itgs, _ = series.facts("abs_itgs_release")
        bop, _ = series.facts("abs_bop_release")
        g, ca = CTX["wld"]["goods"], CTX["wld"]["ca"]
        self.assertEqual(g["2026-10"], number(itgs["goods_balance"]))
        self.assertEqual(ca["2026-Q3"], number(bop["current_account_balance"]))

    def test_treasury_table_matches_the_stored_forecasts(self):
        from ausmacro.sections._kit import fdec
        fc = CTX["tsy"]["fc"]
        cells = [n for n in TREE.find(lambda n: n.tag == "table" and n.attrs.get("class") == "fc")[0].walk() if n.attrs.get("class") in ("fnow", "fwas")]
        texts = [n.text for n in cells]
        want = []
        for key in ("real_gdp", "cpi", "wpi", "unemployment_rate"):
            for y in ("2026_27", "2027_28"):
                want += [fdec(fc[(key, y, "myefo")]), f"(Budget {fdec(fc[(key, y, 'budget')])})"]
        self.assertEqual(texts, want)

    def test_cash_rate_matches_the_bis_copy_of_the_rba_series(self):
        from ausmacro import series
        bis, _ = series.csv_series("bis_cbpol")
        common = [m for m in CTX["cash_series"] if m in bis]
        self.assertGreater(len(common), 40)
        for m in common:
            self.assertAlmostEqual(CTX["cash_series"][m], bis[m], places=6, msg=m)

    def test_cash_rate_chart_follows_the_rba_table(self):
        # independent: walk the RBA rows month by month
        rows = CTX["cash_rows"]
        for m, v in CTX["cash_series"].items():
            y, mm = map(int, m.split("-"))
            last_day = f"{m}-31"
            expected = [lvl for d, _, lvl in rows if d[:7] <= m][-1]
            self.assertEqual(v, expected, m)


class WritingTests(unittest.TestCase):
    def test_no_dashes_or_semicolons_outside_official_quotes(self):
        t = prose_text()
        self.assertEqual(re.findall(r".{20}[–—;].{20}", t), [])
        self.assertEqual(re.findall(r".{10} - .{10}", t), [])

    def test_rba_quotes_are_word_for_word_from_the_archived_statement(self):
        doc = " ".join(CTX["stmt"].values())
        for quote, *_ in CTX["claims"]:
            self.assertTrue(checks.quote_found(quote, doc), quote)

    def test_treasury_quotes_are_word_for_word_from_the_archived_myefo_text(self):
        from ausmacro import series
        doc, _ = series.text("treasury_myefo", "quotes.txt")
        for quote, *_ in CTX["tsy_claims"]:
            self.assertTrue(checks.quote_found(quote, doc), quote)
        self.assertEqual(len(CTX["tsy_claims"]), 3)

    def test_watch_list_is_in_the_future_and_dated(self):
        for d, *_ in CTX["watch"]:
            self.assertGreater(d, edition.EDITION_DATE)


class LinkTests(unittest.TestCase):
    def test_every_source_link_passed_the_link_check(self):
        log = json.loads((HERE / "link_check_2026-12-16.json").read_text())["results"]
        links = {n.attrs["href"] for n in TREE.find(lambda n: n.tag == "a")}
        self.assertTrue(links)
        ids = {n.attrs.get("id") for n in TREE.walk()}
        for href in links:
            if href.startswith("#"):
                self.assertIn(href[1:], ids, href)
                continue
            self.assertTrue(log.get(href, {}).get("ok"), href)


class GlossaryTests(unittest.TestCase):
    def test_every_term_opens_a_defined_popover(self):
        from ausmacro import glossary
        entries = glossary.load()
        terms = TREE.find(lambda n: n.tag == "button" and n.attrs.get("class") == "term")
        pops = {n.attrs["id"]: n for n in TREE.find(lambda n: n.attrs.get("class") == "gpop")}
        self.assertGreater(len(terms), 25)
        # one popover per term, and each section page gives a term its button once, on first use there
        self.assertEqual({b.attrs["popovertarget"] for b in terms}, set(pops))
        for panel in TREE.find(lambda n: n.tag == "section" and n.attrs.get("class") == "panel"):
            ids = [n.attrs["popovertarget"] for n in panel.find(lambda n: n.tag == "button" and n.attrs.get("class") == "term")]
            self.assertEqual(len(ids), len(set(ids)), panel.attrs["id"])
        for b in terms:
            target = b.attrs["popovertarget"]
            self.assertEqual(b.attrs["aria-controls"], target)
            self.assertEqual(b.attrs["aria-expanded"], "false")
            p = pops[target]
            self.assertIn("popover", p.attrs)
            gid = target[2:]
            e = entries[gid]
            self.assertEqual(html.unescape(p.find(lambda n: n.attrs.get("class") == "gterm")[0].text), e["term"])
            self.assertEqual(html.unescape(p.find(lambda n: n.tag == "p")[0].text), e["definition"])
            self.assertEqual(p.find(lambda n: n.tag == "a")[0].attrs["href"], e["url"])

    def test_glossary_entries_are_short_plain_and_sourced(self):
        from ausmacro import glossary
        log = json.loads((HERE / "link_check_2026-12-16.json").read_text())["results"]
        for gid, e in glossary.load().items():
            self.assertTrue(e["definition"] and e["source_title"], gid)
            self.assertLessEqual(len(e["definition"].split()), 30, gid)
            self.assertEqual(re.findall(r"[–—;]", e["definition"]), [], gid)
            self.assertTrue(e["url"].startswith("https://"), gid)
            self.assertTrue(log.get(e["url"], {}).get("ok"), gid)


class MobileTests(unittest.TestCase):
    """The phone layout: a phone version of every chart, definitions as a closable bottom sheet,
    no definition hidden in a view that starts hidden, table roles on the tables that reflow into cards, and the
    rendered page measured in headless Chromium at phone widths."""

    def test_every_chart_has_a_desktop_and_a_phone_version_with_the_same_readouts(self):
        by_chart = {}
        for n in TREE.find(lambda n: n.tag == "svg" and "chart" in n.attrs.get("class", "").split()):
            by_chart.setdefault(n.attrs["aria-labelledby"], []).append(n)
        self.assertEqual(len(by_chart), 19)  # c1, c1q, c2, c3, c4, c4n, c5a to c5c and c5a1 to c5c1, c6, c7, c7y, c8 to c11
        for cid, svgs in by_chart.items():
            self.assertEqual([s.attrs["class"] for s in svgs], ["chart chart-d", "chart chart-m"], cid)
            self.assertEqual(svgs[1].attrs["viewbox"].split()[2], "340", cid)
            # distinct readouts in order (a phone bar carries its readout on the bar and on its larger tap area)
            tips = [list(dict.fromkeys(html.unescape(n.attrs["data-tip"]) for n in s.walk() if "data-tip" in n.attrs)) for s in svgs]
            self.assertTrue(tips[0], cid)
            self.assertEqual(tips[0], tips[1], cid)

    def test_every_definition_has_a_close_button_for_itself(self):
        for p in TREE.find(lambda n: n.attrs.get("class") == "gpop"):
            first = p.children[0]
            self.assertEqual((first.tag, first.attrs.get("class")), ("button", "gclose"), p.attrs["id"])
            self.assertEqual(first.attrs["popovertarget"], p.attrs["id"])
            self.assertEqual(first.attrs["popovertargetaction"], "hide")
            self.assertEqual(first.attrs["aria-label"], "Close")

    def test_no_definition_sits_only_in_a_view_that_starts_hidden(self):
        for b in TREE.find(lambda n: n.tag == "button" and n.attrs.get("class") == "term"):
            n = b.parent
            while n is not None:
                self.assertFalse(n.attrs.get("class") == "view" and "hidden" in n.attrs, b.attrs["data-g"])
                n = n.parent

    def test_tables_that_become_cards_keep_their_table_roles(self):
        for cls in ("sb", "fc"):
            tables = TREE.find(lambda n: n.tag == "table" and n.attrs.get("class") == cls)
            self.assertEqual(len(tables), 1, cls)
            tb = tables[0]
            self.assertEqual(tb.attrs.get("role"), "table", cls)
            for n in tb.walk():
                want = {"thead": "rowgroup", "tbody": "rowgroup", "tr": "row", "td": "cell"}.get(n.tag)
                if n.tag == "th":
                    want = "rowheader" if n.attrs.get("scope") == "row" else "columnheader"
                if want:
                    self.assertEqual(n.attrs.get("role"), want, f"{cls} {n.tag}")

    @unittest.skipUnless((Path(os.environ.get("HEADLESS_DIR", "/opt/headless")) / "node_modules" / "puppeteer-core").exists(),
                         "headless Chromium not installed")
    def test_rendered_page_at_phone_widths(self):
        import tempfile
        root = HERE.parent
        page = root / "editions" / "2026-12" / "index.html"
        page.write_text(PAGE)  # measure exactly what these tests built
        n_terms = len(TREE.find(lambda n: n.tag == "button" and n.attrs.get("class") == "term"))
        with tempfile.TemporaryDirectory() as out:
            subprocess.run(["node", str(root / "tools" / "shoot.mjs"), str(page), out, "320,360,375,390,430,1280"],
                           check=True, capture_output=True, text=True, timeout=900)
            report = json.loads((Path(out) / "layout_report.json").read_text())
        self.assertEqual(len(report), 12)  # six widths, light and dark
        for key, r in report.items():
            self.assertEqual(r["overflowX"], 0, key)       # no sideways scrolling
            self.assertEqual(r["wide"], [], key)           # nothing wider than the screen
            self.assertEqual(r["taps"], [], key)           # every tap target at least 44 px
            self.assertEqual(r["hiddenTerms"], [], key)    # every definition reachable without switching views
            self.assertEqual(r["popsBad"], [], key)        # each opens on screen and closes by a tap outside
            self.assertEqual(r["popsChecked"], n_terms, key)
            if not key.startswith("320"):
                self.assertEqual(r["small"], [], key)      # no text under 12 px from 360 up
        res = subprocess.run(["node", str(root / "tools" / "metrics.mjs"), str(page), "320,360,375,390,430,520,768,1280"],
                             check=True, capture_output=True, text=True, timeout=900)
        for line in res.stdout.strip().splitlines():
            w, m = line.split(" ", 1)
            w, m = int(w), json.loads(m)
            self.assertEqual(m["overflowX"], 0, w)
            self.assertFalse(m["scoreboardScrolls"], w)
            self.assertEqual(m["visibleCharts"], {"m": 13} if w < 520 else {"d": 13}, w)
            floor = 11 if w == 320 else 12.5 if w < 520 else 11
            for k, px in m["chartText"].items():
                self.assertGreaterEqual(px, floor, f"{w} {k}")
            self.assertGreaterEqual(float(m["body"].rstrip("px")), 17, w)
            self.assertEqual(len(m["trends"]), 8, w)
            for tr in m["trends"]:
                self.assertGreaterEqual(tr["minText"], 17, w)   # periods and values at least body size
                self.assertGreaterEqual(tr["capText"], 14, w)   # the small capitals caption
                self.assertTrue(tr["inside"], w)                # nothing spills out of its card
                self.assertGreaterEqual(tr["rows"], 3, w)


class InteractionTests(unittest.TestCase):
    def test_structure(self):
        for f in FIGS:
            fid = f.attrs["id"]
            self.assertTrue(f.attrs.get("data-src"), fid)
            views = f.find(lambda n: n.attrs.get("class") == "view")
            buttons = f.find(lambda n: n.tag == "button" and "data-v" in n.attrs)
            self.assertEqual([v.attrs["data-v"] for v in views][: len(buttons)] if buttons else [], [b.attrs["data-v"] for b in buttons], fid)
            self.assertEqual(["hidden" in v.attrs for v in views], [False] + [True] * (len(views) - 1), fid)
            marks = f.find(lambda n: n.tag == "rect" and n.attrs.get("class") in ("hit", "bar"))
            self.assertTrue(marks and all("data-tip" in m.attrs for m in marks), fid)
            self.assertTrue(f.find(lambda n: n.tag == "details"), fid)  # table view
        for d in TREE.find(lambda n: n.attrs.get("class") == "src"):
            self.assertTrue(d.find(lambda n: n.tag == "summary"))
            self.assertTrue(d.find(lambda n: n.tag == "a" and n.attrs["href"].startswith("https://")))

    def test_script_behaviour_in_a_simulated_page(self):
        script = re.search(r"<script>(.*?)</script>", PAGE, re.S).group(1)
        subprocess.run(["node", "--check", "-"], input=script, text=True, check=True)
        figures = []
        for f in FIGS:
            views = []
            for v in f.find(lambda n: n.attrs.get("class") == "view"):
                svgs = [{"xh": bool(s.find(lambda n: n.attrs.get("class") == "xh")),
                         "tips": [{"tip": html.unescape(n.attrs["data-tip"]), "x": n.attrs.get("data-x")}
                                  for n in s.walk() if "data-tip" in n.attrs]}
                        for s in v.find(lambda n: n.tag == "svg")]
                views.append({"key": v.attrs["data-v"], "hidden": "hidden" in v.attrs, "svgs": svgs})
            figures.append({"id": f.attrs["id"], "src": html.unescape(f.attrs["data-src"]), "views": views,
                            "buttons": [b.attrs["data-v"] for b in f.find(lambda n: n.tag == "button" and "data-v" in n.attrs)]})
        terms = [{"gid": b.attrs["data-g"], "target": b.attrs["aria-controls"]}
                 for b in TREE.find(lambda n: n.tag == "button" and n.attrs.get("class") == "term")]
        pops = [n.attrs["id"][2:] for n in TREE.find(lambda n: n.attrs.get("class") == "gpop")]
        res = subprocess.run(["node", str(HERE / "js_harness.mjs")], input=json.dumps({"script": script, "figures": figures, "terms": terms, "popovers": pops}),
                             text=True, capture_output=True, check=True)
        out = json.loads(res.stdout)
        self.assertEqual(out["hover_failed"], [])
        self.assertEqual(out["toggle_failed"], [])
        self.assertGreater(out["hover_checked"], 300)
        self.assertEqual(out["toggles_checked"], 8)
        self.assertEqual(out["term_failed"], [])
        self.assertEqual(out["terms_native"], len(terms))
        self.assertEqual(out["terms_fallback"], len(terms))
        InteractionTests.js_result = out


class ContrastTests(unittest.TestCase):
    def pairs(self):
        css = re.search(r"<style>(.*?)</style>", PAGE, re.S).group(1)
        return {k: (a, b) for k, a, b in re.findall(r"--([\w-]+):light-dark\((#[0-9a-f]{6}),(#[0-9a-f]{6})\)", css)}

    def test_text_meets_aa(self):
        p = self.pairs()
        css = re.search(r"<style>(.*?)</style>", PAGE, re.S).group(1)
        verdicts = re.findall(r"\.v-\w+\{color:light-dark\((#[0-9a-f]{6}),(#[0-9a-f]{6})\)\}", css)
        for mode in (0, 1):
            bg = p["bg"][mode]
            for name in ("ink", "ink2", "link"):
                self.assertGreaterEqual(checks.contrast_ratio(p[name][mode], bg), 4.5, (name, mode))
            for v in verdicts:
                self.assertGreaterEqual(checks.contrast_ratio(v[mode], bg), 4.5, (v, mode))
            self.assertGreaterEqual(checks.contrast_ratio(bg, p["ink"][mode]), 4.5)  # pressed toggle

    def test_chart_lines_and_bars_meet_aa_for_graphics(self):
        p = self.pairs()
        for mode in (0, 1):
            for name in ("c-infl", "c-wage", "c-lab", "ink2", "ink"):
                self.assertGreaterEqual(checks.contrast_ratio(p[name][mode], p["bg"][mode]), 3.0, (name, mode))
