"""Layout engine for the mcm_* house-style charts.

A Python port of the house chart specification's SVG engine. It resolves a
chart spec into a ``Plan``: a fixed design canvas in pixels (96 px = 1 inch)
holding the panels (data, in data coordinates) and every piece of chrome
(titles, footer, direct labels, legends, in canvas pixels). The matplotlib
and plotly renderers draw a Plan without making layout decisions of their
own, which is what keeps the two backends consistent.

Spec dicts mirror the reference engine:

    spec   = {title, subtitle, source, notes, size, clip, recessions, hlines,
              vlines, x_cats, x_date, x_ticks, x_min, x_max, x_title, y_fmt,
              last_values, end_labels, legend, legend_above,
              series: [...] or panels: [{title, weight, y_zero, y_min, y_max,
                                         y_title, y_fmt, clip, series}]}
    series = {label, short, color, type: line|column|area|candle, pts,
              stack, forecast_from, tag, last, width, opacity}

x is numeric throughout: days since 1970-01-01 for dates (``x_date``), or
0, 1, 2, ... for categories (``x_cats``).
"""
from __future__ import annotations

import math
import re
import warnings
from dataclasses import dataclass, field
from typing import Callable, Optional

import pandas as pd

from pxts.theme import (
    MCM_CANVAS, MCM_CHART_INK, MCM_DOWN_COLOR, MCM_LABEL_CONTRAST,
    MCM_LINE_LIMITS, MCM_TYPE, MCM_UP_COLOR,
)

INK = MCM_CHART_INK
FS = MCM_TYPE["axis"]
CW = 0.56 * FS          # approximate Arial glyph width, regular
BW = 0.62 * FS          # approximate Arial glyph width, bold
TICK_W = 0.75           # tick mark and crosshair stroke, px
ZERO_W = 0.8            # zero line stroke, px


class MCMStyleWarning(UserWarning):
    """A chart departs from the house style (text cut to fit, legend fallback, ...)."""


def _warn(title, msg):
    warnings.warn(f'mcm chart "{title or ""}": {msg}', MCMStyleWarning, stacklevel=4)


# ---------------------------------------------------------------------------
# Plan: what the renderers draw
# ---------------------------------------------------------------------------

@dataclass
class Text:
    """Text anchored at its baseline, in canvas px."""
    x: float
    y: float
    s: str
    size: float = FS
    bold: bool = False
    color: str = INK
    anchor: str = "start"       # start | middle | end
    rotate: bool = False        # rotated 90 degrees anticlockwise about (x, y)
    tie: str = ""               # "" fixed on the canvas | "xy" | "y": follows the data of
    panel: int = 0              #   this panel when an interactive backend zooms or pans


@dataclass
class Line:
    x1: float
    y1: float
    x2: float
    y2: float
    color: str = INK
    width: float = 2.0


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float
    color: str = INK


@dataclass
class Circle:
    x: float
    y: float
    r: float
    color: str = INK


@dataclass
class Poly:
    pts: list
    color: str = INK
    tie: str = ""               # "x": the last point follows the data x of `panel`
    panel: int = 0


@dataclass
class Item:
    """One drawing instruction in a panel's data coordinates.

    kind: span | hline | vline | line | area | bars | wicks | dots
    hover: preformatted tooltip strings, one per point (None = no tooltip).
    """
    kind: str
    x: list = field(default_factory=list)
    y: list = field(default_factory=list)       # line/dots: y; area/bars/wicks: upper
    y0: list = field(default_factory=list)      # area/bars/wicks: lower
    color: object = INK                         # bars and wicks may carry one colour per mark
    width: float = 2.0                          # line: stroke px; bars: thickness in data units
    alpha: object = 1.0                         # scalar, or one value per bar
    dash: object = None                         # None or (on, off) in px
    edge: Optional[str] = None                  # dots: outline colour
    r: float = 3.2                              # dots: radius px
    orient: str = "v"                           # bars: v | h
    off: float = 0.0                            # bars: offset of the bar centre from its slot x
    axis: str = "left"                          # left | right (dual axis)
    name: str = ""
    hover: Optional[list] = None
    names: Optional[list] = None                # dots: per-point tooltip title


@dataclass
class PanelPlan:
    L: float
    R: float
    top: float
    bot: float
    xlim: tuple
    ylim: tuple
    yticks: list = field(default_factory=list)
    ylabels: list = field(default_factory=list)
    yminor: list = field(default_factory=list)
    ylim2: Optional[tuple] = None               # right-hand axis (dual-axis charts only)
    yticks2: list = field(default_factory=list)
    ylabels2: list = field(default_factory=list)
    yminor2: list = field(default_factory=list)
    xticks: list = field(default_factory=list)  # empty on all but the bottom panel
    xlabels: list = field(default_factory=list)
    xminor: list = field(default_factory=list)
    show_y: bool = True                         # False: categories are drawn as chrome (bars)
    items: list = field(default_factory=list)


@dataclass
class Plan:
    W: int
    H: int
    panels: list = field(default_factory=list)
    prims: list = field(default_factory=list)
    x_date: bool = False
    x_cats: Optional[list] = None               # categorical x: slot i is centred on x = i
    y_cats: Optional[list] = None               # categorical y (horizontal bars), top to bottom
    x_tip: str = "%Y"                           # strftime format for a date in the tooltip title
    hover: str = "x"                            # x | y | closest
    alt: str = "Chart"


# ---------------------------------------------------------------------------
# Small helpers (ports of the reference helpers)
# ---------------------------------------------------------------------------

def scale_linear(domain, rng):
    d0, d1 = domain
    r0, r1 = rng
    den = (d1 - d0) or 1
    return lambda v: r0 + (v - d0) / den * (r1 - r0)


def _step(step0):
    mag = 10 ** math.floor(math.log10(step0))
    n = step0 / mag
    return (1 if n < 1.5 else 2 if n < 3 else 5 if n < 7 else 10) * mag


def nice_ticks(lo, hi, count):
    step = _step(((hi - lo) or 1) / count)
    out, t = [], math.ceil(lo / step) * step
    while t <= hi + 1e-9:
        out.append(round(t, 6))
        t += step
    return out


def nice_domain(lo, hi, count=5):
    if not hi > lo:
        p = abs(lo) or 1
        lo, hi = lo - p * 0.5, hi + p * 0.5
    step = _step((hi - lo) / count)
    return {"lo": math.floor(lo / step + 1e-9) * step,
            "hi": math.ceil(hi / step - 1e-9) * step, "step": step}


def padded_domain(lo, hi, count=5):
    sp = (hi - lo) or abs(hi) or 1
    if lo != 0:
        lo -= sp * 0.04
    if hi != 0:
        hi += sp * 0.04
    return nice_domain(lo, hi, count)


