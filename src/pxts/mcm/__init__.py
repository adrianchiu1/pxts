"""MCM house-style charts for matplotlib and plotly.

    mcm_plot(df)          line chart (dual axis via yaxis2)
    mcm_ohlcplot(df)      candlesticks, with optional line overlays
    mcm_barplot(df)       columns, or horizontal bars with horizontal=True
    mcm_areaplot(df)      stacked or overlapping areas
    mcm_scatterplot(df)   scatter with a least-squares line per group
    mcm_panelplot([...])  stacked panels sharing one x-axis
    mcm_pieplot(shares)   draws the house alternative to a pie: sorted bars

Every chart is drawn on a fixed design canvas that includes the title,
subtitle, source and notes; one layout engine (``pxts.mcm._engine``) resolves
the chart and both backends draw the result, so they match.

Options shared by every mcm_* function (keyword only):

    title         str, or dict with 'main' and 'sub'. The title states the
                  takeaway (at most two lines); the subtitle says what is
                  plotted and in what units (one line). A missing title
                  defaults to the placeholder "Title"; a missing subtitle to
                  the name of the variable holding the data (pass sub="" for
                  no subtitle).
    source        agency name or list of names -> "Source: BEA, Federal
                  Reserve; MCM calculations". None -> "Source: MCM calculations".
    notes         str or list: brief footer notes, joined as "Note: a; b".
    size          'standard' (480x278), 'narrow' (371x278, side by side) or
                  'tall' (480x480, stacked panels).
    scale         uniform scale of the design canvas, at most 1.5 (default).
    recessions    list of (start, end) dates, shaded behind the data.
    legend        None (auto: direct labels first, legend as a last resort),
                  True or False.
    legend_above  put the legend in a band above the plot.
    end_labels    names beside the latest values in the right margin.
    last_values   latest value in the right margin (default True).
    clip          'auto' truncates the y-axis when a few observations dwarf
                  the rest; False switches that off.
    yfmt          format spec ('.1f', '+.1f') or callable for values.
    backend       'matplotlib' or 'plotly'. Defaults to get_backend().
"""
from __future__ import annotations

import sys
import warnings

import numpy as np
import pandas as pd

from pxts._backend import get_backend
from pxts.core import validate_ts
from pxts.mcm import _engine as E
from pxts.mcm._engine import MCMStyleWarning
from pxts.plots import _normalize_annot_lines, _resolve_cols
from pxts.theme import MCM_CANVAS, MCM_COLORS, MCM_HOUSE_SOURCE, MCM_MAX_SCALE

__all__ = ["mcm_plot", "mcm_ohlcplot", "mcm_barplot", "mcm_areaplot", "mcm_scatterplot",
           "mcm_panelplot", "mcm_pieplot", "MCMStyleWarning"]

_COMMON = ("title", "source", "notes", "size", "scale", "recessions", "legend", "legend_above",
           "end_labels", "last_values", "clip", "yfmt", "backend")
_PIE_NOTE = "shown as bars rather than a pie, per house style"
TITLE_PLACEHOLDER = "Title"


# ---------------------------------------------------------------------------
# Shared option handling
# ---------------------------------------------------------------------------

def _source_line(source) -> str:
    if isinstance(source, str):
        if source.lower().startswith("source:"):
            return source
        source = [source]
    names = [s for s in (source or []) if s and s != MCM_HOUSE_SOURCE]
    return "Source: " + (", ".join(names) + "; " if names else "") + MCM_HOUSE_SOURCE


def _infer_name(data):
    """Name of the caller's variable holding `data`, as tsplot does for its default title."""
    try:
        frame = sys._getframe(1)
        while frame is not None and frame.f_globals.get("__name__", "").split(".")[0] == "pxts":
            frame = frame.f_back
        if frame is not None:
            return next((n for n, v in frame.f_locals.items() if v is data and not n.startswith("_")), None)
    except Exception:
        pass
    return None


