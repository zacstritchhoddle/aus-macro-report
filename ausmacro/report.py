"""Builds the report page, index.html, from the fetched data.

Every figure, period, date and sentence about the economy is computed from data/*.json when the page is built, so
the page changes whenever a source does. Each section opens with what changed in the latest release, in plain
language, then shows its charts and what the RBA, Treasury and the ABS said about it, each statement beside what the
data show. Every technical term opens its definition, quoted from the issuing body's own glossary.

Run: python -m ausmacro.report
"""
from __future__ import annotations

import datetime as dt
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


# ------------------------------------------------------------------ how a series is named and described

def label(s: Series) -> str:
    """A series' name as a table or chart label: credit series are named by what is borrowed."""
    if s.key.startswith("credit_"):
        return s.name.split(" including")[0] + " credit"
    return s.name


def phrase(s: Series) -> str:
    """How a series reads as the subject of a sentence: 'annual CPI inflation', 'the unemployment rate'."""
    name = story.mid(s.name)
    if s.key.startswith("cpi_"):
        core = s.name.removeprefix("All groups, ").removeprefix("All groups ").removesuffix(" component")
        core = core.removesuffix(", seasonally adjusted")
        return f"annual {core if core.isupper() or 'CPI' in core else core.lower()} inflation"
    if s.key.startswith("credit_"):
        return f"annual growth in {story.mid(s.name.split(' including')[0])} credit"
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


def balance_text(s: Series) -> str:
    """'the balance on goods was a surplus of $1.5 billion in October 2026, smaller than the $4.0 billion surplus in
    September'."""
    v, p = s.last, s.latest
    kind = lambda x: "surplus" if x > 0 else "deficit"
    out = f"{story.mid(s.name)} was a {kind(v)} of {story.money(v)} in {story.period(p)}"
    if s.previous:
        a = s.values[s.previous]
        la, _ = story.pair(s.previous, p)
        if kind(a) != kind(v):
            out += f", after a {kind(a)} of {story.money(a)} in {la}"
        elif round(abs(a)) != round(abs(v)):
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
        return f"{story.money(v)} {'surplus' if v > 0 else 'deficit'}"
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
    return round(math.floor(lo / step) * step, 6), round(math.ceil(hi / step) * step, 6), step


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
    rows = [[period_full(k)] + [fmt(s, s.values[k]) for s in series] for k in reversed(keys)]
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
    title = " and ".join(label(s) for s in series) + f", {story.period(periods[0])} to {story.period(periods[-1])}"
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
    sign = lambda v: MINUS if v < 0 else "+" if v > 0 else ""
    fmt = (lambda v: f"{MINUS if v < 0 else ''}${abs(v):.1f}b") if billions else (lambda v: f"{sign(v)}{abs(v):.1f}%")
    labelled = {periods[-1]}
    svg = charts.vbar_chart(cid, data, lo, hi, ystep, "--c-infl", year_labels(periods), labelled, fmt=fmt)
    title = f"{s.name}, {story.period(periods[0])} to {story.period(periods[-1])}"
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


def lead(*sentences: str | None, more: tuple[str | None, ...] = ()) -> str:
    """The section's main change and what it means, then the other moves in a second paragraph."""
    out = '<p class="lede">' + story.paragraph(*sentences) + "</p>"
    rest = story.paragraph(*more)
    return out + (f'<p class="lede2">{rest}</p>' if rest else "")


def first_move(d: Data, s: Series) -> str:
    """The latest move and what the RBA's explainers say such a move means."""
    way = story.direction(s, s.previous, s.latest) if s.previous else 0
    return story.paragraph(story.sentence(change_text(s)), explain.quote(d, s.key, way))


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
    text = lead(story.sentence(change_text(head)), story.sentence(target), explain.quote(d, head.key, dh),
                more=(story.sentence(change_text(tm)),
                      story.sentence(change_text(d["cpi_m_104104"])), story.sentence(change_text(d["cpi_m_104101"]))))
    body = line(d, "c-cpi", ["cpi_m_10001", "cpi_m_999902"], band=True)
    return Panel("inflation", "Inflation", "Inflation", text, body,
                 release_sources(d, "abs_cpi_release") + data_sources(d, "cpi_m_10001", "cpi_m_999902"))


