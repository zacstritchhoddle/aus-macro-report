"""Builds the report page, index.html, from the fetched data.

Every figure, period, date and sentence about the economy is computed from data/*.json when the page is built, so
the page changes whenever a source does. Each section opens with what changed in the latest release, in plain
language (ausmacro/sentences.py), then shows its charts and what the RBA and Treasury said about it, each statement
beside what the data show. Every technical term opens its definition, quoted from the issuing body's own glossary.

Run: python -m ausmacro.report
"""
from __future__ import annotations

import calendar
import datetime as dt
import html
import math
import re
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from . import PROJECT_ROOT, charts, compare, glossary, quotes, sentences as say, story, verdict
from .data import Data, Series, freq, load, shift, target_band
from .fmt import MINUS, esc, period_full

ASSETS = PROJECT_ROOT / "assets"
OUTPUT = PROJECT_ROOT / "index.html"
SHORT_NAME, NAME = "AAMR", "Automated Australian Macroeconomic Report"
# The author asked for this credit. tools/privacy_check.py allows their name in these words only.
AUTHOR = "Zac Stritch-Hoddle, an economics student at the University of Sydney"
# The same page is also served at the repository's github.io address, so the page names the address to share and index.
SITE = "https://aamr.stritchhoddle.com/"
REPOSITORY = "https://github.com/zacstritchhoddle/aus-macro-report"
ZONE = ZoneInfo("Australia/Sydney")
COLOURS = ("--c-infl", "--c-wage", "--c-lab", "--c-ink2")
# Sources read only so the tests can check other sources against them (tests/test_report.py checks the Data API's
# current account against the ABS's Table 4 workbook); nothing on the page is built from them.
CROSS_CHECKS = ("abs_bop_table4",)


# ------------------------------------------------------------------ how a series is named and described

# What each series is called in legends, tables and the Compare list. The publisher's own name for a charted series is
# under the chart's title. A series not named here keeps the publisher's name.
NAMES = {
    "cpi_m_10001": "Inflation", "cpi_m_999902": "Underlying inflation", "cpi_m_104101": "Goods inflation",
    "cpi_m_104104": "Services inflation", "cpi_m_40055": "Electricity prices", "cpi_m_40081": "Automotive fuel prices",
    "cpi_q_999901": "Inflation, quarterly", "cpi_q_999902": "Underlying inflation, quarterly",
    "wpi": "Wage growth", "real_wpi": "Wage growth after inflation",
    "gdp_y": "Economic growth", "gdp_q": "Economic growth, quarterly",
    "gdppc_y": "Growth in GDP per person", "gdppc_q": "Growth in GDP per person, quarterly",
    "business_investment_y": "Business investment growth", "business_investment_q": "Business investment growth, quarterly",
    "goods_balance": "Goods trade balance", "current_account": "Current account balance",
    "aud_usd": "Australian dollar in US dollars", "cash_rate": "Cash rate target",
    "mortgage_rate_outstanding": "Interest rate on existing home loans", "mortgage_rate_new": "Interest rate on new home loans",
    "credit_housing": "Housing debt growth", "credit_owner_occupier": "Owner-occupier housing debt growth",
    "credit_investor": "Investor housing debt growth", "credit_business": "Business debt growth",
    "credit_total": "Total debt growth", "new_loans_q": "New home loans", "new_loans_investor_q": "New home loans to investors",
    "new_loans_owner_occupier_q": "New home loans to owner-occupiers",
}


def label(s: Series) -> str:
    return NAMES.get(s.key, s.name)


# The clauses of a series' basis that a reader needs to find the same series at its publisher.
QUALIFIERS = ("original", "seasonally adjusted", "chain volume measures", "current prices")


def official(d: Data, series: list[Series]) -> str:
    """The publisher's own names for charted series: 'ABS: All groups CPI (original) and Trimmed Mean (seasonally
    adjusted)'. A qualifier they share is given once."""
    marks = [", ".join(c for c in s.basis.split(", ") if c in QUALIFIERS and c not in s.name) for s in series]
    shared = len(set(marks)) == 1
    names = [s.name + (f" ({m})" if m and not shared else "") for s, m in zip(series, marks)]
    listed = ", ".join(names[:-1]) + (" and " if names[1:] else "") + names[-1]
    return f"{d.publisher(series[0].source)}: {listed}" + (f", {marks[0]}" if shared and marks[0] else "")


def note(series: list[Series], p: str) -> str:
    """' (preliminary estimate)' when a series notes the period, or ''."""
    notes = list(dict.fromkeys(s.notes[p] for s in series if p in s.notes))
    return f" ({'; '.join(notes)})" if notes else ""


def short(v: float) -> str:
    """A published forecast as printed: 2.75 stays 2.75, 3.50 is 3.5 and 4.00 is 4."""
    return story.num(v, 2).rstrip("0").rstrip(".")


def kind(v: float) -> str | None:
    """'surplus' or 'deficit' for a balance in $ million, or None for one that rounds to zero as the report shows
    it (story.money prints whole millions under a billion)."""
    return None if round(v) == 0 else ("surplus" if v > 0 else "deficit")


def amount(s: Series, v: float) -> str:
    """A value as the report shows it, with a balance named as a surplus or a deficit."""
    if s.unit == "$m":
        return f"{story.money(v)} {kind(v)}" if kind(v) else "in balance"
    return story.value(s, v)


# ------------------------------------------------------------------ charts

def axis(values: list[float], band: tuple[float, float] | None = None, zero: bool = False) -> tuple[float, float, float]:
    """Axis limits and gridline step: the smallest step of 1, 2, 2.5 or 5 times a power of ten giving at most five
    intervals."""
    lo, hi = min(values), max(values)
    if band:
        lo, hi = min(lo, band[0]), max(hi, band[1])
    if zero:
        lo, hi = min(lo, 0), max(hi, 0)
    span = (hi - lo) or abs(hi) or 1
    step = min(b * 10 ** e for b in (1, 2, 2.5, 5) for e in range(-2, 7) if span / (b * 10 ** e) <= 5)
    a, b = round(math.floor(lo / step) * step, 6), round(math.ceil(hi / step) * step, 6)
    if a == b:  # every value on one gridline: widen by a step each way, so the chart has a scale to draw on
        a, b = round(a - step, 6), round(b + step, 6)
    return a, b, step


def window(s: Series, years: int) -> list[str]:
    if freq(s.latest) == "D":
        return s.periods
    start = shift(s.latest, -years, years=True)
    return [p for p in s.periods if p > start]


def year_labels(keys: list[str]) -> dict[str, str]:
    """A label at the first period of each year, thinned to at most six. A span with fewer than two such periods is
    labelled each half-year instead, so the axis always shows how long it is."""
    firsts = [k for k in keys if k.endswith(("-01", "-Q1"))]
    if len(firsts) < 2:
        return {k: period_full(k).removesuffix(" quarter") for k in keys if k.endswith(("-01", "-07", "-Q1", "-Q3"))}
    step = max(1, math.ceil(len(firsts) / 6))
    return {k: k[:4] for k in firsts[::step]}


def data_table(keys: list[str], series: list[Series], fmt, names: list[str]) -> str:
    rows = [[period_full(k) + note(series, k)] + [fmt(s, s.values[k]) for s in series] for k in reversed(keys)]
    return charts.table(["Date"] + names, rows)


def legend(names: list[str]) -> str:
    if len(names) < 2:
        return ""
    return '<div class="legend">' + "".join(
        f'<span><i style="background:var({c})"></i>{esc(n)}</span>' for n, c in zip(names, COLOURS)) + "</div>"


def figure(cid: str, title: str, sub: str, svg: str, table: str, lg: str = "", src: str = "") -> str:
    return (f'<figure id="{cid}" data-src="{esc(src)}"><figcaption><div class="ftitle" id="{cid}-t">{esc(title)}</div>'
            f'</figcaption><div class="view"><div class="fsub">{esc(sub)}</div>{lg}{svg}{table}</div></figure>')


