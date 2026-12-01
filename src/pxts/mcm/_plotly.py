"""plotly renderer for mcm_* charts: draws a resolved Plan, makes no layout decisions.

The figure is the fixed design canvas scaled by `scale`, with zero margins, so
paper coordinates are canvas pixels. Axis ranges are fixed (hover only, as in
the house engine): direct labels and legends are placed for these ranges.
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
        showlegend=False, dragmode=False, barmode="overlay",
        font=dict(family=MCM_FONT_FAMILY, size=12 * k, color=INK),
        hovermode={"x": "x unified", "y": "y unified"}.get(plan.hover, "closest"),
        hoversubplots="axis",
        hoverlabel=dict(bgcolor=MCM_TOOLTIP_BG, bordercolor=MCM_TOOLTIP_BG,
                        font=dict(family="ui-monospace, Menlo, Consolas, monospace", size=12 * k,
                                  color=MCM_TOOLTIP_INK)),
    )
    tick = dict(ticks="outside", ticklen=5 * k, tickwidth=TICK_W * k, tickcolor=INK,
                tickfont=dict(family=MCM_FONT_FAMILY, size=12 * k, color=INK), tickmode="array")
    bare = dict(showgrid=False, zeroline=False, showline=False, fixedrange=True, automargin=False)
    minor = lambda vals: dict(tickmode="array", tickvals=vals, ticks="outside", ticklen=3 * k,
                              tickwidth=TICK_W * k, tickcolor=INK, showgrid=False)

    for i, pp in enumerate(plan.panels):
        yref = "y" if i == 0 else f"y{i + 1}"          # a right-hand axis (single panel only) is y2
        yax = "yaxis" if yref == "y" else "yaxis" + yref[1:]
        domain = [1 - pp.bot / H, 1 - pp.top / H]
        layout[yax] = dict(domain=domain, range=list(pp.ylim), anchor="x", **bare)
        if plan.y_cats:
            layout[yax].update(type="category", categoryorder="array", categoryarray=plan.y_cats,
                               showticklabels=False, ticks="")
        elif pp.show_y:
            layout[yax].update(tickvals=pp.yticks, ticktext=pp.ylabels, minor=minor(pp.yminor), **tick)
        yref2 = None
        if pp.ylim2 is not None:
            yref2 = "y2"
            layout["yaxis2"] = dict(domain=domain, range=list(pp.ylim2), anchor="x", overlaying="y",
                                    side="right", tickvals=pp.yticks2, ticktext=pp.ylabels2,
                                    minor=minor(pp.yminor2), **bare, **tick)
        if pp.xticks:
            xa = dict(domain=[pp.L / W, pp.R / W], anchor=yref, tickvals=X(pp.xticks), ticktext=pp.xlabels,
                      showspikes=plan.hover == "x", spikemode="across", spikesnap="hovered data",
                      spikecolor="rgba(0,0,0,0.6)", spikethickness=TICK_W * k, spikedash="solid",
                      ticklabelstandoff=round(-4 * k),      # label baseline 16 px below the plot, as designed
                      **bare, **tick)
            if pp.xminor:
                xa["minor"] = minor(pp.xminor)
            if plan.x_date:
                xa.update(type="date", range=X(pp.xlim), hoverformat=plan.x_tip)
            elif plan.x_cats:
                xa.update(type="category", categoryorder="array", categoryarray=plan.x_cats,
                          range=list(pp.xlim), tickvals=pp.xticks)
            else:
                xa.update(range=list(pp.xlim))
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
                    x=it.x, y=Y(it.y), mode="markers", cliponaxis=False, name=it.name, yaxis=ya,
                    marker=dict(color=it.color, size=2 * it.r * k, opacity=1,
                                line=dict(color=it.edge or it.color, width=0.75 * k)), **hover_args(it)))

    # chrome: canvas px -> paper coordinates (y flipped)
    px, py = (lambda x: x / W), (lambda y: 1 - y / H)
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
        elif isinstance(p, Poly):
            path = "M" + " L".join(f"{px(x)},{py(y)}" for x, y in p.pts) + " Z"
            shapes.append(dict(type="path", xref="paper", yref="paper", path=path, fillcolor=p.color,
                               line_width=0))
    fig.update_layout(shapes=shapes, annotations=annotations, **layout)
    return fig
