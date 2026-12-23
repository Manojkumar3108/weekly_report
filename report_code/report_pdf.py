# -*- coding: UTF-8 -*-
"""
Builds the final Process Management Report PDF (7 pages, A4) from the dataframes
that helper.py / plots.py already return. Charts are drawn as vector SVG, the page
is laid out in HTML and printed to PDF with headless Chromium (playwright).

One-time install:
    pip install playwright
    playwright install chromium

Everything foundry specific comes from the config json (all keys optional):

"report": {
    "customer_name": "Ghatge Patil Industries",
    "line": "SAVELLI",
    "logo_text": "GPI",                    # text in the white logo box
    "logo_image": "data/logo.png",         # optional, used instead of logo_text
    "file_name": "GPI_SAVELLI",            # Process_management_report_Week_50_<file_name>.pdf
    "week_no": 50,                         # default: ISO week of current_week start
    "display_names": {                     # boxplot column -> title on the page (also the order)
        "Bentonite (kg/batch)": "Bentonite",
        "LCA (kg/batch)": "Coal Dust",
        "FSS (kg/batch)": "New Sand",
        "Core sand (MT/Shift)": "Core Sand"
    },
    "high_influence": [                    # rows from SandMan High Influence screen
        {"parameter": "Moisture (%)", "hi1": 1, "hi2": 1, "count": 2, "total": 6}
    ],
    "system_changes": [                    # annotations for the week
        {"date": "08-Dec-2026", "shift": "A", "description": "..."}
    ],
    "pareto_top_n": 25,
    "component_name_column": "component_name"
}
"""
import os
import html
import base64
import datetime as dt
import logging
import numpy as np
import pandas as pd

GREEN = "#5b8f2e"
DARK = "#2f3b4c"
RED = "#d62728"
PREV = "#8fb3d9"      # previous week (light blue)
CUR = "#4f9a52"       # current week (green)
BOX_COLORS = ["#2f6fad", "#7bafd4", "#c6dbef"]   # baseline, previous week, current week
FONT = "'Segoe UI','Open Sans','Noto Sans',Arial,sans-serif"


log = logging.getLogger("weekly_api")

# ----------------------------------------------------------------- small helpers
def esc(x):
    return html.escape(str(x))


def fmt_date(d):
    if d is None or pd.isna(d):
        return "–"
    return pd.Timestamp(d).strftime("%d-%b-%Y")


def fmt_num(v, nd=2):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"{v:,.{nd}f}"


def nice_ticks(lo, hi, n=6):
    """Round axis ticks covering lo..hi"""
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** np.floor(np.log10(raw))
    step = min([s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw])
    start = np.floor(lo / step) * step
    end = np.ceil(hi / step) * step
    ticks = np.arange(start, end + step / 2, step)
    return [round(t, 10) for t in ticks]


def tick_label(t):
    if abs(t) >= 1000:
        return f"{t:,.0f}"
    if float(t).is_integer():
        return f"{t:.0f}"
    s = f"{t:.2f}".rstrip("0")
    return s


def kde(values, grid):
    """Gaussian KDE with Scott's bandwidth (same default as seaborn)"""
    v = np.asarray(values, dtype=float)
    v = v[~np.isnan(v)]
    if len(v) < 2 or v.std(ddof=1) == 0:
        return np.zeros_like(grid)
    bw = v.std(ddof=1) * len(v) ** (-1 / 5)
    z = (grid[:, None] - v[None, :]) / bw
    return np.exp(-0.5 * z ** 2).sum(axis=1) / (len(v) * bw * np.sqrt(2 * np.pi))


class Axes:
    """Maps data to svg pixels for one chart"""

    def __init__(self, w, h, left, right, top, bottom, x0, x1, y0, y1):
        self.w, self.h = w, h
        self.l, self.r, self.t, self.b = left, w - right, top, h - bottom
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1

    def x(self, v):
        return self.l + (v - self.x0) / (self.x1 - self.x0) * (self.r - self.l)

    def y(self, v):
        return self.b - (v - self.y0) / (self.y1 - self.y0) * (self.b - self.t)


def svg_open(w, h):
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" preserveAspectRatio="none" '
            f'xmlns="http://www.w3.org/2000/svg" style="font-family:{FONT};display:block">')


def y_grid(ax, ticks, ylabel=None, fmt=tick_label):
    out = []
    for t in ticks:
        y = ax.y(t)
        out.append(f'<line x1="{ax.l}" x2="{ax.r}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e6e6e6"/>')
        out.append(f'<text x="{ax.l-8}" y="{y+3:.1f}" font-size="9" fill="#555" text-anchor="end">{fmt(t)}</text>')
    out.append(f'<line x1="{ax.l}" x2="{ax.r}" y1="{ax.b}" y2="{ax.b}" stroke="#999"/>')
    if ylabel:
        cy = (ax.t + ax.b) / 2
        out.append(f'<text transform="translate({ax.l-40},{cy:.1f}) rotate(-90)" font-size="9" '
                   f'fill="#555" text-anchor="middle">{esc(ylabel)}</text>')
    return "".join(out)


# ----------------------------------------------------------------- charts
def line_chart(prev_pts, cur_pts, n_days, day_names, opt, ylabel):
    """prev_pts / cur_pts: list of (position, value); position = day*3 + shift index"""
    w, h = 400, 255
    vals = [v for _, v in prev_pts + cur_pts] + [opt]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.1 or 0.1
    ticks = nice_ticks(lo - pad, hi + pad)
    ax = Axes(w, h, 70, 12, 14, 48, -0.6, n_days * 3 - 0.4, ticks[0], ticks[-1])
    s = [svg_open(w, h), y_grid(ax, ticks, ylabel)]
    yo = ax.y(opt)
    s.append(f'<line x1="{ax.l}" x2="{ax.r}" y1="{yo:.1f}" y2="{yo:.1f}" stroke="{RED}" stroke-width="1.5" stroke-dasharray="6 4"/>')
    s.append(f'<text x="{ax.r-4}" y="{yo-5:.1f}" font-size="10" fill="{RED}" text-anchor="end">Optimum {opt}</text>')
    for pts, col, wd in ((prev_pts, PREV, 1.8), (cur_pts, CUR, 2.4)):
        if not pts:
            continue
        d = " ".join(f"{'M' if i == 0 else 'L'}{ax.x(p):.1f},{ax.y(v):.1f}" for i, (p, v) in enumerate(pts))
        s.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{wd}"/>')
        for p, v in pts:
            s.append(f'<circle cx="{ax.x(p):.1f}" cy="{ax.y(v):.1f}" r="2.8" fill="{col}"/>')
    for i in range(n_days):
        s.append(f'<text x="{ax.x(i*3+1):.1f}" y="{ax.b+16}" font-size="9" fill="#555" text-anchor="middle">{day_names[i]}</text>')
    s.append(f'<text x="{(ax.l+ax.r)/2:.1f}" y="{ax.b+32}" font-size="9" fill="#555" text-anchor="middle">Day (3 shifts each)</text>')
    s.append("</svg>")
    return "".join(s)


