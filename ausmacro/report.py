"""Builds the report page, index.html, from the fetched data.

Every figure, period, date and sentence about the economy is computed from data/*.json when the page is built, so
the page changes whenever a source does. Each section opens with what changed in the latest release, in plain
language, then shows its charts and what the RBA, Treasury and the ABS said about it, each statement beside what the
data show. Every technical term opens its definition, quoted from the issuing body's own glossary.

Run: python -m ausmacro.report
"""
from __future__ import annotations

import datetime as dt
import html
import math
import re
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from . import PROJECT_ROOT, charts, compare, explain, glossary, quotes, story, verdict
from .data import Data, Series, freq, load, shift, target_band
from .fmt import MINUS, esc, period_full

ASSETS = PROJECT_ROOT / "assets"
OUTPUT = PROJECT_ROOT / "index.html"
REPOSITORY = "https://github.com/zacstritchhoddle/aus-macro-report"
ZONE = ZoneInfo("Australia/Sydney")
COLOURS = ("--c-infl", "--c-wage", "--c-lab", "--c-ink2")
# Sources read only so the tests can check other sources against them (tests/test_report.py checks the Data API's
# current account against the ABS's Table 4 workbook); nothing on the page is built from them.
CROSS_CHECKS = ("abs_bop_table4",)


# ------------------------------------------------------------------ how a series is named and described

def credit_name(s: Series) -> str:
    """A credit series named by what is borrowed, keeping the RBA's qualifier: 'Housing credit', 'Business credit
    (including select financial businesses)'."""
    head, _, rest = s.name.partition(" including ")
    return f"{head} credit" + (f" (including {rest})" if rest else "")


def label(s: Series) -> str:
    """A series' name as a table or chart label: credit series are named by what is borrowed."""
    if s.key.startswith("credit_"):
        return credit_name(s)
    return s.name


def note(series: list[Series], p: str) -> str:
    """' (preliminary estimate)' when a series notes the period, or ''."""
    notes = list(dict.fromkeys(s.notes[p] for s in series if p in s.notes))
    return f" ({'; '.join(notes)})" if notes else ""


def mid_name(name: str) -> str:
    """A name mid sentence, keeping the capitals of a proper name it starts with: 'Wage Price Index deflated by the
    All groups CPI' reads 'the Wage Price Index deflated by the All groups CPI'."""
    m = re.match(r"(?:[A-Z][a-z]+ ){2,}[A-Z][a-z]+\b", name)
    return f"the {name}" if m and m.end() < len(name) and not name.startswith("The ") else story.mid(name)


def phrase(s: Series) -> str:
    """How a series reads as the subject of a sentence: 'annual CPI inflation', 'the unemployment rate'."""
    name = mid_name(s.name)
    if s.key.startswith("cpi_"):
        core = s.name.removeprefix("All groups, ").removeprefix("All groups ").removesuffix(" component")
        core = core.removesuffix(", seasonally adjusted")
        return f"annual {core if core.isupper() or 'CPI' in core else core.lower()} inflation"
    if s.key.startswith("credit_"):
        return f"{s.basis.split(', ')[0]} in {story.mid(credit_name(s))}"
    if s.basis.startswith("year-ended % change"):
        return f"annual growth in {name}"
    if s.basis.startswith("quarterly % change"):
        return f"quarterly growth in {name}"
    if s.unit == "rate":
        return "the " + s.name.split(" in ")[0]
    return name


def growth_text(s: Series, p: str | None = None) -> str:
    """'gross domestic product grew 0.3% in the September quarter 2026', or '... over the year to ...'."""
    p = p or s.latest
    v = s.values[p]
    name = phrase(s).removeprefix("annual growth in ").removeprefix("quarterly growth in ")
    word = "grew" if s.rounded(v) > 0 else ("fell" if s.rounded(v) < 0 else "was unchanged")
    amount = "" if s.rounded(v) == 0 else f" {story.pct(abs(v), s.decimals)}"
    when = f"over the year to {story.period(p)}" if s.basis.startswith("year-ended") else f"in {story.period(p)}"
    return f"{name} {word}{amount} {when}"


def kind(v: float) -> str | None:
    """'surplus' or 'deficit' for a balance in $ million, or None for one that rounds to zero as the report shows
    it (story.money prints whole millions under a billion)."""
    return None if round(v) == 0 else ("surplus" if v > 0 else "deficit")


def balance_text(s: Series) -> str:
    """'the balance on goods was a surplus of $1.5 billion in October 2026, smaller than the $4.0 billion surplus in
    September'."""
    v, p = s.last, s.latest
    k = kind(v)
    out = (f"{story.mid(s.name)} was a {k} of {story.money(v)} in {story.period(p)}" if k
           else f"{story.mid(s.name)} was in balance in {story.period(p)}")
    if s.previous:
        a = s.values[s.previous]
        la, _ = story.pair(s.previous, p)
        if kind(a) != k:
            out += f", after a {kind(a)} of {story.money(a)} in {la}" if kind(a) else f", after being in balance in {la}"
        elif k and story.money(a) != story.money(v):
            out += f", {'larger' if abs(v) > abs(a) else 'smaller'} than the {story.money(a)} {kind(a)} in {la}"
    return out


def change_text(s: Series) -> str:
    """The latest move of any series, in the form that suits it."""
    if s.unit == "$m":
        return balance_text(s)
    if s.basis.startswith("quarterly % change"):
        return growth_text(s)
    text = story.moved(s, name=phrase(s))
    extra = story.highest_since(s) or story.over_year(s)
    return f"{text}, {extra}" if extra else text


def short(v: float) -> str:
    """A published forecast as printed: 2.75 stays 2.75, 3.50 is 3.5 and 4.00 is 4."""
    return story.num(v, 2).rstrip("0").rstrip(".")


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
    """A label at the first period of each year, thinned to at most six."""
    firsts = [k for k in keys if k.endswith(("-01", "-Q1"))]
    step = max(1, math.ceil(len(firsts) / 6))
    return {k: k[:4] for k in firsts[::step]}


def data_table(keys: list[str], series: list[Series], fmt) -> str:
    rows = [[period_full(k) + note(series, k)] + [fmt(s, s.values[k]) for s in series] for k in reversed(keys)]
    return charts.table(["Period"] + [label(s) for s in series], rows)