def subtitle(d: Data, series: list[Series], measure: str, last: str) -> str:
    """What the chart measures, the publisher's names for it, and any note on its latest period."""
    noted = list(dict.fromkeys(s.notes[last] for s in series if last in s.notes))
    return ". ".join([measure, official(d, series)] + [f"{story.period(last)}: {n}" for n in noted])


def pct_fmt(s: Series, v: float) -> str:
    return story.num(v, s.decimals) + ("%" if s.unit == "%" else "")


def line(d: Data, cid: str, keys: list[str], title: str, measure: str, names: list[str] | None = None, years: int = 3,
         band: bool = False, step: bool = False) -> str:
    """A line chart whose title says what it shows. names are the lines' names, when the chart needs its own."""
    series = [d[k] for k in keys]
    names = names or [label(s) for s in series]
    periods = [p for p in window(series[0], years) if all(p in s.values for s in series)]
    b = target_band(d) if band else None
    lo, hi, ystep = axis([s.values[p] for s in series for p in periods], b)
    lines = [{"name": n, "col": c, "data": {p: s.values[p] for p in periods}} for s, n, c in zip(series, names, COLOURS)]
    fmt = lambda v: story.num(v, series[0].decimals) + ("%" if series[0].unit == "%" else "")
    svg = charts.line_chart(cid, lines, lo, hi, ystep, year_labels(periods),
                            band=(b[0], b[1], f"Target {story.band_text(b)}") if b else None, fmt=fmt, step=step)
    return figure(cid, title, subtitle(d, series, measure, periods[-1]), svg, data_table(periods, series, pct_fmt, names),
                  legend(names), source_line(d, series[0]))


def bars(d: Data, cid: str, key: str, title: str, measure: str, years: int = 5) -> str:
    s = d[key]
    periods = window(s, years)
    billions = s.unit == "$m"
    scale = 1000 if billions else 1
    data = {p: s.values[p] / scale for p in periods}
    lo, hi, ystep = axis(list(data.values()), zero=True)
    sign = lambda v: MINUS if round(v, 1) < 0 else "+" if round(v, 1) > 0 else ""  # as printed, so never "−0.0"
    fmt = (lambda v: f"{MINUS if round(v, 1) < 0 else ''}${abs(v):.1f}b") if billions else (lambda v: f"{sign(v)}{abs(v):.1f}%")
    labelled = {periods[-1]}
    svg = charts.vbar_chart(cid, data, lo, hi, ystep, "--c-infl", year_labels(periods), labelled, fmt=fmt)
    table = data_table(periods, [s], lambda x, v: amount(x, v) if billions else pct_fmt(x, v), [label(s)])
    return figure(cid, title, subtitle(d, [s], measure, periods[-1]), svg, table, src=source_line(d, s))


def cite(d: Data, sid: str) -> str:
    """A source in a few words: 'ABS, Consumer Price Index'."""
    return f"{d.publisher(sid)}, {d.short(sid)}"


def source_line(d: Data, s: Series) -> str:
    return cite(d, s.source)


# ------------------------------------------------------------------ official statements beside the data

def quote_pair(q: quotes.Quote, v: verdict.Verdict, d: Data, G: glossary.Glossary) -> str:
    when = f", {story.day(q.date)}" if q.date else ""
    said = (f'<figure class="qq"><blockquote>{G.mark(esc(q.text))}</blockquote>'
            f'<figcaption>{esc(q.publisher)}, <a href="{esc(q.url)}">{esc(q.document)}</a>{esc(when)}</figcaption></figure>')
    s = d[v.series]
    kind = {"consistent": "v-ok", "inconsistent": "v-no", "forecast": "v-fc", "context": "v-ctx"}[v.kind]
    shown = (f'<div class="qd"><div class="verdict {kind}">{esc(v.label)}</div><p>{G.mark(esc(v.text))}</p>'
             f'<p class="qsrc">Data: <a href="{esc(d.read_url(s.source))}">{esc(source_line(d, s))}</a>, '
             f'{esc(story.period(s.latest).removeprefix("the "))}</p></div>')
    return f'<div class="qpair">{said}{shown}</div>'


def worth(q: quotes.Quote, v: verdict.Verdict | None) -> int:
    """How much a statement earns its place: 3 when the data contradict it, 2 when they bear out a judgement, and 1 when
    it forecasts a figure that can be tested later. 0 when the page can say nothing about it, or when it could only
    match: the RBA sets the cash rate, and a figure repeated from the data agrees with the data."""
    if v is None:
        return 0
    if v.kind == "inconsistent":
        return 3
    has_figure = bool(re.search(r"\d", verdict.without_ranges(q.text)))
    if v.kind == "consistent":
        return 0 if v.series == "cash_rate" or has_figure else 2
    return int(v.kind == "forecast" and bool(re.search(r"\d", q.text)))


def statements(section: str, found: dict[str, list[quotes.Quote]], d: Data, G: glossary.Glossary) -> str:
    """At most one statement from each publisher, the first of those worth most, beside what the data show."""
    chosen: dict[str, tuple[int, quotes.Quote, verdict.Verdict]] = {}
    for q in found.get(section, []):
        v = verdict.check(q, d, section)
        if (n := worth(q, v)) and n > chosen.get(q.publisher, (0,))[0]:
            chosen[q.publisher] = (n, q, v)
    if not chosen:
        return ""
    pairs = "".join(quote_pair(q, v, d, G) for _, q, v in chosen.values())
    who = " and ".join(n if n == "Treasury" else f"the {n}" for n in chosen)
    return f'<h3 class="secsub">What {esc(who)} said</h3><div class="qpairs">{pairs}</div>'


# ------------------------------------------------------------------ sections

@dataclass
class Panel:
    id: str
    tab: str
    title: str
    lead: str = ""
    body: str = ""
    sources: list[tuple[str, str]] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)  # the sources the section is built from, for notes on their reads


class Html(str):
    """Markup that is already safe to put in the page as it is, such as a paragraph para has built. Every
    other string that goes into a lead is text, so it is escaped: names, titles and labels come from the data."""


def para(*parts: str | None) -> Html:
    """Sentences joined into one paragraph of HTML: text is escaped, Html is kept as it is."""
    return Html(" ".join(p if isinstance(p, Html) else html.escape(p, quote=False) for p in parts if p))


def lead(*sentences: str | None, more: tuple[str | None, ...] = ()) -> str:
    """The section's main change, then the other moves in a second paragraph."""
    out = '<p class="lede">' + para(*sentences) + "</p>"
    rest = para(*more)
    return out + (f'<p class="lede2">{rest}</p>' if rest else "")


def ids_of(d: Data, *keys: str) -> list[str]:
    """The sources of the named series, and the release page each is published with."""
    out = []
    for k in keys:
        src = d[k].source
        out += [src] + ([r] if (r := d.registry[src].get("release")) else [])
    return list(dict.fromkeys(out))


def data_sources(d: Data, *keys: str) -> list[tuple[str, str]]:
    """The tables the named series are read from. An ABS table is cited by its release page (release_sources), which
    says when it came out; its data link is in About and beside the key indicators."""
    ids = dict.fromkeys(d[k].source for k in keys)
    return [(cite(d, sid), d.read_url(sid)) for sid in ids if not d.registry[sid].get("release") in d.releases]


def release_sources(d: Data, *ids: str) -> list[tuple[str, str]]:
    out = []
    for i in ids:
        r = d.releases.get(i)
        if r:
            when = f", released {story.day(r.release_date)}" if r.release_date else ""
            out.append((f"{cite(d, i)}, {r.reference_period}{when}", r.url))
    return out