def density_chart(prev_vals, cur_vals, opt, xlabel):
    w, h = 400, 255
    allv = np.concatenate([np.asarray(prev_vals, float), np.asarray(cur_vals, float), [opt]])
    allv = allv[~np.isnan(allv)]
    lo, hi = allv.min(), allv.max()
    span = (hi - lo) or abs(hi) * 0.1 or 1
    lo, hi = lo - span * 0.15, hi + span * 0.15
    grid = np.linspace(lo, hi, 200)
    dp, dc = kde(prev_vals, grid), kde(cur_vals, grid)
    top = max(dp.max(), dc.max()) * 1.12 or 1
    ax = Axes(w, h, 40, 12, 14, 48, lo, hi, 0, top)
    s = [svg_open(w, h)]
    for t in nice_ticks(lo, hi, 7):
        if lo <= t <= hi:
            x = ax.x(t)
            s.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{ax.t}" y2="{ax.b}" stroke="#ececec"/>')
            s.append(f'<text x="{x:.1f}" y="{ax.b+16}" font-size="9" fill="#555" text-anchor="middle">{tick_label(t)}</text>')
    for d, col in ((dp, PREV), (dc, CUR)):
        pts = " ".join(f"{ax.x(g):.1f},{ax.y(v):.1f}" for g, v in zip(grid, d))
        s.append(f'<polygon points="{ax.x(lo):.1f},{ax.b} {pts} {ax.x(hi):.1f},{ax.b}" fill="{col}" fill-opacity="0.35" stroke="none"/>')
        s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/>')
    s.append(f'<line x1="{ax.l}" x2="{ax.r}" y1="{ax.b}" y2="{ax.b}" stroke="#999" stroke-width="2"/>')
    xo = ax.x(opt)
    s.append(f'<line x1="{xo:.1f}" x2="{xo:.1f}" y1="{ax.t}" y2="{ax.b}" stroke="{RED}" stroke-width="1.5" stroke-dasharray="6 4"/>')
    s.append(f'<text x="{xo-4:.1f}" y="{ax.t+12}" font-size="10" fill="{RED}" text-anchor="end">Optimum {opt}</text>')
    s.append(f'<text transform="translate({ax.l-14},{(ax.t+ax.b)/2:.1f}) rotate(-90)" font-size="9" fill="#555" text-anchor="middle">Density</text>')
    s.append(f'<text x="{(ax.l+ax.r)/2:.1f}" y="{ax.b+32}" font-size="9" fill="#555" text-anchor="middle">{esc(xlabel)}</text>')
    s.append("</svg>")
    return "".join(s)


def box_stats(v):
    v = np.asarray(v, float)
    v = v[~np.isnan(v)]
    if len(v) == 0:
        return None
    q1, med, q3 = np.percentile(v, [25, 50, 75])
    iqr = q3 - q1
    lo_lim, hi_lim = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = v[(v >= lo_lim) & (v <= hi_lim)]
    return dict(q1=q1, med=med, q3=q3, wlo=inside.min(), whi=inside.max(),
                out=v[(v < lo_lim) | (v > hi_lim)], vmin=v.min(), vmax=v.max())


def box_chart(series, baseline, ylabel, show_outliers=True, w=400, h=330):
    """series: list of (label, values, color)"""
    stats = [box_stats(v) for _, v, _ in series]
    vals = [baseline]
    for st in stats:
        if st:
            vals += [st["wlo"], st["whi"]] + (list(st["out"]) if show_outliers else [])
    ticks = nice_ticks(min(vals), max(vals))
    ax = Axes(w, h, 70, 12, 14, 34, 0, len(series), ticks[0], ticks[-1])
    s = [svg_open(w, h), y_grid(ax, ticks, ylabel)]
    for i, ((lab, _, col), st) in enumerate(zip(series, stats)):
        cx = ax.x(i + 0.5)
        bw = min(44, (ax.r - ax.l) / max(len(series), 1) * 0.6)     # boxes never overlap
        if st:
            s.append(f'<line x1="{cx}" x2="{cx}" y1="{ax.y(st["whi"]):.1f}" y2="{ax.y(st["q3"]):.1f}" stroke="#555"/>')
            s.append(f'<line x1="{cx}" x2="{cx}" y1="{ax.y(st["q1"]):.1f}" y2="{ax.y(st["wlo"]):.1f}" stroke="#555"/>')
            for wv in (st["whi"], st["wlo"]):
                s.append(f'<line x1="{cx-13}" x2="{cx+13}" y1="{ax.y(wv):.1f}" y2="{ax.y(wv):.1f}" stroke="#555"/>')
            y3, y1 = ax.y(st["q3"]), ax.y(st["q1"])
            s.append(f'<rect x="{cx-bw/2}" y="{y3:.1f}" width="{bw}" height="{max(y1-y3,1):.1f}" fill="{col}" stroke="#555"/>')
            s.append(f'<line x1="{cx-bw/2}" x2="{cx+bw/2}" y1="{ax.y(st["med"]):.1f}" y2="{ax.y(st["med"]):.1f}" stroke="#1d2b3a" stroke-width="2.2"/>')
            if show_outliers:
                for o in st["out"]:
                    s.append(f'<circle cx="{cx}" cy="{ax.y(o):.1f}" r="3" fill="none" stroke="#555"/>')
        wt = "600" if i == len(series) - 1 else "400"
        s.append(f'<text x="{cx}" y="{ax.b+16}" font-size="9" fill="#333" font-weight="{wt}" text-anchor="middle">{esc(lab)}</text>')
    yb = ax.y(baseline)
    s.append(f'<line x1="{ax.l}" x2="{ax.r}" y1="{yb:.1f}" y2="{yb:.1f}" stroke="{RED}" stroke-width="1.5" stroke-dasharray="6 4"/>')
    s.append("</svg>")
    return "".join(s)


def production_chart(pivot, colors, stacked=True):
    """pivot: rows = months + 'Baseline', columns = groups"""
    w, h = 780, 350
    totals = pivot.sum(axis=1)
    top = (totals.max() if stacked else pivot.values.max()) * 1.1 or 1
    ticks = nice_ticks(0, top)
    n = len(pivot.index)
    ax = Axes(w, h, 80, 16, 20, 34, 0, n, 0, ticks[-1])
    s = [svg_open(w, h), y_grid(ax, ticks, "Production (MT)", lambda t: f"{t:,.0f}")]
    for i, idx in enumerate(pivot.index):
        if str(idx) == "Baseline" and i > 0:
            xs = ax.x(i)
            s.append(f'<line x1="{xs}" x2="{xs}" y1="{ax.t}" y2="{ax.b}" stroke="#999" stroke-dasharray="2 3"/>')
        if stacked:
            bw = (ax.r - ax.l) / n * 0.68
            x0 = ax.x(i + 0.5) - bw / 2
            acc = 0
            for g, col in zip(pivot.columns, colors):
                v = pivot.loc[idx, g]
                if v <= 0:
                    continue
                y_top, y_bot = ax.y(acc + v), ax.y(acc)
                s.append(f'<rect x="{x0:.1f}" y="{y_top:.1f}" width="{bw:.1f}" height="{y_bot-y_top:.1f}" fill="{col}" stroke="#fff" stroke-width="1"/>')
                if y_bot - y_top > 16:
                    ink = "#fff" if _dark(col) else "#222"
                    s.append(f'<text x="{x0+bw/2:.1f}" y="{(y_top+y_bot)/2+3:.1f}" font-size="8.5" fill="{ink}" text-anchor="middle">{v:,.0f}</text>')
                acc += v
            s.append(f'<text x="{x0+bw/2:.1f}" y="{ax.y(acc)-6:.1f}" font-size="9" font-weight="700" fill="#222" text-anchor="middle">{acc:,.0f}</text>')
        else:
            k = len(pivot.columns)
            slot = (ax.r - ax.l) / n * 0.8
            bw = slot / k
            for j, (g, col) in enumerate(zip(pivot.columns, colors)):
                v = pivot.loc[idx, g]
                x0 = ax.x(i + 0.5) - slot / 2 + j * bw
                s.append(f'<rect x="{x0:.1f}" y="{ax.y(v):.1f}" width="{bw-1:.1f}" height="{ax.b-ax.y(v):.1f}" fill="{col}"/>')
                if v > 0:
                    s.append(f'<text x="{x0+bw/2:.1f}" y="{ax.y(v)-3:.1f}" font-size="7" fill="#222" text-anchor="middle">{v:,.0f}</text>')
        wt = "700" if str(idx) == "Baseline" else "400"
        s.append(f'<text x="{ax.x(i+0.5):.1f}" y="{ax.b+16}" font-size="9" font-weight="{wt}" fill="#333" text-anchor="middle">{esc(idx)}</text>')
    s.append("</svg>")
    return "".join(s)