def _base_spec(opts: dict, data=None, default_size: str = "standard") -> dict:
    """Split the shared options into an engine spec; reject anything unknown.

    A missing title becomes a placeholder; a missing subtitle becomes the name of
    the variable holding `data`. Each defaults on its own.
    """
    bad = sorted(set(opts) - set(_COMMON))
    if bad:
        raise TypeError(f"unexpected keyword argument(s) {bad}; shared options are {list(_COMMON)}")
    title = opts.get("title")
    if title is not None and not isinstance(title, (str, dict)):
        raise ValueError(f"title must be str, dict or None, got {type(title).__name__}")
    if isinstance(title, dict):
        main, sub = title.get("main"), title.get("sub", title.get("subtitle"))
    else:
        main, sub = title, None
    if main is None:
        main = TITLE_PLACEHOLDER
    if sub is None and data is not None:
        sub = _infer_name(data)
    size = opts.get("size") or default_size
    if size not in MCM_CANVAS:
        raise ValueError(f"size must be one of {list(MCM_CANVAS)}, got {size!r}")
    notes = opts.get("notes")
    spec = {"title": main, "subtitle": sub, "source": _source_line(opts.get("source")),
            "notes": [notes] if isinstance(notes, str) else list(notes or []), "size": size,
            "recessions": [(E.to_days(a), E.to_days(b)) for a, b in opts.get("recessions") or []],
            "clip": opts.get("clip", "auto"), "y_fmt": opts.get("yfmt"),
            "legend": opts.get("legend"), "legend_above": opts.get("legend_above"),
            "end_labels": opts.get("end_labels"), "last_values": opts.get("last_values", True)}
    return spec


def _render(plan, opts):
    scale = opts.get("scale", MCM_MAX_SCALE)
    if not 0 < scale <= MCM_MAX_SCALE:
        raise ValueError(f"scale must be in (0, {MCM_MAX_SCALE}]: charts scale to at most "
                         f"{MCM_MAX_SCALE}x design width, got {scale}")
    backend = opts.get("backend") or get_backend()
    if backend == "matplotlib":
        from pxts.mcm._mpl import render
    elif backend == "plotly":
        from pxts.mcm._plotly import render
    else:
        raise ValueError(f"backend must be 'matplotlib' or 'plotly', got {backend!r}")
    return render(plan, scale)


def _palette(names, colors=None, start=0) -> list:
    """One house colour per series, in default order; `colors` overrides by list or by name."""
    tokens = {f"c{i + 1}": c for i, c in enumerate(MCM_COLORS)}
    if len(names) + start > len(MCM_COLORS) and not colors:
        raise ValueError(f"{len(names) + start} series: the house palette has {len(MCM_COLORS)} colours. "
                         "Beyond eight series, split into two charts.")
    out = []
    for i, name in enumerate(names):
        c = None
        if isinstance(colors, dict):
            c = colors.get(name)
        elif colors is not None and i < len(colors):
            c = colors[i]
        out.append(tokens.get(c, c) if c else MCM_COLORS[(start + i) % len(MCM_COLORS)])
    return out


def _pts(x, series) -> list:
    return [(xv, float(v)) for xv, v in zip(x, series.to_numpy()) if pd.notna(v)]


def _snap(x_days, date):
    """First observation on or after `date` (forecasts start at an observation)."""
    if date is None:
        return None
    d = E.to_days(date)
    return next((x for x in x_days if x >= d), None)


def _forecast(forecast_from, col, x_days):
    ff = forecast_from.get(col) if isinstance(forecast_from, dict) else forecast_from
    return _snap(x_days, ff)


def _slice(df, xaxis):
    """Apply xaxis['range'] by slicing the data, so the y-axis fits what is shown."""
    rng = (xaxis or {}).get("range")
    if not rng:
        return df, {}
    a, b = pd.Timestamp(rng[0]), pd.Timestamp(rng[1])
    return df.loc[(df.index >= a) & (df.index <= b)], {"x_min": E.to_days(a), "x_max": E.to_days(b)}


def _axis_opts(spec, xaxis, yaxis):
    yaxis, xaxis = yaxis or {}, xaxis or {}
    rng = yaxis.get("range")
    spec.update(y_min=rng[0] if rng else None, y_max=rng[1] if rng else None,
                y_zero=yaxis.get("zero"), y_title=yaxis.get("name"), x_title=xaxis.get("name"))


def _annotation_lines(spec, annotations):
    """hline/vline as thin dashed lines. Labels go to the footer: no text inside the plot."""
    if not annotations:
        return
    h = _normalize_annot_lines(annotations.get("hline"))
    v = _normalize_annot_lines(annotations.get("vline"))
    labels = []
    if isinstance(h, dict):
        labels += [f"{k} ({val:g})" for k, val in h.items()]
        h = list(h.values())
    if isinstance(v, dict):
        labels += [f"{k} ({E.format_date(E.to_days(val), '%-d-%b-%y')})" for k, val in v.items()]
        v = list(v.values())
    spec["hlines"] = list(h or [])
    spec["vlines"] = [E.to_days(x) for x in v or []]
    if labels:
        spec["notes"] = spec["notes"] + ["dashed: " + ", ".join(labels)]


