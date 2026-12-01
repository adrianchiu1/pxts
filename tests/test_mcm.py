"""Tests for the mcm_* house-style charts (both backends share one layout engine)."""
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

from pxts import (MCM_COLORS, MCMStyleWarning, mcm_areaplot, mcm_barplot, mcm_ohlcplot,
                  mcm_panelplot, mcm_pieplot, mcm_plot, mcm_scatterplot)
from pxts.mcm import _engine as E

BACKENDS = ["matplotlib", "plotly"]


@pytest.fixture(autouse=True)
def _close_figs():
    yield
    plt.close("all")


@pytest.fixture
def ts():
    idx = pd.date_range("2018-01-01", periods=36, freq="QS")
    rng = np.random.default_rng(0)
    return pd.DataFrame({"A": 2 + rng.normal(size=36), "B": 1 + rng.normal(size=36)}, index=idx)


@pytest.fixture
def ohlc():
    idx = pd.bdate_range("2026-01-01", periods=60)
    rng = np.random.default_rng(1)
    close = 100 + np.cumsum(rng.normal(size=60))
    df = pd.DataFrame({"Open": close - 0.3, "Close": close}, index=idx)
    df["High"], df["Low"] = df.max(axis=1) + 0.5, df.min(axis=1) - 0.5
    return df


def _size(fig):
    if isinstance(fig, go.Figure):
        return round(fig.layout.width), round(fig.layout.height)
    return tuple(round(v) for v in fig.get_size_inches() * fig.dpi)


def _texts(fig):
    if isinstance(fig, go.Figure):
        return [a.text for a in fig.layout.annotations]
    return [t.get_text() for ax in fig.axes for t in ax.texts]


# ---------------------------------------------------------------------------
# Engine: values the specification fixes
# ---------------------------------------------------------------------------

def test_palette_matches_spec():
    assert MCM_COLORS == ["#0545B3", "#D73027", "#000000", "#FDAE61", "#74ADD1", "#F46D43",
                          "#ABD9E9", "#C2C9CB"]


@pytest.mark.parametrize("color,expected", [
    ("#0545B3", "#0545b3"), ("#FDAE61", "#c3864b"), ("#74ADD1", "#679aba"),
    ("#F46D43", "#f26c42"), ("#ABD9E9", "#799aa5"), ("#C2C9CB", "#909596")])
def test_label_colour_darkened_to_3_to_1(color, expected):
    assert E.label_color(color) == expected


def test_wrap_cuts_at_line_limit_with_ellipsis():
    lines = E.wrap("word " * 40, 20, 2)
    assert len(lines) == 2 and lines[1].endswith("…") and all(len(l) <= 20 for l in lines)


def test_signed_format_never_shows_negative_zero():
    assert E.make_fmt("+.1f")(-0.01) == "+0.0"
    assert E.make_fmt(".1f")(-0.01) == "0.0"