def domain_ticks(d):
    out, t = [], d["lo"]
    while t <= d["hi"] + d["step"] * 1e-6:
        out.append(round(t, 10))
        t += d["step"]
    return out


def tick_formatter(d):
    dec = 0 if d["step"] >= 1 else min(3, math.ceil(-math.log10(d["step"]) - 1e-9))
    return lambda v: "0" if abs(v) < 1e-9 else f"{v:.{dec}f}"


def wrap(text, chars, max_lines):
    """Wrap to at most max_lines of about `chars` characters; the last line ends in an ellipsis if cut."""
    out, rest = [], (text or "").strip()
    while rest and len(out) < max_lines:
        if len(rest) <= chars or len(out) == max_lines - 1:
            if len(rest) > chars:
                rest = re.sub(r"\s+\S*$", "", rest[:chars - 1]) + "…"
            out.append(rest)
            break
        k = rest.rfind(" ", 0, chars + 1)
        if k < chars * 0.5:
            k = chars
        out.append(rest[:k].strip())
        rest = rest[k:].strip()
    return out


def label_color(col):
    """Darken a series colour, in the same hue, until text in it reaches 3:1 contrast on white."""
    c = str(col).strip().lstrip("#")
    if len(c) != 6:
        return col
    try:
        rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return col

    def lum(v):
        f = [x / 255 for x in v]
        f = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in f]
        return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]

    for i in range(101):
        k = i / 100
        d = [int(v * (1 - k) + 0.5) for v in rgb]
        if 1.05 / (lum(d) + 0.05) >= MCM_LABEL_CONTRAST:
            return "#" + "".join(f"{v:02x}" for v in d)
    return "#000000"


def make_fmt(f) -> Callable:
    """Number formatter from a format spec ('.1f', '+.1f', ',.0f'), a callable, or None (2 dp)."""
    if callable(f):
        return f
    spec = f or ".2f"

    def fmt(v):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return "—"
        s = format(v, spec)
        if s.startswith("-") and not s.strip("-0.,%"):
            s = ("+" if "+" in spec else "") + s[1:]      # never show "-0.0"
        return s
    return fmt


# ---------------------------------------------------------------------------
# Dates on the x-axis (x = days since 1970-01-01)
# ---------------------------------------------------------------------------

_EPOCH = pd.Timestamp("1970-01-01")


def to_days(v) -> float:
    ts = pd.Timestamp(v)
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return (ts - _EPOCH) / pd.Timedelta(days=1)


def from_days(v) -> pd.Timestamp:
    return _EPOCH + pd.Timedelta(days=float(v))


def index_days(idx: pd.DatetimeIndex) -> list:
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    return [float(v) for v in (idx - _EPOCH) / pd.Timedelta(days=1)]


def date_ticks(xmin, xmax, count):
    """Sparse date ticks: whole years where the span allows, else months, else days."""
    a, b = from_days(xmin), from_days(xmax)
    years = (xmax - xmin) / 365.25
    if years >= count * 0.75:
        step = max(1, int(_step(years / count)))
        y0 = math.ceil((a.year + (a.dayofyear - 1) / 366) / step - 1e-9) * step
        vals = [pd.Timestamp(year=y, month=1, day=1) for y in range(int(y0), b.year + 1, step)]
        fmt = lambda t: str(t.year)
    elif (xmax - xmin) / 30.4 >= count * 0.75:
        months = (xmax - xmin) / 30.4
        step = next((s for s in (1, 2, 3, 6, 12) if months / s <= count), 12)
        first = pd.Timestamp(year=a.year, month=1, day=1)
        vals = [first + pd.DateOffset(months=m) for m in range(0, int(months) + 26, step)]
        fmt = lambda t: f"{t:%b}-{t:%y}"
    else:
        step = max(1, int(_step(max(xmax - xmin, 1) / count)))
        vals = list(pd.date_range(a.normalize(), b, freq=f"{step}D"))
        fmt = lambda t: f"{t.day}-{t:%b}-{t:%y}"
    vals = [t for t in vals if xmin - 1e-9 <= to_days(t) <= xmax + 1e-9]
    return [to_days(t) for t in vals], [fmt(t) for t in vals]


def date_tip_format(xs) -> str:
    """Tooltip date format at the data's own frequency: 2026, 1Q26, Jan-26 or 1-Jan-26."""
    xs = sorted(xs)
    gap = min((b - a for a, b in zip(xs, xs[1:]) if b > a), default=1)
    if gap >= 360:
        return "%Y"
    if gap >= 85:
        return "%qQ%y"
    if gap >= 27:
        return "%b-%y"
    return "%-d-%b-%y" if gap >= 1 else "%-d-%b-%y %H:%M"


def format_date(v, fmt) -> str:
    """strftime for x in days, with %q (quarter) and %-d (day, no padding) on every platform."""
    t = from_days(v)
    return t.strftime(fmt.replace("%q", str(t.quarter)).replace("%-d", str(t.day)))


# ---------------------------------------------------------------------------
# Frame: canvas, title, subtitle, footer
# ---------------------------------------------------------------------------

def _frame(s, extra_notes=()):
    W, H = MCM_CANVAS[s.get("size") or "standard"]
    t_chars = int((W - 12) / (0.52 * MCM_TYPE["title"]))
    s_chars = int((W - 12) / (0.53 * MCM_TYPE["subtitle"]))
    f_chars = int((W - 12) / (0.56 * MCM_TYPE["source"]))
    title, sub = s.get("title") or "", s.get("subtitle") or ""
    t_lines = wrap(title, t_chars, MCM_LINE_LIMITS["title"])
    s_lines = wrap(sub, s_chars, MCM_LINE_LIMITS["subtitle"])
    notes = list(extra_notes) + list(s.get("notes") or [])
    note = "Note: " + "; ".join(notes) if notes else ""
    source = s.get("source") or ""
    foot = ". ".join(t for t in (source, note) if t)
    fits = lambda t: len(t) <= f_chars
    split = bool(source and note and not fits(foot) and fits(source) and fits(note))
    f_lines = [source, note] if split else wrap(foot, f_chars, MCM_LINE_LIMITS["footer"])
    over = []
    if len(wrap(title, t_chars, 99)) > MCM_LINE_LIMITS["title"]:
        over.append("title")
    if len(wrap(sub, s_chars, 99)) > MCM_LINE_LIMITS["subtitle"]:
        over.append("subtitle")
    if not split and len(wrap(foot, f_chars, 99)) > MCM_LINE_LIMITS["footer"]:
        over.append("source/notes")
    if over:
        _warn(title, ", ".join(over) + " cut to the line limits (title 2, subtitle 1, "
              "source and notes 2); shorten the text.")
    plan = Plan(W=W, H=H, alt=" ".join(t_lines) or "Chart")
    y0 = 0
    for i, t in enumerate(t_lines):
        plan.prims.append(Text(6, 19 + i * 20, t, size=MCM_TYPE["title"]))
    if t_lines:
        y0 = 24 + (len(t_lines) - 1) * 20
    for t in s_lines:
        plan.prims.append(Text(6, y0 + 14, t, size=MCM_TYPE["subtitle"]))
    if s_lines:
        y0 += 17
    yb = H - 6
    if f_lines:
        for i, t in enumerate(f_lines):
            plan.prims.append(Text(W - 6, yb - 14 * (len(f_lines) - 1 - i), t,
                                   size=MCM_TYPE["source"], anchor="end"))
        yb -= 15 + 14 * (len(f_lines) - 1)
    return plan, y0, yb


