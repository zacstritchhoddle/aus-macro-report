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


def names(series: list[Series], label) -> dict[str, str]:
    """Each series' name in the picker. Names that several series share take clauses of their basis, one at a time,
    until each is unique."""
    out = {s.key: label(s) for s in series}
    extra = {s.key: [c for c in s.basis.split(", ") if c.lower() not in label(s).lower()] for s in series}
    for i in range(max((len(c) for c in extra.values()), default=0)):
        counts: dict[str, int] = {}
        for n in out.values():
            counts[n] = counts.get(n, 0) + 1
        dup = [k for k, n in out.items() if counts[n] > 1]
        if not dup:
            break
        for k in dup:
            if i < len(extra[k]):
                out[k] += ", " + extra[k][i]
    return out


def group(s: Series) -> str:
    """Series in the same group share a chart: the same unit, and for an index the same base."""
    if s.unit == "index":
        base = re.search(r"[\d/\-]+\s*=\s*100", s.basis)
        return "index " + (re.sub(r"\s", "", base.group(0)) if base else s.key)
    return s.unit


def payload(d: Data, label) -> dict:
    series = [s for s in d.series.values() if freq(s.latest) in ("M", "Q")]
    order = list(d.registry)
    series.sort(key=lambda s: order.index(s.source) if s.source in order else len(order))
    total = d.series.get("cpi_m_10001")

    def lab(s: Series) -> str:  # a city's CPI is named for what it measures as well as the city
        return f"{total.name}, {s.name}" if total and s.key.startswith("cpi_region_") else label(s)

    shown = names(series, lab)
    sources, out = {}, []
    for s in series:
        if s.source not in sources:
            sources[s.source] = {"t": d.short(s.source), "p": d.publisher(s.source), "u": d.read_url(s.source),
                                 "h": re.split(r"[,:;]", d.title(s.source))[0].strip()}
        values, p = [], s.periods[0]
        while p <= s.latest:  # every period from the first to the latest, null where the series has none
            values.append(rounded(s, s.values[p]) if p in s.values else None)
            p = shift(p, 1)
        row = {"k": s.key, "n": shown[s.key], "b": s.basis[0].upper() + s.basis[1:], "u": s.unit,
               "g": group(s), "d": 2 if s.unit == "rate" else s.decimals, "src": s.source,
               "s": s.periods[0], "v": values}
        if s.notes:  # a period the publisher calls preliminary, or a month not over yet, as the rest of the page notes it
            row["nt"] = dict(s.notes)
        out.append(row)
    carried = {r["k"] for r in out}
    default = [k for k in DEFAULT if k in carried] or [out[0]["k"]]
    return {"series": out, "sources": sources, "default": default, "limit": LIMIT}


def body(d: Data, label) -> tuple[str, int]:
    """The panel's controls and chart frame, and how many indicators the reader can choose from."""
    data = payload(d, label)
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    picks = "".join(
        f'<label class="cmp-slot"><span class="cmp-key"><i class="s{i}"></i>Indicator {i + 1}</span>'
        f'<select data-slot="{i}"></select></label>' for i in range(LIMIT))
    ranges = "".join(f'<button type="button" data-years="{y}" aria-pressed="{"true" if y == 5 else "false"}">{t}</button>'
                     for y, t in ((1, "1 year"), (3, "3 years"), (5, "5 years"), (10, "10 years"), (0, "All")))
    html = (f'<div class="cmp" id="cmp"><div class="cmp-pick">{picks}</div>'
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