def legend(series: list[Series]) -> str:
    if len(series) < 2:
        return ""
    return '<div class="legend">' + "".join(
        f'<span><i style="background:var({c})"></i>{esc(label(s))}</span>' for s, c in zip(series, COLOURS)) + "</div>"


def figure(cid: str, title: str, sub: str, svg: str, table: str, lg: str = "", src: str = "") -> str:
    return (f'<figure id="{cid}" data-src="{esc(src)}"><figcaption><div class="ftitle" id="{cid}-t">{esc(title)}</div>'
            f'</figcaption><div class="view"><div class="fsub">{esc(sub)}</div>{lg}{svg}{table}</div></figure>')


def pct_fmt(s: Series, v: float) -> str:
    return story.num(v, s.decimals) + ("%" if s.unit == "%" else "")


def line(d: Data, cid: str, keys: list[str], years: int = 3, band: bool = False, step: bool = False) -> str:
    series = [d[k] for k in keys]
    periods = [p for p in window(series[0], years) if all(p in s.values for s in series)]
    b = target_band(d) if band else None
    lo, hi, ystep = axis([s.values[p] for s in series for p in periods], b)
    lines = [{"name": label(s), "col": c, "data": {p: s.values[p] for p in periods}} for s, c in zip(series, COLOURS)]
    fmt = lambda v: story.num(v, series[0].decimals) + ("%" if series[0].unit == "%" else "")
    svg = charts.line_chart(cid, lines, lo, hi, ystep, year_labels(periods),
                            band=(b[0], b[1], f"Target {story.band_text(b)}") if b else None, fmt=fmt, step=step)
    title = (" and ".join(label(s) for s in series) + f", {story.period(periods[0])} to {story.period(periods[-1])}"
             + note(series, periods[-1]))
    bases = list(dict.fromkeys(s.basis for s in series))
    sub = bases[0] if len(bases) == 1 else ". ".join(
        ", ".join([label(s)] + [x for x in s.basis.split(", ") if x.lower() not in label(s).lower()]) for s in series)
    return figure(cid, title, sub[0].upper() + sub[1:], svg,
                  data_table(periods, series, pct_fmt), legend(series), source_line(d, series[0]))


def bars(d: Data, cid: str, key: str, years: int = 5) -> str:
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
    title = f"{s.name}, {story.period(periods[0])} to {story.period(periods[-1])}{note([s], periods[-1])}"
    sub = s.basis[0].upper() + s.basis[1:] + (", $ billion" if billions else "")
    table = data_table(periods, [s], lambda x, v: amount(x, v) if billions else pct_fmt(x, v))
    return figure(cid, title, sub, svg, table, src=source_line(d, s))


def source_line(d: Data, s: Series) -> str:
    return f"{d.publisher(s.source)}, {d.title(s.source)}"


# ------------------------------------------------------------------ official statements beside the data

def quote_pair(q: quotes.Quote, v: verdict.Verdict | None, d: Data, G: glossary.Glossary) -> str:
    when = f", {story.day(q.date)}" if q.date else ""
    said = (f'<figure class="qq"><blockquote>{G.mark(esc(q.text))}</blockquote>'
            f'<figcaption>{esc(q.publisher)}, <a href="{esc(q.url)}">{esc(q.document)}</a>{esc(when)}</figcaption></figure>')
    if v is None:
        return f'<div class="qpair qsolo">{said}</div>'
    s = d[v.series]
    kind = {"consistent": "v-ok", "inconsistent": "v-no", "forecast": "v-fc", "context": "v-ctx"}[v.kind]
    shown = (f'<div class="qd"><div class="verdict {kind}">{esc(v.label)}</div><p>{G.mark(esc(v.text))}</p>'
             f'<p class="qsrc">Data: <a href="{esc(d.read_url(s.source))}">{esc(source_line(d, s))}</a>, '
             f'{esc(story.period(s.latest))}</p></div>')
    return f'<div class="qpair">{said}{shown}</div>'


def statements(section: str, found: dict[str, list[quotes.Quote]], d: Data, G: glossary.Glossary) -> str:
    items = found.get(section, [])
    if not items:
        return ""
    pairs = "".join(quote_pair(q, verdict.check(q, d, section), d, G) for q in items)
    names = list(dict.fromkeys(q.publisher for q in items))
    names = [n if n == "Treasury" else f"the {n}" for n in names]
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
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
    """Markup that is already safe to put in the page as it is, such as an explainer's quote with its link. Every
    other string that goes into a lead is text, so it is escaped: names, titles and labels come from the data."""


def para(*parts: str | None) -> Html:
    """Sentences joined into one paragraph of HTML: text is escaped, Html is kept as it is."""
    return Html(" ".join(p if isinstance(p, Html) else html.escape(p, quote=False) for p in parts if p))


def why(d: Data, key: str, direction: int) -> Html:
    """The explainer's sentence on a move, as Html (explain.quote escapes the sentence and builds its link)."""
    return Html(explain.quote(d, key, direction))


def lead(*sentences: str | None, more: tuple[str | None, ...] = ()) -> str:
    """The section's main change and what it means, then the other moves in a second paragraph."""
    out = '<p class="lede">' + para(*sentences) + "</p>"
    rest = para(*more)
    return out + (f'<p class="lede2">{rest}</p>' if rest else "")


def first_move(d: Data, s: Series) -> str:
    """The latest move and what the RBA's explainers say such a move means."""
    way = story.direction(s, s.previous, s.latest) if s.previous else 0
    return para(story.sentence(change_text(s)), why(d, s.key, way))


def ids_of(d: Data, *keys: str) -> list[str]:
    """The sources of the named series, and the release page each is published with."""
    out = []
    for k in keys:
        src = d[k].source
        out += [src] + ([r] if (r := d.registry[src].get("release")) else [])
    return list(dict.fromkeys(out))


def data_sources(d: Data, *keys: str) -> list[tuple[str, str]]:
    out = []
    for k in keys:
        src = d[k].source
        item = (f"{d.publisher(src)}, {d.title(src)}", d.read_url(src))
        if item not in out:
            out.append(item)
    return out