# ---------------------------------------------------------------------------
# Every chart form, both backends
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("backend", BACKENDS)
class TestCharts:
    def test_line_is_fixed_canvas_with_chrome_inside(self, ts, backend):
        fig = mcm_plot(ts, title={"main": "A leads B", "sub": "Growth, %"}, source=["BEA"],
                       notes="illustrative", backend=backend)
        assert _size(fig) == (720, 417)                  # 480 x 278 at 1.5x
        texts = _texts(fig)
        assert "A leads B" in texts and "Growth, %" in texts
        assert "Source: BEA; MCM calculations. Note: illustrative" in texts

    def test_direct_labels_not_legend(self, ts, backend):
        texts = _texts(mcm_plot(ts, backend=backend))
        assert any("A" in t for t in texts) and any("B" in t for t in texts)

    def test_scale_and_size(self, ts, backend):
        assert _size(mcm_plot(ts, size="narrow", scale=1, backend=backend)) == (371, 278)
        with pytest.raises(ValueError, match="scale"):
            mcm_plot(ts, scale=2, backend=backend)

    def test_dual_axis_labels_sides(self, ts, backend):
        fig = mcm_plot(ts, yaxis={"cols": ["A"]}, yaxis2={"cols": ["B"]}, backend=backend)
        joined = " ".join(_texts(fig))
        assert "A (LHS)" in joined and "B (RHS)" in joined

    def test_forecast_and_recession(self, ts, backend):
        fig = mcm_plot(ts, forecast_from="2026-01-01", recessions=[("2020-01-01", "2020-07-01")],
                       backend=backend)
        if backend == "plotly":
            assert any(t.line.dash not in (None, "solid") for t in fig.data if t.mode == "lines")
            assert any(s.fillcolor == "#CECEE8" and s.opacity == 0.5 for s in fig.layout.shapes)
        else:
            assert any(not l.is_dashed() is False for ax in fig.axes for l in ax.lines)

    def test_axis_truncation_adds_footer_note(self, ts, backend):
        ts = ts.copy()
        ts.iloc[10, 0] = 60
        assert any("axis truncated (60.00 in 3Q20)" in t for t in _texts(mcm_plot(ts, backend=backend)))
        assert not any("truncated" in t for t in _texts(mcm_plot(ts, clip=False, backend=backend)))

    def test_ohlc_finds_columns_and_uses_up_down_colours(self, ohlc, backend):
        fig = mcm_ohlcplot(ohlc, overlays=["Close"], backend=backend)
        assert _size(fig) == (720, 417)
        if backend == "plotly":
            bars = [t for t in fig.data if t.type == "bar"][0]
            assert set(bars.marker.color) <= {"#1A9850", "#D73027"}

    def test_ohlc_missing_column(self, ts, backend):
        with pytest.raises(ValueError, match="open"):
            mcm_ohlcplot(ts, backend=backend)

    def test_columns_stacked_with_total(self, ts, backend):
        fig = mcm_barplot(ts, stacked=True, total=True, forecast_from="2026-01-01", backend=backend)
        assert any(t.startswith("Total") for t in _texts(fig))      # end label, no legend

    def test_columns_categorical(self, backend):
        df = pd.DataFrame({"2025": [1, 2, 3], "2026": [2, 1, 4]}, index=list("ABC"))
        assert _size(mcm_barplot(df, backend=backend)) == (720, 417)

    def test_horizontal_bars_sorted_with_values(self, backend):
        s = pd.Series({"x": 1.0, "y": 3.0, "z": 2.0})
        texts = _texts(mcm_barplot(s, horizontal=True, value_labels=True, backend=backend))
        cats = [t for t in texts if t in ("x", "y", "z")]
        assert cats == ["y", "z", "x"] and "3.0" in texts

    def test_horizontal_stacked_net_marker(self, backend):
        df = pd.DataFrame({"a": [1, 2], "b": [-1, 1]}, index=["p", "q"])
        assert "Net" in _texts(mcm_barplot(df, horizontal=True, stacked=True, total=True, backend=backend))

    def test_areas(self, ts, backend):
        pos = ts.abs()
        assert _size(mcm_areaplot(pos, backend=backend)) == (720, 417)
        assert _size(mcm_areaplot(pos, stacked=False, size="narrow", backend=backend)) == (556, 417)

    def test_scatter(self, backend):
        rng = np.random.default_rng(2)
        df = pd.DataFrame({"x": rng.random(20), "y": rng.random(20), "g": ["u", "v"] * 10})
        texts = _texts(mcm_scatterplot(df, "x", "y", group="g", backend=backend))
        assert "u" in texts and "v" in texts and "x" in texts

    def test_panels_default_tall(self, ts, backend):
        fig = mcm_panelplot([{"df": ts[["A"]], "weight": 2},
                             {"df": ts[["B"]], "kind": "area", "title": "B, pp"}], backend=backend)
        assert _size(fig) == (720, 720)
        assert any("B, pp" in t for t in _texts(fig))

    def test_pie_draws_bars_and_says_so(self, backend):
        with pytest.warns(MCMStyleWarning, match="pie"):
            fig = mcm_pieplot({"a": 60, "b": 40}, backend=backend)
        assert any("shown as bars rather than a pie" in t for t in _texts(fig))

    def test_accessor(self, ts, backend):
        assert _size(ts.ts.mcm_plot(backend=backend)) == (720, 417)