def labour(d: Data) -> Panel:
    ur = d["unemployment_rate"]
    text = lead(first_move(d, ur), more=(story.sentence(change_text(d["participation_rate"])),
                story.sentence(change_text(d["wpi"])), story.sentence(growth_text(d["real_wpi"]))))
    body = line(d, "c-ur", ["unemployment_rate"]) + sampling(d) + line(d, "c-wpi", ["wpi", "cpi_q_999901"], years=5)
    return Panel("labour", "Labour", "Jobs and wages", text, body,
                 release_sources(d, "abs_lf_release", "abs_wpi_release")
                 + data_sources(d, "unemployment_rate", "wpi", "cpi_q_999901")
                 + ([("ABS, " + d.title("abs_lf_methodology"), d.raw["abs_lf_methodology"]["url"])]
                    if "abs_lf_methodology" in d.raw else []))


def sampling(d: Data) -> str:
    """Whether the ABS's own confidence interval says the month's change in employment is clear of sampling error."""
    m = d.raw.get("abs_lf_methodology") or {}
    e = (m.get("movements") or {}).get("employment")
    s = d["employed"]
    if not e or not s.previous or m.get("to_period") != story.period(s.latest):
        return ""
    change, lo, hi = e["change"], e["lower"], e["upper"]
    clear = not (lo < 0 < hi)
    way = "rose" if change > 0 else "fell"
    level = round(m["confidence_level"] * 100)
    sign = lambda v: f"a {'rise' if v > 0 else 'fall'} of {story.people(v)}"
    verdict_text = ("so the change is larger than sampling error alone would explain" if clear
                    else "so the survey can't tell whether employment really changed")
    return (f"<p>Employment {way} by an estimated {story.people(change)} in {story.period(s.latest)}. "
            f"The ABS's {level}% confidence interval for that change runs from {sign(lo)} to {sign(hi)}, "
            f"{verdict_text}.</p>")


def activity(d: Data) -> Panel:
    q, y = d["gdp_q"], d["gdp_y"]
    dq = story.direction(q, q.previous, q.latest)
    text = lead(story.sentence(growth_text(q) + f", and {story.pct(y.last, y.decimals)} over the year"),
                explain.quote(d, "gdp_q", dq), more=(story.sentence(growth_text(d["gdppc_y"])),
                story.sentence(change_text(d["saving_ratio"])), story.sentence(growth_text(d["business_investment_q"]))))
    body = bars(d, "c-gdp", "gdp_q") + line(d, "c-gdpy", ["gdp_y", "gdppc_y"], years=5)
    return Panel("activity", "Activity", "Economic activity", text, body,
                 release_sources(d, "abs_na_release") + data_sources(d, "gdp_q", "business_investment_q"))


