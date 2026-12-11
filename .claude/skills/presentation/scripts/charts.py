"""Charts drawn from data, for the presentation skill. Python 3.8+, standard library only.

A chart is a JSON spec in <deck>/charts/<name>.json; the slide says {{CHART:<name>}}.
deck.py replaces the placeholder with the SVG returned by render().

Common keys
  type         "hbar" | "vbar" | "line"
  data         path to a .csv or .json file (relative to the deck), or the rows inline
  caption      short caps line above the plot (what is measured, and the unit)
  source       REQUIRED: where the numbers come from (printed under the chart)
  illustrative true for a sketch that is not to scale: no source needed, but the chart
               is stamped "illustrative, not to scale". Never present a sketch as data.
  format       Python format for value labels, e.g. "{:.0f} ms", "{:,.2f} €"
  tick_format  Python format for the axis ticks (default: same number, no unit)
  highlight    label (or list of labels / series names) drawn in the accent colour
  refs         [{"value": 30, "label": "limit 30 s"}]: dashed reference lines
  min, max     force the value axis; a non-zero min is announced under the chart
  height       viewBox height (default: computed)

hbar / vbar data: rows {"label": ..., "value": ...}; grouped vbar: {"label": ..., "<series>": v, ...}
line data: rows {"x": ..., "<series>": v, ...}; x numeric or categorical
           "x_label", "y_label" name the axes.
"""
import csv
import hashlib
import html
import json
import math
from pathlib import Path

W = 540                 # viewBox width, the size of the figure column in every theme
CHAR = 0.56             # average glyph width / font size, for label placement


def _esc(s):
    return html.escape(str(s), quote=True)


def text_w(s, size=14):
    return len(str(s)) * size * CHAR