# ---------------------------------------------------------------------------
# Line chart
# ---------------------------------------------------------------------------

def mcm_plot(df, *, yaxis=None, yaxis2=None, xaxis=None, colors=None, forecast_from=None,
             annotations=None, **opts):
    """Line chart in the MCM house style.

    Two to four lines get direct labels placed clear of the data, and latest
    values in the right margin; more than four get names beside the latest
    values; a legend is the last resort.

    Args:
        df: DataFrame with a DatetimeIndex.
        yaxis: dict with optional keys cols (list, or dict {display: column}),
            range, name, zero (include zero in the axis).
        yaxis2: dict with a 'cols' key and optional range, name. Draws a
            dual-axis chart, with labels marked (LHS)/(RHS). House style is one
            y-axis per chart: use this only when the two series have different
            units and a second axis was asked for.
        xaxis: dict with optional keys range (two dates), name.
        colors: list, or dict {column: colour}; 'c1'..'c8' or hex. Default is
            the house palette in order.
        forecast_from: date, or dict {column: date}. From there on lines are dashed.
        annotations: dict with hline / vline (list, or dict {label: value}).
            Drawn as thin dashed lines; labels are moved to the footer note.
        **opts: shared options, see the pxts.mcm module docstring.

    Returns:
        matplotlib.figure.Figure or plotly.graph_objects.Figure
    """
    validate_ts(df)
    left, right, names = _resolve_cols(df, yaxis, yaxis2)
    spec = _base_spec(opts, df)
    df, xr = _slice(df, xaxis)
    x = E.index_days(df.index)
    spec.update(xr, x_date=True)
    cols = left + right
    pal = _palette(cols, colors)
    series = [{"label": names.get(c, c), "color": pal[i], "pts": _pts(x, df[c]),
               "forecast_from": _forecast(forecast_from, c, x)} for i, c in enumerate(cols)]
    if not right:
        _axis_opts(spec, xaxis, yaxis)
        _annotation_lines(spec, annotations)
        spec["series"] = series
        return _render(E.build_chart(spec), opts)
    if forecast_from is not None or annotations:
        warnings.warn("forecast_from and annotations are not drawn on dual-axis charts.",
                      MCMStyleWarning, stacklevel=2)
    for se, c in zip(series, cols):
        se["axis"] = "right" if c in right else "left"
    spec.update(series=series, x_title=(xaxis or {}).get("name"),
                y_title=(yaxis or {}).get("name"), y2_title=yaxis2.get("name"),
                y_range=(yaxis or {}).get("range"), y2_range=yaxis2.get("range"))
    return _render(E.build_dual(spec), opts)


# ---------------------------------------------------------------------------
# Candlesticks
# ---------------------------------------------------------------------------

def _ohlc_cols(df, given: dict) -> dict:
    lower = {str(c).lower(): c for c in df.columns}
    out = {}
    for k in ("open", "high", "low", "close"):
        col = given.get(k) or lower.get(k)
        if col is None or col not in df.columns:
            raise ValueError(f"no {k!r} column: pass {k}=<column name>. Available: {list(df.columns)}")
        out[k] = col
    return out