def release_sources(d: Data, *ids: str) -> list[tuple[str, str]]:
    out = []
    for i in ids:
        r = d.releases.get(i)
        if r:
            when = f", released {story.day(r.release_date)}" if r.release_date else ""
            out.append((f"{d.publisher(i)}, {r.title}, {r.reference_period}{when}", r.url))
    return out


def inflation(d: Data) -> Panel:
    head, tm = d["cpi_m_10001"], d["cpi_m_999902"]
    band = target_band(d)
    where = story.against_band(head.last, band)
    target = (f"That is {where} the RBA's {story.band_text(band)} target range" if where else None)
    dh = story.direction(head, head.previous, head.latest)
    text = lead(story.sentence(change_text(head)), story.sentence(target), why(d, head.key, dh),
                more=(story.sentence(change_text(tm)),
                      story.sentence(change_text(d["cpi_m_104104"])), story.sentence(change_text(d["cpi_m_104101"]))))
    body = line(d, "c-cpi", ["cpi_m_10001", "cpi_m_999902"], band=True)
    return Panel("inflation", "Inflation", "Inflation", text, body,
                 release_sources(d, "abs_cpi_release") + data_sources(d, "cpi_m_10001", "cpi_m_999902"),
                 ids=ids_of(d, "cpi_m_10001", "cpi_m_999902") + ["rba_statement"])  # which states the target band


def labour(d: Data) -> Panel:
    ur = d["unemployment_rate"]
    text = lead(first_move(d, ur), more=(story.sentence(change_text(d["participation_rate"])),
                story.sentence(change_text(d["wpi"])), story.sentence(growth_text(d["real_wpi"]))))
    body = line(d, "c-ur", ["unemployment_rate"]) + sampling(d) + line(d, "c-wpi", ["wpi", "cpi_q_999901"], years=5)
    return Panel("labour", "Labour", "Jobs and wages", text, body,
                 release_sources(d, "abs_lf_release", "abs_wpi_release")
                 + data_sources(d, "unemployment_rate", "wpi", "cpi_q_999901")
                 + ([("ABS, " + d.title("abs_lf_methodology"), d.raw["abs_lf_methodology"]["url"])]
                    if "abs_lf_methodology" in d.raw else []),
                 ids=ids_of(d, "unemployment_rate", "wpi", "cpi_q_999901") + ["abs_lf_methodology"])


def sampling(d: Data) -> str:
    """Whether the ABS's own confidence interval says the month's change in employment is clear of sampling error."""
    m = d.raw.get("abs_lf_methodology") or {}
    e = (m.get("movements") or {}).get("employment")
    s = d["employed"]
    if not e or not s.previous or m.get("to_period") != story.period(s.latest):
        return ""
    change, lo, hi = e["change"], e["lower"], e["upper"]
    # A change or a bound that rounds to zero at the precision story.people prints is no change, not a rise or a fall,
    # and an interval that reaches no change, as printed, does not rule it out.
    shown = lambda v: 0 if story.people(v) == story.people(0) else v
    clear = not (shown(lo) <= 0 <= shown(hi))
    way = (f"{'rose' if change > 0 else 'fell'} by an estimated {story.people(change)}" if shown(change)
           else "was estimated to be unchanged")
    level = round(m["confidence_level"] * 100)
    sign = lambda v: f"a {'rise' if v > 0 else 'fall'} of {story.people(v)}" if shown(v) else "no change"
    verdict_text = ("so the change is larger than sampling error alone would explain" if clear
                    else "so the survey can't tell whether employment really changed")
    return (f"<p>Employment {way} in {story.period(s.latest)}. "
            f"The ABS's {level}% confidence interval for that change runs from {sign(lo)} to {sign(hi)}, "
            f"{verdict_text}.</p>")


def activity(d: Data) -> Panel:
    q, y = d["gdp_q"], d["gdp_y"]
    dq = story.direction(q, q.previous, q.latest)
    # The year's figure takes its own verb when it moves the other way from the quarter's, so a fall in the
    # quarter is never read as a fall over the year.
    qv, yv = q.rounded(q.last), y.rounded(y.last)
    year = (story.pct(abs(y.last), y.decimals) if (qv > 0) == (yv > 0) and qv and yv else
            f"{'grew' if yv > 0 else 'fell'} {story.pct(abs(y.last), y.decimals)}" if yv else "was unchanged")
    text = lead(story.sentence(growth_text(q) + f", and {year} over the year"),
                why(d, "gdp_q", dq), more=(story.sentence(growth_text(d["gdppc_y"])),
                story.sentence(change_text(d["saving_ratio"])), story.sentence(growth_text(d["business_investment_q"]))))
    body = bars(d, "c-gdp", "gdp_q") + line(d, "c-gdpy", ["gdp_y", "gdppc_y"], years=5)
    return Panel("activity", "Activity", "Economic activity", text, body,
                 release_sources(d, "abs_na_release") + data_sources(d, "gdp_q", "business_investment_q"),
                 ids=ids_of(d, "gdp_q", "business_investment_q"))


def external(d: Data) -> Panel:
    goods, ca, aud = d["goods_balance"], d["current_account"], d["aud_usd"]
    daily = d["aud_usd_daily"]
    da = story.direction(goods, goods.previous, goods.latest)
    text = lead(story.sentence(balance_text(goods)), why(d, "goods_balance", da), more=(story.sentence(balance_text(ca)),
                story.sentence(change_text(d["tot"])),
                story.sentence(change_text(aud) + f", and was {story.value(daily, daily.last)} on {story.day(daily.latest)}")))
    body = bars(d, "c-goods", "goods_balance", years=3) + line(d, "c-aud", ["aud_usd"], years=3)
    return Panel("external", "External", "Trade, the current account and the dollar", text, body,
                 release_sources(d, "abs_itgs_release", "abs_bop_release")
                 + data_sources(d, "goods_balance", "current_account", "tot", "aud_usd", "aud_usd_daily"),
                 ids=ids_of(d, "goods_balance", "current_account", "tot", "aud_usd"))


def _terms(s: Series) -> str:
    """'SDR terms' or 'A$ terms', from the series' basis."""
    m = re.search(r"([^,]+ terms)", s.basis)
    return m.group(1).strip() if m else ""