# ---------------------------------------------------------------------------
# Label placement and legends (canvas px)
# ---------------------------------------------------------------------------

def _dense(px):
    out = []
    for i, (x, y) in enumerate(px):
        out.append((x, y))
        if i < len(px) - 1:
            x2, y2 = px[i + 1]
            n = int(math.hypot(x2 - x, y2 - y) / 3)
            out.extend((x + (x2 - x) * k / n, y + (y2 - y) * k / n) for k in range(1, n))
    return out


def _box_dist(b, pts):
    m = math.inf
    for x, y in pts:
        d = math.hypot(max(b[0] - x, 0, x - b[1]), max(b[2] - y, 0, y - b[3]))
        if d < m:
            m = d
    return m


def _overlap(a, b):
    return a[0] < b[1] and a[1] > b[0] and a[2] < b[3] and a[3] > b[2]


def _place_labels(items, box, rects=(), extra=()):
    """Direct labels clear of all data. items: (label, own_px); boxes are (x0, x1, y0, y1).

    `extra` holds pixel paths of unlabelled series, avoided like any other data.
    Returns label centres [(x, baseline_y), ...], or None when any label has no clean spot.
    """
    L, R, top, bot = box
    dens = [_dense(px) for _, px in items]
    more = [p for px in extra for p in _dense(px)]
    placed, out = [], []
    for k, (label, _) in enumerate(items):
        own = dens[k]
        others = [p for j, d in enumerate(dens) if j != k for p in d] + more
        w = len(label) * BW + 4
        best = None
        for i in range(40):
            cx = L + (R - L) * (0.06 + 0.88 * i / 39)
            near = min(own, key=lambda p: abs(p[0] - cx))
            for dy in (-9, -21, 20, 32):
                by = near[1] + dy
                b = (cx - w / 2, cx + w / 2, by - 11, by + 2)
                if b[0] < L + 2 or b[1] > R - 2 or b[2] < top + 2 or b[3] > bot - 2:
                    continue
                pad = (b[0] - 2, b[1] + 2, b[2] - 2, b[3] + 2)
                if (_box_dist(pad, own) == 0 or (others and _box_dist(pad, others) == 0)
                        or any(_overlap(pad, r) for r in rects)
                        or any(_overlap(pad, r) for r in placed)):
                    continue
                gap_own = _box_dist(b, own)
                if gap_own > 24:
                    continue
                score = min(_box_dist(b, others) if others else 40, 40) - 0.3 * gap_own
                if best is None or score > best[0]:
                    best = (score, cx, by, b)
        if best is None:
            return None
        placed.append(best[3])
        out.append((best[1], best[2]))
    return out


def _legend_key(prims, kind, lx, ly, color, width=2.0):
    if kind == "line":
        prims.append(Line(lx, ly - 4, lx + 14, ly - 4, color, width))
    elif kind == "dot":
        prims.append(Circle(lx + 7, ly - 4, 3.5, color))
    else:
        prims.append(Rect(lx + 2, ly - 9, 10, 10, color))


def _floating_legend(prims, entries, pts, rects, box, centre=False):
    """Compact legend in the emptiest corner of the plot, with no background.

    entries: (label, color, kind) with kind line | rect | dot.
    """
    L, R, top, bot = box
    lw = max(28 + len(e[0]) * CW for e in entries) + 8
    lh = len(entries) * 16 + 6
    left, right = L + 8, R - lw - 4
    cands = [(right, top + 2), (left, top + 2), (right, bot - lh - 2), (left, bot - lh - 2)]
    if centre:
        cands = [cands[1], cands[0], cands[3], cands[2],
                 ((L + R - lw) / 2, top + 2), ((L + R - lw) / 2, bot - lh - 2)]
    best = None
    for x, y in cands:
        if x < L or x + lw > R + 2 or y < top - 1 or y + lh > bot + 1:
            continue
        b = (x - 3, x + lw + 3, y - 3, y + lh + 3)
        hits = sum(1 for px, py in pts if b[0] <= px <= b[1] and b[2] <= py <= b[3])
        hits += 50 * sum(1 for r in rects if _overlap(b, r))
        if best is None or hits < best[0]:
            best = (hits, x, y)
    if best is None:
        best = (0, max(L, cands[0][0]), top + 2)
    for i, (label, color, kind) in enumerate(entries):
        ly = best[2] + 14 + i * 16
        _legend_key(prims, kind, best[1], ly, color)
        prims.append(Text(best[1] + 18, ly, label))


def _decollide(labels, bot):
    """Right-margin labels (py, text, color): keep 13 px apart, inside the panel."""
    lv = sorted(labels, key=lambda l: l[0])
    lv = [list(l) for l in lv]
    for i in range(1, len(lv)):
        if lv[i][0] - lv[i - 1][0] < 13:
            lv[i][0] = lv[i - 1][0] + 13
    over = lv[-1][0] - (bot + 4) if lv else 0
    if over > 0:
        for l in lv:
            l[0] -= over
    return lv


# ---------------------------------------------------------------------------
# The main engine: line / column / area / candle, one or more stacked panels
# ---------------------------------------------------------------------------