def mcm_ohlcplot(df, *, open=None, high=None, low=None, close=None, overlays=None,
                 yaxis=None, xaxis=None, colors=None, annotations=None, **opts):
    """Candlestick chart in the MCM house style.

    Up candles are green and down candles red: the one exception to the series
    palette. Bars are evenly spaced, so weekends and holidays leave no gaps.

    Args:
        df: DataFrame with a DatetimeIndex and open/high/low/close columns
            (found case-insensitively, or named with open=, high=, low=, close=).
        overlays: list (or dict {display: column}) of columns drawn as lines
            over the candles, e.g. moving averages.
        yaxis: dict with optional keys range, name.
        xaxis: dict with optional keys range (two dates), name.
        colors: colours for the overlays. Default starts at c1.
        annotations: dict with hline / vline, as in mcm_plot.
        **opts: shared options, see the pxts.mcm module docstring.
    """
    validate_ts(df)
    spec = _base_spec(opts, df)
    df, _ = _slice(df, xaxis)
    k = _ohlc_cols(df, dict(open=open, high=high, low=low, close=close))
    df = df.dropna(subset=list(k.values()))
    if isinstance(overlays, dict):
        over_names, overlays = {v: n for n, v in overlays.items()}, list(overlays.values())
    else:
        over_names, overlays = {}, list(overlays or [])
    days = E.index_days(df.index)
    n = len(days)
    pos = list(range(n))
    tip = E.date_tip_format(days)
    at = lambda d: float(np.interp(d, days, pos))      # a date's place on the evenly spaced axis
    spec["x_cats"] = [E.format_date(d, tip) for d in days]
    spec["recessions"] = [(at(a), at(b)) for a, b in spec["recessions"]]
    _axis_opts(spec, xaxis, yaxis)
    _annotation_lines(spec, annotations)
    spec["vlines"] = [at(v) for v in spec.get("vlines", [])]
    # date ticks on an evenly spaced axis: each tick sits on the first bar on or after its date
    W = MCM_CANVAS[spec["size"]][0]
    t_days, t_labels = E.date_ticks(days[0], days[-1], max(2, int((W - 60) / 55)))
    ticks = {}
    for d, lab in zip(t_days, t_labels):
        i = next((j for j, v in enumerate(days) if v >= d), None)
        if i is not None:
            ticks.setdefault(i, lab)
    spec["x_ticks"], spec["x_tick_labels"] = list(ticks), list(ticks.values())
    o, h, l, c = (df[k[key]].to_numpy(dtype=float) for key in ("open", "high", "low", "close"))
    pal = _palette(overlays, colors)
    spec["series"] = [{"type": "candle", "label": "", "pts": list(zip(pos, o, h, l, c))}] + [
        {"label": over_names.get(col, col), "color": pal[i], "pts": _pts(pos, df[col])}
        for i, col in enumerate(overlays)]
    return _render(E.build_chart(spec), opts)


# ---------------------------------------------------------------------------
# Columns and horizontal bars
# ---------------------------------------------------------------------------

def mcm_barplot(df, *, cols=None, stacked=False, horizontal=False, total=None, sort=None,
                value_labels=False, yaxis=None, xaxis=None, colors=None, forecast_from=None, **opts):
    """Column chart, or horizontal bars with horizontal=True, in the MCM house style.

    Columns (default): the index runs along the x-axis, as dates (DatetimeIndex)
    or categories (any other index). Horizontal bars: one row per index label,
    top to bottom; use them when category names are long.

    Args:
        df: DataFrame (or Series); each column is a series.
        cols: list (or dict {display: column}) of columns. Default: all.
        stacked: stack the series; positive and negative values stack separately.
            Stacked columns are named by end labels in the right margin.
        horizontal: draw horizontal bars instead of columns.
        total: True, or a column name. Stacked columns: a black line with the
            total. Stacked horizontal bars: a black dot marking the net value.
            True sums the plotted columns.
        sort: horizontal bars only. True (default) sorts by the total (stacked)
            or the first series, largest first; False keeps the index order.
        value_labels: horizontal bars only: print each value at the end of its bar.
        yaxis: dict with optional keys range, name, zero (columns only).
        xaxis: dict with optional key name; range (two dates) for date columns.
        colors: list or dict; related series may share a family (blues c1/c5/c7).
        forecast_from: date (columns on a DatetimeIndex): later columns at 50% opacity.
        **opts: shared options, see the pxts.mcm module docstring.
    """
    spec = _base_spec(opts, opts.pop("_data", df))
    if isinstance(df, pd.Series):
        df = df.to_frame(df.name or "Value")
    names = {}
    if isinstance(cols, dict):
        names, cols = {v: n for n, v in cols.items()}, list(cols.values())
    cols = list(cols) if cols is not None else [c for c in df.columns if c != total]
    missing = [c for c in cols + ([total] if isinstance(total, str) else []) if c not in df.columns]
    if missing:
        raise ValueError(f"Column(s) {missing!r} not in DataFrame. Available: {list(df.columns)}")
    is_date = isinstance(df.index, pd.DatetimeIndex)
    if is_date and not horizontal:
        df, xr = _slice(df, xaxis)
    else:
        xr = {}
    total_vals, total_name = None, "Total"
    if total is True:
        total_vals = df[cols].sum(axis=1)
    elif isinstance(total, str):
        total_vals, total_name = df[total], total
    pal = _palette(cols, colors)
    spec.update(xr)

    if horizontal:
        if sort is None or sort is True:
            key = total_vals if total_vals is not None else (df[cols].sum(axis=1) if stacked else df[cols[0]])
            order = key.sort_values(ascending=False).index
            df = df.loc[order]
            total_vals = total_vals.loc[order] if total_vals is not None else None
        cats = [E.format_date(E.to_days(i), "%-d-%b-%y") if is_date else str(i) for i in df.index]
        series = [{"label": names.get(c, c), "color": pal[i], "vals": [float(v) for v in df[c]]}
                  for i, c in enumerate(cols)]
        if total_vals is not None:
            series.append({"label": "Net" if total is True else total_name, "type": "dot",
                           "color": MCM_COLORS[2], "vals": [float(v) for v in total_vals]})
        spec.update(cats=cats, series=series, stacked=stacked, value_labels=value_labels,
                    val_fmt=opts.get("yfmt"), x_title=(xaxis or {}).get("name"))
        return _render(E.build_barh(spec), opts)

    if is_date:
        x = E.index_days(df.index)
        spec["x_date"] = True
    else:
        x = list(range(len(df)))
        spec["x_cats"] = [str(i) for i in df.index]
        if opts.get("last_values") is None:
            spec["last_values"] = False
    _axis_opts(spec, xaxis, yaxis)
    if spec["y_zero"] is None:
        spec["y_zero"] = True
    ff = _snap(x, forecast_from) if is_date else None
    series = [{"label": names.get(c, c), "short": names.get(c, c), "type": "column", "color": pal[i],
               "stack": "s" if stacked else None, "pts": _pts(x, df[c]), "forecast_from": ff}
              for i, c in enumerate(cols)]
    if total_vals is not None:
        series.append({"label": total_name, "type": "line", "color": MCM_COLORS[2],
                       "pts": _pts(x, total_vals), "forecast_from": ff})
    spec["series"] = series
    return _render(E.build_chart(spec), opts)