def _change(s: Series, p: str) -> str:
    """'fell 3.0%', 'rose 0.6%' or 'was unchanged' for a % change series."""
    v = s.rounded(s.values[p])
    return "was unchanged" if v == 0 else f"{'rose' if v > 0 else 'fell'} {story.pct(abs(v), s.decimals)}"


def commodities(d: Data) -> Panel | None:
    """The RBA's Index of Commodity Prices and the ABS's monthly commodity exports. Left out until the index is read."""
    if "icp_m_AI_SDR" not in d.series:
        return None
    m, y = d["icp_m_AI_SDR"], d["icp_y_AI_SDR"]
    shown: list[tuple[str, str]] = []  # every change the lead prints, to say which the RBA's release states

    def change(s: Series, p: str) -> str:
        shown.append((s.key, p))
        return _change(s, p)

    first = (f"The RBA's Index of Commodity Prices {change(m, m.latest)} in {_terms(m)} in {story.period(m.latest)}"
             + note([m], m.latest))
    if m.previous:
        first += f", after it {change(m, m.previous)} in {story.pair(m.previous, m.latest)[0]}"
    record = story.highest_since(m)
    if record and (m.last > 0) == record.startswith("the highest"):
        first += f", its largest monthly {'rise' if m.last > 0 else 'fall'} since {record.split(' since ', 1)[1]}"
    year = f"Over the year to {story.period(y.latest)} it {change(y, y.latest)} in {_terms(y)}"
    if "icp_y_AI_AD" in d.series:
        a = d["icp_y_AI_AD"]
        other = change(a, a.latest)
        if other.split()[0] == _change(y, y.latest).split()[0]:
            other = other.split(" ", 1)[-1]
        year += f" and {other} in {_terms(a)}"
    more = []
    if "icp_m_AIS_SDR" in d.series:
        sm, sy = d["icp_m_AIS_SDR"], d["icp_y_AIS_SDR"]
        more.append(story.sentence(f"measured with spot prices, the index {change(sm, sm.latest)} in {_terms(sm)} in "
                                   f"{story.period(sm.latest)} and {change(sy, sy.latest)} over the year"))

    subs = sorted((d[k] for k in d.series if re.fullmatch(r"icp_m_[A-Z]{2}_SDR", k) and k != "icp_m_AI_SDR"
                   and d[k].latest == m.latest), key=lambda s: -s.last)
    if subs:
        parts = [f"{story.mid(s.name.rsplit(', ', 1)[0])} {change(s, s.latest)}" for s in subs]
        more.append(story.sentence(f"among the subindices in {_terms(m)}, " + ", ".join(parts[:-1])
                                   + (" and " if len(parts) > 1 else "") + parts[-1]))
    if any(k not in d.stated for k in shown) and "icp_AI_SDR" in d.series:
        dp = d["icp_AI_SDR"].decimals
        more.append(story.sentence(
            ("these changes are" if not any(k in d.stated for k in shown) else
             "the changes the RBA's release does not state are")
            + f" calculated from index levels published to {story.count_word(dp)} decimal place{'s' if dp > 1 else ''}"))
    groups = [d[k] for k in d.series if re.fullmatch(r"exports_\d+", k) and k != "exports_1000"]
    if groups and "exports_1000" in d.series:
        p = d["exports_1000"].latest
        now = [g for g in groups if p in g.values]
        top = max(now, key=lambda g: g.values[p])
        ago = shift(p, -1, years=True)
        text = (f"the largest commodity export in {story.period(p)} was {story.mid(top.name)}, "
                f"worth {story.money(top.values[p])}")
        if ago in top.values:
            change = top.diff(ago, p)
            text += f", {story.pct(abs(change))} {'more' if change > 0 else 'less'} than a year earlier"
        more.append(story.sentence(text))
        total = sum(g.values[p] for g in now)
        share = total / d["exports_1000"].values[p] * 100
        more.append(story.sentence(f"the {story.count_word(len(now))} commodity export groups tracked here made up "
                                   f"{story.pct(share, 0)} of Australia's goods exports in {story.period(p)}"))
        if all(ago in g.values for g in now):
            before = sum(g.values[ago] for g in now)
            more.append(why(d, "commodity_exports", (total > before) - (total < before)))
    text = lead(story.sentence(first), story.sentence(year), why(d, "icp", (m.rounded(m.last) > 0) - (m.rounded(m.last) < 0)),
                more=tuple(more))
    body = line(d, "c-icp", [k for k in ("icp_AI_SDR", "icp_AI_AD") if k in d.series], years=5)
    sub_y = [k.replace("icp_m_", "icp_y_") for k in (s.key for s in subs)][:len(COLOURS)]
    if sub_y:
        body += line(d, "c-icpsub", sub_y, years=5)
    if groups:
        ranked = sorted(groups, key=lambda g: -g.last)[:len(COLOURS)]
        body += line(d, "c-cexp", [g.key for g in ranked], years=5)
    sources = [(f"{d.publisher(sid)}, {r['title']}" + (f", released {story.day(r['date'])}" if r.get("date") else ""),
                r["url"]) for sid in ("rba_icp_release",) if isinstance(r := d.raw.get(sid), dict)]
    sources += release_sources(d, "abs_itgs_release")
    sources += data_sources(d, *[k for k in ("icp_AI_SDR", "exports_1000") if k in d.series])
    return Panel("commodities", "Commodities", "Commodity prices and exports", text, body, sources,
                 ids=["rba_icp_release"] + ids_of(d, *[k for k in ("icp_AI_SDR", "exports_1000") if k in d.series]))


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
    changes = cash["changes"]
    last = changes[-1]
    st = d.raw.get("rba_statement") or {}
    board = board_name(d)
    decided, current = decision(d)
    act = ("left the cash rate target at" if last[1] == 0 else
           ("raised the cash rate target to" if last[1] > 0 else "lowered the cash rate target to"))
    opening = (f"On {story.day(decided)} the {board} {act} {story.pct(last[2], 2)}" if decided else
               f"The {board}'s latest decision, which took effect on {story.day(last[0])}, {act} {story.pct(last[2], 2)}")
    stale = stale_statement(d)
    unread = (f"The RBA statement read for this page, dated {story.day(stale['date'])}, is not the statement on this "
              f"decision, so it is not quoted here" if stale else None)
    year = (decided or last[0])[:4]
    moves = [c for c in changes if c[0][:4] == year and c[1] != 0]
    ups, downs = sum(c[1] > 0 for c in moves), sum(c[1] < 0 for c in moves)
    moved = []
    if ups:
        moved.append(f"raised the rate {story.times(ups)}")
    if downs:
        moved.append(f"lowered {'it' if ups else 'the rate'} {story.times(downs)}")
    so_far = f"It has {' and '.join(moved)} in {year}" if moved else f"It has not changed the rate in {year}"
    tm = d["cpi_m_999902"]
    gap = cash["latest"]["cash_rate_target"] - tm.last
    real = (f"The cash rate target is {story.num(abs(gap), 2)} percentage points {'above' if gap >= 0 else 'below'} "
            f"{phrase(tm)} of {story.pct(tm.last, tm.decimals)} in {story.period(tm.latest)}")
    earlier = real_gap_before(d)
    then = (f"Before the {story.period(tm.latest, year=False)} figure was released on {story.day(earlier[0])}, the "
            f"target was {story.num(abs(earlier[1]), 2)} percentage points {'above' if earlier[1] >= 0 else 'below'} "
            f"the {story.period(tm.previous)} figure of {story.pct(tm.values[tm.previous], tm.decimals)}"
            if earlier else None)
    text = lead(story.sentence(opening), story.sentence(unread), story.sentence(so_far),
                para(story.sentence(real), story.sentence(then), why(d, "real_cash_rate", policy_direction(d))),
                more=(story.sentence(change_text(d["mortgage_rate_outstanding"])),
                      story.sentence(change_text(d["credit_housing"])), story.sentence(growth_text(d["new_loans_q"]))))
    body = (line(d, "c-cash", ["cash_rate"], years=4, step=True)
            + line(d, "c-credit", ["credit_housing", "credit_business"]))
    srcs = [(f"RBA, {st['title']}, {story.day(st['date'])}", st["url"])] if st.get("url") and current else []
    mr = cash.get("latest") or {}
    if not current and mr.get("media_release_url") and mr.get("media_release_number"):
        srcs.append((f"RBA, media release {mr['media_release_number']}", mr["media_release_url"]))
    srcs.append((f"{d.publisher('rba_cash_rate')}, {d.title('rba_cash_rate')}", d.read_url("rba_cash_rate")))
    return Panel("policy", "Policy", "Interest rates and credit", text, body,
                 srcs + data_sources(d, "cash_rate", "cpi_m_999902", "mortgage_rate_outstanding", "credit_housing")
                 + release_sources(d, "abs_lending_release"),
                 ids=["rba_cash_rate", "rba_statement", "abs_lending_release"]
                 + ids_of(d, "cash_rate", "cpi_m_999902", "mortgage_rate_outstanding", "credit_housing", "new_loans_q"))


