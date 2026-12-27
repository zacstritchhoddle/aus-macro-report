"""Phone versions of the report's SVG charts.

Each phone chart uses a 340-unit-wide viewBox, so one unit is about one CSS px on a phone
(0.85 px at 320, 0.96 px at 360, 1.17 px at 430). Text sizes below are in viewBox units.
The page carries the desktop SVG and the phone SVG together, and CSS shows one or the other at the
520 px breakpoint.
"""
from __future__ import annotations

import math

from .fmt import MINUS, esc, f1, fsign, period_full

PW = 340           # phone viewBox width
FT = 13            # tick and band label size (units)
FV = 14            # end and value label size (units, weight 600)
CH_NUM = 0.60      # Inter tabular width per character, in em


def tw(s: str, size: float, per: float = CH_NUM) -> float:
    return len(s) * size * per


def decimals(v: float) -> int:
    return len(f"{round(v, 6):f}".rstrip("0").split(".")[1])


def tick_labels(values: list[float]) -> list[str]:
    """The figures on a scale, all with the decimals its finest one needs, and with thousands marked."""
    dp = max(map(decimals, values))
    return [f"{round(v, 6) + 0:,.{dp}f}".replace("-", MINUS) for v in values]


def spread(ys: list[float], gap: float, lo: float = -math.inf, hi: float = math.inf) -> list[float]:
    """Label positions moved apart so that every two are at least gap apart, each as near its own point as that
    allows, and kept between lo and hi where there is room. Labels whose wanted positions crowd together form a
    group centred on the mean of those positions; neighbouring groups that would overlap merge, and a group pushed
    past an edge is moved back inside."""
    groups: list[list[int]] = []

    def start(g: list[int]) -> float:
        top = sum(ys[i] for i in g) / len(g) - (len(g) - 1) * gap / 2
        return max(lo, min(top, hi - (len(g) - 1) * gap))

    for i in sorted(range(len(ys)), key=lambda j: ys[j]):
        groups.append([i])
        while len(groups) > 1 and start(groups[-1]) < start(groups[-2]) + len(groups[-2]) * gap - 1e-9:
            last = groups.pop()
            groups[-1] += last
    out = list(ys)
    for g in groups:
        y0 = start(g)
        for n, i in enumerate(g):
            out[i] = y0 + n * gap
    return out


def ticks(lo: float, hi: float, step: float, cap: int = 6) -> list[float]:
    """The scale's gridlines from lo to hi. With more than cap of them the step is doubled and the scale widened to
    whole steps, so a chart always starts and ends on a labelled line."""
    if int(round((hi - lo) / step)) + 1 > cap:
        step *= 2
        lo, hi = math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step
    return [round(lo + i * step, 6) for i in range(int(round((hi - lo) / step)) + 1)]


def pick_x(positions: list[tuple[float, str]], left: float, right: float, size: float = FT, gap: float = 14) -> list[tuple[float, str, str]]:
    """Keep the first and last desktop x labels; keep a middle one only if it clears its neighbours by gap."""
    if not positions:
        return []
    def span(x, lab, anchor):
        w = tw(lab, size)
        return (x, x + w) if anchor == "start" else ((x - w, x) if anchor == "end" else (x - w / 2, x + w / 2))
    first, last = positions[0], positions[-1]
    a0 = "start" if first[0] - tw(first[1], size) / 2 < left else "middle"
    a1 = "end" if last[0] + tw(last[1], size) / 2 > right else "middle"
    keep = [(first[0], first[1], a0)]
    last_span = span(last[0], last[1], a1)
    for x, lab in positions[1:-1]:
        s = span(x, lab, "middle")
        if s[0] - span(*keep[-1])[1] >= gap and last_span[0] - s[1] >= gap:
            keep.append((x, lab, "middle"))
    if len(positions) > 1:
        keep.append((last[0], last[1], a1))
    return keep