# ------------------------------------------------------------------ data
def load_rows(spec, base):
    d = spec.get("data")
    if isinstance(d, list):
        rows = d
    else:
        p = Path(base) / d
        if p.suffix.lower() == ".csv":
            with open(p, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        else:
            rows = json.loads(p.read_text(encoding="utf-8"))
    out = []
    for r in rows:
        o = {}
        for k, v in r.items():
            if isinstance(v, str) and k != "label":
                try:
                    v = float(v) if v.strip() not in ("",) else None
                except ValueError:
                    pass
            o[k] = v
        out.append(o)
    if not out:
        raise ValueError("chart has no data")
    return out


# ------------------------------------------------------------------ scales
def nice_ticks(lo, hi, n=5):
    """Round ticks covering [lo, hi]: steps of 1, 2, 2.5 or 5 times a power of ten."""
    if hi == lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.floor(lo / step + 1e-9) * step
    stop = math.ceil(hi / step - 1e-9) * step
    k = int(round((stop - start) / step))
    return [round(start + i * step, 10) for i in range(k + 1)]


def fmt(v, f):
    if f:
        return f.format(v)
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def _footer(spec, y, lo_forced):
    """Source line, truncated-scale notice, illustrative stamp."""
    s, notes = "", []
    if lo_forced:
        notes.append("axis does not start at zero")
    if spec.get("illustrative"):
        s += f'<text x="{W/2}" y="{y}" text-anchor="middle" class="ch-illus">illustrative, not to scale</text>'
        y += 20
    src = spec.get("source")
    if src:
        line = "Source: " + src + (" · " + ", ".join(notes) if notes else "")
        s += f'<text x="{W/2}" y="{y}" text-anchor="middle" class="ch-src">{_esc(line)}</text>'
        y += 20
    elif notes:
        s += f'<text x="{W/2}" y="{y}" text-anchor="middle" class="ch-src">{_esc(notes[0])}</text>'
        y += 20
    return s, y


def _ref_labels(refs, pos, y_top, x_min, x_max, size=13.5):
    """Place reference labels on rows so they never overlap each other.
    pos(v) gives the x of a value. Returns (svg, rows_used)."""
    placed, s = [], ""
    for r in sorted(refs, key=lambda r: r["value"]):
        x = pos(r["value"])
        w = text_w(r["label"], size)
        anchor, x0 = "start", x + 6
        if x0 + w > x_max:
            anchor, x0 = "end", x - 6 - w
        x0 = max(x_min, x0)
        row = 0
        while any(rw == row and not (x0 + w + 8 < a or x0 > b + 8) for a, b, rw in placed):
            row += 1
        placed.append((x0, x0 + w, row))
        tx = x0 if anchor == "start" else x0 + w
        s += (f'<text x="{tx:.1f}" y="{y_top - row * 20:.1f}" text-anchor="{anchor}" '
              f'class="ch-reflab">{_esc(r["label"])}</text>')
    return s, (max(p[2] for p in placed) + 1 if placed else 0)


def _legend(names, hl, y, x0=60):
    """Legend that wraps inside the viewBox (never centred on the plot alone)."""
    s, x, row = "", x0, 0
    for k, name in enumerate(names):
        w = 22 + text_w(name, 14) + 22
        if x + w > W - 10 and x > x0:
            x, row = x0, row + 1
        cls = "ch-shi" if name in hl else f"ch-s{k % 4 + 1}"
        yy = y + row * 24
        s += (f'<g class="{cls}"><rect x="{x}" y="{yy - 11}" width="14" height="14" class="ch-key"/>'
              f'<text x="{x + 20}" y="{yy + 1}" class="ch-lab">{_esc(name)}</text></g>')
        x += w
    return s, (row + 1) * 24


def _check(spec):
    if not spec.get("source") and not spec.get("illustrative"):
        raise ValueError("chart without a source: add \"source\", or \"illustrative\": true for a sketch")


# ------------------------------------------------------------------ horizontal bars
def hbar(spec, rows):
    hl = set(_as_list(spec.get("highlight")))
    f = spec.get("format")
    vals = [r["value"] for r in rows]
    refs = spec.get("refs", [])
    lo = spec.get("min", 0)
    hi = spec.get("max", max(vals + [r["value"] for r in refs]))
    ticks = nice_ticks(lo, hi)
    lo, hi = ticks[0], ticks[-1]
    lab_w = max(text_w(r["label"], 14) for r in rows) + 14
    val_w = max(text_w(fmt(v, f), 14) for v in vals) + 12
    x0 = min(max(110, lab_w + 8), 240)
    x1 = W - max(30, val_w)
    px = (x1 - x0) / (hi - lo)
    pos = lambda v: x0 + (v - lo) * px

    n = len(rows)
    bh = 40 if n <= 5 else max(18, 260 // n)
    gap = bh * 0.55
    s = ""
    y = 26
    if spec.get("caption"):
        s += f'<text x="{W/2}" y="{y}" text-anchor="middle" class="ch-cap">{_esc(spec["caption"])}</text>'
        y += 22
    rs, rows_used = _ref_labels(refs, pos, 0, 8, W - 8)
    top = y + rows_used * 20 + 14
    if refs:
        s += f'<g transform="translate(0,{top - 12})">{rs}</g>'
    h_plot = n * (bh + gap) - gap
    axis_y = top + h_plot + 14
    s += '<g>'
    for t in ticks:
        if t != lo:
            s += f'<line x1="{pos(t):.1f}" y1="{top - 8}" x2="{pos(t):.1f}" y2="{axis_y}" class="ch-grid"/>'
    s += '</g>'
    vals_svg = ""
    for i, r in enumerate(rows):
        yy = top + i * (bh + gap)
        w = max(2, (r["value"] - lo) * px)
        h = " hi" if r["label"] in hl else ""
        s += f'<rect x="{x0}" y="{yy:.1f}" width="{w:.1f}" height="{bh}" class="ch-bar{h}"/>'
        s += f'<text x="{x0 - 10}" y="{yy + bh / 2 + 5:.1f}" text-anchor="end" class="ch-lab{h}">{_esc(r["label"])}</text>'
        vals_svg += f'<text x="{x0 + w + 8:.1f}" y="{yy + bh / 2 + 5:.1f}" class="ch-val{h}">{_esc(fmt(r["value"], f))}</text>'
    for r in refs:
        s += f'<line x1="{pos(r["value"]):.1f}" y1="{top - 10}" x2="{pos(r["value"]):.1f}" y2="{axis_y}" class="ch-ref"/>'
    s += vals_svg  # drawn last: their halo masks the reference lines
    s += f'<line x1="{x0}" y1="{top - 8}" x2="{x0}" y2="{axis_y}" class="ch-axis"/>'
    s += f'<line x1="{x0}" y1="{axis_y}" x2="{x1}" y2="{axis_y}" class="ch-axis"/>'
    tf = spec.get("tick_format")
    for t in ticks:
        s += f'<text x="{pos(t):.1f}" y="{axis_y + 22}" text-anchor="middle" class="ch-tick">{_esc(fmt(t, tf))}</text>'
    y = axis_y + 50
    if spec.get("x_label"):
        s += f'<text x="{(x0 + x1) / 2:.1f}" y="{y - 4}" text-anchor="middle" class="ch-lab">{_esc(spec["x_label"])}</text>'
        y += 24
    foot, y = _footer(spec, y, spec.get("min", 0) != 0)
    return s + foot, y


# ------------------------------------------------------------------ vertical bars (single or grouped)
def vbar(spec, rows):
    hl = set(_as_list(spec.get("highlight")))
    f = spec.get("format")
    series = [k for k in rows[0] if k != "label"]
    grouped = series != ["value"]
    allv = [r[k] for r in rows for k in series if r.get(k) is not None]
    refs = spec.get("refs", [])
    lo = spec.get("min", 0)
    hi = spec.get("max", max(allv + [r["value"] for r in refs]))
    ticks = nice_ticks(lo, hi)
    lo, hi = ticks[0], ticks[-1]
    tf = spec.get("tick_format")
    x0 = 18 + max(text_w(fmt(t, tf), 13) for t in ticks) + 10
    x1 = W - 16
    s, y = "", 26
    if spec.get("caption"):
        s += f'<text x="{W/2}" y="{y}" text-anchor="middle" class="ch-cap">{_esc(spec["caption"])}</text>'
        y += 22
    if grouped:
        lg, lh = _legend(series, hl, y + 6)
        s += lg
        y += lh + 4
    top = y + 26
    H_plot = spec.get("plot_height", 270)
    base = top + H_plot
    py = H_plot / (hi - lo)
    pos = lambda v: base - (v - lo) * py
    for t in ticks:
        s += f'<line x1="{x0}" y1="{pos(t):.1f}" x2="{x1}" y2="{pos(t):.1f}" class="ch-grid"/>'
        s += f'<text x="{x0 - 8}" y="{pos(t) + 4:.1f}" text-anchor="end" class="ch-tick">{_esc(fmt(t, tf))}</text>'
    n = len(rows)
    slot = (x1 - x0) / n
    k = len(series)
    bw = min(64 if k == 1 else 34, slot * 0.7 / k)
    vals_svg = ""
    for i, r in enumerate(rows):
        cx = x0 + slot * (i + 0.5)
        for j, name in enumerate(series):
            v = r.get(name)
            if v is None:
                continue
            bx = cx - k * bw / 2 + j * bw
            top_y = pos(v)
            if grouped:
                cls = "ch-sbar " + ("ch-shi" if name in hl else f"ch-s{j % 4 + 1}")
                vcls = "ch-val hi" if name in hl else "ch-val"
            else:
                h = " hi" if r["label"] in hl else ""
                cls, vcls = "ch-bar" + h, "ch-val" + h
            s += f'<rect x="{bx + 1:.1f}" y="{top_y:.1f}" width="{bw - 2:.1f}" height="{base - top_y:.1f}" class="{cls}"/>'
            vals_svg += f'<text x="{bx + bw / 2:.1f}" y="{top_y - 7:.1f}" text-anchor="middle" class="{vcls}">{_esc(fmt(v, f))}</text>'
        lab_cls = "ch-lab hi" if (not grouped and r["label"] in hl) else "ch-lab"
        s += f'<text x="{cx:.1f}" y="{base + 22}" text-anchor="middle" class="{lab_cls}">{_esc(r["label"])}</text>'
    for r in refs:
        s += f'<line x1="{x0}" y1="{pos(r["value"]):.1f}" x2="{x1}" y2="{pos(r["value"]):.1f}" class="ch-ref"/>'
    s += vals_svg
    for r in refs:
        s += f'<text x="{x1}" y="{pos(r["value"]) - 7:.1f}" text-anchor="end" class="ch-reflab">{_esc(r["label"])}</text>'
    s += f'<line x1="{x0}" y1="{top - 6}" x2="{x0}" y2="{base}" class="ch-axis"/>'
    s += f'<line x1="{x0}" y1="{base}" x2="{x1}" y2="{base}" class="ch-axis"/>'
    y = base + 50
    if spec.get("y_label"):
        s += f'<text x="{x0}" y="{top - 14}" class="ch-tick">{_esc(spec["y_label"])}</text>'
    foot, y = _footer(spec, y, spec.get("min", 0) != 0)
    return s + foot, y


# ------------------------------------------------------------------ lines
def line(spec, rows):
    hl = set(_as_list(spec.get("highlight")))
    series = [k for k in rows[0] if k != "x"]
    xs = [r["x"] for r in rows]
    numeric = all(isinstance(x, (int, float)) for x in xs)
    allv = [r[k] for r in rows for k in series if r.get(k) is not None]
    refs = spec.get("refs", [])
    lo = spec.get("min", min(0, min(allv)))
    hi = spec.get("max", max(allv + [r["value"] for r in refs]))
    ticks = nice_ticks(lo, hi)
    lo, hi = ticks[0], ticks[-1]
    tf = spec.get("tick_format")
    x0 = 18 + max(text_w(fmt(t, tf), 13) for t in ticks) + 10
    x1 = W - 20
    s, y = "", 26
    if spec.get("caption"):
        s += f'<text x="{W/2}" y="{y}" text-anchor="middle" class="ch-cap">{_esc(spec["caption"])}</text>'
        y += 22
    if len(series) > 1:
        lg, lh = _legend(series, hl, y + 6)
        s += lg
        y += lh + 4
    top = y + 26
    H_plot = spec.get("plot_height", 270)
    base = top + H_plot
    py = H_plot / (hi - lo)
    ypos = lambda v: base - (v - lo) * py
    if numeric:
        xt = spec.get("x_ticks") or nice_ticks(min(xs), max(xs), 6)
        xlo, xhi = min(xt[0], min(xs)), max(xt[-1], max(xs))
        xpos = lambda v: x0 + (v - xlo) / (xhi - xlo) * (x1 - x0)
    else:
        xt = xs
        xpos = lambda v: x0 + (xs.index(v) + 0.5) * (x1 - x0) / len(xs)
    for t in ticks:
        s += f'<line x1="{x0}" y1="{ypos(t):.1f}" x2="{x1}" y2="{ypos(t):.1f}" class="ch-grid"/>'
        s += f'<text x="{x0 - 8}" y="{ypos(t) + 4:.1f}" text-anchor="end" class="ch-tick">{_esc(fmt(t, tf))}</text>'
    xf = spec.get("x_format")
    for t in xt:
        s += f'<text x="{xpos(t):.1f}" y="{base + 22}" text-anchor="middle" class="ch-tick">{_esc(fmt(t, xf) if numeric else t)}</text>'
    # points outside the axis range are clipped at the frame, never flattened onto it
    cid = "clip" + hashlib.md5(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()[:8]
    s += f'<clipPath id="{cid}"><rect x="{x0}" y="{top - 4}" width="{x1 - x0}" height="{H_plot + 4}"/></clipPath>'
    order = [n for n in series if n not in hl] + [n for n in series if n in hl]
    for name in order:
        j = series.index(name)
        cls = "ch-shi" if name in hl else f"ch-s{j % 4 + 1}"
        pts = [(xpos(r["x"]), ypos(r[name])) for r in rows if r.get(name) is not None]
        s += f'<g class="{cls}" clip-path="url(#{cid})">'
        s += '<polyline points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts) + '" class="ch-line"/>'
        if len(pts) <= 12:
            s += "".join(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4" class="ch-dot"/>' for a, b in pts)
        s += "</g>"
    for r in refs:
        s += f'<line x1="{x0}" y1="{ypos(r["value"]):.1f}" x2="{x1}" y2="{ypos(r["value"]):.1f}" class="ch-ref"/>'
        s += f'<text x="{x1}" y="{ypos(r["value"]) - 7:.1f}" text-anchor="end" class="ch-reflab">{_esc(r["label"])}</text>'
    s += f'<line x1="{x0}" y1="{top - 6}" x2="{x0}" y2="{base}" class="ch-axis"/>'
    s += f'<line x1="{x0}" y1="{base}" x2="{x1}" y2="{base}" class="ch-axis"/>'
    if spec.get("y_label"):
        s += f'<text x="{x0}" y="{top - 14}" class="ch-tick">{_esc(spec["y_label"])}</text>'
    y = base + 48
    if spec.get("x_label"):
        s += f'<text x="{(x0 + x1) / 2:.1f}" y="{y}" text-anchor="middle" class="ch-lab">{_esc(spec["x_label"])}</text>'
        y += 26
    foot, y = _footer(spec, y, spec.get("min", 0) != 0)
    return s + foot, y


KINDS = {"hbar": hbar, "vbar": vbar, "line": line}


def render(spec, base="."):
    """Return the <svg> for a chart spec (dict). base: the deck directory, for data paths."""
    _check(spec)
    rows = load_rows(spec, base)
    body, h = KINDS[spec["type"]](spec, rows)
    h = spec.get("height", math.ceil(h - 6))
    label = spec.get("alt") or spec.get("caption") or spec["type"] + " chart"
    return (f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="{_esc(label)}" '
            f'font-family="inherit">{body}</svg>')


if __name__ == "__main__":
    import sys
    p = Path(sys.argv[1])
    print(render(json.loads(p.read_text(encoding="utf-8")), p.parent.parent))