def target_on(d: Data, day: str) -> float | None:
    """The cash rate target in force on a day: RBA table F1's observation on that day or the business day before,
    or, before F1 begins or without it, the level the table of decisions set."""
    f1 = ((d.raw.get("rba_cash_rate_target") or {}).get("FIRMMCRTD") or {}).get("observations") or {}
    earlier = [k for k in f1 if k <= day]
    if earlier:
        return f1[max(earlier)]
    levels = [lvl for eff, _, lvl in d.raw["rba_cash_rate"]["changes"] if eff <= day]
    return levels[-1] if levels else None


def real_gap_before(d: Data) -> tuple[str, float] | None:
    """The day the latest trimmed mean figure was released and, on the day before it, the gap between the cash rate
    target then in force and the trimmed mean figure then latest. None when the CPI release read is not the one
    that published the latest figure."""
    tm = d["cpi_m_999902"]
    release = d.releases.get(d.registry[tm.source].get("release") or "")
    if not (tm.previous and release and release.release_date and release.period == tm.latest):
        return None
    day = (dt.date.fromisoformat(release.release_date) - dt.timedelta(days=1)).isoformat()
    target = target_on(d, day)
    return (release.release_date, target - tm.values[tm.previous]) if target is not None else None


def real_direction(d: Data) -> int:
    """Whether the gap the page shows, the cash rate target now less the latest trimmed mean figure, is wider (1),
    narrower (-1) or the same (0) as it was on the day before that figure was released, judged at the two decimal
    places the page shows. 0 when the earlier gap is not known."""
    earlier = real_gap_before(d)
    if earlier is None:
        return 0
    tm = d["cpi_m_999902"]
    now = round(d.raw["rba_cash_rate"]["latest"]["cash_rate_target"] - tm.last, 2)
    before = round(earlier[1], 2)
    return (now > before) - (now < before)


def policy_direction(d: Data) -> int:
    """The direction of the move the policy lead's explainer speaks to. The explainer's sentences are about interest
    rates moving ("Lower interest rates increases aggregate demand ..."), and the lead reports the Board's decisions,
    so a sentence on a move is chosen only when the cash rate target itself moved the same way as the gap the lead
    compares (real_direction), over the same days. When the gap moved only because inflation did, with the target
    unchanged (or moving the other way), the lead's own sentences state the comparison, and the explainer's sentence
    on what the cash rate is goes beside them (0)."""
    way = real_direction(d)
    earlier = real_gap_before(d)
    if not way or earlier is None:
        return 0
    before = target_on(d, (dt.date.fromisoformat(earlier[0]) - dt.timedelta(days=1)).isoformat())
    now = d.raw["rba_cash_rate"]["latest"]["cash_rate_target"]
    if before is None:
        return 0
    target = (round(now, 2) > round(before, 2)) - (round(now, 2) < round(before, 2))
    return way if target == way else 0


def board_name(d: Data) -> str:
    """The RBA's decision-making board, as its latest statement names it ('Monetary Policy Board')."""
    title = (d.raw.get("rba_statement") or {}).get("title", "")
    return title.removeprefix("Statement by the ").split(":")[0] if title.startswith("Statement by the ") else "RBA"