def external(d: Data) -> Panel:
    goods, ca, aud = d["goods_balance"], d["current_account"], d["aud_usd"]
    daily = d["aud_usd_daily"]
    da = story.direction(goods, goods.previous, goods.latest)
    text = lead(story.sentence(balance_text(goods)), explain.quote(d, "goods_balance", da), more=(story.sentence(balance_text(ca)),
                story.sentence(change_text(d["tot"])),
                story.sentence(change_text(aud) + f", and was {story.value(daily, daily.last)} on {story.day(daily.latest)}")))
    body = bars(d, "c-goods", "goods_balance", years=3) + line(d, "c-aud", ["aud_usd"], years=3)
    return Panel("external", "External", "Trade, the current account and the dollar", text, body,
                 release_sources(d, "abs_itgs_release", "abs_bop_release")
                 + data_sources(d, "goods_balance", "current_account", "aud_usd", "aud_usd_daily"))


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
    first = f"The RBA's Index of Commodity Prices {_change(m, m.latest)} in {_terms(m)} in {story.period(m.latest)}"
    if m.previous:
        first += f", after it {_change(m, m.previous)} in {story.pair(m.previous, m.latest)[0]}"
    record = story.highest_since(m)
    if record and (m.last > 0) == record.startswith("the highest"):
        first += f", its largest monthly {'rise' if m.last > 0 else 'fall'} since {record.split(' since ', 1)[1]}"
    year = f"Over the year to {story.period(y.latest)} it {_change(y, y.latest)} in {_terms(y)}"
    if "icp_y_AI_AD" in d.series:
        a = d["icp_y_AI_AD"]
        other = _change(a, a.latest)
        if other.split()[0] == _change(y, y.latest).split()[0]:
            other = other.split(" ", 1)[-1]
        year += f" and {other} in {_terms(a)}"
    more = []
    if "icp_m_AIS_SDR" in d.series:
        sm, sy = d["icp_m_AIS_SDR"], d["icp_y_AIS_SDR"]
        more.append(story.sentence(f"measured with spot prices, the index {_change(sm, sm.latest)} in "
                                   f"{story.period(sm.latest)} and {_change(sy, sy.latest)} over the year"))
    subs = sorted((d[k] for k in d.series if re.fullmatch(r"icp_m_[A-Z]{2}_SDR", k) and k != "icp_m_AI_SDR"
                   and d[k].latest == m.latest), key=lambda s: -s.last)
    if subs:
        parts = [f"{story.mid(s.name.rsplit(', ', 1)[0])} {_change(s, s.latest)}" for s in subs]
        more.append(story.sentence(f"among the subindices in {_terms(m)}, " + ", ".join(parts[:-1])
                                   + (" and " if len(parts) > 1 else "") + parts[-1]))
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
            more.append(explain.quote(d, "commodity_exports", (total > before) - (total < before)))
    text = lead(story.sentence(first), story.sentence(year), explain.quote(d, "icp", (m.rounded(m.last) > 0) - (m.rounded(m.last) < 0)),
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
    return Panel("commodities", "Commodities", "Commodity prices and exports", text, body, sources)


def policy(d: Data) -> Panel:
    cash = d.raw["rba_cash_rate"]
    changes = cash["changes"]
    last = changes[-1]
    st = d.raw.get("rba_statement") or {}
    board = board_name(d)
    when = story.day(st["date"]) if st.get("date") else story.day(last[0])
    act = ("left the cash rate target at" if last[1] == 0 else
           ("raised the cash rate target to" if last[1] > 0 else "lowered the cash rate target to"))
    year = last[0][:4]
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
            f"annual trimmed mean inflation of {story.pct(tm.last, tm.decimals)} in {story.period(tm.latest)}")
    text = lead(story.sentence(f"On {when} the {board} {act} {story.pct(last[2], 2)}"), story.sentence(so_far),
                story.paragraph(story.sentence(real), explain.quote(d, "real_cash_rate", real_direction(d))),
                more=(story.sentence(change_text(d["mortgage_rate_outstanding"])),
                      story.sentence(change_text(d["credit_housing"])), story.sentence(growth_text(d["new_loans_q"]))))
    body = (line(d, "c-cash", ["cash_rate"], years=4, step=True)
            + line(d, "c-credit", ["credit_housing", "credit_business"]))
    srcs = [(f"RBA, {st['title']}, {story.day(st['date'])}", st["url"])] if st.get("url") else []
    return Panel("policy", "Policy", "Interest rates and credit", text, body,
                 srcs + data_sources(d, "cash_rate", "mortgage_rate_outstanding", "credit_housing")
                 + release_sources(d, "abs_lending_release"))


def real_direction(d: Data) -> int:
    """Whether the gap between the cash rate and trimmed mean inflation widened (1), narrowed (-1) or held (0)
    between the two latest inflation months, using the cash rate at the end of each month."""
    cash, tm = d["cash_rate"].values, d["cpi_m_999902"]
    if tm.latest not in cash or tm.previous not in cash:
        return 0
    now, before = cash[tm.latest] - tm.last, cash[tm.previous] - tm.values[tm.previous]
    return (round(now, 2) > round(before, 2)) - (round(now, 2) < round(before, 2))


def board_name(d: Data) -> str:
    """The RBA's decision-making board, as its latest statement names it ('Monetary Policy Board')."""
    title = (d.raw.get("rba_statement") or {}).get("title", "")
    return title.removeprefix("Statement by the ").split(":")[0] if title.startswith("Statement by the ") else "RBA"