def _dark(hexcol):
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b < 0.55


def month_bar_chart(labels, values, partial, baseline, color, ylabel):
    """values: number or None; partial: list of bool (hatched column, no value)"""
    w, h = 400, 295
    vals = [v for v in values if v is not None] + [baseline]
    ticks = nice_ticks(0, max(vals) * 1.2)
    n = len(labels)
    ax = Axes(w, h, 66, 12, 14, 40, 0, n, 0, ticks[-1])
    s = [svg_open(w, h),
         '<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
         '<rect width="6" height="6" fill="#f1f1f1"/><line x1="0" y1="0" x2="0" y2="6" stroke="#d6d6d6" stroke-width="2"/></pattern></defs>',
         y_grid(ax, ticks, ylabel)]
    bw = (ax.r - ax.l) / n * 0.72
    for i, (lab, v, p) in enumerate(zip(labels, values, partial)):
        x0 = ax.x(i + 0.5) - bw / 2
        if p:
            s.append(f'<rect x="{x0:.1f}" y="{ax.y(ticks[-1]*0.93):.1f}" width="{bw:.1f}" height="{ax.b-ax.y(ticks[-1]*0.93):.1f}" fill="url(#hatch)" stroke="#ddd"/>')
            s.append(f'<text transform="translate({x0+bw/2+3:.1f},{ax.b-6}) rotate(-90)" font-size="8" fill="#999">partial</text>')
        elif v is not None:
            s.append(f'<rect x="{x0:.1f}" y="{ax.y(v):.1f}" width="{bw:.1f}" height="{ax.b-ax.y(v):.1f}" fill="{color}"/>')
            s.append(f'<text x="{x0+bw/2:.1f}" y="{ax.y(v)-4:.1f}" font-size="8.5" fill="#333" text-anchor="middle">{v:.2f}</text>')
        cx = ax.x(i + 0.5)
        s.append(f'<text transform="translate({cx:.1f},{ax.b+14}) rotate(-35)" font-size="9" fill="#555" text-anchor="end">{esc(lab)}</text>')
    yb = ax.y(baseline)
    s.append(f'<line x1="{ax.l}" x2="{ax.r}" y1="{yb:.1f}" y2="{yb:.1f}" stroke="{RED}" stroke-width="1.5" stroke-dasharray="6 4"/>')
    s.append("</svg>")
    return "".join(s)


MONTH_COLORS = ["#e8747c", "#d98b3a", "#a8a23a", "#6fae3e", "#3fae7a", "#3aa9a4",
                "#3fa0c8", "#6c8ee0", "#9b7fe0", "#c46fd8", "#e06cb0", "#8c8c8c"]


def month_box_chart(df, col, baseline, label=None):
    """Sand fusion: one box per month, each month its own colour, full page width"""
    months = list(dict.fromkeys(df["date"]))
    series = [(m, df.loc[df["date"] == m, col].values, MONTH_COLORS[i % len(MONTH_COLORS)])
              for i, m in enumerate(months)]
    return box_chart(series, baseline, label or col, True, w=780, h=330)


# ----------------------------------------------------------------- data helpers
def _slug(text_):
    """same key as the chart JSON: "Coal Dust" -> "coal_dust" """
    return "_".join("".join(ch.lower() if ch.isalnum() else " " for ch in str(text_)).split())


def shift_points(ps_raw, prop, start, n_days, shift_col):
    """Shift averages placed at day*3 + shift index"""
    d = ps_raw[(ps_raw["_date"] >= start) & (ps_raw["_date"] < start + pd.Timedelta(days=n_days))]
    if d.empty or prop not in d:
        return []
    if shift_col and shift_col in d:
        shifts = sorted(ps_raw[shift_col].dropna().astype(str).unique())[:3]
        d = d[d[shift_col].astype(str).isin(shifts)]
        g = d.groupby(["_date", d[shift_col].astype(str)])[prop].mean()
        pts = [((day - start).days * 3 + shifts.index(sh), v) for (day, sh), v in g.items() if not np.isnan(v)]
    else:
        g = d.groupby("_date")[prop].mean()
        pts = [((day - start).days * 3 + 1, v) for day, v in g.items() if not np.isnan(v)]
    return sorted(pts)


def month_partial(end_date):
    """True if end_date is before the last day of its month"""
    e = pd.Timestamp(end_date)
    return e.day < e.days_in_month