def build_chart(s, _no_auto=False) -> Plan:
    s = dict(s)
    xc = s.get("x_cats")
    x_date = bool(s.get("x_date")) and not xc
    panels = s.get("panels") or [{k: s.get(k) for k in
                                  ("series", "y_zero", "y_min", "y_max", "y_title", "y_fmt")}]
    all_series = [se for p in panels for se in p["series"]]
    for se in all_series:
        se.setdefault("type", "line")
    val_fmt = lambda p: make_fmt(p.get("y_fmt") or s.get("y_fmt"))
    stacked = lambda se: se.get("stack") is not None and se["type"] != "line"
    if s.get("end_labels") is not None:
        end_mode = s["end_labels"]
    else:
        end_mode = any(stacked(se) for se in all_series) or (
            s.get("legend") is not True
            and any(sum(se["type"] == "line" for se in p["series"]) > 4 for p in panels))

    # ---- x domain ----
    xs = sorted({pt[0] for se in all_series for pt in se["pts"]})
    bar_xs = sorted({pt[0] for se in all_series if se["type"] in ("column", "candle") for pt in se["pts"]})
    spacing = min((b - a for a, b in zip(bar_xs, bar_xs[1:])), default=1) if len(bar_xs) > 1 else 1
    xmin, xmax = (-0.5, len(xc) - 0.5) if xc else (xs[0], xs[-1])
    if not xc and bar_xs:
        xmin, xmax = min(xmin, bar_xs[0] - spacing / 2), max(xmax, bar_xs[-1] + spacing / 2)
    xmin = s["x_min"] if s.get("x_min") is not None else xmin
    xmax = s["x_max"] if s.get("x_max") is not None else xmax
    if s.get("size") == "narrow" and len(bar_xs) > 24:
        _warn(s.get("title"), f"{len(bar_xs)} bars on the narrow canvas; consider a full-width chart.")
    x_tip = date_tip_format(xs)
    if x_date:
        tip_x = lambda v: format_date(v, x_tip)
    else:
        tip_x = (lambda v: str(xc[int(v)])) if xc else (lambda v: f"{v:g}")

    # ---- y domains, stacking, right-margin labels ----
    P = []
    for p in panels:
        lo, hi, acc = math.inf, -math.inf, {}
        for se in p["series"]:
            if se["type"] == "candle":
                lo = min([lo] + [q[3] for q in se["pts"]])
                hi = max([hi] + [q[2] for q in se["pts"]])
                continue
            if stacked(se):
                a = acc.setdefault(se["stack"], ({}, {}))
                seg = []
                for x, y in se["pts"]:
                    m = a[0] if y >= 0 else a[1]
                    b = m.get(x, 0)
                    m[x] = b + y
                    seg.append((x, b, b + y))
                se["_seg"] = seg
            else:
                se["_seg"] = [(x, 0, y) for x, y in se["pts"]]
            for x, b, t in se["_seg"]:
                if se["type"] != "line":
                    lo, hi = min(lo, b), max(hi, b)
                lo, hi = min(lo, t), max(hi, t)
        # robust axis: when a few observations dwarf the rest, truncate at the 5th/95th percentile
        # of the per-x extremes plus half their range; clipped points are marked and footnoted
        ext = {}
        for se in p["series"]:
            if se["type"] == "candle":
                continue
            for x, b, t in se["_seg"]:
                e = ext.get(x, (math.inf, -math.inf))
                lo_, hi_ = (t, t) if se["type"] == "line" else (min(b, t), max(b, t))
                ext[x] = (min(e[0], lo_), max(e[1], hi_))
        clip = None
        if (s.get("clip", "auto") is not False and p.get("clip") is not False
                and p.get("y_min") is None and p.get("y_max") is None and len(ext) >= 16):
            his, los = sorted(e[1] for e in ext.values()), sorted(e[0] for e in ext.values())
            qn = lambda a, f: a[int(f * (len(a) - 1) + 0.5)]
            h95, l05 = qn(his, 0.95), qn(los, 0.05)
            r = max(h95 - l05, 1e-9)
            c_hi = h95 + 0.5 * r if hi > h95 + 0.75 * r else None
            c_lo = l05 - 0.5 * r if lo < l05 - 0.75 * r else None
            if c_hi is not None or c_lo is not None:
                pk = tr = None
                for x, e in ext.items():
                    if c_hi is not None and e[1] > c_hi and (pk is None or e[1] > pk[1]):
                        pk = (x, e[1])
                    if c_lo is not None and e[0] < c_lo and (tr is None or e[0] < tr[1]):
                        tr = (x, e[0])
                clip = (pk, tr)
                hi = c_hi if c_hi is not None else hi
                lo = c_lo if c_lo is not None else lo
        if p.get("y_zero"):
            lo, hi = min(lo, 0), max(hi, 0)
        span = (hi - lo) or abs(hi) or 1
        if p.get("y_min") is None and lo != 0:
            lo -= span * 0.04
        if p.get("y_max") is None and hi != 0:
            hi += span * 0.04
        d = nice_domain(p["y_min"] if p.get("y_min") is not None else lo,
                        p["y_max"] if p.get("y_max") is not None else hi, p.get("ticks") or 5)
        if p.get("y_min") is not None:
            d["lo"] = p["y_min"]
        if p.get("y_max") is not None:
            d["hi"] = p["y_max"]
        lasts = []
        for se in p["series"]:
            if se["type"] == "candle" or not se["_seg"]:
                continue
            lp = se["_seg"][-1]
            if end_mode and stacked(se):
                if se.get("last") is not False:
                    lasts.append((se, se.get("short") or se["label"], (lp[1] + lp[2]) / 2))
                continue
            show = se["last"] if se.get("last") is not None else (
                s.get("last_values", True) is not False and (se["type"] == "line" or se.get("stack") is None))
            if show:
                name = (se.get("short") or se["label"]) + " " if end_mode else ""
                lasts.append((se, name + val_fmt(p)(lp[2]), lp[2]))
        P.append({"p": p, "d": d, "ticks": domain_ticks(d), "tf": tick_formatter(d),
                  "lasts": lasts, "ext": ext, "clip": clip})

    # ---- which series are labelled how ----
    drawable = [se for se in all_series if se["type"] != "candle"]
    auto = []
    if not _no_auto and s.get("legend") is not True and not end_mode:
        for p in panels:
            ds = [se for se in p["series"] if se["type"] != "candle"]
            ln = [se for se in ds if se["type"] == "line"]
            if len(ds) >= 2 and len(ln) <= 4:
                auto += [se for se in ln if se.get("tag") in (None, "auto")]
    is_auto = lambda se: any(se is a for a in auto)

    def labelled(se):
        return (end_mode or isinstance(se.get("tag"), (list, tuple)) or is_auto(se) or any(
            len(p["series"]) == 1 and p["series"][0] is se and (p.get("title") or len(panels) == 1)
            for p in panels))
    need_legend = s["legend"] if s.get("legend") is not None else (
        len(drawable) > 1 and not all(labelled(se) for se in drawable))

    # ---- frame and margins ----
    clip_notes = []
    for q in P:
        if q["clip"]:
            f = val_fmt(q["p"])
            b = [f"{f(c[1])} in {tip_x(c[0])}" for c in q["clip"] if c]
            clip_notes.append("axis truncated (" + ", ".join(b) + ")")
    plan, y0, yb = _frame(s, clip_notes)
    plan.x_date, plan.x_tip, plan.x_cats = x_date, x_tip, ([str(c) for c in xc] if xc else None)
    W = plan.W
    any_y_title = any(p.get("y_title") for p in panels)
    L = round(max(len(q["tf"](t)) for q in P for t in q["ticks"]) * CW + 14 + (16 if any_y_title else 0))
    last_w = max([len(l[1]) for q in P for l in q["lasts"]] + [0]) * CW
    R = W - (round(last_w + 14) if last_w else 10)
    sx = scale_linear((xmin, xmax), (L, R))

    if need_legend and s.get("legend_above"):
        lx, ly = L, y0 + 16
        for se in drawable:
            w = 28 + len(se["label"]) * CW
            if lx + w > W - 6 and lx > L:
                lx, ly = L, ly + 16
            _legend_key(plan.prims, "line" if se["type"] == "line" else "rect", lx, ly,
                        se["color"], se.get("width", 2))
            plan.prims.append(Text(lx + 18, ly, se["label"]))
            lx += w
        y0 = ly + 2
    top = y0 + 10
    xt_y = None
    if s.get("x_title"):
        xt_y, yb = yb, yb - 15
    x_lab_y, plot_bottom = yb, yb - 16

    # ---- panel geometry ----
    gap, t_h = 12, 16
    fixed = sum((t_h if p.get("title") else 0) + (gap if i else 0) for i, p in enumerate(panels))
    wsum = sum(p.get("weight") or 1 for p in panels)
    cy = top
    for i, q in enumerate(P):
        if i:
            cy += gap
        if q["p"].get("title"):
            q["title_y"] = cy + 11
            cy += t_h
        q["top"] = cy
        q["bot"] = cy + (plot_bottom - top - fixed) * (q["p"].get("weight") or 1) / wsum
        cy = q["bot"]
        q["sy"] = scale_linear((q["d"]["lo"], q["d"]["hi"]), (q["bot"], q["top"]))
    band = spacing * 0.8                       # bar slot, data units
    band_px = abs(sx(xmin + spacing) - sx(xmin)) * 0.8

    # ---- bar geometry (shared by drawing and label placement) ----
    for q in P:
        cols = [se for se in q["p"]["series"] if se["type"] == "column"]
        keys = [f"s{se['stack']}" if se.get("stack") is not None else f"c{i}" for i, se in enumerate(cols)]
        groups = list(dict.fromkeys(keys))
        n = len(groups)
        for se, key in zip(cols, keys):
            w = band / n
            se["_off"] = (groups.index(key) - (n - 1) / 2) * w
            se["_bw"] = w * 0.9 if n > 1 else w
            se["_rects"] = [(sx(x + se["_off"] - se["_bw"] / 2), sx(x + se["_off"] + se["_bw"] / 2),
                             q["sy"](max(b, t)), q["sy"](min(b, t))) for x, b, t in se["_seg"]]

    # ---- auto-placement of direct labels ----
    def series_px(se, q):
        src = [(v[0], v[4]) for v in se["pts"]] if se["type"] == "candle" else [(v[0], v[2]) for v in se["_seg"]]
        return [(sx(x), q["sy"](y)) for x, y in src]

    for q in P:
        ser = [se for se in q["p"]["series"] if is_auto(se)]
        if not ser:
            continue
        rects = [r for se in q["p"]["series"] for r in se.get("_rects", [])]
        for se in q["p"]["series"]:
            if se["type"] != "area":
                continue
            seg = se["_seg"]
            for i, (x, b, t) in enumerate(seg):
                nx = seg[i + 1][0] if i < len(seg) - 1 else x
                rects.append((sx(x), max(sx(nx), sx(x) + 1), q["sy"](max(b, t)), q["sy"](min(b, t))))
        if q["d"]["lo"] <= 0 <= q["d"]["hi"]:      # keep labels off the zero line
            z = q["sy"](0)
            rects.append((L, R, z - 1, z + 1))
        pos = _place_labels([(se["label"], series_px(se, q)) for se in ser], (L, R, q["top"], q["bot"]),
                            rects, [series_px(se, q) for se in q["p"]["series"] if not is_auto(se)])
        if pos is None:
            _warn(s.get("title"), "no clean spot for a direct label; falling back to a legend.")
            for se in all_series:
                for k in ("_seg", "_rects", "_off", "_bw", "_auto"):
                    se.pop(k, None)
            return build_chart({**s, "legend": True}, _no_auto=True)
        for se, xy in zip(ser, pos):
            se["_auto"] = xy

    # ---- panels ----
    for qi, q in enumerate(P):
        p, sy, d = q["p"], q["sy"], q["d"]
        f = val_fmt(p)
        pp = PanelPlan(L=L, R=R, top=q["top"], bot=q["bot"], xlim=(xmin, xmax), ylim=(d["lo"], d["hi"]),
                       yticks=q["ticks"], ylabels=[q["tf"](t) for t in q["ticks"]],
                       yminor=[t + d["step"] / 2 for t in q["ticks"][:-1]])
        plan.panels.append(pp)
        for a, b in s.get("recessions") or []:
            x0, x1 = max(a, xmin), min(b, xmax)
            if x1 > x0:
                pp.items.append(Item("span", x=[x0, x1], name="Recession"))
        if p.get("title"):
            plan.prims.append(Text((L + R) / 2, q["title_y"], p["title"], anchor="middle", bold=True))
        if p.get("y_title"):
            plan.prims.append(Text(10, (q["top"] + q["bot"]) / 2, p["y_title"], anchor="middle", rotate=True))

        def fc_name(se, x):
            ff = se.get("forecast_from")
            return se["label"] + (" (fcst)" if ff is not None and x >= ff else "")

        def tips(se):
            return [f"{fc_name(se, x)}  {f(y)}" for x, y in se["pts"]]

        for se in p["series"]:
            if se["type"] != "area":
                continue
            seg = sorted(se["_seg"])
            ff, op = se.get("forecast_from"), se.get("opacity", 1.0)
            parts = [(seg, op, tips(se))]
            if ff is not None:
                tp = dict(zip([v[0] for v in se["_seg"]], tips(se)))
                act, fc = [v for v in seg if v[0] <= ff], [v for v in seg if v[0] >= ff]
                parts = [(act, op, [tp[v[0]] if v[0] < ff else None for v in act]),
                         (fc, op * 0.5, [tp[v[0]] for v in fc])]
            for part, alpha, hv in parts:
                if len(part) > 1 or (len(part) == 1 and ff is None):
                    pp.items.append(Item("area", x=[v[0] for v in part], y=[v[2] for v in part],
                                         y0=[v[1] for v in part], color=se["color"], alpha=alpha,
                                         name=se["label"], hover=hv))
            if op < 1:                         # translucent fill keeps a solid edge in the exact colour
                pp.items.append(Item("line", x=[v[0] for v in seg], y=[v[2] for v in seg],
                                     color=se["color"], width=1.5))
        for se in p["series"]:
            if se["type"] != "column":
                continue
            ff = se.get("forecast_from")
            pp.items.append(Item(
                "bars", x=[v[0] for v in se["_seg"]], y=[max(v[1], v[2]) for v in se["_seg"]],
                y0=[min(v[1], v[2]) for v in se["_seg"]], color=se["color"], width=se["_bw"], off=se["_off"],
                alpha=[0.5 if ff is not None and v[0] >= ff else 1.0 for v in se["_seg"]],
                name=se["label"], hover=tips(se)))
        for se in p["series"]:
            if se["type"] != "candle":
                continue
            col = [MCM_UP_COLOR if c >= o else MCM_DOWN_COLOR for _, o, _, _, c in se["pts"]]
            px_unit = spacing / (band_px / 0.8) if band_px else 0     # data units per px
            body = max(1.0, band_px * 0.6) * px_unit
            min_h = abs(d["hi"] - d["lo"]) / max(q["bot"] - q["top"], 1)   # 1 px in y units
            pp.items.append(Item("wicks", x=[v[0] for v in se["pts"]], y=[v[2] for v in se["pts"]],
                                 y0=[v[3] for v in se["pts"]], color=col, width=1.0))
            pp.items.append(Item(
                "bars", x=[v[0] for v in se["pts"]],
                y=[max(v[1], v[4], min(v[1], v[4]) + min_h) for v in se["pts"]],
                y0=[min(v[1], v[4]) for v in se["pts"]], color=col, width=body,
                name=se.get("label") or "", hover=[
                    f"O {f(o)}  H {f(h)}  L {f(l)}  C {f(c)}" for _, o, h, l, c in se["pts"]]))
        if d["lo"] <= 0 <= d["hi"]:            # over areas/columns, under lines
            pp.items.append(Item("hline", y=[0], width=ZERO_W))
        for y in s.get("hlines") or []:
            pp.items.append(Item("hline", y=[y], width=TICK_W, dash=(4, 3)))
        for x in s.get("vlines") or []:
            pp.items.append(Item("vline", x=[x], width=TICK_W, dash=(4, 3)))
        if q["clip"]:                          # a small triangle at the plot edge per clipped observation
            for x, e in q["ext"].items():
                X = sx(x)
                if e[1] > d["hi"]:
                    plan.prims.append(Poly([(X - 3, q["top"] + 6), (X + 3, q["top"] + 6), (X, q["top"] + 1)],
                                           tie="x", panel=qi))
                if e[0] < d["lo"]:
                    plan.prims.append(Poly([(X - 3, q["bot"] - 6), (X + 3, q["bot"] - 6), (X, q["bot"] - 1)],
                                           tie="x", panel=qi))
        for se in p["series"]:
            if se["type"] != "line":
                continue
            pts, ff, tp = se["pts"], se.get("forecast_from"), tips(se)
            base = dict(color=se["color"], width=se.get("width", 2), name=se["label"])
            if ff is None:
                pp.items.append(Item("line", x=[v[0] for v in pts], y=[v[1] for v in pts], hover=tp, **base))
                continue
            act = [(v, t if v[0] < ff else None) for v, t in zip(pts, tp) if v[0] <= ff]
            fc = [(v, t) for v, t in zip(pts, tp) if v[0] >= ff]
            if act:
                pp.items.append(Item("line", x=[v[0][0] for v in act], y=[v[0][1] for v in act],
                                     hover=[v[1] for v in act], **base))
            if fc:
                pp.items.append(Item("line", x=[v[0][0] for v in fc], y=[v[0][1] for v in fc],
                                     hover=[v[1] for v in fc], dash=(5, 3), **base))
        if not need_legend:
            for se in p["series"]:
                tag = se.get("tag")
                if isinstance(tag, (list, tuple)):
                    xy = (sx(tag[0]), sy(tag[1]))
                elif is_auto(se) and se.get("_auto"):
                    xy = se["_auto"]
                else:
                    continue
                plan.prims.append(Text(xy[0], xy[1], se["label"], anchor="middle", bold=True,
                                       color=label_color(se["color"]), tie="xy", panel=qi))
        for py, txt, color in _decollide([(sy(v), txt, label_color(se["color"]))
                                          for se, txt, v in q["lasts"]], q["bot"]):
            plan.prims.append(Text(R + 6, py + 4, txt, color=color, tie="y", panel=qi))

    # ---- floating legend: emptiest corner of the top panel, no background ----
    if need_legend and not s.get("legend_above"):
        q = P[0]
        pts = [pt for se in q["p"]["series"] for pt in _dense(series_px(se, q))]
        rects = [r for se in q["p"]["series"] for r in se.get("_rects", [])]
        _floating_legend(plan.prims, [(se["label"], se["color"], "line" if se["type"] == "line" else "rect")
                                      for se in drawable], pts, rects, (L, R, q["top"], q["bot"]), centre=True)

    # ---- x axis on the bottom panel only ----
    pb = plan.panels[-1]
    if s.get("x_ticks") is not None:
        pb.xticks = list(s["x_ticks"])
        pb.xlabels = list(s.get("x_tick_labels") or [tip_x(t) for t in pb.xticks])
    elif xc:
        max_l = max(len(str(c)) for c in xc)
        every = max(1, math.ceil(len(xc) / max(1, int((R - L) / (max_l * CW + 8)))))
        pb.xticks = [i for i in range(len(xc)) if i % every == 0]
        pb.xlabels = [str(xc[i]) for i in pb.xticks]
    elif x_date:
        pb.xticks, pb.xlabels = date_ticks(xmin, xmax, max(2, int((R - L) / 55)))
    else:
        pb.xticks = [t for t in nice_ticks(xmin, xmax, max(2, int((R - L) / 55))) if xmin - 1e-9 <= t <= xmax + 1e-9]
        pb.xlabels = [f"{t:g}" for t in pb.xticks]
    if s.get("x_title"):
        plan.prims.append(Text((L + R) / 2, xt_y, s["x_title"], anchor="middle"))
    return plan