def inflation(d: Data) -> Panel:
    head, underlying = d["cpi_m_10001"], d["cpi_m_999902"]
    band = target_band(d)
    where = story.against_band(head.last, band)
    text = lead(say.rate("Inflation", head),
                f"That is {where} the {story.band_text(band)} range the RBA aims for." if where else None,
                more=(say.rate("Underlying inflation", underlying, aside="which leaves out the biggest price rises and falls"),
                      say.over_the_year(("goods prices", d["cpi_m_104101"]), ("services prices", d["cpi_m_104104"]))))
    title = f"Inflation is {where} the RBA's {story.band_text(band)} target" if where else "Inflation over the year"
    body = line(d, "c-cpi", ["cpi_m_10001", "cpi_m_999902"], title, "Change in prices over the year", band=True)
    return Panel("inflation", "Inflation", "Inflation", text, body,
                 release_sources(d, "abs_cpi_release") + data_sources(d, "cpi_m_10001", "cpi_m_999902"),
                 ids=ids_of(d, "cpi_m_10001", "cpi_m_999902") + ["rba_statement"])  # which states the target band


def survey(d: Data, s: Series, movement: str) -> dict | None:
    """The ABS's confidence interval for the latest change in a Labour Force figure, when the table read is for the
    series' latest month."""
    m = d.raw.get("abs_lf_methodology") or {}
    return (m.get("movements") or {}).get(movement) if m.get("to_period") == story.period(s.latest) else None


def survey_rate(d: Data, name: str, key: str, aside: str = "") -> str:
    """A Labour Force rate, 'little changed' when the ABS's interval cannot tell its change from none."""
    found = survey(d, d[key], key)
    return say.rate(name, d[key], (found["lower"], found["upper"]) if found else None, aside)


def labour(d: Data) -> Panel:
    ur = d["unemployment_rate"]
    jobs = survey(d, d["employed"], "employment")
    text = lead(survey_rate(d, "The unemployment rate", "unemployment_rate"),
                more=(say.employment(jobs, d.raw["abs_lf_methodology"]["confidence_level"], d["employed"].latest) if jobs else None,
                      survey_rate(d, "The participation rate", "participation_rate",
                                  "the share of people aged 15 and over in work or looking for it")))
    text += lead(say.pay(d["wpi"], d["cpi_q_999901"], d["real_wpi"]))
    body = (line(d, "c-ur", ["unemployment_rate"], say.year_ago_title("Unemployment is", ur) or "Unemployment rate",
                 "Share of the labour force out of work")
            + line(d, "c-wpi", ["wpi", "cpi_q_999901"], say.wages_title(d["wpi"], d["cpi_q_999901"]),
                   "Change over the year", names=["Wages", "Prices"], years=5))
    return Panel("labour", "Jobs", "Jobs and wages", text, body,
                 release_sources(d, "abs_lf_release", "abs_wpi_release", "abs_cpi_release")
                 + data_sources(d, "unemployment_rate", "wpi", "cpi_q_999901")
                 + ([(cite(d, "abs_lf_methodology"), d.raw["abs_lf_methodology"]["url"])] if jobs else []),
                 ids=ids_of(d, "unemployment_rate", "wpi", "cpi_q_999901") + ["abs_lf_methodology"])


def activity(d: Data) -> Panel:
    q, y, person = d["gdp_q"], d["gdp_y"], d["gdppc_y"]
    same = lambda s: "the quarter" if s.latest == q.latest else None
    invested = d["business_investment_q"]
    text = lead(say.quarter_and_year("The economy", q, y),
                more=(say.quarter_and_year("GDP per person", d["gdppc_q"], person, "fell", same(d["gdppc_q"])),
                      say.quarter_and_year("Business investment", invested, d["business_investment_y"], "fell", same(invested)),
                      say.rate("The household saving ratio", d["saving_ratio"],
                               aside="the share of disposable income households save")))
    body = (bars(d, "c-gdp", "gdp_q", say.growth_title(q), "Change each quarter, after inflation")
            + line(d, "c-gdpy", ["gdp_y", "gdppc_y"],
                   say.pace_title(("GDP per person", person), ("the whole economy", y), "Growth in the economy and GDP per person"),
                   "Change over the year, after inflation", names=["The economy", "GDP per person"], years=5))
    return Panel("activity", "Growth", "Economic growth", text, body,
                 release_sources(d, "abs_na_release") + data_sources(d, "gdp_q", "business_investment_q"),
                 ids=ids_of(d, "gdp_q", "business_investment_q"))


def external(d: Data) -> Panel:
    goods, aud = d["goods_balance"], d["aud_usd"]
    text = lead(say.goods_trade(goods),
                more=(say.current_account(d["current_account"]), say.terms_of_trade(d["tot"]),
                      say.dollar(d["aud_usd_daily"], aud)))
    body = (bars(d, "c-goods", "goods_balance", say.trade_title(goods), "Goods exports minus goods imports, $ billion", years=3)
            + line(d, "c-aud", ["aud_usd"],
                   f"The Australian dollar averaged {story.value(aud, aud.last)} in {story.period(aud.latest)}",
                   "US dollars per Australian dollar, monthly average"))
    return Panel("external", "Trade", "Trade and the dollar", text, body,
                 release_sources(d, "abs_itgs_release", "abs_bop_release", "abs_na_release")
                 + data_sources(d, "goods_balance", "current_account", "tot", "aud_usd"),
                 ids=ids_of(d, "goods_balance", "current_account", "tot", "aud_usd"))


# The RBA's subindices that do not overlap: non-rural commodities include the bulk commodities and base metals.
COMMODITY_TYPES = {"BC": "Bulk commodities", "RC": "Rural commodities", "BM": "Base metals"}


def commodities(d: Data) -> Panel | None:
    """The RBA's Index of Commodity Prices and the ABS's monthly commodity exports. Left out until the index is read."""
    if any(k not in d.series for k in ("icp_AI_AD", "icp_AI_SDR")):
        return None
    aud, sdr = d["icp_m_AI_AD"], d["icp_m_AI_SDR"]
    types = {c: d[f"icp_m_{c}_SDR"] for c in COMMODITY_TYPES
             if f"icp_m_{c}_SDR" in d.series and d[f"icp_m_{c}_SDR"].latest == sdr.latest}
    groups = [d[k] for k in d.series if re.fullmatch(r"exports_\d+", k) and k != "exports_1000"]
    ranked = sorted((g for g in groups if g.latest == max(x.latest for x in groups)), key=lambda g: -g.last)
    text = lead(say.commodity_prices(aud, sdr, note([aud, sdr], sdr.latest)),
                more=(say.commodity_prices_year(d["icp_y_AI_AD"], d["icp_y_AI_SDR"]),
                      say.commodity_types([(COMMODITY_TYPES[c].lower(), s) for c, s in types.items()]) if types else None,
                      say.largest_export(ranked[0]) if ranked else None))
    body = line(d, "c-icp", ["icp_AI_SDR", "icp_AI_AD"], commodity_title(d),
                "Average of 2024/25 = 100. Recent months may be revised",
                names=["In SDR", "In Australian dollars"], years=5)
    yearly = [c for c in types if f"icp_y_{c}_SDR" in d.series]
    if yearly:
        top = max(yearly, key=lambda c: d[f"icp_y_{c}_SDR"].last)
        rising = d[f"icp_y_{top}_SDR"].rounded(d[f"icp_y_{top}_SDR"].last) > 0
        body += line(d, "c-icpsub", [f"icp_y_{c}_SDR" for c in yearly],
                     f"Prices of {COMMODITY_TYPES[top].lower()} have risen most over the year" if rising
                     else "Commodity prices by type", "Change over the year, in SDR",
                     names=[COMMODITY_TYPES[c] for c in yearly], years=5)
    if ranked:
        body += line(d, "c-cexp", [g.key for g in ranked[:len(COLOURS)]],
                     f"{ranked[0].name} earned the most of any commodity export", "$ million a month", years=5)
    sources = [(f"{cite(d, 'rba_icp_release')}, {r['title'].removeprefix('Index of Commodity Prices ')}"
                + (f", released {story.day(r['date'])}" if r.get("date") else ""), r["url"])
               for r in (d.raw.get("rba_icp_release"),) if isinstance(r, dict)]
    keys = ["icp_AI_SDR"] + [g.key for g in ranked[:1]]
    sources += (release_sources(d, "abs_itgs_release") if ranked else []) + data_sources(d, *keys)
    return Panel("commodities", "Commodities", "Commodities", text, body, sources,
                 ids=["rba_icp_release"] + ids_of(d, *keys))