# ----------------------------------------------------------------- page parts
CSS = f"""
@page {{ size: A4; margin: 0 }}
* {{ box-sizing: border-box }}
body {{ margin: 0; font-family: {FONT}; color: #222; font-size: 9.5pt }}
.page {{ width: 210mm; height: 297mm; position: relative; overflow: hidden; page-break-after: always; background: #fff }}
.page:last-child {{ page-break-after: auto }}
.hdr {{ height: 15mm; background: {DARK}; color: #fff; font-size: 15pt; font-weight: 600; padding: 0 9.5mm;
        display: flex; align-items: center; position: relative }}
.hdr:after {{ content: ""; position: absolute; right: 0; top: 0; border-top: 15mm solid {GREEN}; border-left: 15mm solid transparent }}
.body {{ padding: 6mm 9.5mm 0 }}
.ftr {{ position: absolute; bottom: 0; left: 0; right: 0; height: 11mm; background: {DARK}; color: #fff; display: flex; align-items: center; font-size: 8.5pt }}
.ftr .pn {{ background: {GREEN}; height: 100%; width: 22mm; display: flex; align-items: center; padding-left: 8mm; font-weight: 700; font-size: 12pt;
            clip-path: polygon(0 0, 100% 0, 75% 100%, 0 100%) }}
.ftr .mid {{ flex: 1; opacity: .9; padding-left: 2mm }}
.ftr .site {{ padding-right: 9.5mm; font-weight: 700 }}
h2 {{ font-size: 12.5pt; color: {DARK}; margin: 0 0 3mm; font-weight: 700 }}
h2 .tag {{ display: inline-block; background: {GREEN}; color: #fff; font-size: 9pt; width: 6mm; height: 6mm; line-height: 6mm; text-align: center;
           border-radius: 1mm; margin-right: 2.5mm; vertical-align: 1px }}
p.note {{ color: #666; font-size: 9pt; margin: 0 0 3.5mm }}
p.small {{ color: #555; font-size: 8.5pt; margin: 2.5mm 0 4mm }}
table.t {{ width: 100%; border-collapse: collapse; font-size: 9.5pt }}
table.t th {{ background: {GREEN}; color: #fff; font-weight: 600; text-align: left; padding: 2.6mm 3mm }}
table.t td {{ border: 1px solid #ddd; padding: 2.3mm 3mm }}
table.t td.n, table.t th.n {{ text-align: right }}
table.t td.c, table.t th.c {{ text-align: center }}
tr.warn td {{ background: #fdf3f3 }}
.pill {{ display: inline-block; font-size: 8pt; font-weight: 600; padding: .4mm 2mm; border-radius: 1mm }}
.pill.r {{ background: #fde5e5; color: #b3261e }}
.pill.g {{ background: #e5f3e1; color: #2e6b1f }}
.legend {{ display: flex; gap: 6mm; font-size: 8.5pt; color: #444; margin: 2mm 0 4mm; flex-wrap: wrap }}
.legend i {{ display: inline-block; width: 3.2mm; height: 3.2mm; margin-right: 1.5mm; vertical-align: -2px }}
.legend i.dash {{ width: 5mm; height: 0; border-top: 2px dashed {RED}; vertical-align: 3px; background: none }}
.grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4mm }}
.card {{ border: 1px solid #ddd; padding: 3mm 3mm 2mm }}
.card .ct {{ font-size: 10pt; font-weight: 600; margin-bottom: 1mm }}
.card .ct span {{ font-weight: 400; color: #666; font-size: 8.5pt; margin-left: 1.5mm }}
.card .cs {{ font-size: 8.5pt; color: #444; margin-bottom: 1mm }}
.info {{ display: flex; border: 1px solid #ddd; margin-bottom: 6mm }}
.info > div {{ padding: 3mm 4mm; border-left: 1px solid #ddd; font-size: 8.5pt; color: #555 }}
.info > div:first-child {{ border-left: 0 }}
.info b {{ display: block; color: #222; font-size: 10pt; margin-top: .5mm; white-space: nowrap }}
.logo {{ border: 1px solid #444; border-radius: 2mm; display: flex; align-items: center; justify-content: center; font-weight: 800; color: {DARK};
         letter-spacing: 1px }}
.logo img {{ max-width: 90%; max-height: 90%; object-fit: contain }}
.pareto td {{ padding: .9mm 1.5mm; font-size: 8pt; border: 0 }}
.pareto tr:nth-child(even) td {{ background: #f4f6f8 }}
.pareto .nm {{ text-align: right; width: 40%; color: #333 }}
.pareto .bar {{ position: relative }}
.pareto .bar div {{ height: 4.2mm; display: inline-block; vertical-align: middle }}
.pareto .bar span {{ margin-left: 1.5mm; vertical-align: middle; color: #333 }}
.pareto .cum {{ text-align: center; color: #2f6fad; font-weight: 600; width: 13% }}
.pareto tr.after .cum {{ color: #777; font-weight: 400 }}
.pareto tr.cut td {{ border-bottom: 1.5px dashed {RED} }}
.cover {{ background: #fff }}
.cover .top {{ height: 152mm; background-color: {DARK};
  background-image: radial-gradient(rgba(255,255,255,.07) 1px, transparent 1px); background-size: 3.5px 3.5px; position: relative; color: #fff }}
.cover .brand {{ position: absolute; left: 20mm; top: 22mm }}
.cover .brand .sm {{ font-size: 32pt; font-weight: 600; letter-spacing: -.5px; line-height: 1 }}
.cover .brand .sm span {{ color: #8bc34a }}
.cover .brand .tl {{ font-size: 10.5pt; border-top: 1.5px solid #8bc34a; margin-top: 1.5mm; padding-top: 1mm }}
.cover .lg {{ position: absolute; right: 20mm; top: 16mm; width: 36mm; height: 20mm; background: #fff; border: 0; font-size: 17pt }}
.cover .pmr {{ position: absolute; left: 20mm; top: 107mm; letter-spacing: 3.5px; font-size: 12pt }}
.cover .wk {{ position: absolute; left: 19mm; top: 116mm; font-size: 60pt; font-weight: 900; font-family: 'Segoe UI Black','Arial Black',{FONT}; line-height: 1 }}
.cover .wk span {{ color: #8bc34a }}
.cover .dt {{ position: absolute; right: 20mm; top: 122mm; text-align: right; font-size: 13pt; line-height: 1.5 }}
.cover .stripe {{ display: flex; height: 4mm }}
.cover .stripe div:nth-child(1) {{ flex: 3; background: {GREEN} }}
.cover .stripe div:nth-child(2) {{ flex: 1; background: #8bc34a }}
.cover .stripe div:nth-child(3) {{ flex: 1; background: #c5e1a5 }}
.cover .cust {{ text-align: center; margin-top: 18mm }}
.cover .cust .k {{ letter-spacing: 2px; font-size: 9pt; color: #555 }}
.cover .cust .v {{ font-size: 26pt; font-weight: 800; color: {DARK}; margin-top: 1mm }}
.cover .cust .ul {{ width: 20mm; height: 1.4mm; background: {GREEN}; margin: 5mm auto 9mm }}
.cover .meta {{ display: flex; width: 124mm; margin: 0 auto; border: 1px solid #ddd }}
.cover .meta div {{ flex: 1; text-align: center; padding: 5mm 0; font-size: 9pt; letter-spacing: 1.5px; color: #555 }}
.cover .meta div + div {{ border-left: 1px solid #ddd }}
.cover .meta b {{ display: block; font-size: 14pt; color: #222; letter-spacing: 0; margin-top: 1.5mm }}
.cover .cf {{ position: absolute; left: 20mm; right: 20mm; bottom: 12mm; border-top: 1px solid #ddd; padding-top: 5mm;
             display: flex; justify-content: space-between; font-size: 9pt; color: #555 }}
.cover .cf b {{ color: #222 }}
"""


def page(title, body, n, total, foot_text):
    return (f'<div class="page"><div class="hdr">{esc(title)}</div><div class="body">{body}</div>'
            f'<div class="ftr"><div class="pn">{n}</div><div class="mid">{esc(foot_text)} · Page {n} of {total}</div>'
            f'<div class="site">www.sandman.co.in</div></div></div>')


def logo_html(rep, data_dir, cls="logo", style=""):
    img = rep.get("logo_image")
    if img:
        p = img if os.path.isabs(img) else os.path.join(os.path.dirname(data_dir), img)
        if os.path.exists(p):
            ext = os.path.splitext(p)[1].lstrip(".").lower().replace("jpg", "jpeg")
            b64 = base64.b64encode(open(p, "rb").read()).decode()
            return f'<div class="{cls}" style="{style}"><img src="data:image/{ext};base64,{b64}"></div>'
    return f'<div class="{cls}" style="{style}">{esc(rep.get("logo_text", ""))}</div>'