def line_chart_m(cid, series, ylo, yhi, ystep, xlabels_at, band=None, fmt=lambda v: f1(v) + "%",
                 step=False, endlabels=True, small=False):
    w = PW
    h = 154 if small else 222
    mt, mb = 12, 32
    tv = ticks(ylo, yhi, ystep, cap=4 if small else 6)
    ylo, yhi = tv[0], tv[-1]
    ml = math.ceil(8 + max(tw(t, FT) for t in tick_labels(tv)))
    keys = list(series[0]["data"].keys()); n = len(keys)
    ends = [s.get("end", fmt(s["data"][keys[-1]])) for s in series]
    mr = math.ceil(7 + 4 + max(tw(e, FV) for e in ends)) if endlabels else 12
    pw, ph = w - ml - mr, h - mt - mb
    X = lambda i: ml + (pw * i / (n - 1) if n > 1 else 0)
    Y = lambda v: mt + ph * (yhi - v) / (yhi - ylo)
    o = [f'<svg class="chart chart-m" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    if band:
        lo, hi, lab = band
        o.append(f'<rect class="band" x="{ml}" y="{Y(hi):.1f}" width="{pw}" height="{Y(lo)-Y(hi):.1f}"/>')
    for v, lab in zip(tv, tick_labels(tv)):
        o.append(f'<line class="grid" x1="{ml}" x2="{ml+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        o.append(f'<text class="ytick" x="{ml-6}" y="{Y(v)+4.5:.1f}">{lab}</text>')
    if ylo < 0 < yhi:
        o.append(f'<line class="axis" x1="{ml}" x2="{ml+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    # no band label inside a phone line chart: the band is keyed in the legend row above the chart (band_key)
    xs = [(X(i), xlabels_at[k]) for i, k in enumerate(keys) if k in xlabels_at]
    for x, lab, a in pick_x(xs, 0, w):
        o.append(f'<text class="xtick" x="{x:.1f}" y="{h-7}" text-anchor="{a}">{esc(lab)}</text>')
    lab_y = []
    for s in series:
        pts = [(X(i), Y(s["data"][k])) for i, k in enumerate(keys)]
        if step:
            d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}" + "".join(f" H{x1:.1f} V{y1:.1f}" for (x1, y1) in pts[1:])
        else:
            d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        o.append(f'<path class="ln" style="stroke:var({s["col"]})" d="{d}"/>')
        lab_y.append(pts[-1][1] + 5)
    if endlabels:
        # end labels at least FV + 2 units apart, inside the chart
        lab_y = spread(lab_y, FV + 2, lo=FV, hi=h - mb + 5)
        for j, s in enumerate(series):
            x, y = X(n - 1), Y(s["data"][keys[-1]])
            o.append(f'<circle class="dot{' st' if step else ''}" cx="{x:.1f}" cy="{y:.1f}" r="3.5" style="fill:var({s["col"]})"/>')
            o.append(f'<text class="endlab" x="{x+7:.1f}" y="{lab_y[j]:.1f}">{esc(ends[j])}</text>')
    o.append(f'<line class="xh" x1="0" x2="0" y1="{mt}" y2="{mt+ph}"/>')
    colw = pw / (n - 1) if n > 1 else pw
    for i, k in enumerate(keys):
        tip = period_full(k) + ": " + ", ".join((s["name"] + " " if len(series) > 1 else "") + fmt(s["data"][k]) for s in series)
        o.append(f'<rect class="hit" x="{X(i)-colw/2:.1f}" y="{mt}" width="{colw:.1f}" height="{ph}" data-x="{X(i):.1f}" data-tip="{esc(tip)}"/>')
    o.append("</svg>")
    return "".join(o)


def vbar_chart_m(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt=lambda v: fsign(v) + "%"):
    """Phone vertical bars. Value labels: the last bar's label sits to the right of the bar's end, like a line
    chart's end label; any other labelled bar keeps its label above (or below, if negative) the bar, centred,
    and shifted to start at the bar's left edge if it would run into the y-axis labels."""
    w, h = PW, 220
    mt, mb = 14, 30
    keys = list(data.keys()); n = len(keys)
    tv = ticks(ylo, yhi, ystep, cap=6)
    ylo, yhi = tv[0], tv[-1]
    ml = math.ceil(8 + max(tw(t, FT) for t in tick_labels(tv)))
    last_lab = keys[-1] in labelled
    mr = math.ceil(tw(fmt(data[keys[-1]]), FV) + 4) if last_lab else 6
    pw, ph = w - ml - mr, h - mt - mb
    slot = pw / n; bw = min(18, slot * 0.62); rx = min(3, bw * 0.25)
    Y = lambda v: mt + ph * (yhi - v) / (yhi - ylo)
    o = [f'<svg class="chart chart-m" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    for v, lab in zip(tv, tick_labels(tv)):
        o.append(f'<line class="grid" x1="{ml}" x2="{ml+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        o.append(f'<text class="ytick" x="{ml-6}" y="{Y(v)+4.5:.1f}">{lab}</text>')
    for i, k in enumerate(keys):
        val = data[k]; cx = ml + slot * (i + 0.5)
        y0, y1 = Y(max(0, val)), Y(min(0, val))
        o.append(f'<rect class="bar" data-i="{i}" x="{cx-bw/2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(y1-y0,1):.1f}" rx="{rx:.1f}" style="fill:var({col})" data-tip="{esc(period_full(k) + ": " + fmt(val))}"/>')
        if k in labelled:
            s = fmt(val); wv = tw(s, FV)
            if i == n - 1:
                o.append(f'<text class="vallab" x="{cx+bw/2+4:.1f}" y="{Y(val)+5:.1f}">{esc(s)}</text>')
            else:
                ty = y0 - 6 if val >= 0 else y1 + FV + 2
                if cx - wv / 2 < ml:
                    o.append(f'<text class="vallab" x="{cx-bw/2:.1f}" y="{ty:.1f}">{esc(s)}</text>')
                else:
                    o.append(f'<text class="vallab mid" x="{cx:.1f}" y="{ty:.1f}">{esc(s)}</text>')
        o.append(f'<rect class="hit" data-i="{i}" x="{cx-slot/2:.1f}" y="{mt}" width="{slot:.1f}" height="{ph}" data-tip="{esc(period_full(k) + ": " + fmt(val))}"/>')
    xs = [(ml + slot * (i + 0.5), xlabels_at[k]) for i, k in enumerate(keys) if k in xlabels_at]
    for x, lab, a in pick_x(xs, 0, w):
        o.append(f'<text class="xtick" x="{x:.1f}" y="{h-7}" text-anchor="{a}">{esc(lab)}</text>')
    o.append(f'<line class="axis" x1="{ml}" x2="{ml+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    o.append("</svg>")
    return "".join(o)


def band_key(label: str) -> str:
    """Phone-only legend entry for a shaded band, shown under the desktop chart's legend row."""
    return f'<div class="legend lg-m"><span><i class="lg-band"></i>{esc(label)}</span></div>'