# ---------------------------------------------------------------------------
# Dual-axis lines (an exception to the one-axis rule; labels say LHS / RHS)
# ---------------------------------------------------------------------------

def build_dual(s) -> Plan:
    plan, y0, yb = _frame(s)
    plan.x_date = bool(s.get("x_date"))
    ser = s["series"]
    side = lambda se: "right" if se.get("axis") == "right" else "left"
    D = {}
    for k in ("left", "right"):
        v = [pt[1] for se in ser if side(se) == k for pt in se["pts"]]
        rng = s.get("y_range" if k == "left" else "y2_range")
        d = padded_domain(min(v), max(v))
        if rng:
            d = nice_domain(rng[0], rng[1])
            d["lo"], d["hi"] = rng
        d["tf"] = tick_formatter(d)
        D[k] = d
    tw = lambda d: max(len(d["tf"](v)) for v in domain_ticks(d)) * CW
    xs = sorted({pt[0] for se in ser for pt in se["pts"]})
    xmin = s["x_min"] if s.get("x_min") is not None else xs[0]
    xmax = s["x_max"] if s.get("x_max") is not None else xs[-1]
    titles = (s.get("y_title"), s.get("y2_title"))
    L = round(tw(D["left"]) + 14 + (16 if titles[0] else 0))
    R = round(plan.W - tw(D["right"]) - 14 - (16 if titles[1] else 0))
    top, lab_y = y0 + 10, yb
    if s.get("x_title"):
        plan.prims.append(Text((L + R) / 2, yb, s["x_title"], anchor="middle"))
        lab_y = yb - 15
    bot = lab_y - 16
    sx = scale_linear((xmin, xmax), (L, R))
    SY = {k: scale_linear((D[k]["lo"], D[k]["hi"]), (bot, top)) for k in D}
    pp = PanelPlan(L=L, R=R, top=top, bot=bot, xlim=(xmin, xmax), ylim=(D["left"]["lo"], D["left"]["hi"]),
                   ylim2=(D["right"]["lo"], D["right"]["hi"]))
    for k, suffix in (("left", ""), ("right", "2")):
        t = domain_ticks(D[k])
        setattr(pp, "yticks" + suffix, t)
        setattr(pp, "ylabels" + suffix, [D[k]["tf"](v) for v in t])
        setattr(pp, "yminor" + suffix, [v + D[k]["step"] / 2 for v in t[:-1]])
    if titles[0]:
        plan.prims.append(Text(10, (top + bot) / 2, titles[0], anchor="middle", rotate=True))
    if titles[1]:
        plan.prims.append(Text(plan.W - 4, (top + bot) / 2, titles[1], anchor="middle", rotate=True))
    plan.panels.append(pp)
    for a, b in s.get("recessions") or []:
        x0, x1 = max(a, xmin), min(b, xmax)
        if x1 > x0:
            pp.items.append(Item("span", x=[x0, x1], name="Recession"))
    if D["left"]["lo"] < 0 < D["left"]["hi"]:
        pp.items.append(Item("hline", y=[0], width=ZERO_W))
    labs = [f"{se['label']} ({'LHS' if side(se) == 'left' else 'RHS'})" for se in ser]
    PX = []
    for se, lab in zip(ser, labs):
        f = make_fmt(se.get("fmt") or s.get("y_fmt"))
        PX.append([(sx(x), SY[side(se)](y)) for x, y in se["pts"]])
        pp.items.append(Item("line", x=[v[0] for v in se["pts"]], y=[v[1] for v in se["pts"]],
                             color=se["color"], width=se.get("width", 2), axis=side(se), name=lab,
                             hover=[f"{lab}  {f(v[1])}" for v in se["pts"]]))
    box = (L, R, top, bot)
    pos = _place_labels(list(zip(labs, PX)), box)
    if pos:
        for (x, y), lab, se in zip(pos, labs, ser):
            plan.prims.append(Text(x, y, lab, anchor="middle", bold=True, color=label_color(se["color"]),
                                   tie="xy"))
    else:
        _warn(s.get("title"), "no clean spot for a direct label; falling back to a legend.")
        _floating_legend(plan.prims, [(lab, se["color"], "line") for lab, se in zip(labs, ser)],
                         [p for px in PX for p in _dense(px)], [], box)
    count = max(2, int((R - L) / 55))
    if plan.x_date:
        pp.xticks, pp.xlabels = date_ticks(xmin, xmax, count)
        plan.x_tip = date_tip_format(xs)
    else:
        pp.xticks = [t for t in nice_ticks(xmin, xmax, count) if xmin - 1e-9 <= t <= xmax + 1e-9]
        pp.xlabels = [f"{t:g}" for t in pp.xticks]
    return plan