# ----------------------------------------------------------------- main entry
def build_report_pdf(gen_config, results_dir, data_dir, data_end,
                     ps_raw, req_properties, previous_week_df, current_week_df,
                     cons_box_df, core_sand_df, production_df, comp_raw, pareto_df,
                     rej_month_df=None, sand_fusion_df=None, generated=None):
    """
    data_end: dict with the last date in each input, e.g.
              {"prepared_sand": ts, "consumption": ts, "rejection": ts or None, "sand_fusion": ts or None}
    Returns the path of the PDF.
    """
    rep = gen_config.get("report", {})
    per = gen_config["periods"]
    cw_s, cw_e = pd.Timestamp(per["current_week"]["start_date"]), pd.Timestamp(per["current_week"]["end_date"])
    pw_s, pw_e = pd.Timestamp(per["previous_week"]["start_date"]), pd.Timestamp(per["previous_week"]["end_date"])
    mw_s, mw_e = pd.Timestamp(per["monthwise"]["start_date"]), pd.Timestamp(per["monthwise"]["end_date"])
    week_no = rep.get("week_no", cw_s.isocalendar()[1])
    cust = rep.get("customer_name", "")
    line = rep.get("line", "")
    grp = gen_config.get("Group_for_analysis", "")
    generated = pd.Timestamp(generated or dt.date.today())
    period_txt = f"{fmt_date(cw_s)} to {fmt_date(cw_e)}"
    foot = f"{cust} · {line} · Week {week_no}"
    has_rej = rej_month_df is not None
    has_sf = sand_fusion_df is not None
    # weekly_report.hidden_sections (Report layout tab, Show unticked): chart / table keys left out of the PDF
    HIDE = set(rep.get("hide_sections", []))
    show_prod = "production_stacked_bar" not in HIDE
    show_srej = has_rej and "sand_rejection_bar" not in HIDE
    show_trej = has_rej and "total_rejection_bar" not in HIDE
    show_sf = has_sf and "sand_fusion_boxplot" not in HIDE
    show_hi = "high_influence_table" not in HIDE
    show_pareto = "product_mix_pareto" not in HIDE
    show_changes = "system_changes_table" not in HIDE
    HIDDEN_NOTE = '<p class="small" style="padding:20mm 0;text-align:center">This section is hidden in the report layout (weekly_report.hidden_sections).</p>'
    total_pages = 7
    pages = []

    def short_note(end):
        if end is None or pd.isna(end):
            return ""
        return ""          # no "short of week end" note in the report

    # ---------------- page 1: cover
    pages.append(f"""
    <div class="page cover"><div class="top">
      <div class="brand"><div class="sm">sand<span>man</span></div><div class="tl">Green Sand – <b><i>Art to Analytics</i></b></div></div>
      {logo_html(rep, data_dir, "logo lg")}
      <div class="pmr">PROCESS MANAGEMENT REPORT</div>
      <div class="wk">WEEK <span>{week_no}</span></div>
      <div class="dt">{fmt_date(cw_s)}<br>to {fmt_date(cw_e)}</div>
    </div>
    <div class="stripe"><div></div><div></div><div></div></div>
    <div class="cust"><div class="k">CUSTOMER</div><div class="v">{esc(cust)}</div><div class="ul"></div></div>
    <div class="meta"><div>LINE<b>{esc(line)}</b></div><div>GROUP FOR ANALYSIS<b>{esc(grp)}</b></div></div>
    <div class="cf"><span>Generated {fmt_date(generated)}</span><b>www.sandman.co.in</b></div></div>""")

    # ---------------- page 2: summary (contents and data status)
    TT = gen_config.get("titles", {})                     # database column -> ui_name (for display only)
    props_txt = " and ".join(TT.get(p, p) for p in req_properties)
    rows = [
        ("Green sand statistics", f"{esc(props_txt)} are deviating from optimum.", 3, None),
        ("Consumption statistics", f"Data available up to {fmt_date(data_end['consumption'])}{short_note(data_end['consumption'])}", 4,
         data_end["consumption"]),
    ]
    if show_prod:
        rows.append(("Production statistics", f"Data available up to {fmt_date(data_end['consumption'])}{short_note(data_end['consumption'])}", 5,
                     data_end["consumption"]))
    if show_srej or show_trej:
        rows.append(("Rejection statistics", f"Data available up to {fmt_date(data_end['rejection'])}{short_note(data_end['rejection'])}", 5,
                     data_end["rejection"]))
    if show_sf:
        rows.append(("Sand fusion statistics", (f"Data available up to {fmt_date(data_end['sand_fusion'])}"
                     if data_end["sand_fusion"] is not None and not pd.isna(data_end["sand_fusion"])
                     else "No sand fusion data for this period"), 5,
                     data_end["sand_fusion"]))
    changes = rep.get("system_changes", [])
    if show_pareto:
        rows.append(("Product mix", f"Product mix for {period_txt.replace(' to ', ' to ')}", 6, None))
    if show_changes:
        rows.append(("Annotations and system changes", f"{len(changes)} annotation{'s' if len(changes) != 1 else ''}" if changes else "No annotations", 6, None))
    rows.append(("How to read the charts", "How to read the density plot and boxplot", 7, None))
    trs = "".join(
        f'<tr><td class="c">{i}</td><td>{esc(a)}</td><td>{b}</td><td class="c">{p}</td></tr>'
        for i, (a, b, p, e) in enumerate(rows, 1))
    body = f"""
    <div class="info">{logo_html(rep, data_dir, "logo", "width:26mm;flex:none;margin:3mm;font-size:13pt")}
      <div>Foundry<b>{esc(cust)}</b></div><div>Line<b>{esc(line)}</b></div>
      <div>Period<b>{period_txt}</b></div><div>Group for analysis<b>{esc(grp)}</b></div></div>
    <h2>Contents and data status</h2>
    <table class="t"><tr><th class="c" style="width:12mm">S.No</th><th style="width:48mm">Section</th><th>Status</th><th class="c" style="width:16mm">Page</th></tr>{trs}</table>"""
    pages.append(page("Sandman Summary", body, 2, total_pages, foot))

    # ---------------- page 3: green sand statistics
    opt = gen_config["optimum"]
    trs = ""
    for p in req_properties:
        pv, cv = previous_week_df[p].mean(), current_week_df[p].mean()
        dev = (cv - opt[p]) / opt[p] * 100
        trs += (f'<tr><td><b>{esc(TT.get(p, p))}</b></td><td class="n">{opt[p]}</td><td class="n">{fmt_num(pv)}</td>'
                f'<td class="n">{fmt_num(cv)}</td><td class="n"><span class="pill r">{dev:+.1f}%</span></td></tr>')
    n_days = (cw_e - cw_s).days + 1
    day_names = [(cw_s + pd.Timedelta(days=i)).strftime("%a") for i in range(n_days)]
    shift_col = rep.get("shift_column", "shift")
    charts = ""
    for i, p in enumerate(req_properties, 1):
        if f"sand_property_{i}_line_chart" not in HIDE:
            prev_pts = shift_points(ps_raw, p, pw_s, n_days, shift_col)
            cur_pts = shift_points(ps_raw, p, cw_s, n_days, shift_col)
            charts += (f'<div class="card"><div class="ct">{esc(TT.get(p, p))}<span>shift averages</span></div>'
                       f'{line_chart(prev_pts, cur_pts, n_days, day_names, opt[p], TT.get(p, p))}</div>')
        if f"sand_property_{i}_density_plot" not in HIDE:
            charts += (f'<div class="card"><div class="ct">{esc(TT.get(p, p))}<span>distribution</span></div>'
                       f'{density_chart(previous_week_df[p].values, current_week_df[p].values, opt[p], TT.get(p, p))}</div>')
    hi_html = ""
    if not show_hi:
        hi_html = ""
    elif has_rej:
        hi_rows = [r for r in rep.get("high_influence", []) if r["total"]][:2]   # first two rows of the Frequency Summary
        if hi_rows:
            hi_trs = "".join(
                f'<tr><td><b>{esc(r["parameter"])}</b></td><td class="n">{r["hi1"]}</td><td class="n">{r["hi2"]}</td>'
                f'<td class="n">{r["count"]} / {r["total"]}</td><td class="n">{r["count"]/r["total"]*100:.2f}%</td></tr>' for r in hi_rows)
        else:
            hi_trs = '<tr><td colspan="5" class="c" style="color:#666">No High Influence data for this week.</td></tr>'
        hi_html = f"""
        <h2 style="margin-top:4mm"><span class="tag">B</span>High Influence diagnostics</h2>
        <p class="note">Frequency Summary for {esc(grp)}, {period_txt.replace(' to ', ' to ')}.</p>
        <table class="t"><tr><th>Parameter</th><th class="n">High Influence-1</th><th class="n">High Influence-2</th><th class="n">Count / Total</th><th class="n">Percentage</th></tr>{hi_trs}</table>"""
    else:
        # no rejection data (e.g. TML / HPML): say so instead of leaving the section out
        hi_html = """
        <h2 style="margin-top:4mm"><span class="tag">B</span>High Influence diagnostics</h2>
        <p class="note">Frequency Summary for """ + esc(grp) + ", " + period_txt + """.</p>
        <table class="t"><tr><th>Parameter</th><th class="n">High Influence-1</th><th class="n">High Influence-2</th><th class="n">Count / Total</th><th class="n">Percentage</th></tr>
        <tr><td colspan="5" class="c" style="color:#666">No High Influence diagnostics for this foundry, as there is no rejection data.</td></tr></table>"""
    body = f"""
    <h2><span class="tag">A</span>Sand properties deviation</h2>
    <p class="note">The two sand properties furthest from optimum this week: <b>{"</b> and <b>".join(esc(TT.get(p, p)) for p in req_properties)}</b>.</p>
    <div class="legend" style="margin-top:4mm"><span><i style="background:{PREV}"></i>Previous week ({fmt_date(pw_s)} – {fmt_date(pw_e)})</span>
      <span><i style="background:{CUR}"></i>Current week ({fmt_date(cw_s)} – {fmt_date(cw_e)})</span><span><i class="dash"></i>Optimum</span></div>
    <div class="grid2">{charts}</div>
    <p class="small">* For other sand properties, see SandMan.</p>{hi_html}"""
    pages.append(page("Green Sand Statistics", body, 3, total_pages, foot))

    # ---------------- page 4: consumption
    names = rep.get("display_names", {})
    box_cols = [c for c in cons_box_df.columns if c not in ("date", "shift")]
    core_cols = [c for c in core_sand_df.columns if c not in ("date", "shift")]
    all_cols = [c for c in box_cols + core_cols if c not in rep.get("hide_plots", [])   # e.g. RBA has no LCA
                and f"consumption_boxplot_{_slug(names.get(c, c.split('(')[0].strip()))}" not in HIDE]   # report layout
    order = [c for c in names if c in all_cols] + [c for c in all_cols if c not in names]
    hide = gen_config.get("boxplot_hide_outliers", [])
    cards = ""
    for k, c in enumerate(order):
        # odd number of plots (e.g. 3 when LCA is hidden): the last one spans the full width,
        # so the consumption page is filled with no empty box
        wide = len(order) % 2 == 1 and k == len(order) - 1
        # with 3 plots the charts are made taller too, so they fill the page height
        size = ({"w": 820, "h": 420} if wide else {"w": 400, "h": 460}) if len(order) % 2 == 1 else {}
        src = cons_box_df if c in box_cols else core_sand_df
        labels = src["date"].unique().tolist()
        base_lab, prev_lab, cur_lab = labels[0], labels[1] if len(labels) > 1 else None, labels[-1]
        series = [("Baseline", src.loc[src["date"] == base_lab, c].values, BOX_COLORS[0]),
                  ("Previous week", src.loc[src["date"] == prev_lab, c].values, BOX_COLORS[1]),
                  ("Current week", src.loc[src["date"] == cur_lab, c].values, BOX_COLORS[2])]
        unit = c[c.find("(") + 1:c.rfind(")")] if "(" in c else ""
        unit_txt = unit.replace("/", " / ").replace("Shift", "shift")
        title = names.get(c, c.split("(")[0].strip())
        base = gen_config["baseline_addition"].get(c, np.nan)
        cur_avg = np.nanmean(series[2][1]) if len(series[2][1]) else np.nan
        pct = (cur_avg - base) / base * 100 if base else np.nan
        colr = "#2e6b1f" if abs(pct) <= 5 else ("#c62828" if pct > 0 else "#1f5fa8")
        span = ' style="grid-column:1 / -1"' if wide else ""
        cards += (f'<div class="card"{span}><div class="ct">{esc(title)}<span>{esc(unit_txt)}</span></div>'
                  f'<div class="cs">Baseline <b>{base}</b> · Current week avg <b>{fmt_num(cur_avg, 1)}</b> '
                  f'<b style="color:{colr}">({pct:+.1f}% vs baseline)</b></div>'
                  f'{box_chart(series, base, unit_txt, c not in hide, **size)}</div>')
    body = f"""
    <h2>Additive consumption, {period_txt}</h2>
    <p class="note">Each chart compares the baseline period, the previous week and the current week. The red dashed line is the baseline value.</p>
    <div class="legend"><span><i style="background:{BOX_COLORS[0]}"></i>Baseline period</span><span><i style="background:{BOX_COLORS[1]}"></i>Previous week</span>
      <span><i style="background:{BOX_COLORS[2]}"></i>Current week</span><span><i class="dash"></i>Baseline value</span></div>
    <div class="grid2">{cards}</div>
    <p class="small">* kg / batch is based on the current recycle sand capacity. Circles are outliers.</p>""" if cards else HIDDEN_NOTE
    pages.append(page("Consumption Statistics", body, 4, total_pages, foot))

    # ---------------- page 5: production and rejection / sand fusion
    xt = list(dict.fromkeys(production_df["date"]))
    group_order = [g for g in gen_config["group"].keys() if g in set(production_df["Group"])]
    group_order += [g for g in production_df["Group"].unique() if g not in group_order]
    pivot = production_df.pivot_table(index="date", columns="Group", values="Production", aggfunc="sum", fill_value=0)
    pivot = pivot.reindex(index=xt, columns=group_order, fill_value=0)
    import seaborn as sns   # only for the palette, same palettes as the matplotlib plots
    pal = sns.color_palette(gen_config.get("production_palette", "Greens_r"), len(group_order) + 1).as_hex()[:len(group_order)]
    stacked = gen_config.get("production_chart", "grouped") == "stacked"
    leg = "".join(f'<span><i style="background:{c}"></i>{esc(g)}</span>' for g, c in zip(group_order, pal))
    cons_end = pd.Timestamp(data_end["consumption"])
    prod_note = "Last column is the baseline monthly average."
    if month_partial(cons_end) and cons_end <= mw_e:
        prod_note += f" {cons_end.strftime('%b-%y')} is a partial month (data up to {fmt_date(cons_end)})."
    mw_txt = f"{mw_s.strftime('%b-%y')} – {mw_e.strftime('%b-%y')}"
    body = f"""
    <h2>Monthly production, {mw_txt}</h2>
    <div class="legend">{leg}</div>
    <div class="card">{production_chart(pivot, pal, stacked)}</div>
    <p class="small">{prod_note}</p>""" if show_prod else ""
    if show_srej or show_trej:
        months = pd.date_range(mw_s, mw_e, freq="MS")
        rej_end = pd.Timestamp(data_end["rejection"])
        lookup = rej_month_df.set_index("date")
        labs, sv, tv, part = [], [], [], []
        for m in months:
            if m > rej_end:
                continue
            key = m.strftime("%b-%y")
            labs.append(m.strftime("%b"))
            is_part = (m.year == rej_end.year and m.month == rej_end.month and month_partial(rej_end))
            part.append(is_part)
            sv.append(None if is_part or key not in lookup.index else float(lookup.loc[key, "Sand rejection (%)"]))
            tv.append(None if is_part or key not in lookup.index else float(lookup.loc[key, "Total rejection (%)"]))
        b_s = gen_config["baseline_rej"]["Sand rejection (%)"]
        b_t = gen_config["baseline_rej"]["Total rejection (%)"]
        part_note = (f"Hatched “partial” columns: the month is not complete yet (rejection data up to {fmt_date(rej_end)}), "
                     f"so no rate is shown instead of a misleading 0.") if any(part) else ""
        one = ' style="grid-column:1 / -1"' if not (show_srej and show_trej) else ""   # only one: full width
        srej = (f'<div class="card"{one}><div class="ct">Sand rejection<span>% of production · <span style="color:{RED};margin:0">- - baseline {b_s:.2f}%</span></span></div>'
                f'{month_bar_chart(labs, sv, part, b_s, "#7bafd4", "Sand rejection (%)")}</div>') if show_srej else ""
        trej = (f'<div class="card"{one}><div class="ct">Total rejection<span>% of production · <span style="color:{RED};margin:0">- - baseline {b_t:.2f}%</span></span></div>'
                f'{month_bar_chart(labs, tv, part, b_t, "#7cb46c", "Total rejection (%)")}</div>') if show_trej else ""
        body += f"""
        <h2>Monthly rejection, {mw_txt}</h2>
        <div class="grid2">{srej}{trej}</div><p class="small">{part_note}</p>"""
    if show_sf:
        sf_cfg = gen_config.get("sand_fusion", {})
        sf_col = sf_cfg.get("column", "sand_fusion_weightage")
        sf_base = sf_cfg.get("baseline", 7.5)
        body += f"""
        <h2>Monthly sand fusion, {mw_txt}</h2>
        <div class="card"><div class="ct">{esc(TT.get(sf_col, "Sand fusion weightage"))}<span>· <span style="color:{RED};margin:0">- - optimum {sf_base}</span></span></div>
        {month_box_chart(sand_fusion_df, sf_col, sf_base, TT.get(sf_col, "Sand fusion weightage")) if len(sand_fusion_df) else '<p class="small" style="padding:30px;text-align:center">No sand fusion data for this period.</p>'}</div>"""
    rej_shown = show_srej or show_trej
    title5 = ("Production and Rejection Statistics" if show_prod and rej_shown else
              "Production and Sand Fusion Statistics" if show_prod and show_sf else
              "Production Statistics" if show_prod else
              "Rejection Statistics" if rej_shown else
              "Sand Fusion Statistics" if show_sf else "Production and Rejection Statistics")
    pages.append(page(title5, body or HIDDEN_NOTE, 5, total_pages, foot))

    # ---------------- page 6: product mix and annotations
    top_n = rep.get("pareto_top_n", gen_config.get("pareto_top_n", 25))
    name_map = {}
    id_col = "component_id"
    nm_col = rep.get("component_name_column", "component_name")
    if id_col and id_col in comp_raw and nm_col in comp_raw:
        name_map = dict(zip(comp_raw[id_col].astype(str), comp_raw[nm_col].astype(str)))
    pdf_ = pareto_df.copy()
    n_all = len(pdf_)
    cut = int((pdf_["Cumulative production (%)"] < 80).sum()) + 1   # rows up to and incl. reaching 80 %
    cut = min(cut, n_all)
    shown = pdf_.head(top_n)
    mx = shown["Production(%)"].max() or 1
    trs = ""
    for i, (cid, r) in enumerate(shown.iterrows()):
        after = i >= cut
        cls = ("after" if after else "") + (" cut" if i == cut - 1 else "")
        colr = "#a9c98f" if after else GREEN
        nm = name_map.get(str(cid), str(cid))
        trs += (f'<tr class="{cls}"><td class="nm">{esc(nm)}</td><td class="bar"><div style="width:{r["Production(%)"]/mx*82:.1f}%;background:{colr}"></div>'
                f'<span>{r["Production(%)"]:.1f}</span></td><td class="cum">{r["Cumulative production (%)"]:.1f}%</td></tr>')
    rest = n_all - len(shown)
    rest_pct = 100 - shown["Cumulative production (%)"].iloc[-1] if len(shown) else 0
    rest_txt = f"The remaining {rest} components make up {rest_pct:.0f}% of production." if rest > 0 else ""
    if changes:
        ch_trs = "".join(f'<tr><td class="c">{i}</td><td>{esc(c.get("date",""))}</td><td>{esc(c.get("shift",""))}</td><td>{esc(c.get("description",""))}</td></tr>'
                         for i, c in enumerate(changes, 1))
    else:
        ch_trs = f'<tr><td colspan="4" class="c" style="color:#555;padding:4mm">No system changes recorded for {period_txt.replace(" to ", " to ")}.</td></tr>'
    pareto_html = f"""
    <h2>Product mix, {period_txt}</h2>
    <p class="note">Top {len(shown)} of {n_all} components by share of production. Dark bars are the {cut} components that together make 80% of production.</p>
    <div class="card"><table class="pareto" style="width:100%;border-collapse:collapse">
      <tr><td class="nm" style="font-weight:600;background:none">Component</td><td style="text-align:center;font-weight:600">Share of production (%)</td><td class="cum" style="color:#333">Cumulative</td></tr>
      {trs}</table></div>
    <p class="small">{rest_txt}</p>"""
    changes_html = f"""
    <h2 style="margin-top:5mm">System changes</h2>
    <table class="t"><tr><th class="c" style="width:12mm">S.No</th><th style="width:30mm">Date</th><th style="width:18mm">Shift</th><th>Description</th></tr>{ch_trs}</table>"""
    body = (pareto_html if show_pareto else "") + (changes_html if show_changes else "")
    pages.append(page("Product Mix and Annotations", body or HIDDEN_NOTE, 6, total_pages, foot))

    # ---------------- page 7: how to read the charts (fixed text)
    pages.append(page("How to Read the Charts", HOW_TO_READ, 7, total_pages, foot))

    doc = f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Process Management Report – Week {week_no} – {esc(cust)} ({esc(line)})</title><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'
    file_name = rep.get("file_name", f"{rep.get('logo_text', cust)}_{line}".replace(" ", "_"))
    html_path = os.path.join(results_dir, f"Process_management_report_Week_{week_no}_{file_name}.html")
    pdf_path = html_path[:-5] + ".pdf"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(doc)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        # use playwright's own chromium if installed, otherwise the Edge / Chrome already on the PC
        browser, tried = None, []
        t0 = dt.datetime.now()
        for channel in (None, "msedge", "chrome"):
            try:
                # 30 s limit each, so a browser that does not start cannot hang the request
                browser = (p.chromium.launch(channel=channel, timeout=30000) if channel
                           else p.chromium.launch(timeout=30000))
                break
            except Exception as exc:
                tried.append(f"{channel or 'playwright chromium'}: {str(exc).splitlines()[0][:120]}")
                continue
        if browser is None:
            raise RuntimeError("No browser found for PDF export: run 'playwright install chromium' "
                               "or install Microsoft Edge / Google Chrome. Tried: " + " | ".join(tried))
        log.info("PDF browser: %s started in %.1f s", "playwright chromium" if not tried else
                 ["msedge", "chrome"][len(tried) - 1], (dt.datetime.now() - t0).total_seconds())
        pg = browser.new_page()
        pg.goto("file:///" + os.path.abspath(html_path).replace("\\", "/"), timeout=60000)
        pg.pdf(path=pdf_path, format="A4", print_background=True, prefer_css_page_size=True)
        browser.close()
    os.remove(html_path)
    return pdf_path