def as_printed(text: str) -> str:
    """A figure's text as the publisher printed it, with a leading hyphen set as the minus sign the page uses."""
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

    def cell(k: str, p: str) -> str:
        if (k, p) not in value:
            return "<td></td>"
        shown = esc(text.get((k, p)) or fmt(value[(k, p)]))
        if marked is not None and (k, p) in marked and p not in whole:
            return f'<td class="out">{shown}<span class="vh"> (outcome)</span></td>'
        return f"<td>{shown}</td>"

    head = "".join(f"<th>{esc(period_full(p) if '-Q' in p else p)}{' (outcome)' if p in whole else ''}</th>" for p in periods)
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
    """A forecast table's notes, as the publisher wrote them, or a plain line when they could not be read. With the
    row labels the table shows, a lettered note about an item the table does not show is left out (note_applies)."""
    if not notes:
        return '<p class="tnote">The notes to this table could not be read, so the basis of each figure is not shown here.</p>'
    return "".join(f'<p class="tnote">{esc(n)}</p>' for n in notes if shown is None or note_applies(n, shown))


def forecast_phrase(name: str, value: float, notes: list[str] | None) -> str:
    """'the consumer price index at 3.5% (through-the-year growth to the June quarter)'."""
    return f"{story.mid(name)} at {short(value)}% ({basis_note(name, notes) or NO_BASIS})"


# Said in place of a forecast's basis when the table's notes could not be read, so a growth rate never reads as a level.
NO_BASIS = "on a basis the notes read here do not state"


def outlook(d: Data) -> Panel:
    parts, sources, leads = [], [], []
    smp = d.raw.get("rba_smp")
    if isinstance(smp, dict) and smp.get("values"):
        labels = smp.get("labels") or {}
        notes = smp.get("notes")
        issue = story.period(smp["issue"])
        # The RBA shades outcomes; a CPI figure is a forecast when its own cell is not shaded, or, without the
        # shaded cells, when its column is not an outcome column.
        shaded = smp.get("actual_cells", smp.get("shaded"))
        outcome = ({(k, p) for k, p in shaded} if shaded is not None else
                   {("cpi", p) for p in smp.get("actual_periods") or []})
        cpi = [(p, v) for k, p, v in smp["values"] if k == "cpi" and (k, p) not in outcome]
        if cpi and labels.get("cpi"):
            basis = basis_note(labels["cpi"], notes)
            leads.append(story.sentence(f"the RBA's {issue} forecasts for {story.mid(labels['cpi'])} are "
                                        f"{story.pct(cpi[0][1])} for {story.period(cpi[0][0])} and "
                                        f"{story.pct(cpi[-1][1])} for {story.period(cpi[-1][0])}"
                                        + f" ({basis or NO_BASIS})"))
        parts.append(f'<h3 class="secsub">RBA forecasts, Statement on Monetary Policy, {esc(issue)}</h3>'
                     + forecast_table(smp["values"], labels, set(smp.get("actual_periods") or []),
                                      printed=smp.get("as_printed"), shaded=shaded) + table_notes(notes))
        sources.append((f"RBA, Statement on Monetary Policy, {issue}, forecast table", smp["url"]))
    newest = quotes.newest_treasury(d, "economic")
    sid = None
    if newest:
        sid, doc = newest
        name = d.title(sid).removesuffix(", latest")
        dated = f", {story.day(doc['release_date'])}" if doc.get("release_date") else ""
        actual = set(doc.get("outcome_years") or [])
        labels = doc.get("labels") or {}
        # Treasury keeps each table's notes apart ({"economic": [...], "aggregates": [...]}).
        tnotes = doc.get("notes")
        notes = tnotes.get("economic") if isinstance(tnotes, dict) else tnotes
        anotes = tnotes.get("aggregates") if isinstance(tnotes, dict) else None
        econ = doc["economic"]
        cpi = {p: v for k, p, v in econ if k == "cpi" and p not in actual}
        ur = {p: v for k, p, v in econ if k == "unemployment_rate" and p not in actual}
        if cpi and ur and labels.get("cpi") and labels.get("unemployment_rate"):
            both = [p for p in cpi if p in ur]
            a = forecast_phrase(labels["cpi"], cpi[both[0] if both else min(cpi)], notes)
            b = forecast_phrase(labels["unemployment_rate"], ur[both[0] if both else min(ur)], notes)
            what = (f"{a} and {b} for {both[0]}" if both else
                    f"{a} for {min(cpi)} and {b} for {min(ur)}")
            leads.append(story.sentence(f"Treasury's {name}{dated.replace(',', ' of')} forecasts {what}"))
        printed = doc.get("as_printed")
        shown = [labels[k] for k in dict.fromkeys(k for k, _, _ in econ) if k in labels]
        parts.append(f'<h3 class="secsub">Treasury forecasts, {esc(name)}{esc(dated)}</h3>'
                     + forecast_table(econ, labels, actual, printed=printed) + table_notes(notes, shown))
        agg = doc.get("aggregates") or []
        if agg:
            unit = {"_bn": " ($ billion)", "_pct_gdp": " (% of GDP)"}
            names = doc.get("labels") or {}
            alabels = {f"{k}{suffix}": f"{names[k]}{text}" for k in names for suffix, text in unit.items()}
            ashown = [alabels[k] for k in dict.fromkeys(k for k, _, _ in agg) if k in alabels]
            parts.append(forecast_table(agg, alabels, actual, printed=printed)
                         + (table_notes(anotes, ashown) if anotes else ""))
        sources.append((f"Treasury, {name}{dated}", doc.get("pdf_url") or d.url(sid)))
    return Panel("outlook", "Outlook", "Official forecasts", lead(*leads) if leads else "", "".join(parts), sources,
                 ids=["rba_smp"] + [k for k, src in d.registry.items() if src.kind == "treasury_index"])