# ---------------------------------------------------------------------------
# Scatter: a least-squares line per group, named in the right margin
# ---------------------------------------------------------------------------

def build_scatter(s) -> Plan:
    plan, y0, yb = _frame(s)
    plan.hover = "closest"
    ser = s["series"]
    pts = [p for se in ser for p in se["pts"]]
    dx = padded_domain(min(p[0] for p in pts), max(p[0] for p in pts))
    dy = padded_domain(min(p[1] for p in pts), max(p[1] for p in pts))
    tfx = make_fmt(s["x_fmt"]) if s.get("x_fmt") else tick_formatter(dx)
    tfy = make_fmt(s["y_fmt"]) if s.get("y_fmt") else tick_formatter(dy)
    named = len(ser) > 1 or s.get("fit", True)
    lw = max(len(se["label"]) for se in ser) * CW if named and any(se["label"] for se in ser) else 0
    L = round(max(len(tfy(v)) for v in domain_ticks(dy)) * CW + 14 + (16 if s.get("y_title") else 0))
    R = round(plan.W - lw - 14) if lw else plan.W - 10
    xt_y = None
    if s.get("x_title"):
        xt_y, yb = yb, yb - 15
    lab_y, top = yb, y0 + 10
    bot = lab_y - 16
    sx, sy = scale_linear((dx["lo"], dx["hi"]), (L, R)), scale_linear((dy["lo"], dy["hi"]), (bot, top))
    xt, yt = domain_ticks(dx), domain_ticks(dy)
    pp = PanelPlan(L=L, R=R, top=top, bot=bot, xlim=(dx["lo"], dx["hi"]), ylim=(dy["lo"], dy["hi"]),
                   yticks=yt, ylabels=[tfy(v) for v in yt], yminor=[v + dy["step"] / 2 for v in yt[:-1]],
                   xticks=xt, xlabels=[tfx(v) for v in xt], xminor=[v + dx["step"] / 2 for v in xt[:-1]])
    plan.panels.append(pp)
    if s.get("y_title"):
        plan.prims.append(Text(10, (top + bot) / 2, s["y_title"], anchor="middle", rotate=True))
    if s.get("x_title"):
        plan.prims.append(Text((L + R) / 2, xt_y, s["x_title"], anchor="middle"))
    if dy["lo"] < 0 < dy["hi"]:
        pp.items.append(Item("hline", y=[0], width=ZERO_W))
    if dx["lo"] < 0 < dx["hi"]:
        pp.items.append(Item("vline", x=[0], width=ZERO_W))
    ends = []
    for se in ser:
        n = len(se["pts"])
        mx, my = sum(p[0] for p in se["pts"]) / n, sum(p[1] for p in se["pts"]) / n
        sxx = sum((p[0] - mx) ** 2 for p in se["pts"])
        b = sum((p[0] - mx) * (p[1] - my) for p in se["pts"]) / (sxx or 1)
        a = my - b * mx
        end_y = sy(se["pts"][-1][1]) if not s.get("fit", True) else sy(a + b * dx["hi"])
        if s.get("fit", True) and n > 1:
            pp.items.append(Item("line", x=[dx["lo"], dx["hi"]], y=[a + b * dx["lo"], a + b * dx["hi"]],
                                 color=se["color"], width=1.5))
        ends.append((min(bot, max(top, end_y)), se["label"], label_color(se["color"])))
    xn, yn = s.get("x_title") or "x", s.get("y_title") or "y"
    for se in ser:
        pp.items.append(Item(
            "dots", x=[p[0] for p in se["pts"]], y=[p[1] for p in se["pts"]], color=se["color"],
            edge="#FFFFFF", r=3.2, name=se["label"],
            names=[str(p[2]) if len(p) > 2 and p[2] is not None else se["label"] for p in se["pts"]],
            hover=[f"{xn}  {tfx(p[0])}<br>{yn}  {p[1]:.2f}" for p in se["pts"]]))
    if lw:
        ends.sort()
        ends = [list(e) for e in ends]
        for i in range(1, len(ends)):
            if ends[i][0] - ends[i - 1][0] < 13:
                ends[i][0] = ends[i - 1][0] + 13
        for py, txt, color in ends:
            plan.prims.append(Text(R + 6, py + 4, txt, color=color, tie="y"))
    return plan