def forecast_table(rows: list, labels: dict[str, str], actual: set[str], fmt=short) -> str:
    periods = sorted({p for _, p, _ in rows})
    keys = list(dict.fromkeys(k for k, _, _ in rows if k in labels))
    value = {(k, p): v for k, p, v in rows}
    head = "".join(f"<th>{esc(period_full(p) if '-Q' in p else p)}{' (outcome)' if p in actual else ''}</th>" for p in periods)
    body = "".join(f"<tr><th>{esc(labels[k])}</th>" + "".join(
        f"<td>{fmt(value[(k, p)]) if (k, p) in value else ''}</td>" for p in periods) + "</tr>" for k in keys)
    return f'<div class="sbwrap"><table class="fc"><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def outlook(d: Data) -> Panel:
    parts, sources, leads = [], [], []
    smp = d.raw.get("rba_smp")
    if isinstance(smp, dict) and smp.get("values"):
        labels = smp.get("labels") or {}
        issue = story.period(smp["issue"])
        cpi = [(p, v) for k, p, v in smp["values"] if k == "cpi" and p not in smp["actual_periods"]]
        if cpi:
            leads.append(story.sentence(f"the RBA's {issue} forecasts have annual CPI inflation at "
                                        f"{story.pct(cpi[0][1])} in {story.period(cpi[0][0])} and "
                                        f"{story.pct(cpi[-1][1])} in {story.period(cpi[-1][0])}"))
        parts.append(f'<h3 class="secsub">RBA forecasts, Statement on Monetary Policy, {esc(issue)}</h3>'
                     + forecast_table(smp["values"], labels, set(smp["actual_periods"]))
                     + '<p class="tnote">Values as published in the forecast table.</p>')
        sources.append((f"RBA, Statement on Monetary Policy, {issue}, forecast table", smp["url"]))
    newest = quotes.newest_treasury(d, "economic")
    if newest:
        sid, doc = newest
        name = d.title(sid).removesuffix(", latest")
        dated = f", {story.day(doc['release_date'])}" if doc.get("release_date") else ""
        actual = set(doc.get("outcome_years") or [])
        labels = doc.get("labels") or {}
        econ = doc["economic"]
        cpi = [(p, v) for k, p, v in econ if k == "cpi" and p not in actual]
        ur = [(p, v) for k, p, v in econ if k == "unemployment_rate" and p not in actual]
        if cpi and ur:
            leads.append(story.sentence(f"Treasury's {name}{dated.replace(',', ' of')} forecasts CPI inflation of {short(cpi[0][1])}% and an "
                                        f"unemployment rate of {short(ur[0][1])}% for {cpi[0][0]}"))
        parts.append(f'<h3 class="secsub">Treasury forecasts, {esc(name)}{esc(dated)}</h3>'
                     + forecast_table(econ, labels, actual)
                     + '<p class="tnote">Financial years, as published.</p>')
        agg = doc.get("aggregates") or []
        if agg:
            unit = {"_bn": " ($ billion)", "_pct_gdp": " (% of GDP)"}
            names = doc.get("labels") or {}
            alabels = {f"{k}{suffix}": f"{names[k]}{text}" for k in names for suffix, text in unit.items()}
            parts.append(forecast_table(agg, alabels, actual))
        sources.append((f"Treasury, {name}{dated}", doc.get("pdf_url") or d.url(sid)))
    return Panel("outlook", "Outlook", "Official forecasts", lead(*leads) if leads else "", "".join(parts), sources)


def upcoming(d: Data, today: dt.date) -> Panel:
    items = []
    for sid, r in d.releases.items():
        if r.next_release_date and r.next_release_date >= today.isoformat():
            items.append((r.next_release_date, r.next_release_title or r.title, d.publisher(sid), r.url,
                          "latest release"))
    board = d.raw.get("rba_board_schedule") or []
    future = [b for b in board if b["decision_date"] >= today.isoformat()]
    if future:
        b = future[0]
        items.append((b["decision_date"], f"{board_name(d)} decision", "RBA", d.url("rba_board_schedule"),
                      "meeting schedule"))
    items.sort()
    rows = "".join(f'<li><span class="wdate">{esc(story.weekday(day))}</span><span class="wwhat">{esc(title)}</span>'
                   f'<span class="wwhy">{esc(pub)}, <a href="{esc(url)}">{link}</a></span></li>'
                   for day, title, pub, url, link in items)
    text = lead(story.sentence(f"the next release that will update this report is {items[0][1]} on "
                               f"{story.weekday(items[0][0])}")) if items else ""
    sources = [(f"{d.publisher(s)}, {d.title(s)}", d.url(s)) for s in ("rba_board_schedule",) if s in d.raw]
    return Panel("upcoming", "Upcoming", "Upcoming releases", text, f'<ol class="watch">{rows}</ol>', sources)


