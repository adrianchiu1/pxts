"""matplotlib renderer for mcm_* charts: draws a resolved Plan, makes no layout decisions."""
from __future__ import annotations

from functools import lru_cache

from pxts.mcm._engine import INK, TICK_W, Circle, Line, Plan, Poly, Rect, Text
from pxts.theme import MCM_CHART_BG, MCM_FONT_FAMILY, MCM_RECESSION_COLOR

PT = 0.75       # canvas px (96 per inch) to points (72 per inch)


@lru_cache(maxsize=1)
def _font_family() -> str:
    """First installed family of the house chain (Arial, then its metric-compatible stand-ins)."""
    from matplotlib import font_manager
    have = {f.name for f in font_manager.fontManager.ttflist}
    chain = [f.strip().strip('"') for f in MCM_FONT_FAMILY.split(",")]
    return next((f for f in chain if f in have), "sans-serif")


def _style_axis(ax, side, ticks, labels, minor, family):
    axis = ax.yaxis if side in ("left", "right") else ax.xaxis
    axis.set_ticks(ticks)
    axis.set_ticklabels(labels, fontfamily=family)
    axis.set_ticks(minor, minor=True)
    which = "y" if side in ("left", "right") else "x"
    opts = dict(axis=which, direction="out", color=INK, labelcolor=INK, width=TICK_W * PT,
                **{side: True, "label" + side: True})
    ax.tick_params(which="major", length=5 * PT, labelsize=12 * PT,
                   pad=(3 if which == "y" else 2.5) * PT, **opts)
    ax.tick_params(which="minor", length=3 * PT, **opts)


def _bare_axes(fig, pp, plan, zorder):
    ax = fig.add_axes([pp.L / plan.W, 1 - pp.bot / plan.H, (pp.R - pp.L) / plan.W, (pp.bot - pp.top) / plan.H],
                      zorder=zorder)
    ax.set_facecolor("none")
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(which="both", left=False, right=False, bottom=False, top=False,
                   labelleft=False, labelright=False, labelbottom=False, labeltop=False)
    ax.set_xlim(*pp.xlim)
    ax.margins(0)
    return ax


def _draw_item(ax, it, z):
    from matplotlib.colors import to_rgba
    lw = it.width * PT
    dashes = dict(dashes=[d * PT for d in it.dash], dash_capstyle="butt") if it.dash else {}
    if it.kind == "span":
        ax.axvspan(it.x[0], it.x[1], facecolor=MCM_RECESSION_COLOR, alpha=0.5, linewidth=0, zorder=0)
    elif it.kind == "hline":
        ax.axhline(it.y[0], color=it.color, linewidth=lw, zorder=z, **dashes)
    elif it.kind == "vline":
        ax.axvline(it.x[0], color=it.color, linewidth=lw, zorder=z, **dashes)
    elif it.kind == "line":
        ax.plot(it.x, it.y, color=it.color, linewidth=lw, zorder=z, solid_joinstyle="round",
                solid_capstyle="round", label=it.name or "_nolegend_", **dashes)
    elif it.kind == "area":
        ax.fill_between(it.x, it.y0, it.y, facecolor=it.color, alpha=it.alpha, linewidth=0, zorder=z)
    elif it.kind == "bars":
        n = len(it.x)
        cols = it.color if isinstance(it.color, list) else [it.color] * n
        alphas = it.alpha if isinstance(it.alpha, list) else [it.alpha] * n
        rgba = [to_rgba(c, a) for c, a in zip(cols, alphas)]
        pos = [x + it.off for x in it.x]
        size = [b - a for a, b in zip(it.y0, it.y)]
        if it.orient == "h":
            ax.barh(pos, size, left=it.y0, height=it.width, color=rgba, linewidth=0, zorder=z)
        else:
            ax.bar(pos, size, bottom=it.y0, width=it.width, color=rgba, linewidth=0, zorder=z)
    elif it.kind == "wicks":
        ax.vlines(it.x, it.y0, it.y, colors=it.color, linewidth=lw, zorder=z)
    elif it.kind == "dots":
        ax.scatter(it.x, it.y, s=(2 * it.r * PT) ** 2, c=it.color, edgecolors=it.edge or "none",
                   linewidths=0.75 * PT, zorder=z, clip_on=False)


def render(plan: Plan, scale: float = 1.5):
    """Draw a Plan as a matplotlib Figure at the design size (inches), `scale` x 96 dpi."""
    import matplotlib as mpl
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle as MCircle, Polygon, Rectangle

    family = _font_family()
    with mpl.rc_context({"lines.scale_dashes": False}):
        fig = plt.figure(figsize=(plan.W / 96, plan.H / 96), dpi=96 * scale, facecolor=MCM_CHART_BG)
        for i, pp in enumerate(plan.panels):
            ax = _bare_axes(fig, pp, plan, zorder=1 + i)
            ax.set_ylim(*pp.ylim)
            if pp.show_y:
                _style_axis(ax, "left", pp.yticks, pp.ylabels, pp.yminor, family)
            if pp.xticks:
                _style_axis(ax, "bottom", pp.xticks, pp.xlabels, pp.xminor, family)
            ax2 = None
            if pp.ylim2 is not None:
                ax2 = _bare_axes(fig, pp, plan, zorder=1 + i)
                ax2.set_ylim(*pp.ylim2)
                _style_axis(ax2, "right", pp.yticks2, pp.ylabels2, pp.yminor2, family)
            for z, it in enumerate(pp.items):
                _draw_item(ax2 if it.axis == "right" and ax2 is not None else ax, it, z + 1)
            for a in (ax, ax2):
                if a is not None:              # drawing must not move the fixed, pre-computed domains
                    a.set_xlim(*pp.xlim)
                    a.set_ylim(*(pp.ylim2 if a is ax2 else pp.ylim))

        # chrome in canvas px: an overlay spanning the whole figure, y running downwards
        ov = fig.add_axes([0, 0, 1, 1], zorder=100)
        ov.set_xlim(0, plan.W)
        ov.set_ylim(plan.H, 0)
        ov.axis("off")
        ha = {"start": "left", "middle": "center", "end": "right"}
        for p in plan.prims:
            if isinstance(p, Text):
                ov.text(p.x, p.y, p.s, fontsize=p.size * PT, fontfamily=family,
                        fontweight="bold" if p.bold else "normal", color=p.color, ha=ha[p.anchor],
                        va="baseline", rotation=90 if p.rotate else 0, rotation_mode="anchor")
            elif isinstance(p, Line):
                ov.plot([p.x1, p.x2], [p.y1, p.y2], color=p.color, linewidth=p.width * PT,
                        solid_capstyle="butt")
            elif isinstance(p, Rect):
                ov.add_patch(Rectangle((p.x, p.y), p.w, p.h, facecolor=p.color, linewidth=0))
            elif isinstance(p, Circle):
                ov.add_patch(MCircle((p.x, p.y), p.r, facecolor=p.color, linewidth=0))
            elif isinstance(p, Poly):
                ov.add_patch(Polygon(p.pts, closed=True, facecolor=p.color, linewidth=0))
    return fig