def rba_cadence(d: Data) -> str | None:
    """How often the RBA's statistical tables the page uses have a new observation, from each table's own frequency:
    'Figures from the RBA's daily tables F1 and F11.1, which have an observation for each business day, can change
    on any business day, and those from its monthly tables D1, F6 and I2 when each month's figure is published'."""
    groups: dict[str, list[str]] = {}
    for sid, src in d.registry.items():
        content = d.raw.get(sid)
        if src.kind != "rba_table" or sid in CROSS_CHECKS or not isinstance(content, dict):
            continue
        freqs = {s.get("frequency") for s in content.values() if isinstance(s, dict)}
        if len(freqs) != 1 or None in freqs:
            continue
        f = freqs.pop().lower()
        if f == "daily":
            days = [k for s in content.values() for k in (s.get("observations") or {})]
            f = "business" if days and all(dt.date.fromisoformat(k).weekday() < 5 for k in days) else "daily"
        m = re.search(r"\(Table ([^)]+)\)", src.title)
        groups.setdefault(f, []).append(m.group(1) if m else src.title)
    def names(items: list[str]) -> str:
        items = sorted(items)
        return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
    parts = []
    for f in ("business", "daily"):
        if f in groups:
            n = len(groups[f])
            parts.append(f"figures from the RBA's daily table{'s' if n > 1 else ''} {names(groups[f])}, which "
                         f"{'have' if n > 1 else 'has'} an observation for each "
                         f"{'business day' if f == 'business' else 'day'}, can change on any "
                         f"{'business day' if f == 'business' else 'day'}")
    for f, unit in (("monthly", "month"), ("quarterly", "quarter")):
        if f in groups:
            n = len(groups[f])
            parts.append(f"{'those' if parts else 'figures'} from its {f} table{'s' if n > 1 else ''} "
                         f"{names(groups[f])} when each {unit}'s figure is published")
    return ", and ".join(parts) if parts else None


def upcoming(d: Data, today: dt.date) -> Panel:
    items = []
    for sid, r in d.releases.items():
        if r.next_release_date and r.next_release_date >= today.isoformat():
            items.append((r.next_release_date, r.next_release_title or r.title, d.publisher(sid), r.url,
                          "latest release"))
    abs_next = min(items) if items else None
    board = d.raw.get("rba_board_schedule") or []
    decided, _ = decision(d)
    # a meeting whose decision the table of decisions already holds is past, even on its own day
    future = [b for b in board if b["decision_date"] >= today.isoformat()
              and not (decided and b["decision_date"] <= decided)]
    if future:
        b = future[0]
        items.append((b["decision_date"], f"{board_name(d)} decision", "RBA", d.url("rba_board_schedule"),
                      "meeting schedule"))
    items.sort()
    rows = "".join(f'<li><span class="wdate">{esc(story.weekday(day))}</span><span class="wwhat">{esc(title)}</span>'
                   f'<span class="wwhy">{esc(pub)}, <a href="{esc(url)}">{link}</a></span></li>'
                   for day, title, pub, url, link in items)
    said = []
    if abs_next:
        said.append(story.sentence(f"the next scheduled release among the {abs_next[2]} publications this report uses "
                                   f"is {abs_next[1]} on {story.weekday(abs_next[0])}"))
    if future:
        said.append(story.sentence(f"the next {board_name(d)} decision is due on {story.weekday(future[0]['decision_date'])}"))
    cadence = rba_cadence(d)
    if cadence:
        said.append(story.sentence(cadence + ", so the page can change before then"))
    text = lead(*said) if said else ""
    sources = [(f"{d.publisher(s)}, {d.title(s)}", d.url(s)) for s in ("rba_board_schedule",) if s in d.raw]
    return Panel("upcoming", "Upcoming", "Upcoming releases", text, f'<ol class="watch">{rows}</ol>', sources,
                 ids=["rba_board_schedule"])


SIZE_ORDER = {"small": 1, "moderate": 2, "large": 3}


def move_rank(s: Series) -> tuple[int, float, float]:
    """How big the latest move is, by the measure the page's size words use (story.size): first the word itself
    (no change, small, moderate, large), then the share of the series' own earlier moves, as shown, that were
    smaller, and last the standardised change, which only breaks ties."""
    a, b = s.previous, s.latest
    if story.direction(s, a, b) == 0:
        return (0, 0.0, 0.0)
    p = s.periods
    earlier = [c for c in (story.shown_move(s, x, y) for x, y in zip(p, p[1:]) if y < b) if c]
    move = story.shown_move(s, a, b)
    share = sum(c < move for c in earlier) / len(earlier) if earlier else 0.0
    return (SIZE_ORDER[story.size(s, a, b)], share, abs(story.standardised_change(s)))


def summary(d: Data, panels: list[Panel], keys: list[str]) -> Panel:
    movers = [d[k] for k in keys if d[k].previous]
    top = max(movers, key=move_rank)
    focus = (f'<div class="qlab">In focus</div><h2 class="q">{esc(story.sentence(phrase(top)).rstrip("."))}</h2>'
             f'<p class="answer">{first_move(d, top)}</p>')
    rows = []
    for s in [d[k] for k in keys]:
        compare = [f"{period_full(p)}{note([s], p)}: {amount(s, s.values[p])}" for p in (s.previous, s.year_ago()) if p]
        rows.append(f'<tr><th>{esc(label(s))}</th><td class="sm">{esc(s.basis[0].upper() + s.basis[1:])}</td>'
                    f'<td class="sv">{esc(amount(s, s.last))}</td>'
                    f'<td class="sper">{esc(period_full(s.latest) + note([s], s.latest))}</td>'
                    f'<td class="scmp">{esc(", ".join(compare))}</td>'
                    f'<td class="ssrc"><a href="{esc(d.read_url(s.source))}">{esc(source_line(d, s))}</a></td></tr>')
    board = ('<h2 class="sub">Key indicators</h2><div class="sbwrap"><table class="sb"><thead><tr><th>Indicator</th>'
             '<th>Measure</th><th>Latest</th><th>Period</th><th>Earlier periods</th><th>Source</th></tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table></div>')
    changes = "".join(f'<li><a href="#{p.id}">{esc(p.title)}</a>: {first_sentence(p.lead)}</li>' for p in panels if p.lead)
    body = f'{focus}<h2 class="sub">What changed</h2><ul class="findings">{changes}</ul>{board}'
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


def offline_note(d: Data, publisher: str, ids: list[str]) -> str:
    """One plain line for all of a publisher's sources that could not be read while its services are offline."""
    status = [d.status(sid) for sid in ids]
    tried = max((day for s in status if (day := sydney_day(s["checked_at"]))), default=None)
    read = sorted({day for sid, s in zip(ids, status) if (day := sydney_day(s["last_ok_at"] or d.retrieved(sid)))})
    who = publisher if publisher == "Treasury" else f"the {publisher}"
    copies = ("the last copies saved" if not read else f"the copies read on {story.day(read[0])}" if len(read) == 1 else
              f"the copies read between {story.day(read[0])} and {story.day(read[-1])}")
    return (story.sentence(f"{who}'s online services were unavailable when this page last checked them"
                           + (f", on {story.day(tried)}" if tried else ""))
            + f" The {publisher} figures and text here are {copies}, anything {who} has released since is not shown yet, "
              "and links to its website may not open. The page checks every hour and will update when the services "
              "return.")


