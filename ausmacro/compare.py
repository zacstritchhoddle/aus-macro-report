"""The Compare panel: readers choose indicators and see them over time on one chart.

Every value, name, unit and source comes from the same series the rest of the report uses. The page carries them as
JSON, and assets/report.js draws the charts in the reader's browser. Indicators in different units are drawn on
separate charts that share a time axis, so no chart has two scales.
"""
from __future__ import annotations

import json
import re

from .data import Data, Series, freq, shift

LIMIT = 3  # three series at most: the three colours that stay distinct for every reader in light and dark mode
DEFAULT = ("cpi_q_999901", "wpi")  # inflation against wages growth, when both are in the data


def rounded(s: Series, v: float) -> float | int:
    """A value rounded exactly as the report prints it (see story.value), so the readout matches its tables to the
    digit and the page stays small."""
    # Money switches to billions on the value as printed in millions (story.money), so a value that rounds to
    # $1,000 million is carried as 1000, which the panel prints "$1.0 billion" as the report does. A people count just
    # under a million stays just under it, so it is printed in the same words.
    if s.unit == "$m":
        if abs(v) >= 1000:
            return int(float(f"{v / 1000:.1f}") * 1000)
        return int(f"{v:.0f}")
    if s.unit == "persons":
        if abs(v) >= 1e6:
            return round(float(f"{v / 1e6:.2f}") * 1e6)
        r = int(round(v, -2))
        return r if r < 1e6 else 999999.5
    return float(f"{v:.{2 if s.unit == 'rate' else s.decimals}f}")


# The report's own topics, in the order of its sections, and the sources filed under each.
TOPICS = {
    "Inflation": ("abs_cpi_monthly", "abs_cpi_monthly_sa", "abs_cpi_quarterly"),
    "Jobs": ("abs_labour_force", "abs_wpi"),
    "Growth": ("abs_national_accounts", "abs_business_investment"),
    "Trade": ("abs_goods_trade", "abs_current_account", "rba_exchange_rates"),
    "Commodities": ("rba_commodity_prices", "abs_commodity_exports"),
    "Rates": ("rba_cash_rate_target", "rba_housing_rates", "rba_credit", "abs_housing_lending"),
}

# Everyday words a reader may search for that an indicator's own name does not use, by the start of its key.
ALSO = {
    "cpi_": "CPI prices cost of living", "cpi_m_40081": "petrol diesel", "cpi_m_40055": "power energy bills",
    "wpi": "wages pay salary WPI", "real_wpi": "wages pay salary real WPI", "unemploy": "jobless jobs", "employ": "jobs work",
    "gdp": "GDP economy", "rnndipc": "living standards", "saving_ratio": "savings", "tot": "export import prices",
    "goods_balance": "exports imports surplus deficit", "current_account": "surplus deficit",
    "aud_usd": "exchange rate currency AUD USD dollar", "cash_rate": "interest rates RBA", "mortgage": "mortgage variable fixed",
    "credit_": "credit loans lending", "new_loans": "mortgage lending", "exports_": "exports",
    "exports_1400": "iron ore", "exports_y_1400": "iron ore",
}


def version(s: Series) -> str:
    """Which version of a measure a series is, as the reader chooses it beside the others in the same row."""
    basis = s.basis.lower()
    if s.key.startswith("cpi_"):
        return "Quarterly" if s.key.startswith("cpi_q_") else "Monthly"
    if s.unit == "$m":
        return "$ million"
    if s.unit == "index":
        return "Index"
    if basis.startswith("monthly % change"):
        return "Over the month"
    if basis.startswith("quarterly % change"):
        return "Over the quarter"
    return "Over the year" if basis.startswith("year-ended") else ""


def place(s: Series, label) -> tuple[str, str]:
    """The row a series is listed in and the version of that row it is. Versions of one measure share a row."""
    if s.key.startswith("cpi_region_"):
        return "Inflation by city", s.name
    if s.key.startswith("icp_"):
        measure, currency = s.name.rsplit(", ", 1)
        return measure, f"{currency}, {version(s)[0].lower()}{version(s)[1:]}"
    if s.key.startswith("exports_"):
        return f"{s.name} exports", version(s)
    return label(s).removesuffix(", quarterly"), version(s)


def full_name(s: Series, label, row: str, option: str, alone: bool) -> str:
    """A series' name on the chart, where the row it was chosen from is no longer in view."""
    if label(s) != s.name:
        return label(s)
    if alone:
        return row
    if s.key.startswith("cpi_region_"):
        return f"Inflation, {option}"
    return f"{row}, {option}" if s.key.startswith("icp_") else f"{row}, {option[0].lower()}{option[1:]}"


