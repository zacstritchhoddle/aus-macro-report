"""SVG charts drawn from the same stored values the text uses. Pure: values in, markup out."""
from __future__ import annotations

from .fmt import esc, f1, fsign, period_full

W, H = 480, 260
ML, MR, MT, MB = 34, 56, 14, 28


def line_chart_d(cid, series, ylo, yhi, ystep, xlabels_at, band=None, fmt=lambda v: f1(v) + "%",
               w=W, h=H, ml=ML, mr=MR, step=False, endlabels=True):
    keys = list(series[0]["data"].keys())
    n = len(keys)
    pw, ph = w - ml - mr, h - MT - MB
    X = lambda i: ml + (pw * i / (n - 1) if n > 1 else 0)
    Y = lambda v: MT + ph * (yhi - v) / (yhi - ylo)
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    if band:
        lo, hi, lab = band
        out.append(f'<rect class="band" x="{ml}" y="{Y(hi):.1f}" width="{pw}" height="{Y(lo)-Y(hi):.1f}"/>')
    v = ylo
    while v <= yhi + 1e-9:
        out.append(f'<line class="grid" x1="{ml}" x2="{ml+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        out.append(f'<text class="ytick" x="{ml-6}" y="{Y(v)+4:.1f}">{v:g}</text>')
        v += ystep
    if ylo < 0 < yhi:
        out.append(f'<line class="axis" x1="{ml}" x2="{ml+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    for i, k in enumerate(keys):
        if k in xlabels_at:
            anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
            out.append(f'<text class="xtick" x="{X(i):.1f}" y="{h-8}" text-anchor="{anchor}">{esc(xlabels_at[k])}</text>')
    for s in series:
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
            dy = s.get("dy", 0)
            out.append(f'<text class="endlab" x="{x+7:.1f}" y="{y+4+dy:.1f}">{esc(s.get("end", fmt(s["data"][keys[-1]])))}</text>')
    if band:  # inside the band's bottom right, clear of the lines, drawn last so its halo masks any crossing
        out.append(f'<text class="bandlab" x="{ml+pw-4}" y="{Y(lo)-5:.1f}" text-anchor="end">{esc(lab)}</text>')
    # hover columns
    out.append(f'<line class="xh" x1="0" x2="0" y1="{MT}" y2="{MT+ph}" />')
    colw = pw / (n - 1) if n > 1 else pw
    for i, k in enumerate(keys):
        tip = period_full(k) + ": " + ", ".join(
            (s["name"] + " " if len(series) > 1 else "") + fmt(s["data"][k]) for s in series)
        out.append(f'<rect class="hit" x="{X(i)-colw/2:.1f}" y="{MT}" width="{colw:.1f}" height="{ph}" data-x="{X(i):.1f}" data-tip="{esc(tip)}"/>')
    out.append("</svg>")
    return "".join(out)


def hbar_chart_d(cid, items, xlo, xhi, xstep, col, band=None, fmt=lambda v: f1(v) + "%", w=W, labw=150):
    bh, gap = 18, 14
    top = 24 if band else 10
    h = top + len(items) * (bh + gap) + 22
    pw = w - labw - 48
    X = lambda v: labw + pw * (v - xlo) / (xhi - xlo)
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    if band:
        lo, hi, lab = band
        out.append(f'<rect class="band" x="{X(lo):.1f}" y="{top-6}" width="{X(hi)-X(lo):.1f}" height="{h-top-16}"/>')
        out.append(f'<text class="bandlab" x="{X(lo):.1f}" y="{top-10}">{esc(lab)}</text>')
    v = xlo
    while v <= xhi + 1e-9:
        out.append(f'<line class="grid" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-6}" y2="{h-22}"/>')
        out.append(f'<text class="xtick" x="{X(v):.1f}" y="{h-6}" text-anchor="middle">{v:g}</text>')
        v += xstep
    for i, (lab, val) in enumerate(items):
        y = top + i * (bh + gap)
        x0, x1 = X(min(0, val)), X(max(0, val))
        out.append(f'<text class="barlab" x="{labw-8}" y="{y+bh/2+4:.1f}">{esc(lab)}</text>')
        out.append(f'<rect class="bar" x="{x0:.1f}" y="{y}" width="{max(x1-x0,1):.1f}" height="{bh}" rx="4" style="fill:var({col})" data-tip="{esc(lab + ": " + fmt(val))}"/>')
        out.append(f'<text class="vallab" x="{x1+6:.1f}" y="{y+bh/2+4:.1f}">{esc(fmt(val))}</text>')
    out.append(f'<line class="axis" x1="{X(0):.1f}" x2="{X(0):.1f}" y1="{top-6}" y2="{h-22}"/>')
    out.append("</svg>")
    return "".join(out)

def vbar_chart_d(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt=lambda v: fsign(v) + "%", w=W, h=H):
    keys = list(data.keys()); n = len(keys)
    pw, ph = w - ML - 20, h - MT - MB
    slot = pw / n; bw = min(24, slot * 0.62)
    Y = lambda v: MT + ph * (yhi - v) / (yhi - ylo)
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{cid}-t">']
    v = ylo
    while v <= yhi + 1e-9:
        out.append(f'<line class="grid" x1="{ML}" x2="{ML+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        out.append(f'<text class="ytick" x="{ML-6}" y="{Y(v)+4:.1f}">{v:g}</text>')
        v = round(v + ystep, 6)
    for i, k in enumerate(keys):
        val = data[k]; cx = ML + slot * (i + 0.5)
        y0, y1 = Y(max(0, val)), Y(min(0, val))
        out.append(f'<rect class="bar" x="{cx-bw/2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(y1-y0,1):.1f}" rx="4" style="fill:var({col})" data-tip="{esc(period_full(k) + ": " + fmt(val))}"/>')
        if k in labelled:
            ty = y0 - 6 if val >= 0 else y1 + 14
            out.append(f'<text class="vallab mid" x="{cx:.1f}" y="{ty:.1f}">{esc(fmt(val))}</text>')
        if k in xlabels_at:
            out.append(f'<text class="xtick" x="{cx:.1f}" y="{h-8}" text-anchor="middle">{esc(xlabels_at[k])}</text>')
    out.append(f'<line class="axis" x1="{ML}" x2="{ML+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    out.append("</svg>")
    return "".join(out)

def table(head, rows):
    t = ["<details class='tbl'><summary>Show the numbers</summary><table><thead><tr>"]
    t += [f"<th>{esc(h)}</th>" for h in head]
    t.append("</tr></thead><tbody>")
    for r in rows:
        t.append("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>")
    t.append("</tbody></table></details>")
    return "".join(t)


# Each chart is drawn twice: the desktop SVG (class chart-d) and the phone SVG (class chart-m).
# CSS shows one or the other at the 520 px breakpoint.
from .charts_m import band_key, hbar_chart_m, line_chart_m, vbar_chart_m  # noqa: E402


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


def hbar_chart(cid, items, xlo, xhi, xstep, col, band=None, fmt=lambda v: f1(v) + "%", w=W, labw=150):
    return _d(hbar_chart_d(cid, items, xlo, xhi, xstep, col, band, fmt, w, labw)) + hbar_chart_m(cid, items, xlo, xhi, xstep, col, band, fmt)


def vbar_chart(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt=lambda v: fsign(v) + "%", w=W, h=H):
    return _d(vbar_chart_d(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt, w, h)) + vbar_chart_m(cid, data, ylo, yhi, ystep, col, xlabels_at, labelled, fmt)