# ---------------------------------------------------------------------------
# Style guard rails
# ---------------------------------------------------------------------------

def test_more_than_eight_series_rejected(ts):
    wide = pd.DataFrame({f"s{i}": ts["A"] + i for i in range(9)})
    with pytest.raises(ValueError, match="split into two charts"):
        mcm_plot(wide, backend="plotly")


def test_long_title_warns(ts):
    with pytest.warns(MCMStyleWarning, match="title cut"):
        mcm_plot(ts, title="word " * 60, backend="plotly")


def test_unknown_option_rejected(ts):
    with pytest.raises(TypeError, match="font"):
        mcm_plot(ts, font={"size": 20}, backend="plotly")


def test_default_title_is_placeholder_and_variable_name():
    idx = pd.date_range("2020-01-01", periods=8, freq="QS")
    gdp_growth = pd.DataFrame({"A": range(8), "B": range(1, 9)}, index=idx)
    for fig in (mcm_plot(gdp_growth, backend="plotly"), gdp_growth.ts.mcm_plot(backend="matplotlib"),
                mcm_barplot(gdp_growth, backend="plotly"), mcm_areaplot(gdp_growth, backend="plotly")):
        texts = _texts(fig)
        assert "Title" in texts and "gdp_growth" in texts
    # each half defaults on its own
    texts = _texts(mcm_plot(gdp_growth, title="A leads", backend="plotly"))
    assert "A leads" in texts and "Title" not in texts and "gdp_growth" in texts
    texts = _texts(mcm_plot(gdp_growth, title={"sub": "Growth, %"}, backend="plotly"))
    assert "Title" in texts and "Growth, %" in texts and "gdp_growth" not in texts
    texts = _texts(mcm_plot(gdp_growth, title={"main": "A leads", "sub": ""}, backend="plotly"))
    assert "gdp_growth" not in texts


def test_default_source_is_house():
    idx = pd.date_range("2020-01-01", periods=8, freq="QS")
    df = pd.DataFrame({"A": range(8)}, index=idx)
    assert "Source: MCM calculations" in _texts(mcm_plot(df, backend="plotly"))


def test_plotly_zoom_is_on_and_labels_follow_data(ts):
    fig = mcm_plot(ts, backend="plotly")
    assert fig.layout.dragmode == "zoom"
    assert fig.layout.xaxis.fixedrange is False and fig.layout.yaxis.fixedrange is False
    assert fig.layout.xaxis.tickmode == "auto"                      # date ticks adapt to the zoom
    lo, hi = fig.layout.yaxis.range                                 # y ticks continue past the view
    assert min(fig.layout.yaxis.tickvals) < lo and max(fig.layout.yaxis.tickvals) > hi
    direct = [a for a in fig.layout.annotations if a.text in ("<b>A</b>", "<b>B</b>")]
    assert len(direct) == 2 and all(a.xref == "x" and a.yref == "y" for a in direct)
    title = [a for a in fig.layout.annotations if a.text == "Title"][0]
    assert title.xref == "paper" and title.yref == "paper"


def test_plotly_ignores_pxts_default_template(ts):
    fig = mcm_plot(ts, backend="plotly")
    assert fig.layout.font.family.startswith("Arial")
    assert fig.data[-1].line.color in MCM_COLORS


def test_existing_tsplot_untouched(ts):
    from pxts import tsplot
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fig = tsplot(ts, backend="plotly")
    assert fig.data[0].line.color not in MCM_COLORS