def commodity_title(d: Data) -> str:
    """Prices against a year ago, when both currencies agree on the direction."""
    ways = {(v > 0) - (v < 0) for s in (d["icp_y_AI_AD"], d["icp_y_AI_SDR"]) for v in (s.rounded(s.last),)}
    way = {1: "higher", -1: "lower"}.get(ways.pop()) if len(ways) == 1 else None
    return f"Commodity prices are {way} than a year ago" if way else "Commodity prices in SDR and Australian dollars"


def decision(d: Data) -> tuple[str | None, bool]:
    """The date of the Board's latest decision in the RBA's table of decisions, and whether the statement read is
    the one on that decision.

    The table gives the date each decision took effect, the day after it was announced, so the announcement date is
    taken from the statement when the statement's media release number is the decision's, or else from the RBA's
    meeting schedule: the latest decision date before the change took effect, after the previous change took
    effect. None when neither settles it."""
    cash = d.raw["rba_cash_rate"]
    changes = cash["changes"]
    effective = changes[-1][0]
    before = changes[-2][0] if len(changes) > 1 else ""
    st = d.raw.get("rba_statement") or {}
    board = d.raw.get("rba_board_schedule") or []
    scheduled = max((b["decision_date"] for b in board if before < b["decision_date"] < effective), default=None)
    number = (cash.get("latest") or {}).get("media_release_number")
    if st.get("date") and st["date"] < effective:
        if number and st.get("number"):
            if st["number"] == number:
                return st["date"], True
        elif scheduled and st["date"] == scheduled:
            return st["date"], True
    return scheduled, False


def stale_statement(d: Data) -> dict | None:
    """The statement read, when it is not the one on the latest decision in the table of decisions."""
    st = d.raw.get("rba_statement")
    return st if isinstance(st, dict) and st.get("date") and not decision(d)[1] else None


def policy(d: Data) -> Panel:
    cash = d.raw["rba_cash_rate"]
    st = d.raw.get("rba_statement") or {}
    decided, current = decision(d)
    text = lead(say.decision(cash["changes"], decided), say.year_so_far(cash["changes"], decided),
                say.gap_to_inflation(cash["latest"]["cash_rate_target"], d["cpi_m_999902"]),
                more=(say.rate("The average rate on existing owner-occupier home loans", d["mortgage_rate_outstanding"]),
                      say.debt("Housing debt", d["credit_housing"]),
                      say.home_loans(d["new_loans_q"], d["new_loans_investor_q"], d["new_loans_owner_occupier_q"])))
    body = (line(d, "c-cash", ["cash_rate"], say.cash_rate_title(d["cash_rate"]), "End of each month", years=4, step=True)
            + line(d, "c-credit", ["credit_housing", "credit_business"],
                   say.pace_title(("Business debt", d["credit_business"]), ("housing debt", d["credit_housing"]),
                                  "Growth in housing and business debt"),
                   "Change over the year", names=["Housing debt", "Business debt"]))
    srcs = [(f"{cite(d, 'rba_statement')}, {story.day(st['date'])}", st["url"])] if st.get("url") and current else []
    mr = cash.get("latest") or {}
    if not current and mr.get("media_release_url") and mr.get("media_release_number"):
        srcs.append((f"RBA, media release {mr['media_release_number']}", mr["media_release_url"]))
    srcs.append((cite(d, "rba_cash_rate"), d.read_url("rba_cash_rate")))
    return Panel("policy", "Rates", "Interest rates and borrowing", text, body,
                 srcs + data_sources(d, "cash_rate", "mortgage_rate_outstanding", "credit_housing")
                 + release_sources(d, "abs_cpi_release", "abs_lending_release"),
                 ids=["rba_cash_rate", "rba_statement", "abs_lending_release"]
                 + ids_of(d, "cash_rate", "cpi_m_999902", "mortgage_rate_outstanding", "credit_housing", "new_loans_q"))


def as_printed(text: str) -> str:
    """A figure as the publisher printed it, with a leading hyphen set as the minus sign the page uses and a fraction as
    one character: '3 1/2' is '3½'."""
    for plain, single in (("1/4", "¼"), ("1/2", "½"), ("3/4", "¾")):
        text = re.sub(rf"(?:(?<=\d) |(?<![\d/])){plain}(?!\d)", single, text)
    return MINUS + text[1:] if text.startswith("-") else text


def forecast_table(rows: list, labels: dict[str, str], actual: set[str], fmt=short,
                   printed: list | None = None, shaded: list | None = None) -> str:
    """A forecast table. Each figure is shown as the publisher printed it ("3 1/2", "12.0") where that text was read,
    and otherwise from its value. Outcomes: with the publisher's shaded cells (shaded, [[row, period], ...]), a column
    is headed "(outcome)" only when every figure in it is shaded, and any other shaded figure is shaded here too and
    named an outcome to screen readers; without them, the periods in actual are outcome columns."""
    periods = sorted({p for _, p, _ in rows})
    keys = list(dict.fromkeys(k for k, _, _ in rows if k in labels))
    value = {(k, p): v for k, p, v in rows}
    text = {(k, p): as_printed(t) for k, p, t in printed or [] if isinstance(t, str) and t.strip()}
    marked = {(k, p) for k, p in shaded} if shaded is not None else None
    if marked is None:
        whole = set(actual)
    else:
        whole = {p for p in periods
                 if (cells := [(k, p) for k in keys if (k, p) in value]) and all(c in marked for c in cells)}

    def period(p: str, outcome: bool) -> str:  # printed above each figure on phones, where the headings are out of sight
        return esc(period_full(p).removesuffix(" quarter") if "-Q" in p else p) + (" (outcome)" if outcome else "")

    def cell(k: str, p: str) -> str:
        if (k, p) not in value:
            return "<td></td>"
        shown = esc(text.get((k, p)) or fmt(value[(k, p)]))
        if marked is not None and (k, p) in marked and p not in whole:
            return f'<td class="out" data-p="{period(p, True)}">{shown}<span class="vh"> (outcome)</span></td>'
        return f'<td data-p="{period(p, p in whole)}">{shown}</td>'

    def heading(p: str) -> str:  # the year, or the month and year, is kept on one line
        when, quarter = (period_full(p).removesuffix(" quarter"), " quarter") if "-Q" in p else (p, "")
        return f'<th><span class="nb">{esc(when)}</span>{quarter}{" (outcome)" if p in whole else ""}</th>'

    head = "".join(map(heading, periods))
    body = "".join(f"<tr><th>{esc(labels[k])}</th>" + "".join(cell(k, p) for p in periods) + "</tr>" for k in keys)
    return f'<div class="sbwrap"><table class="fc"><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def basis_note(label: str, notes: list[str] | None) -> str | None:
    """What a forecast table's own notes say a row measures. 'Consumer price index' under Treasury's note 'Employment,
    the consumer price index and the wage price index are through-the-year growth to the June quarter.' measures
    'through-the-year growth to the June quarter'. A row no note names takes the table's general basis, such as the
    RBA's 'Percentage change through the four quarters to quarter shown, unless otherwise specified'. None when the
    notes say neither."""
    if not notes:
        return None
    sentences = [s.strip() for n in notes for s in re.split(r"(?<=\.)\s+", re.sub(r"^\(?[a-z]\)\s*", "", n.strip()))]
    name = re.sub(r"\s*\(.*\)\s*$", "", label).strip().lower()
    for s in sentences:
        # The row must be the subject the note describes: named before the note's verb, and not as part of a longer
        # name ("Real Wage Price Index ... are both deflated by Consumer Price Index" says nothing of the CPI's basis).
        m = re.search(r"^(.*?)\b(?:is|are)\s+(.+?)\.?$", s)
        if name and m and re.search(rf"(?:^|,|\band|\bthe)\s*{re.escape(name)}(?![\w-])", m.group(1).lower()):
            return m.group(2)
    for s in sentences:
        if re.search(r"\bunless otherwise\b", s, re.I):
            s = s.rstrip(".")
            return s[0].lower() + s[1:]
    return None