def _howto():
    w, h = 400, 255
    g = np.linspace(0, 25, 200)

    def curve(mu, col, lab):
        ax = Axes(w, h, 20, 20, 30, 50, 0, 25, 0, 0.17)
        y = np.exp(-0.5 * ((g - mu) / 2.5) ** 2) / (2.5 * np.sqrt(2 * np.pi))
        pts = " ".join(f"{ax.x(a):.1f},{ax.y(b):.1f}" for a, b in zip(g, y))
        return (ax, f'<polygon points="{ax.x(0)},{ax.b} {pts} {ax.x(25)},{ax.b}" fill="{col}" fill-opacity=".35"/>'
                    f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/>'
                    f'<line x1="{ax.x(mu)}" x2="{ax.x(mu)}" y1="{ax.y(y.max())}" y2="{ax.b}" stroke="{col}" stroke-dasharray="4 3"/>'
                    f'<text x="{ax.x(mu)}" y="{ax.y(y.max())-6}" font-size="10" fill="{col}" text-anchor="middle">{lab}</text>')

    def axis(ax):
        s = f'<line x1="{ax.l}" x2="{ax.r}" y1="{ax.b}" y2="{ax.b}" stroke="#999"/>'
        for t in range(0, 26, 5):
            s += f'<text x="{ax.x(t)}" y="{ax.b+16}" font-size="9" fill="#555" text-anchor="middle">{t}</text>'
        s += f'<text x="{(ax.l+ax.r)/2}" y="{ax.b+30}" font-size="9" fill="#555" text-anchor="middle">Sand property value</text>'
        return s

    ax, a = curve(10, "#7ba3d6", "Peak")
    fa = svg_open(w, h) + a + axis(ax) + "</svg>"
    ax, b1 = curve(10, "#7ba3d6", "Period 1")
    _, b2 = curve(15, "#e8a04f", "Period 2")
    fb = svg_open(w, h) + b1 + b2 + axis(ax) + "</svg>"
    box = (svg_open(1060, 300) +
           '<text x="530" y="40" font-size="15" fill="#444" text-anchor="middle">Interquartile range (IQR)</text>'
           '<path d="M380 55 V48 H700 V55" fill="none" stroke="#666"/>'
           '<line x1="200" x2="380" y1="130" y2="130" stroke="#2f6fad" stroke-width="3"/><line x1="700" x2="880" y1="130" y2="130" stroke="#2f6fad" stroke-width="3"/>'
           '<line x1="200" x2="200" y1="108" y2="152" stroke="#2f6fad" stroke-width="3"/><line x1="880" x2="880" y1="108" y2="152" stroke="#2f6fad" stroke-width="3"/>'
           '<rect x="380" y="90" width="320" height="80" fill="#c6dbef" stroke="#555"/><line x1="530" x2="530" y1="90" y2="170" stroke="#1d2b3a" stroke-width="4"/>'
           '<circle cx="110" cy="130" r="6" fill="none" stroke="#555" stroke-width="2"/><circle cx="140" cy="130" r="6" fill="none" stroke="#555" stroke-width="2"/>'
           '<circle cx="960" cy="130" r="6" fill="none" stroke="#555" stroke-width="2"/>'
           '<text x="125" y="98" font-size="15" fill="#444" text-anchor="middle">Outliers</text><text x="960" y="98" font-size="15" fill="#444" text-anchor="middle">Outlier</text>'
           '<text x="200" y="200" font-size="15" font-weight="600" text-anchor="middle">Minimum</text><text x="200" y="220" font-size="13" fill="#666" text-anchor="middle">Q1 − 1.5 × IQR</text>'
           '<text x="380" y="200" font-size="15" font-weight="600" text-anchor="middle">Q1 (25%)</text><text x="530" y="200" font-size="15" font-weight="600" text-anchor="middle">Median</text>'
           '<text x="700" y="200" font-size="15" font-weight="600" text-anchor="middle">Q3 (75%)</text>'
           '<text x="880" y="200" font-size="15" font-weight="600" text-anchor="middle">Maximum</text><text x="880" y="220" font-size="13" fill="#666" text-anchor="middle">Q3 + 1.5 × IQR</text>'
           "</svg>")
    return f"""
    <h2>Density plot</h2>
    <div class="grid2"><div class="card">{fa}<div style="text-align:center;font-size:9pt;color:#444">Figure A – one period</div></div>
      <div class="card">{fb}<div style="text-align:center;font-size:9pt;color:#444">Figure B – two periods compared</div></div></div>
    <p style="margin:2mm 0">A density plot shows how the values of a sand property were spread over a period. The <b>peak</b> is where most readings fell; a <b>wider</b> curve means more variation.</p>
    <p style="margin:2mm 0 6mm">When two periods are drawn together (Figure B), a shift of the peak shows the property moved between periods. In this report, blue is the previous week, green is the current week and the red dashed line is the optimum.</p>
    <h2>Boxplot</h2>
    <div class="card">{box}</div>
    <p style="margin:2mm 0">A boxplot summarises data with five numbers: minimum, first quartile (Q1), median, third quartile (Q3) and maximum. The box holds the middle 50% of readings; its height is the <b>interquartile range (IQR = Q3 − Q1)</b>.</p>
    <p style="margin:2mm 0 6mm">Whiskers reach the furthest readings within 1.5 × IQR of the box. Readings beyond that are drawn as circles (<b>outliers</b>). A taller box or longer whiskers mean less consistent consumption; compare the current week's box with the baseline box and the red baseline line.</p>
    <h2>Colours used in this report</h2>
    <table class="t">
      <tr><td style="width:42mm"><span class="legend" style="margin:0;display:inline"><i style="background:{PREV}"></i></span>Light blue</td><td>Previous week</td></tr>
      <tr><td><span class="legend" style="margin:0;display:inline"><i style="background:{CUR}"></i></span>Green</td><td>Current week</td></tr>
      <tr><td><span class="legend" style="margin:0;display:inline"><i class="dash"></i></span>Red dashed line</td><td>Optimum (sand properties) or baseline (consumption, rejection)</td></tr>
      <tr><td><span class="legend" style="margin:0;display:inline"><i style="background:{BOX_COLORS[0]}"></i></span>Dark blue box</td><td>Baseline period (consumption boxplots)</td></tr>
      <tr><td><span class="legend" style="margin:0;display:inline"><i style="background:#eee;border:1px solid #ccc"></i></span>Hatched column</td><td>Month not complete yet; no rate shown</td></tr>
    </table>"""


HOW_TO_READ = _howto()