def summary(d: Data, panels: list[Panel], keys: list[str]) -> Panel:
    movers = [d[k] for k in keys if d[k].previous]
    top = max(movers, key=lambda s: abs(story.standardised_change(s)))
    focus = (f'<div class="qlab">In focus</div><h2 class="q">{esc(story.sentence(phrase(top)).rstrip("."))}</h2>'
             f'<p class="answer">{first_move(d, top)}</p>')
    rows = []
    for s in [d[k] for k in keys]:
        compare = [f"{period_full(p)}: {amount(s, s.values[p])}" for p in (s.previous, s.year_ago()) if p]
        rows.append(f'<tr><th>{esc(label(s))}</th><td class="sv">{esc(amount(s, s.last))}</td>'
                    f'<td>{esc(period_full(s.latest))}</td><td>{esc(", ".join(compare))}</td>'
                    f'<td><a href="{esc(d.read_url(s.source))}">{esc(source_line(d, s))}</a></td></tr>')
    board = ('<h2 class="sub">Key indicators</h2><div class="sbwrap"><table class="sb"><thead><tr><th>Indicator</th>'
             '<th>Latest</th><th>Period</th><th>Earlier periods</th><th>Source</th></tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table></div>')
    changes = "".join(f'<li><a href="#{p.id}">{esc(p.title)}</a>: {first_sentence(p.lead)}</li>' for p in panels if p.lead)
    body = f'{focus}<h2 class="sub">What changed</h2><ul class="findings">{changes}</ul>{board}'
    return Panel("summary", "Summary", "Summary", "", body)


def first_sentence(html: str) -> str:
    text = html.removeprefix('<p class="lede">').removesuffix("</p>")
    end = text.find(". ")
    return text[: end + 1] if end > 0 else text


TERM_COUNT = "\x00terms\x00"


def about(d: Data, built: dt.datetime) -> Panel:
    rows = []
    for sid, src in d.registry.items():
        if sid not in d.raw:
            continue
        got = d.retrieved(sid)
        when = f", content last changed {story.day(got[:10])}" if got else ""
        rows.append(f'<li>{esc(src.publisher)}, <a href="{esc(d.read_url(sid))}">{esc(src.title)}</a>{esc(when)}</li>')
    text = (f"<p>This page was built on {esc(story.day(built.date().isoformat()))} from {len(rows)} official sources. "
            f"It is rebuilt automatically when any of them publishes something new. Every figure, sentence and date "
            f"about the economy is computed from the data, and each of the {TERM_COUNT} defined terms quotes the "
            f"issuing body's own glossary. The code is on <a href=\"{REPOSITORY}\">GitHub</a>.</p>")
    return Panel("about", "About", "About this report", "", f'{text}<ul class="working">{"".join(rows)}</ul>')


def comparison(d: Data) -> Panel:
    html, n = compare.body(d, label)
    text = (f'<p class="lede">Choose up to three of the {n} monthly and quarterly indicators in this report and see '
            f'them over time. Indicators measured in different units are drawn on separate charts that share the same '
            f'dates, so each keeps its own scale.</p>')
    return Panel("compare", "Compare", "Compare indicators", text, html)


# ------------------------------------------------------------------ the page

def render(p: Panel, G: glossary.Glossary, found: dict, d: Data, section: str | None, nav: str) -> str:
    G.scope()
    srcs = ""
    if p.sources:
        items = "".join(f'<p><a href="{esc(u)}">{esc(t)}</a></p>' for t, u in dict.fromkeys(p.sources))
        srcs = (f'<section class="row srcs" aria-label="Sources"><div class="main cite"><h3 class="srchead">Sources</h3>'
                f'<div class="srclist">{items}</div></div></section>')
    said = statements(section, found, d, G) if section else ""
    return (f'<section class="panel" id="{p.id}" aria-label="{esc(p.title)}"><h2 class="sec">{esc(p.title)}</h2>'
            f'<section class="row"><div class="main">{G.mark(p.lead)}{p.body}{said}</div></section>{srcs}{nav}</section>')


def build(d: Data | None = None, now: dt.datetime | None = None) -> str:
    d = d or load()
    now = now or dt.datetime.now(ZONE)
    G = glossary.Glossary(glossary.definitions(d.raw, d.registry))
    found = quotes.collect(d)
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

    body = "".join(render(p, G, found, d, sec, pager(i)) for i, (p, sec) in enumerate(panels))
    body = body.replace(TERM_COUNT, str(len(G.used)))  # the About panel counts the terms the page defines
    tabs = ('<nav class="tabs" aria-label="Report sections"><div class="tabsin">'
            + "".join(f'<a href="#{p.id}"{" aria-current=\"page\"" if i == 0 else ""}>{esc(p.tab)}</a>'
                      for i, (p, _) in enumerate(panels)) + "</div></nav>")
    released = max([r.release_date for r in d.releases.values() if r.release_date]
                   + [d.raw.get(s, {}).get("date") or "" for s in ("rba_statement", "rba_icp_release")])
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