def note_applies(note: str, shown: list[str]) -> bool:
    """Whether a lettered table note describes something the table shown here has. A note such as "a) Total is equal
    to the sum of amounts from 2025-26 to 2029-30." is keyed to one item of the publisher's table, named before the
    note's verb; under a table without that item (here, no Total column) it would describe nothing on the page. A
    note is left out only when every one of its sentences names, before its verb, an item the table does not show.
    Unlettered notes, such as the source line, and sentences whose subject cannot be read, apply to the whole table."""
    m = re.match(r"\(?[a-z]\)\s*(.+)$", note.strip(), re.S)
    if not m:
        return True
    names = [re.sub(r"\s*\(.*\)\s*$", "", s).strip().lower() for s in shown]
    for sentence in re.split(r"(?<=\.)\s+(?=[A-Z])", m.group(1)):
        v = re.match(r"(.+?)\s+(?:is|are|was|were|measures?|refers?\s+to|includes?|excludes?|equals?)\b", sentence)
        if not v or any(n and re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", v.group(1).lower()) for n in names):
            return True
    return False


def table_notes(notes: list[str] | None, shown: list[str] | None = None) -> str:
    """A forecast table's notes, as the publisher wrote them, folded away, or a plain line when they could not be read.
    With the row labels the table shows, a lettered note about an item it does not show is left out (note_applies)."""
    if not notes:
        return '<p class="tnote">The notes to this table could not be read, so what each figure measures is not shown.</p>'
    kept = "".join(f"<p>{esc(n)}</p>" for n in notes if shown is None or note_applies(n, shown))
    return f'<details class="src"><summary>Notes to this table</summary>{kept}</details>'


# The rows of the RBA's forecast table shown first. The rest are folded away under it.
KEY_FORECASTS = ("cpi", "trimmed_mean", "unemployment_rate", "wpi", "gdp_growth", "household_consumption", "cash_rate")
# What the RBA assumes in order to forecast the rest, by notes (c) to (f) of its table: not its own forecasts.
ASSUMPTIONS = ("cash_rate", "twi", "brent_oil_price", "population_growth")


def ahead(points: list[tuple[str, float]], end, today: dt.date) -> list[tuple[str, float]]:
    """Forecasts for periods that have not ended, or all of them when every period has."""
    return [x for x in points if end(x[0]) >= today] or points


def june_quarter(year: str) -> str:
    """The quarter a financial year ends in: 2026-27 ends in the June quarter 2027."""
    return f"{int(year[:4]) + 1}-Q2"


def rba_forecasts(smp: dict, key: str, basis: str) -> list[tuple[str, float]]:
    """The RBA's forecasts of one measure, without the outcomes it shades, or nothing unless the table's notes confirm
    what the figures measure: a growth rate must never be read as a level."""
    label = (smp.get("labels") or {}).get(key)
    if not label or basis not in f"{label} {basis_note(label, smp.get('notes')) or ''}".lower():
        return []
    shaded = smp.get("actual_cells", smp.get("shaded"))
    outcome = ({(k, p) for k, p in shaded} if shaded is not None else
               {(key, p) for p in smp.get("actual_periods") or []})
    return sorted((p, v) for k, p, v in smp["values"] if k == key and (k, p) not in outcome)


def outlook(d: Data, today: dt.date | None = None) -> Panel:
    today = today or dt.datetime.now(ZONE).date()
    parts, sources, leads = [], [], []
    smp = d.raw.get("rba_smp")
    cpi, jobless = [], []
    if isinstance(smp, dict) and smp.get("values"):
        labels = {k: v + (" (assumption)" if k in ASSUMPTIONS else "") for k, v in (smp.get("labels") or {}).items()}
        notes, issue = smp.get("notes"), story.period(smp["issue"])
        cpi, jobless = rba_forecasts(smp, "cpi", "four quarters"), rba_forecasts(smp, "unemployment_rate", "quarterly")
        coming = lambda points: ahead(points, verdict.period_end, today)
        leads += [say.rba_path("inflation", coming(cpi))] if cpi else []
        leads += [say.rba_path("an unemployment rate", coming(jobless), "It" if cpi else "The RBA")] if jobless else []
        table = lambda rows: forecast_table(rows, labels, set(smp.get("actual_periods") or []),
                                            printed=smp.get("as_printed"),
                                            shaded=smp.get("actual_cells", smp.get("shaded")))
        rows = sorted((r for r in smp["values"] if r[0] in KEY_FORECASTS), key=lambda r: KEY_FORECASTS.index(r[0]))
        others = [r for r in smp["values"] if r[0] not in KEY_FORECASTS]
        parts.append(f'<h3 class="secsub">RBA forecasts, {esc(issue)}</h3><p class="fsub">Change over the year, %, unless '
                     f'marked</p>' + (table(rows) if rows else "")
                     + (f'<details class="src"><summary>More RBA forecasts</summary><p>Shaded figures are outcomes.</p>{table(others)}</details>' if others else "")
                     + table_notes(notes))
        sources.append((f"{cite(d, 'rba_smp')}, {issue}", smp["url"]))
    if newest := quotes.newest_treasury(d, "economic"):
        sid, doc = newest
        dated = f", {story.day(doc['release_date'])}" if doc.get("release_date") else ""
        actual, labels = set(doc.get("outcome_years") or []), doc.get("labels") or {}
        # Treasury keeps each table's notes apart ({"economic": [...], "aggregates": [...]}).
        tnotes = doc.get("notes")
        notes = tnotes.get("economic") if isinstance(tnotes, dict) else tnotes
        anotes = tnotes.get("aggregates") if isinstance(tnotes, dict) else None
        econ, printed = doc["economic"], doc.get("as_printed")
        leads.append(treasury_lead(econ, labels, notes, actual, dict(cpi), dict(jobless), today))
        shown = [labels[k] for k in dict.fromkeys(k for k, _, _ in econ) if k in labels]
        parts.append(f'<h3 class="secsub">Treasury forecasts{esc(dated)}</h3><p class="fsub">{esc(d.short(sid))}, years to '
                     f'June, %</p>' + forecast_table(econ, labels, actual, printed=printed) + table_notes(notes, shown))
        if agg := doc.get("aggregates") or []:
            unit = {"_bn": " ($ billion)", "_pct_gdp": " (% of GDP)"}
            alabels = {f"{k}{suffix}": f"{labels[k]}{text}" for k in labels for suffix, text in unit.items()}
            ashown = [alabels[k] for k in dict.fromkeys(k for k, _, _ in agg) if k in alabels]
            parts.append('<h3 class="secsub">Treasury budget forecasts</h3><p class="fsub">Years to June. A minus sign means a deficit</p>'
                         + forecast_table(agg, alabels, actual, printed=printed) + (table_notes(anotes, ashown) if anotes else ""))
        sources.append((f"{cite(d, sid)}{dated}", doc.get("pdf_url") or d.url(sid)))
    return Panel("outlook", "Forecasts", "Forecasts", lead(*leads) if any(leads) else "", "".join(parts), sources,
                 ids=["rba_smp"] + [k for k, src in d.registry.items() if src.kind == "treasury_index"])


def treasury_lead(econ: list, labels: dict[str, str], notes: list[str] | None, actual: set[str], cpi: dict[str, float],
                  jobless: dict[str, float], today: dt.date) -> str | None:
    """Treasury's next inflation and unemployment forecasts beside the RBA's for the same quarter. None unless the
    table's notes say both are for the June quarter, since only then do the two bodies' figures measure the same thing."""
    if any("june quarter" not in (basis_note(labels.get(k, ""), notes) or "").lower() for k in ("cpi", "unemployment_rate")):
        return None
    of = lambda key: {june_quarter(y): v for k, y, v in econ if k == key and y not in actual}
    inflation, rate = of("cpi"), of("unemployment_rate")
    both = [(q, inflation[q]) for q in sorted(inflation) if q in rate]
    if not both:
        return None
    q = ahead(both, verdict.period_end, today)[0][0]
    return say.treasury_beside_rba(q, (inflation[q], rate[q]),
                                   (cpi[q], jobless[q]) if q in cpi and q in jobless else None)


def next_period(r) -> str | None:
    """The period a release's next issue covers, when its title names the month that period ends in: the Wage Price
    Index of 'December 2026' after the September quarter's is the December quarter 2026."""
    coming = shift(r.period, 1)
    end = verdict.period_end(coming)
    return coming if re.search(rf"\b{end:%B}(?: quarter)? {end:%Y}$", r.next_release_title or "", re.I) else None


def upcoming(d: Data, today: dt.date) -> Panel:
    items = []
    for sid, r in d.releases.items():
        if r.next_release_date and r.next_release_date >= today.isoformat():
            covers = next_period(r)
            name = d.registry[sid].get("plain")
            items.append((r.next_release_date, name if name and covers else r.next_release_title or r.title,
                          covers if name else None, d.publisher(sid), r.url, r.title))
    items.sort(key=lambda x: x[0])
    said = []
    if items:
        day, name, covers = items[0][:3]
        said.append(f"Next: {name}{f' for {story.period(covers)}' if covers else ''}, on {story.weekday(day)}.")
    decided, _ = decision(d)
    # a meeting whose decision the table of decisions already holds is past, even on its own day
    future = [b for b in d.raw.get("rba_board_schedule") or [] if b["decision_date"] >= today.isoformat()
              and not (decided and b["decision_date"] <= decided)]
    if future:
        day = future[0]["decision_date"]
        items.append((day, "interest rate decision", None, "RBA", d.url("rba_board_schedule"), "meeting schedule"))
        said.append(f"The RBA's next interest rate decision is on {story.weekday(day)}.")
        items.sort(key=lambda x: x[0])
    rows = "".join(f'<li><span class="wdate">{esc(story.weekday(day))}</span><span class="wwhat">{esc(name[0].upper() + name[1:])}'
                   f'{esc(", " + story.period(covers).removeprefix("the ")) if covers else ""}</span>'
                   f'<span class="wwhy">{esc(pub)}, <a href="{esc(url)}">{esc(title)}</a></span></li>'
                   for day, name, covers, pub, url, title in items)
    sources = [(cite(d, s), d.url(s)) for s in ("rba_board_schedule",) if s in d.raw]
    return Panel("upcoming", "Coming up", "Coming up", lead(*said) if said else "", f'<ol class="watch">{rows}</ol>',
                 sources, ids=["rba_board_schedule"])


SIZE_ORDER = {"small": 1, "moderate": 2, "large": 3}


def move_rank(s: Series) -> tuple[int, float, float]:
    """How big the latest move is against the series' own earlier moves: first in broad steps (story.size), then the
    share of those moves, as shown, that were smaller, and last the standardised change, which only breaks ties."""
    a, b = s.previous, s.latest
    if not a or story.direction(s, a, b) == 0:
        return (0, 0.0, 0.0)
    p = s.periods
    earlier = [c for c in (story.shown_move(s, x, y) for x, y in zip(p, p[1:]) if y < b) if c]
    move = story.shown_move(s, a, b)
    share = sum(c < move for c in earlier) / len(earlier) if earlier else 0.0
    return (SIZE_ORDER[story.size(s, a, b)], share, abs(story.standardised_change(s)))


# The series each section's first sentence is about, which decides the section that leads the Summary.
LEADS = {"inflation": "cpi_m_10001", "labour": "unemployment_rate", "activity": "gdp_q", "external": "goods_balance",
         "commodities": "icp_AI_AD", "policy": "cash_rate"}


def headline(d: Data, panels: list[Panel]) -> Panel | None:
    """The section whose main figure moved most, for its own history. A change in unemployment that the ABS's survey
    cannot tell from none does not lead."""
    def rank(p: Panel) -> tuple[int, float, float]:
        s = d[LEADS[p.id]]
        found = survey(d, s, s.key)
        return (0, 0.0, 0.0) if found and found["lower"] <= 0 <= found["upper"] else move_rank(s)

    return max((p for p in panels if p.lead and LEADS.get(p.id) in d.series), key=rank, default=None)


def earlier_days(s: Series) -> tuple[str | None, str | None]:
    """For a daily series, its last day in the month before and its last day up to the same date a year before."""
    last = s.latest
    a_year = f"{int(last[:4]) - 1}{last[4:]}"
    before = lambda test: max((p for p in s.periods if test(p)), default=None)
    return before(lambda p: p[:7] < last[:7]), before(lambda p: p <= a_year)


# The five currencies in the SDR, the IMF's basket of major currencies, by the RBA's series for each.
MAJOR = {"FXRUSD": "US dollar", "FXRCR": "Chinese yuan", "FXRJY": "Japanese yen", "FXREUR": "Euro", "FXRUKPS": "British pound"}


def rate_ago(rates: dict[str, float], months: int) -> float | None:
    """The rate the same day some months before the latest, or on the last trading day up to it. None when the nearest
    is more than ten days older, which no run of public holidays explains."""
    latest = max(rates)
    month = shift(latest[:7], -months)
    last_day = calendar.monthrange(int(month[:4]), int(month[5:]))[1]
    wanted = f"{month}-{min(int(latest[8:]), last_day):02d}"
    found = max((p for p in rates if p <= wanted), default=None)
    if not found or (dt.date.fromisoformat(wanted) - dt.date.fromisoformat(found)).days > 10:
        return None
    return rates[found]


def currencies(d: Data) -> str:
    """The Australian dollar against each major currency: what it buys, and its change over a month and a year."""
    table = {sid: s["observations"] for sid, s in d.raw.get("rba_exchange_rates", {}).items() if s.get("observations")}
    if not table:
        return ""
    latest = max(map(max, table.values()))

    def change(rates: dict[str, float], months: int) -> float | None:
        then = rate_ago(rates, months)
        return (rates[latest] / then - 1) * 100 if then else None

    def shown(v: float | None) -> str:
        return "" if v is None else ("+" if round(v, 1) > 0 else "") + story.pct(v)

    rows = "".join(f'<tr><th>{name} <span class="code">{esc(d.raw["rba_exchange_rates"][sid]["units"])}</span></th>'
                   f"<td>{table[sid][latest]:.2f}</td><td>{shown(change(table[sid], 1))}</td>"
                   f"<td>{shown(change(table[sid], 12))}</td></tr>"
                   for sid, name in MAJOR.items() if latest in table.get(sid, {}))
    if not rows:
        return ""
    overall = change(table["FXRTWI"], 12) if latest in table.get("FXRTWI", {}) else None
    lead_in = f"<p>{esc(say.dollar_overall(overall, latest))}</p>" if overall is not None else ""
    return (f'<h2 class="sub">The Australian dollar</h2>{lead_in}<table class="fx"><thead><tr><th>Currency</th><th>1 AUD buys</th>'
            f'<th>Past month</th><th>Past year</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<p class="tnote">{esc(story.day(latest))}. A plus sign means the Australian dollar rose. '
            f'<a href="{esc(d.read_url("rba_exchange_rates"))}">RBA, {esc(d.short("rba_exchange_rates"))}</a></p>')


# What the key indicators measure, in a few words under each name.
MEASURES = {"cpi_m_10001": "over the year", "cpi_m_999902": "trimmed mean, over the year", "wpi": "over the year",
            "gdp_y": "GDP, after inflation, over the year", "goods_balance": "in the month", "current_account": "in the quarter",
            "credit_housing": "over the year", "aud_usd_daily": "latest day"}


def indicator(d: Data, s: Series) -> str:
    """One row of the key indicators: the latest figure, the one before and the one a year earlier."""
    before, ago = earlier_days(s) if freq(s.latest) == "D" else (s.previous, s.year_ago())
    when = lambda p: (story.day(p) if freq(p) == "D" else period_full(p)) + note([s], p)
    cell = lambda p, cls, name: (f'<td class="{cls}" data-l="{name}">{esc(amount(s, s.values[p]))} <span class="per">'
                                 f'{esc(when(p))}</span></td>' if p else f'<td class="{cls}"></td>')
    previous = {"D": "End of previous month", "Q": "Previous quarter"}.get(freq(s.latest), "Previous month")
    name = "Australian dollar" if s.key == "aud_usd_daily" else label(s)
    measure = MEASURES.get(s.key)
    return (f'<tr><th>{esc(name)}{f" <span class=\"per\">{esc(measure)}</span>" if measure else ""}</th>'
            f'<td class="sv">{esc(amount(s, s.last))} <span class="per">{esc(when(s.latest))}</span></td>'
            f'{cell(before, "sprev", previous)}{cell(ago, "sago", "A year earlier")}'
            f'<td class="ssrc"><a href="{esc(d.read_url(s.source))}">{esc(source_line(d, s))}</a></td></tr>')


def summary(d: Data, panels: list[Panel], keys: list[str], G: glossary.Glossary | None = None) -> Panel:
    mark = G.mark if G else str
    top = headline(d, panels)
    first = ""
    if top:
        said = first_sentence(top.lead)
        rest = re.match(r'\s*<p class="lede">(.*?)</p>', top.lead, re.S).group(1)[len(said):].strip()
        first = (f'<div class="qlab">{esc(top.title)}</div><h2 class="q">{said}</h2>'
                 + (f'<p class="answer">{mark(rest)}</p>' if rest else ""))
    changes = "".join(f'<li><a href="#{p.id}">{esc(p.title)}</a>: {mark(first_sentence(p.lead))}</li>' for p in panels
                      if p.lead and p is not top and p.id != "upcoming")
    coming = next((p for p in panels if p.id == "upcoming" and p.lead), None)
    ahead_text = first_sentence(coming.lead).removeprefix("Next: ") if coming else ""
    rows = "".join(indicator(d, d[k]) for k in keys)
    board = ('<h2 class="sub">Key indicators</h2><div class="sbwrap"><table class="sb"><thead><tr><th>Indicator</th>'
             '<th>Latest</th><th>Previous</th><th>A year earlier</th><th>Source</th></tr></thead>'
             f'<tbody>{rows}</tbody></table></div>')
    body = (f'{first}<h2 class="sub">Also in this report</h2><ul class="findings">{changes}</ul>'
            + (f'<p><a href="#upcoming">{esc(coming.title)}</a>: {ahead_text}</p>' if coming else "") + board + currencies(d))
    return Panel("summary", "Summary", "Summary", "", body, ids=[d[k].source for k in keys])


def first_sentence(html: str) -> str:
    """The first sentence of a lead's first paragraph, with none of the paragraph's markup."""
    m = re.match(r'\s*<p class="lede">(.*?)</p>', html, re.S)
    text = m.group(1) if m else html
    end = text.find(". ")
    return text[: end + 1] if end > 0 else text


TERM_COUNT = "\x00terms\x00"


def sydney_day(stamp: str | None) -> str | None:
    """An ISO time from the manifest, such as 2026-12-18T05:32:19Z, as its date in Sydney."""
    if not stamp:
        return None
    t = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(ZONE).date().isoformat()


def is_offline(d: Data, sid: str) -> bool:
    """Whether the publisher answered the latest attempt to read a source by saying its service is unavailable."""
    return bool(re.match(r"HTTPError: HTTP Error 503\b", str(d.status(sid)["last_error"] or "")))


def offline_notes(d: Data) -> list[str]:
    """One short line for each publisher whose services were offline at the latest attempt to read them."""
    known = [sid for sid in d.registry if sid in d.raw or sid in d.releases]
    out = []
    for publisher in dict.fromkeys(d.publisher(sid) for sid in known if is_offline(d, sid)):
        ids = [sid for sid in known if d.publisher(sid) == publisher]
        status = [d.status(sid) for sid in ids if is_offline(d, sid)]
        tried = max((day for x in status if (day := sydney_day(x["checked_at"]))), default=None)
        read = min((day for sid, x in zip([i for i in ids if is_offline(d, i)], status)
                    if (day := sydney_day(x["last_ok_at"] or d.retrieved(sid)))), default=None)
        # A source with no record of its latest attempt says nothing either way.
        some = any((x := d.status(sid))["last_ok_at"] and not x["last_error"] for sid in ids)
        who = publisher if publisher == "Treasury" else f"the {publisher}"
        out.append(story.sentence(f"{'some of ' if some else ''}{who}'s online services were offline"
                                  + (f" on {story.day(tried)}" if tried else "")) + " "
                   + (f"Anything released since {story.day(read)} may be missing here." if read else
                      "The latest releases may be missing here."))
    return out


def read_notes(d: Data, ids: list[str], today: dt.date) -> list[str]:
    """Plain lines on sources whose latest read failed, from the manifest, and on ABS releases whose scheduled date has
    passed while the page read still shows the earlier period. A publisher that is offline is said once, in the Summary
    and in About (offline_notes)."""
    known = [sid for sid in dict.fromkeys(ids) if sid in d.registry and (sid in d.raw or sid in d.releases)]
    out = []
    for sid in known:
        status = d.status(sid)
        if status["last_error"] and not is_offline(d, sid):
            tried, ok = sydney_day(status["checked_at"]), sydney_day(status["last_ok_at"] or d.retrieved(sid))
            on = f" on {story.day(tried)}" if tried else ""
            copy = f"This page uses the copy read on {story.day(ok)}." if ok else "This page uses the last copy saved."
            if str(status["last_error"]).startswith("HeldBack"):
                out.append(f"New figures from {cite(d, sid)} failed our checks{on}. {copy}")
            elif d.registry[sid].kind == "treasury_index":
                # The page shows the newer of the Treasury documents, which may be the other one.
                out.append(f"We could not read {cite(d, sid)}{on}. A newer document may not be shown.")
            else:
                out.append(f"We could not read {cite(d, sid)}{on}. {copy}")
        r = d.releases.get(sid)
        if r and r.next_release_date and r.next_release_date < today.isoformat() and not is_offline(d, sid):
            out.append(f"The {d.publisher(sid)} was due to release {r.next_release_title or 'the next ' + r.title} on "
                       f"{story.day(r.next_release_date)}. It is not here yet.")
    return out


def latest_release(d: Data) -> str:
    """The latest date on which a publisher released data or a document this page uses. An ABS release counts only once
    the figures read reach the period it reports, since its page can be read while the ABS's data service is offline."""
    def reached(sid: str, period: str) -> bool:
        fed = [s for s in d.series.values() if s.source in d.registry and d.registry[s.source].get("release") == sid
               and freq(s.latest) == freq(period)]
        return not fed or any(s.latest >= period for s in fed)

    dates = [r.release_date for sid, r in d.releases.items() if r.release_date and reached(sid, r.period)]
    for sid, content in d.raw.items():
        if sid not in d.registry or sid in CROSS_CHECKS or not isinstance(content, dict):
            continue
        if d.registry[sid].kind == "rba_table":
            dates += [s["publication_date"] for s in content.values() if isinstance(s, dict) and s.get("publication_date")]
        elif d.registry[sid].kind == "treasury_index":
            dates.append(content.get("release_date"))
        elif sid in ("rba_statement", "rba_icp_release"):
            dates.append(content.get("date"))
    return max(filter(None, dates))


def published(d: Data, sid: str) -> str | None:
    """The date the publisher gives its content, where the data hold one: a release's release date, the publication
    date of an RBA table's series, a statement's or release's date, or an issue."""
    content = d.raw.get(sid)
    r = d.releases.get(sid)
    if r and r.release_date:
        return f"released {story.day(r.release_date)}"
    if not isinstance(content, dict):
        return None
    if d.registry[sid].kind == "rba_table":
        dates = [s["publication_date"] for s in content.values() if isinstance(s, dict) and s.get("publication_date")]
        return f"published {story.day(max(dates))}" if dates else None
    if content.get("release_date"):
        return f"released {story.day(content['release_date'])}"
    if isinstance(content.get("date"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", content["date"]):
        return f"dated {story.day(content['date'])}"
    if isinstance(content.get("issue"), str) and re.fullmatch(r"\d{4}-\d{2}", content["issue"]):
        return f"{story.period(content['issue'])} issue"
    return None


def about(d: Data, built: dt.datetime) -> Panel:
    rows, checks = [], []
    for sid, src in d.registry.items():
        if sid not in d.raw:
            continue
        read = sydney_day(d.status(sid)["last_ok_at"] or d.retrieved(sid))
        when = published(d, sid) or (f"read on {story.day(read)}" if read else "")
        item = (f'<li>{esc(src.publisher)}, <a href="{esc(d.read_url(sid))}">{esc(src.title)}</a>'
                f'{esc(", " + when if when else "")}</li>')
        (checks if sid in CROSS_CHECKS else rows).append(item)
    notes = "".join(f'<p class="readnote">{esc(n)}</p>'
                    for n in offline_notes(d) + read_notes(d, list(d.registry), built.date()))
    html = (f"<p>Every figure and sentence about the economy here is worked out by code from {len(rows)} official "
            f"sources. The page rebuilds itself when they publish something new. The {TERM_COUNT} defined terms quote "
            f"the ABS and RBA glossaries. The code is on <a href=\"{REPOSITORY}\">GitHub</a>.</p>"
            f"<p>“Seasonally adjusted” means regular seasonal patterns have been taken out. Recent figures are often "
            f"revised.</p>{notes}<h2 class=\"sub\">Who made this</h2><p>{SHORT_NAME} is built by {esc(AUTHOR)}. It is a "
            f"personal project, not affiliated with the University.</p><details class=\"src\"><summary>All {len(rows)} sources</summary>"
            f"<ul class=\"working\">{''.join(rows)}</ul>")
    if checks:
        html += f'<p>Read only to check the figures above:</p><ul class="working">{"".join(checks)}</ul>'
    return Panel("about", "About", "About", "", html + "</details>")


def comparison(d: Data) -> Panel:
    html, n = compare.body(d, label)
    text = lead(f"Pick up to three of {n} indicators and see them over time. Different units get separate charts.")
    return Panel("compare", "Compare", "Compare indicators", text, html, ids=list(compare.payload(d, label)["sources"]))


# ------------------------------------------------------------------ the page

def render(p: Panel, G: glossary.Glossary, found: dict, d: Data, section: str | None, nav: str,
           today: dt.date | None = None) -> str:
    G.scope()
    notes = read_notes(d, p.ids, today) if today and p.ids else []
    if p.id == "summary":
        notes = offline_notes(d) + notes
    reads = "".join(f'<p class="readnote">{esc(n)}</p>' for n in notes)
    srcs = ""
    if p.sources:
        items = "".join(f'<p><a href="{esc(u)}">{esc(t)}</a></p>' for t, u in dict.fromkeys(p.sources))
        srcs = (f'<section class="row srcs" aria-label="Sources"><div class="main cite"><h3 class="srchead">Sources</h3>'
                f'<div class="srclist">{items}</div></div></section>')
    said = statements(section, found, d, G) if section else ""
    return (f'<section class="panel" id="{p.id}" aria-label="{esc(p.title)}"><h2 class="sec">{esc(p.title)}</h2>'
            f'<section class="row"><div class="main">{G.mark(p.lead)}{reads}{p.body}{said}</div></section>{srcs}{nav}</section>')


def build(d: Data | None = None, now: dt.datetime | None = None) -> str:
    d = d or load()
    now = now or dt.datetime.now(ZONE)
    G = glossary.Glossary(glossary.definitions(d.raw, d.registry))
    found = quotes.collect(d)
    stale = stale_statement(d)
    if stale:  # a statement on an earlier decision is not quoted beside the latest one
        found = {k: [q for q in v if not (q.url == stale.get("url") and q.date == stale.get("date"))]
                 for k, v in found.items()}
    sections = [(inflation(d), "inflation"), (labour(d), "labour"), (activity(d), "activity"),
                (external(d), "external"), (commodities(d), "commodities"), (policy(d), "policy"),
                (outlook(d, now.date()), None), (upcoming(d, now.date()), None)]
    keys = ["cpi_m_10001", "cpi_m_999902", "unemployment_rate", "wpi", "gdp_y", "goods_balance", "current_account",
            "cash_rate", "credit_housing", "aud_usd_daily"]
    sections = [(p, sec) for p, sec in sections if p]
    panels = ([(summary(d, [p for p, _ in sections], keys, G), None), (comparison(d), None)] + sections
              + [(about(d, now), None)])

    def pager(i: int) -> str:
        prev = (f'<a class="prev" href="#{panels[i - 1][0].id}"><span>Previous</span>{esc(panels[i - 1][0].title)}</a>'
                if i else "")
        nxt = (f'<a class="next" href="#{panels[i + 1][0].id}"><span>Next</span>{esc(panels[i + 1][0].title)}</a>'
               if i < len(panels) - 1 else "")
        return f'<nav class="pn" aria-label="Previous and next sections">{prev}{nxt}</nav>'

    body = "".join(render(p, G, found, d, sec, pager(i), now.date()) for i, (p, sec) in enumerate(panels))
    body = body.replace(TERM_COUNT, str(len(G.used)))  # the About panel counts the terms the page defines
    tabs = ('<nav class="tabs" aria-label="Report sections"><div class="tabsin">'
            + "".join(f'<a href="#{p.id}"{" aria-current=\"page\"" if i == 0 else ""}>{esc(p.tab)}</a>'
                      for i, (p, _) in enumerate(panels)) + "</div></nav>")
    released = latest_release(d)
    description = (f"Australia's economy in plain English, from official ABS, RBA and Treasury data. Updated "
                   f"{story.day(now.date().isoformat())}.")
    css, js = (ASSETS / "report.css").read_text(), (ASSETS / "report.js").read_text()
    return f"""<!DOCTYPE html>
<html lang="en-AU">
<head>
<meta charset="utf-8">
<title>{SHORT_NAME}: {NAME}</title>
<meta name="description" content="{esc(description)}">
<meta property="og:title" content="{SHORT_NAME}: {NAME}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{SITE}">
<link rel="canonical" href="{SITE}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Libre+Franklin:wght@400;600;700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<style>{css}</style>
</head>
<body>
<header class="mast">
  <h1>{SHORT_NAME}</h1>
  <div class="kicker">{NAME}</div>
  <div class="issue">{esc(story.period(now.date().isoformat()[:7]))}</div>
  <div class="dateline">Updated {esc(story.day(now.date().isoformat()))}, with data released up to {esc(story.day(released))}</div>
</header>
{tabs}
<main>
{body}
</main>
<footer><div class="fname"><b>{SHORT_NAME}</b> {NAME}</div>Built {esc(now.strftime('%-d %B %Y, %-I.%M %p').replace('AM', 'am').replace('PM', 'pm'))} Sydney time. <a href="{REPOSITORY}">Source code</a></footer>
{G.popovers()}
<div id="tip" role="presentation"></div>
<script>{js}</script>
</body>
</html>
"""


def main() -> None:
    OUTPUT.write_text(build())
    print(f"wrote {OUTPUT.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