# ---------------------------------------------------------------------------
# Horizontal bars: categories top to bottom; a 'dot' series marks a net value
# ---------------------------------------------------------------------------

def build_barh(s) -> Plan:
    plan, y0, yb = _frame(s)
    plan.hover = "y"
    cats, n = [str(c) for c in s["cats"]], len(s["cats"])
    bars = [se for se in s["series"] if se.get("type") != "dot"]
    dots = [se for se in s["series"] if se.get("type") == "dot"]
    vf = make_fmt(s.get("val_fmt") or ".1f")
    stacked = bool(s.get("stacked"))
    lo = hi = 0
    seg = [[None] * n for _ in bars]
    for i in range(n):
        p = m = 0
        for k, se in enumerate(bars):
            v = se["vals"][i]
            if stacked:
                if v >= 0:
                    seg[k][i], p = (p, p + v), p + v
                else:
                    seg[k][i], m = (m + v, m), m + v
            else:
                seg[k][i] = (min(0, v), max(0, v))
                p, m = max(p, v), min(m, v)
        lo, hi = min(lo, m), max(hi, p)
    for se in dots:
        lo, hi = min([lo] + list(se["vals"])), max([hi] + list(se["vals"]))
    d = padded_domain(lo, hi)
    tf = make_fmt(s["x_fmt"]) if s.get("x_fmt") else tick_formatter(d)
    show_vals = s.get("value_labels") and not stacked
    vl = max(len(vf(v)) for se in bars for v in se["vals"]) * CW + 8 if show_vals else 0
    L = round(max(len(c) for c in cats) * CW + 14)
    R = round(plan.W - 12 - vl)
    xt_y = None
    if s.get("x_title"):
        xt_y, yb = yb, yb - 15
    lab_y, top = yb, y0 + 10
    bot = lab_y - 16
    sx = scale_linear((d["lo"], d["hi"]), (L, R))
    band = (bot - top) / n
    xt = domain_ticks(d)
    plan.y_cats = cats                         # category i is centred on y = i, top to bottom
    pp = PanelPlan(L=L, R=R, top=top, bot=bot, xlim=(d["lo"], d["hi"]), ylim=(n - 0.5, -0.5), show_y=False,
                   xticks=xt, xlabels=[tf(v) for v in xt], xminor=[v + d["step"] / 2 for v in xt[:-1]])
    plan.panels.append(pp)
    if s.get("x_title"):
        plan.prims.append(Text((L + R) / 2, xt_y, s["x_title"], anchor="middle"))
    for i, c in enumerate(cats):
        plan.prims.append(Text(L - 8, top + band * (i + 0.5) + 4, c, anchor="end", tie="y"))
    nb, gw = len(bars), 0.8
    bw = 0.6 if stacked else gw / nb
    bh = bw if stacked else bw * 0.9
    rects = []
    for k, se in enumerate(bars):
        off = 0.0 if stacked else -gw / 2 + k * bw + bh / 2
        pp.items.append(Item("bars", orient="h", x=list(range(n)), y=[b for _, b in seg[k]],
                             y0=[a for a, _ in seg[k]], color=se["color"], width=bh, off=off, name=se["label"],
                             hover=[f"{se['label']}  {vf(v)}" for v in se["vals"]]))
        for i, (a, b) in enumerate(seg[k]):
            yc = top + band * (i + 0.5 + off)
            r = (sx(a), sx(b), yc - band * bh / 2, yc + band * bh / 2)
            rects.append(r)
            if show_vals:
                v = se["vals"][i]
                plan.prims.append(Text(r[1] + 4 if v >= 0 else r[0] - 4, (r[2] + r[3]) / 2 + 4, vf(v),
                                       anchor="start" if v >= 0 else "end", tie="xy"))
    if d["lo"] < 0 < d["hi"]:
        pp.items.append(Item("vline", x=[0], width=ZERO_W))
    dpts = []
    for se in dots:
        pp.items.append(Item("dots", x=list(se["vals"]), y=list(range(n)), color=se["color"],
                             edge="#FFFFFF", r=3.5, name=se["label"],
                             hover=[f"{se['label']}  {vf(v)}" for v in se["vals"]]))
        dpts += [(sx(v), top + band * (i + 0.5)) for i, v in enumerate(se["vals"])]
    if len(s["series"]) > 1:
        _floating_legend(plan.prims, [(se["label"], se["color"], "dot" if se.get("type") == "dot" else "rect")
                                      for se in s["series"]], dpts, rects, (L, R, top, bot))
    return plan
