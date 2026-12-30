"""SVG charts drawn from the same stored values the text uses. Pure: values in, markup out."""
from __future__ import annotations

import math

from .fmt import esc, f1, fsign, period_full

W, H = 480, 260
ML, MR, MT, MB = 34, 56, 14, 28
FE = 12  # end label size in the desktop charts (text.endlab in report.css), in viewBox units


def line_chart_d(cid, series, ylo, yhi, ystep, xlabels_at, band=None, fmt=lambda v: f1(v) + "%",
               w=W, h=H, ml=ML, mr=MR, step=False, endlabels=True):
    keys = list(series[0]["data"].keys())
    n = len(keys)
    grid = ticks(ylo, yhi, ystep, cap=math.inf)
    marks = tick_labels(grid)
    # the margin grows for long figures on the scale, such as 15,000
    ml = max(ml, math.ceil(8 + max(tw(t, 11) for t in marks)))
    ends = [s.get("end", fmt(s["data"][keys[-1]])) for s in series] if endlabels else []
    mr = max([mr] + [math.ceil(13 + tw(t, FE)) for t in ends])  # and for long figures at the ends of the lines
    pw, ph = w - ml - mr, h - MT - MB
    X = lambda i: ml + (pw * i / (n - 1) if n > 1 else 0)
    Y = lambda v: MT + ph * (yhi - v) / (yhi - ylo)
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    if band:
        lo, hi, band_name = band
        out.append(f'<rect class="band" x="{ml}" y="{Y(hi):.1f}" width="{pw}" height="{Y(lo)-Y(hi):.1f}"/>')
    for v, lab in zip(grid, marks):
        out.append(f'<line class="grid" x1="{ml}" x2="{ml+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        out.append(f'<text class="ytick" x="{ml-6}" y="{Y(v)+4:.1f}">{lab}</text>')
    if ylo < 0 < yhi:
        out.append(f'<line class="axis" x1="{ml}" x2="{ml+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    for i, k in enumerate(keys):
        if k in xlabels_at:
            anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
            out.append(f'<text class="xtick" x="{X(i):.1f}" y="{h-8}" text-anchor="{anchor}">{esc(xlabels_at[k])}</text>')
    # end labels at least FE + 2 units apart (the label's font size in the desktop chart, plus a gap), inside the chart
    lab_y = spread([Y(s["data"][keys[-1]]) + 4 for s in series], FE + 2, lo=FE, hi=h - MB + 4) if endlabels else []
    for j, s in enumerate(series):
        pts = [(X(i), Y(s["data"][k])) for i, k in enumerate(keys)]
        if step:
            d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                d += f" H{x1:.1f} V{y1:.1f}"
        else:
            d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        out.append(f'<path class="ln" style="stroke:var({s["col"]})" d="{d}"/>')
        if endlabels:
            x, y = pts[-1]
            out.append(f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="3.5" style="fill:var({s["col"]})"/>')
            out.append(f'<text class="endlab" x="{x+7:.1f}" y="{lab_y[j]:.1f}">{esc(ends[j])}</text>')
    if band:  # inside the band's bottom right, clear of the lines, drawn last so its halo masks any crossing
        out.append(f'<text class="bandlab" x="{ml+pw-4}" y="{Y(lo)-5:.1f}" text-anchor="end">{esc(band_name)}</text>')
    # hover columns
    out.append(f'<line class="xh" x1="0" x2="0" y1="{MT}" y2="{MT+ph}" />')
    colw = pw / (n - 1) if n > 1 else pw
    for i, k in enumerate(keys):
        tip = period_full(k) + ": " + ", ".join(
            (s["name"] + " " if len(series) > 1 else "") + fmt(s["data"][k]) for s in series)
        out.append(f'<rect class="hit" x="{X(i)-colw/2:.1f}" y="{MT}" width="{colw:.1f}" height="{ph}" data-x="{X(i):.1f}" data-tip="{esc(tip)}"/>')
    out.append("</svg>")
    return "".join(out)


def vbar_chart_d(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt=lambda v: fsign(v) + "%", w=W, h=H):
    """Desktop vertical bars. As on phones, the last bar's label sits to the right of the bar: centred above it, the
    label is wider than the bar's slot and its halo would cut into the bar before."""
    keys = list(data.keys()); n = len(keys)
    mr = max(20, math.ceil(tw(fmt(data[keys[-1]]), FE) + 6)) if keys[-1] in labelled else 20
    grid = ticks(ylo, yhi, ystep, cap=math.inf)
    marks = tick_labels(grid)
    ml = max(ML, math.ceil(8 + max(tw(t, 11) for t in marks)))
    pw, ph = w - ml - mr, h - MT - MB
    slot = pw / n; bw = min(24, slot * 0.62)
    Y = lambda v: MT + ph * (yhi - v) / (yhi - ylo)
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    for v, lab in zip(grid, marks):
        out.append(f'<line class="grid" x1="{ml}" x2="{ml+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        out.append(f'<text class="ytick" x="{ml-6}" y="{Y(v)+4:.1f}">{lab}</text>')
    for i, k in enumerate(keys):
        val = data[k]; cx = ml + slot * (i + 0.5)
        y0, y1 = Y(max(0, val)), Y(min(0, val))
        out.append(f'<rect class="bar" data-i="{i}" x="{cx-bw/2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(y1-y0,1):.1f}" rx="4" style="fill:var({col})" data-tip="{esc(period_full(k) + ": " + fmt(val))}"/>')
        if k in labelled and i == n - 1:
            out.append(f'<text class="vallab" x="{cx+bw/2+4:.1f}" y="{Y(val)+4:.1f}">{esc(fmt(val))}</text>')
        elif k in labelled:
            ty = y0 - 6 if val >= 0 else y1 + 14
            out.append(f'<text class="vallab mid" x="{cx:.1f}" y="{ty:.1f}">{esc(fmt(val))}</text>')
        # the whole column answers the pointer, so a bar only a pixel or two high can still be read
        out.append(f'<rect class="hit" data-i="{i}" x="{cx-slot/2:.1f}" y="{MT}" width="{slot:.1f}" height="{ph}" data-tip="{esc(period_full(k) + ": " + fmt(val))}"/>')
        if k in xlabels_at:
            out.append(f'<text class="xtick" x="{cx:.1f}" y="{h-8}" text-anchor="middle">{esc(xlabels_at[k])}</text>')
    out.append(f'<line class="axis" x1="{ml}" x2="{ml+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    out.append("</svg>")
    return "".join(out)

def table(head, rows):
    t = ["<details class='tbl'><summary>Data table</summary><table><thead><tr>"]
    t += [f"<th>{esc(h)}</th>" for h in head]
    t.append("</tr></thead><tbody>")
    for r in rows:
        t.append("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>")
    t.append("</tbody></table></details>")
    return "".join(t)


# Each chart is drawn twice: the desktop SVG (class chart-d) and the phone SVG (class chart-m).
# CSS shows one or the other at the 520 px breakpoint.
from .charts_m import band_key, line_chart_m, spread, tick_labels, ticks, tw, vbar_chart_m  # noqa: E402


def _d(svg: str) -> str:
    return svg.replace('<svg class="chart"', '<svg class="chart chart-d"', 1)


def line_chart(cid, series, ylo, yhi, ystep, xlabels_at, band=None, fmt=lambda v: f1(v) + "%",
               w=W, h=H, ml=ML, mr=MR, step=False, endlabels=True):
    small = w < W
    if small:  # desktop small multiples: room for 15-unit labels
        ml, mr = 40, 56
    d = line_chart_d(cid, series, ylo, yhi, ystep, xlabels_at, band, fmt, w, h, ml, mr, step, endlabels)
    m = line_chart_m(cid, series, ylo, yhi, ystep, xlabels_at, band, fmt, step, endlabels, small=small)
    return _d(d) + (band_key(band[2]) if band else "") + m


def vbar_chart(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt=lambda v: fsign(v) + "%", w=W, h=H):
    return _d(vbar_chart_d(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt, w, h)) + vbar_chart_m(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt)