def group(s: Series) -> str:
    """Series in the same group share a chart: the same unit, and for an index the same base."""
    if s.unit == "index":
        base = re.search(r"[\d/\-]+\s*=\s*100", s.basis)
        return "index " + (re.sub(r"\s", "", base.group(0)) if base else s.key)
    return s.unit


def payload(d: Data, label) -> dict:
    series = [s for s in d.series.values() if freq(s.latest) in ("M", "Q")]
    order = [sid for ids in TOPICS.values() for sid in ids]
    topic = {sid: t for t, ids in TOPICS.items() for sid in ids}
    series.sort(key=lambda s: order.index(s.source) if s.source in order else len(order))
    placed = {s.key: place(s, label) for s in series}
    rows = [row for row, _ in placed.values()]
    sources, out = {}, []
    for s in series:
        if s.source not in sources:
            sources[s.source] = {"t": d.short(s.source), "p": d.publisher(s.source), "u": d.read_url(s.source),
                                 "h": re.split(r"[,:;]", d.title(s.source))[0].strip()}
        values, p = [], s.periods[0]
        while p <= s.latest:  # every period from the first to the latest, null where the series has none
            values.append(rounded(s, s.values[p]) if p in s.values else None)
            p = shift(p, 1)
        listed, option = placed[s.key]
        row = {"k": s.key, "n": full_name(s, label, listed, option, rows.count(listed) == 1),
               "t": topic.get(s.source, ""), "f": listed, "o": option,
               "x": " ".join(words for start, words in ALSO.items() if s.key.startswith(start)), "b": s.basis[0].upper() + s.basis[1:], "u": s.unit,
               "g": group(s), "d": 2 if s.unit == "rate" else s.decimals, "src": s.source,
               "s": s.periods[0], "v": values}
        if s.notes:  # a period the publisher calls preliminary, or a month not over yet, as the rest of the page notes it
            row["nt"] = dict(s.notes)
        out.append(row)
    carried = {r["k"] for r in out}
    default = [k for k in DEFAULT if k in carried] or [out[0]["k"]]
    return {"series": out, "sources": sources, "default": default, "limit": LIMIT, "topics": list(TOPICS)}


def body(d: Data, label) -> tuple[str, int]:
    """The panel's controls and chart frame, and how many indicators the reader can choose from."""
    data = payload(d, label)
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    picks = "".join(
        f'<div class="cmp-slot"><button type="button" class="cmp-choose" aria-haspopup="dialog"></button>'
        f'<button type="button" class="cmp-drop">×</button></div>' for _ in range(LIMIT))
    picker = ('<dialog class="cmp-dlg" aria-labelledby="cmp-dh"><div class="cmp-box"><div class="cmp-top">'
              '<h3 class="cmp-dh" id="cmp-dh" tabindex="-1"></h3>'
              '<button type="button" class="cmp-close" aria-label="Close">×</button></div>'
              '<input class="cmp-search" type="search" aria-label="Search indicators" placeholder="Search, such as petrol or wages" '
              'autocomplete="off" spellcheck="false"><div class="cmp-topics" role="group" aria-label="Topic"></div>'
              '<p class="vh cmp-count" role="status"></p><div class="cmp-list"></div></div></dialog>')
    ranges = "".join(f'<button type="button" data-years="{y}" aria-pressed="{"true" if y == 5 else "false"}">{t}</button>'
                     for y, t in ((1, "1 year"), (3, "3 years"), (5, "5 years"), (10, "10 years"), (0, "All")))
    html = (f'<div class="cmp" id="cmp"><div class="cmp-pick">{picks}</div>{picker}'
            f'<div class="cmp-range" role="group" aria-label="Time shown">{ranges}</div>'
            f'<figure class="cmp-fig"><figcaption><div class="ftitle" id="cmp-t"></div><div class="fsub" id="cmp-r"></div></figcaption>'
            f'<div class="cmp-read" aria-live="polite"></div>'
            f'<div class="cmp-plot" tabindex="0" role="group" aria-labelledby="cmp-t" '
            f'aria-describedby="cmp-help"></div>'
            f'<p class="cmp-help" id="cmp-help">Tap or move along the chart, or use the arrow keys, to read the values at any date.</p>'
            f'<details class="tbl cmp-tbl"><summary>Data table</summary><div></div></details>'
            f'<div class="cite cmp-src"></div></figure>'
            f'<noscript><p>The comparison chart needs JavaScript. The main indicators are charted, with data '
            f'tables, in their own sections.</p></noscript>'
            f'<script type="application/json" id="cmp-data">{blob}</script></div>')
    return html, len(data["series"])


