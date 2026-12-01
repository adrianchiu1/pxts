"""plotly renderer for mcm_* charts: draws a resolved Plan, makes no layout decisions.

The figure is the fixed design canvas scaled by `scale`, with zero margins, so
paper coordinates are canvas pixels. Zoom and pan are on: axis ticks are
plotly's own, and chrome tied to the data (direct labels, latest values,
truncation markers) is anchored in data coordinates so it follows. Titles,
footer and a fallback legend stay put; double-click restores the house view.
"""
from __future__ import annotations

from html import escape

from pxts.mcm._engine import INK, TICK_W, Circle, Line, Plan, Poly, Rect, Text, from_days
from pxts.theme import (
    MCM_CHART_BG, MCM_FONT_FAMILY, MCM_RECESSION_COLOR, MCM_TOOLTIP_BG, MCM_TOOLTIP_INK,
)

_DAY_MS = 86_400_000


def _rgba(color, alpha):
    c = color.lstrip("#")
    return f"rgba({int(c[0:2], 16)},{int(c[2:4], 16)},{int(c[4:6], 16)},{alpha:g})"


def render(plan: Plan, scale: float = 1.5):
    """Draw a Plan as a plotly Figure of plan.W x plan.H design px, scaled by `scale`."""
    import plotly.graph_objects as go

    k, W, H = scale, plan.W, plan.H
    fig = go.Figure()

    # x and (for horizontal bars) y positions: dates, category names or plain numbers
    if plan.x_date:
        X = lambda vals: [from_days(v).isoformat() for v in vals]
        x_unit = _DAY_MS
    elif plan.x_cats:
        X = lambda vals: [plan.x_cats[int(v)] if float(v).is_integer() else v for v in vals]
        x_unit = 1
    else:
        X = lambda vals: list(vals)
        x_unit = 1
    Y = (lambda vals: [plan.y_cats[int(v)] for v in vals]) if plan.y_cats else (lambda vals: list(vals))

    def hover_args(it):
        if not it.hover:
            return dict(hoverinfo="skip")
        if it.names:
            return dict(text=it.names, customdata=it.hover,
                        hovertemplate="<b>%{text}</b><br>%{customdata}<extra></extra>")
        return dict(customdata=it.hover, hovertemplate="%{customdata}<extra></extra>")

    def carrier(it, yref):
        """Invisible markers carrying the tooltip rows, for marks whose geometry cannot."""
        keep = [i for i, h in enumerate(it.hover) if h is not None]
        fig.add_trace(go.Scatter(
            x=X([it.x[i] for i in keep]), y=[it.y[i] for i in keep], mode="markers",
            marker=dict(color=it.color, size=1, opacity=0), name=it.name, yaxis=yref,
            customdata=[it.hover[i] for i in keep], hovertemplate="%{customdata}<extra></extra>"))

    shapes, annotations = [], []
    layout = dict(
        width=W * k, height=H * k, margin=dict(l=0, r=0, t=0, b=0, pad=0),
        template=go.layout.Template(), paper_bgcolor=MCM_CHART_BG, plot_bgcolor=MCM_CHART_BG,
        showlegend=False, dragmode="zoom", barmode="overlay",
        font=dict(family=MCM_FONT_FAMILY, size=12 * k, color=INK),
        hovermode={"x": "x unified", "y": "y unified"}.get(plan.hover, "closest"),
        hoversubplots="axis",
        hoverlabel=dict(bgcolor=MCM_TOOLTIP_BG, bordercolor=MCM_TOOLTIP_BG,
                        font=dict(family="ui-monospace, Menlo, Consolas, monospace", size=12 * k,
                                  color=MCM_TOOLTIP_INK)),
    )
    tick = dict(ticks="outside", ticklen=5 * k, tickwidth=TICK_W * k, tickcolor=INK,
                tickfont=dict(family=MCM_FONT_FAMILY, size=12 * k, color=INK))
    bare = dict(showgrid=False, zeroline=False, showline=False, fixedrange=False, automargin=False)
    minor_style = dict(ticks="outside", ticklen=3 * k, tickwidth=TICK_W * k, tickcolor=INK, showgrid=False)

    def ticks(vals, labels, minor_vals=()):
        """The engine's ticks, in a form that keeps working when zoomed or panned.

        Evenly stepped plain numbers are continued at the same step well beyond the
        house view, with the engine's own number format; anything else stays as given.
        """
        vals, labels, minor_vals = list(vals), list(labels), list(minor_vals)
        try:
            plain = len(vals) > 1 and all(abs(float(l) - v) < 1e-9 for v, l in zip(vals, labels))
        except (TypeError, ValueError):
            plain = False
        if plain:
            step, n = vals[1] - vals[0], len(vals)
            dec = max(len(l.partition(".")[2]) for l in labels)
            vals = [round(vals[0] + i * step, 10) for i in range(-3 * n, 4 * n)]
            labels = ["0" if abs(v) < 1e-9 else f"{v:.{dec}f}" for v in vals]
            if minor_vals:
                minor_vals = [v + step / 2 for v in vals]
        out = dict(tickmode="array", tickvals=vals, ticktext=labels)
        if minor_vals:
            out["minor"] = dict(tickmode="array", tickvals=minor_vals, **minor_style)
        return out

    date_ticks = dict(tickmode="auto", tickformatstops=[
        dict(dtickrange=[None, "M1"], value="%-d-%b-%y"),
        dict(dtickrange=["M1", "M11"], value="%b-%y"),
        dict(dtickrange=["M12", None], value="%Y")])

    for i, pp in enumerate(plan.panels):
        yref = "y" if i == 0 else f"y{i + 1}"          # a right-hand axis (single panel only) is y2
        yax = "yaxis" if yref == "y" else "yaxis" + yref[1:]
        domain = [1 - pp.bot / H, 1 - pp.top / H]
        layout[yax] = dict(domain=domain, range=list(pp.ylim), anchor="x", **bare)
        if plan.y_cats:
            layout[yax].update(type="category", categoryorder="array", categoryarray=plan.y_cats,
                               showticklabels=False, ticks="")
        elif pp.show_y:
            layout[yax].update(**ticks(pp.yticks, pp.ylabels, pp.yminor), **tick)
        yref2 = None
        if pp.ylim2 is not None:
            yref2 = "y2"
            layout["yaxis2"] = dict(domain=domain, range=list(pp.ylim2), anchor="x", overlaying="y",
                                    side="right", **ticks(pp.yticks2, pp.ylabels2, pp.yminor2),
                                    **bare, **tick)
        if pp.xticks:
            xa = dict(domain=[pp.L / W, pp.R / W], anchor=yref,
                      showspikes=plan.hover == "x", spikemode="across", spikesnap="hovered data",
                      spikecolor="rgba(0,0,0,0.6)", spikethickness=TICK_W * k, spikedash="solid",
                      ticklabelstandoff=round(-4 * k),      # label baseline 16 px below the plot, as designed
                      **bare, **tick)
            if plan.x_date:
                xa.update(type="date", range=X(pp.xlim), hoverformat=plan.x_tip,
                          nticks=len(pp.xticks) + 2, **date_ticks)
            elif plan.x_cats:
                xa.update(type="category", categoryorder="array", categoryarray=plan.x_cats,
                          range=list(pp.xlim), tickmode="array", tickvals=pp.xticks, ticktext=pp.xlabels)
            else:
                xa.update(range=list(pp.xlim), **ticks(pp.xticks, pp.xlabels, pp.xminor))
            layout["xaxis"] = xa

        for it in pp.items:
            ya = yref2 if it.axis == "right" and yref2 else yref
            dash = ",".join(f"{d * k:g}px" for d in it.dash) if it.dash else "solid"
            line = dict(color=it.color if isinstance(it.color, str) else INK, width=it.width * k, dash=dash)
            if it.kind == "span":
                shapes.append(dict(type="rect", xref="x", yref="paper", x0=X(it.x)[0], x1=X(it.x)[1],
                                   y0=domain[0], y1=domain[1], fillcolor=MCM_RECESSION_COLOR, opacity=0.5,
                                   line_width=0, layer="below"))
            elif it.kind == "hline":
                fig.add_trace(go.Scatter(x=X(pp.xlim), y=[it.y[0]] * 2, mode="lines", line=line,
                                         yaxis=ya, hoverinfo="skip"))
            elif it.kind == "vline":
                if plan.y_cats:                # a category axis has no numeric extent to draw a trace over
                    shapes.append(dict(type="line", xref="x", yref="paper", x0=it.x[0], x1=it.x[0],
                                       y0=domain[0], y1=domain[1], line=line, layer="above"))
                else:
                    fig.add_trace(go.Scatter(x=X(it.x) * 2, y=list(pp.ylim), mode="lines", line=line,
                                             yaxis=ya, hoverinfo="skip"))
            elif it.kind == "line":
                partial = bool(it.hover) and any(h is None for h in it.hover)
                fig.add_trace(go.Scatter(
                    x=X(it.x), y=it.y, mode="lines", line=dict(shape="linear", **line), name=it.name,
                    yaxis=ya, **(dict(hoverinfo="skip") if partial else hover_args(it))))
                if partial:
                    carrier(it, ya)
            elif it.kind == "area":
                fig.add_trace(go.Scatter(
                    x=X(list(it.x) + list(it.x)[::-1]), y=list(it.y) + list(it.y0)[::-1], mode="lines",
                    fill="toself", fillcolor=_rgba(it.color, it.alpha), line=dict(width=0),
                    yaxis=ya, hoverinfo="skip"))
                if it.hover:
                    carrier(it, ya)
            elif it.kind == "bars":
                size = [b - a for a, b in zip(it.y0, it.y)]
                common = dict(base=it.y0, marker=dict(color=it.color, opacity=it.alpha, line_width=0),
                              name=it.name, yaxis=ya, **hover_args(it))
                if it.orient == "h":
                    fig.add_trace(go.Bar(y=Y(it.x), x=size, orientation="h", width=it.width,
                                         offset=it.off - it.width / 2, **common))
                else:
                    fig.add_trace(go.Bar(x=X(it.x), y=size, width=it.width * x_unit,
                                         offset=(it.off - it.width / 2) * x_unit, **common))
            elif it.kind == "wicks":
                cols = it.color if isinstance(it.color, list) else [it.color] * len(it.x)
                for c in dict.fromkeys(cols):
                    xs, ys = [], []
                    for x, lo, hi, col in zip(X(it.x), it.y0, it.y, cols):
                        if col == c:
                            xs += [x, x, None]
                            ys += [lo, hi, None]
                    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=c, width=it.width * k),
                                             yaxis=ya, hoverinfo="skip"))
            elif it.kind == "dots":
                fig.add_trace(go.Scatter(
                    x=it.x, y=Y(it.y), mode="markers", name=it.name, yaxis=ya,
                    marker=dict(color=it.color, size=2 * it.r * k, opacity=1,
                                line=dict(color=it.edge or it.color, width=0.75 * k)), **hover_args(it)))

    # chrome: canvas px -> paper coordinates (y flipped)
    px, py = (lambda x: x / W), (lambda y: 1 - y / H)

    def data_xy(i):
        """Canvas px -> data coordinates of panel i, and that panel's y-axis reference."""
        pp = plan.panels[i]
        fx = lambda x: pp.xlim[0] + (x - pp.L) / (pp.R - pp.L) * (pp.xlim[1] - pp.xlim[0])
        fy = lambda y: pp.ylim[0] + (pp.bot - y) / (pp.bot - pp.top) * (pp.ylim[1] - pp.ylim[0])
        return fx, fy, "y" if i == 0 else f"y{i + 1}"
    xanchor = {"start": "left", "middle": "center", "end": "right"}
    for p in plan.prims:
        if isinstance(p, Text):
            text = escape(p.s, quote=False)
            mid = 0.35 * p.size                # centre of the line box sits this far above the baseline
            ann = dict(text=f"<b>{text}</b>" if p.bold else text, xref="paper", yref="paper",
                       showarrow=False, borderpad=0,
                       font=dict(family=MCM_FONT_FAMILY, size=p.size * k, color=p.color))
            if p.rotate:
                ann.update(x=px(p.x - mid), y=py(p.y), xanchor="center", yanchor="middle", textangle=-90)
            else:
                ann.update(x=px(p.x), y=py(p.y - mid), xanchor=xanchor[p.anchor], yanchor="middle")
            if p.tie:                          # anchored to the data, so it follows a zoom or pan
                fx, fy, yref = data_xy(p.panel)
                ann.update(yref=yref, y=fy(p.y - mid))
                if p.tie == "xy":
                    ann.update(xref="x", x=X([fx(p.x)])[0])
            annotations.append(ann)
        elif isinstance(p, Line):
            shapes.append(dict(type="line", xref="paper", yref="paper", x0=px(p.x1), x1=px(p.x2),
                               y0=py(p.y1), y1=py(p.y2), line=dict(color=p.color, width=p.width * k)))
        elif isinstance(p, Rect):
            shapes.append(dict(type="rect", xref="paper", yref="paper", x0=px(p.x), x1=px(p.x + p.w),
                               y0=py(p.y + p.h), y1=py(p.y), fillcolor=p.color, line_width=0))
        elif isinstance(p, Circle):
            shapes.append(dict(type="circle", xref="paper", yref="paper", x0=px(p.x - p.r), x1=px(p.x + p.r),
                               y0=py(p.y + p.r), y1=py(p.y - p.r), fillcolor=p.color, line_width=0))
        elif isinstance(p, Poly) and p.tie:    # truncation marker: follows its observation's x
            fx, _, _ = data_xy(p.panel)
            ax_, ay_ = p.pts[-1]
            path = "M" + " L".join(f"{(x - ax_) * k:g},{(ay_ - y) * k:g}" for x, y in p.pts) + " Z"
            shapes.append(dict(type="path", xref="x", yref="paper", xsizemode="pixel", ysizemode="pixel",
                               xanchor=X([fx(ax_)])[0], yanchor=py(ay_), path=path, fillcolor=p.color,
                               line_width=0))
        elif isinstance(p, Poly):
            path = "M" + " L".join(f"{px(x)},{py(y)}" for x, y in p.pts) + " Z"
            shapes.append(dict(type="path", xref="paper", yref="paper", path=path, fillcolor=p.color,
                               line_width=0))
    fig.update_layout(shapes=shapes, annotations=annotations, **layout)
    return fig