def mcm_pieplot(shares, **kwargs):
    """Pie and donut charts are not used in the house style: this draws the alternative.

    Shares of one total at one date become horizontal bars sorted from largest
    to smallest, with each share printed at the end of its bar.

    Args:
        shares: Series or dict {category: share}.
        **kwargs: forwarded to mcm_barplot.
    """
    warnings.warn("pie and donut charts are not used in the house style; drawing sorted "
                  "horizontal bars instead.", MCMStyleWarning, stacklevel=2)
    s = pd.Series(shares, dtype=float)
    notes = kwargs.pop("notes", None)
    notes = [notes] if isinstance(notes, str) else list(notes or [])
    kwargs.setdefault("yfmt", ".0f")
    return mcm_barplot(s.to_frame(s.name or "Share"), horizontal=True, sort=True, value_labels=True,
                       notes=notes + [_PIE_NOTE], _data=shares, **kwargs)


# ---------------------------------------------------------------------------
# Areas
# ---------------------------------------------------------------------------

def mcm_areaplot(df, *, cols=None, stacked=True, opacity=None, yaxis=None, xaxis=None,
                 colors=None, forecast_from=None, **opts):
    """Area chart in the MCM house style.

    Stacked areas (default) are named by end labels in the right margin.
    Overlapping areas (stacked=False) use a translucent fill with a solid edge
    in the exact series colour, so both stay readable where they cross.

    Args:
        df: DataFrame with a DatetimeIndex.
        cols: list (or dict {display: column}) of columns. Default: all.
        stacked: stack the series (default) or overlay them.
        opacity: fill opacity. Default 1 stacked, 0.4 overlapping.
        yaxis: dict with optional keys range, name, zero.
        xaxis: dict with optional keys range (two dates), name.
        colors: list or dict; components of one aggregate may share a family.
        forecast_from: date: later values at half opacity.
        **opts: shared options, see the pxts.mcm module docstring.
    """
    validate_ts(df)
    names = {}
    if isinstance(cols, dict):
        names, cols = {v: n for n, v in cols.items()}, list(cols.values())
    cols = list(cols) if cols is not None else list(df.columns)
    spec = _base_spec(opts, df)
    df, xr = _slice(df, xaxis)
    x = E.index_days(df.index)
    spec.update(xr, x_date=True)
    _axis_opts(spec, xaxis, yaxis)
    if not stacked and spec["end_labels"] is None:
        spec["end_labels"] = True
    pal = _palette(cols, colors)
    op = opacity if opacity is not None else (1.0 if stacked else 0.4)
    spec["series"] = [{"label": names.get(c, c), "short": names.get(c, c), "type": "area",
                       "color": pal[i], "stack": "s" if stacked else None, "opacity": op,
                       "pts": _pts(x, df[c]), "forecast_from": _snap(x, forecast_from)}
                      for i, c in enumerate(cols)]
    return _render(E.build_chart(spec), opts)