def read_notes(d: Data, ids: list[str], today: dt.date) -> list[str]:
    """Plain lines on publishers that are offline and on other sources whose latest read failed, from the manifest, and
    on ABS releases whose scheduled next release date has passed while the release page read still shows the earlier
    period."""
    known = [sid for sid in dict.fromkeys(ids) if sid in d.registry and (sid in d.raw or sid in d.releases)]
    offline: dict[str, list[str]] = {}
    for sid in known:
        if is_offline(d, sid):
            offline.setdefault(d.publisher(sid), []).append(sid)
    out = [offline_note(d, publisher, sids) for publisher, sids in offline.items()]
    for sid in known:
        name = f"{d.publisher(sid)}, {d.title(sid)}"
        status = d.status(sid)
        if status["last_error"] and not is_offline(d, sid):
            tried = sydney_day(status["checked_at"])
            ok = sydney_day(status["last_ok_at"] or d.retrieved(sid))
            when = f", on {story.day(tried)}" if tried else ""
            if str(status["last_error"]).startswith("HeldBack"):
                # Read, but held back because the page or its tests failed with it.
                out.append(story.sentence(f"new content from {name}{when} was read but not published, because the "
                                          "page could not be built and checked with it, so the page uses "
                                          + (f"the copy read on {story.day(ok)}" if ok else "the last copy saved")))
            elif d.registry[sid].kind == "treasury_index":
                # The page shows the newer of the Treasury documents, which may be the other one.
                out.append(story.sentence(f"the latest attempt to read {name}{when}, failed, so a newer document "
                                          "there may not be shown, and Treasury's forecasts here come from the newer "
                                          "of the documents that were read"))
            else:
                out.append(story.sentence(f"the latest attempt to read {name}{when}, failed, so the page uses "
                                          + (f"the copy read on {story.day(ok)}" if ok else "the last copy saved")))
        r = d.releases.get(sid)
        if r and r.next_release_date and r.next_release_date < today.isoformat():
            out.append(story.sentence(f"the {d.publisher(sid)} scheduled {r.next_release_title or 'its next release of ' + r.title} "
                                      f"for {story.day(r.next_release_date)}, but the release page read for this page "
                                      f"still shows {r.reference_period}"))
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
        status = d.status(sid)
        read = sydney_day(status["last_ok_at"] or d.retrieved(sid))
        when = published(d, sid) or (f"read on {story.day(read)}" if read else "")
        item = (f'<li>{esc(src.publisher)}, <a href="{esc(d.read_url(sid))}">{esc(src.title)}</a>'
                f'{esc(", " + when if when else "")}</li>')
        (checks if sid in CROSS_CHECKS else rows).append(item)
    text = (f"<p>This page was built on {esc(story.day(built.date().isoformat()))} from {len(rows)} official sources. "
            f"It is rebuilt automatically when any of them publishes something new. Every figure, sentence and date "
            f"about the economy is computed from the data, and each of the {TERM_COUNT} defined terms quotes the "
            f"issuing body's own glossary. The code is on <a href=\"{REPOSITORY}\">GitHub</a>.</p>")
    notes = read_notes(d, list(d.registry), built.date())
    if notes:
        text += "".join(f'<p class="readnote">{esc(n)}</p>' for n in notes)
    html = f'{text}<ul class="working">{"".join(rows)}</ul>'
    if checks:
        html += ('<p>Also read, so that the tests can check the figures above against it; nothing on the page is built '
                 f'from it:</p><ul class="working">{"".join(checks)}</ul>')
    return Panel("about", "About", "About this report", "", html)


def comparison(d: Data) -> Panel:
    html, n = compare.body(d, label)
    text = (f'<p class="lede">Choose up to three of the {n} monthly and quarterly indicators in this report and see '
            f'them over time. Indicators measured in different units are drawn on separate charts that share the same '
            f'dates, so each keeps its own scale.</p>')
    return Panel("compare", "Compare", "Compare indicators", text, html, ids=list(compare.payload(d, label)["sources"]))


# ------------------------------------------------------------------ the page

def render(p: Panel, G: glossary.Glossary, found: dict, d: Data, section: str | None, nav: str,
           today: dt.date | None = None) -> str:
    G.scope()
    notes = read_notes(d, p.ids, today) if today and p.ids else []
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
                (outlook(d), "budget"), (upcoming(d, now.date()), None)]
    keys = ["cpi_m_10001", "cpi_m_999902", "unemployment_rate", "wpi", "gdp_y", "goods_balance", "current_account",
            "cash_rate", "credit_housing", "aud_usd"]
    sections = [(p, sec) for p, sec in sections if p]
    panels = ([(summary(d, [p for p, _ in sections], keys), None), (comparison(d), None)] + sections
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
    publishers = ", ".join(sorted({s.publisher for sid, s in d.registry.items() if sid in d.raw}))
    description = (f"Australian macroeconomic report built live from official {publishers} data, updated "
                   f"{story.day(now.date().isoformat())}.")
    css, js = (ASSETS / "report.css").read_text(), (ASSETS / "report.js").read_text()
    return f"""<!DOCTYPE html>
<html lang="en-AU">
<head>
<meta charset="utf-8">
<title>Australian Macroeconomic Report</title>
<meta name="description" content="{esc(description)}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Libre+Franklin:wght@400;600;700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<style>{css}</style>
</head>
<body>
<header class="mast">
  <div class="kicker">Australian Macroeconomic Report</div>
  <h1>{esc(story.period(now.date().isoformat()[:7]))}</h1>
  <div class="dateline">Updated {esc(story.day(now.date().isoformat()))}, with data released up to {esc(story.day(released))}</div>
</header>
{tabs}
{body}
<footer>Built {esc(now.strftime('%-d %B %Y, %-I.%M %p').replace('AM', 'am').replace('PM', 'pm'))} Sydney time from official data. <a href="{REPOSITORY}">Source code</a></footer>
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