# ---------------------------------------------------------------------------
# Scatter
# ---------------------------------------------------------------------------

def mcm_scatterplot(df, x, y, *, group=None, label=None, fit=True, xaxis=None, yaxis=None,
                    colors=None, **opts):
    """Scatter chart in the MCM house style.

    A least-squares line is drawn per group, and each group is named in the
    right margin where its line ends. Axis titles carry the units.

    Args:
        df: DataFrame, one row per point.
        x, y: column names.
        group: column whose values split the points into coloured groups.
        label: column naming each point in the tooltip. Default: the index.
        fit: draw the least-squares line per group.
        xaxis, yaxis: dicts with optional keys name (axis title), fmt (tick format).
        colors: list, or dict {group: colour}.
        **opts: shared options, see the pxts.mcm module docstring.
    """
    xaxis, yaxis = xaxis or {}, yaxis or {}
    spec = _base_spec(opts, df)
    data = df.dropna(subset=[x, y])
    point_names = data[label] if label else pd.Series(data.index, index=data.index)
    groups = list(dict.fromkeys(data[group])) if group else [None]
    pal = _palette(groups, colors)
    series = []
    for i, g in enumerate(groups):
        m = data[group] == g if group else pd.Series(True, index=data.index)
        series.append({"label": str(g) if group else "", "color": pal[i],
                       "pts": [(float(a), float(b), n) for a, b, n in
                               zip(data.loc[m, x], data.loc[m, y], point_names[m])]})
    spec.update(series=series, fit=fit, x_title=xaxis.get("name", x), y_title=yaxis.get("name", y),
                x_fmt=xaxis.get("fmt"), y_fmt=yaxis.get("fmt"))
    return _render(E.build_scatter(spec), opts)


# ---------------------------------------------------------------------------
# Stacked panels
# ---------------------------------------------------------------------------

def mcm_panelplot(panels, *, forecast_from=None, **opts):
    """Stacked panels sharing one x-axis, in the MCM house style (default size 'tall').

    Each panel has its own y-scale and an optional bold centred title; the
    x-axis is drawn on the bottom panel only. This is not a dual axis.

    Args:
        panels: list of dicts, top to bottom, each with:
            df      DataFrame with a DatetimeIndex (required)
            kind    'line' (default), 'column' or 'area'
            cols    list or dict {display: column}. Default: all columns.
            title   panel title, e.g. 'Slope (10y less 2y), pp'
            weight  relative height (default 1)
            stacked stack columns / areas
            zero    include zero in the y-axis
            range   (lo, hi) for the y-axis
            yfmt    value format for this panel
            colors  colours for this panel. By default the palette runs on
                    across panels, so no colour means two things in one chart.
        forecast_from: date applied to every panel.
        **opts: shared options, see the pxts.mcm module docstring.
    """
    if not panels:
        raise ValueError("panels must be a non-empty list of dicts")
    spec = {**_base_spec(opts, default_size="tall"), "x_date": True, "panels": []}
    used = 0
    for p in panels:
        df = p["df"]
        validate_ts(df)
        kind = p.get("kind", "line")
        if kind not in ("line", "column", "area"):
            raise ValueError(f"panel kind must be 'line', 'column' or 'area', got {kind!r}")
        cols, names = p.get("cols"), {}
        if isinstance(cols, dict):
            names, cols = {v: n for n, v in cols.items()}, list(cols.values())
        cols = list(cols) if cols is not None else list(df.columns)
        x = E.index_days(df.index)
        pal = _palette(cols, p.get("colors"), start=0 if p.get("colors") else used)
        used += len(cols)
        rng = p.get("range")
        spec["panels"].append({
            "title": p.get("title"), "weight": p.get("weight", 1), "y_fmt": p.get("yfmt"),
            "y_zero": p.get("zero", kind != "line"), "y_min": rng[0] if rng else None,
            "y_max": rng[1] if rng else None,
            "series": [{"label": names.get(c, c), "short": names.get(c, c), "type": kind,
                        "color": pal[i], "stack": "s" if p.get("stacked") and kind != "line" else None,
                        "pts": _pts(x, df[c]), "forecast_from": _snap(x, forecast_from)}
                       for i, c in enumerate(cols)]})
    return _render(E.build_chart(spec), opts)
