"""Every mcm_* chart form, on illustrative data.

    python examples/mcm_demo.py [outdir]     # writes one PNG per chart (matplotlib)

`charts()` returns {name: callable(backend) -> figure}; titles are computed
from the data, as the house style asks.
"""
import sys

import numpy as np
import pandas as pd

from pxts import (mcm_areaplot, mcm_barplot, mcm_ohlcplot, mcm_panelplot, mcm_pieplot,
                  mcm_plot, mcm_scatterplot)

ILL = "illustrative data"


def _ar(rng, n, mu, phi, sd):
    v, out = mu, []
    for _ in range(n):
        v = mu + phi * (v - mu) + sd * rng.normal()
        out.append(v)
    return np.array(out)


def charts():
    rng = np.random.default_rng(20261201)
    q = pd.date_range("2015-01-01", "2026-07-01", freq="QS")
    yrs = pd.date_range("2000-01-01", "2026-01-01", freq="YS")
    qlab = lambda t: f"{t.quarter}Q{t:%y}"
    rec = [("2020-01-01", "2020-07-01")]
    out = {}

    # ---- line, single axis: forecast, recession, axis truncation ----
    shock = pd.Series(0.0, index=q)
    shock.loc["2020-04-01"], shock.loc["2020-07-01"] = -9, -4
    shock.loc["2021-04-01"], shock.loc["2021-07-01"] = 7.5, 3
    gdp_growth = pd.DataFrame({f"Economy {k}": _ar(rng, len(q), mu, 0.7, 0.45) + shock.values * w
                        for k, mu, w in (("A", 2.4, 1), ("B", 1.5, 1), ("C", 0.8, 0.8))}, index=q)
    since = gdp_growth.loc["2022":"2025"].mean()
    gap = since["Economy A"] - since["Economy B"]
    out["line"] = lambda b: mcm_plot(
        gdp_growth, forecast_from="2026-01-01", recessions=rec, yfmt=".1f", backend=b,
        title={"main": f"Economy A has {'outgrown' if gap >= 0 else 'grown more slowly than'} "
                       f"Economy B by {abs(gap):.1f}pp a year since 2022",
               "sub": f"Real GDP growth, % y/y, quarterly to {qlab(q[-1])}"},
        notes=[ILL, "2026 forecast (dashed)", "shading marks recession"])

    # ---- defaults: no title given -> placeholder title, variable name as subtitle ----
    out["defaults"] = lambda b: mcm_plot(gdp_growth, backend=b)

    # ---- line, dual axis ----
    lv, idx = 100.0, []
    for t in q:
        idx.append(lv)
        lv *= 1 + 0.03 * rng.normal() + (0.05 if 2021 <= t.year + (t.month - 1) / 12 < 2022.5 else 0) \
            - (0.04 if 2022.5 <= t.year + (t.month - 1) / 12 < 2023.75 else 0)
    dual = pd.DataFrame({"Commodities": idx}, index=q)
    dual["Inflation"] = 0.3 + 0.022 * dual["Commodities"] + 0.25 * rng.normal(size=len(q))
    rho = dual.corr().iloc[0, 1]
    out["dual"] = lambda b: mcm_plot(
        dual, yaxis={"cols": ["Commodities"]}, yaxis2={"cols": ["Inflation"]}, backend=b,
        title={"main": f"Inflation has {'moved with' if rho >= 0.5 else 'diverged from'} the commodity "
                       f"index, with a correlation of {rho:.2f} since 2015",
               "sub": "Commodity index, 2015=100 (LHS); headline inflation, % y/y (RHS)"}, notes=[ILL])

    # ---- candlesticks with a moving average ----
    d = pd.bdate_range("2026-06-01", "2026-11-30")
    close = 100 * np.exp(np.cumsum(0.0008 + 0.012 * rng.normal(size=len(d))))
    opn = np.r_[close[0], close[:-1]] * (1 + 0.003 * rng.normal(size=len(d)))
    px = pd.DataFrame({"open": opn, "close": close}, index=d)
    px["high"] = px.max(axis=1) * (1 + 0.006 * rng.random(len(d)))
    px["low"] = px[["open", "close"]].min(axis=1) * (1 - 0.006 * rng.random(len(d)))
    px["20-day avg"] = px["close"].rolling(20).mean()
    chg = 100 * (px["close"].iloc[-1] / px["close"].iloc[0] - 1)
    side = "above" if px["close"].iloc[-1] >= px["20-day avg"].iloc[-1] else "below"
    out["ohlc"] = lambda b: mcm_ohlcplot(
        px, overlays=["20-day avg"], yfmt=".1f", backend=b,
        title={"main": f"The index is {'up' if chg >= 0 else 'down'} {abs(chg):.0f}% since June "
                       f"and ends {side} its 20-day average",
               "sub": f"Equity index, daily open, high, low and close, to {d[-1].day}-{d[-1]:%b-%y}"},
        notes=[ILL])

    # ---- scatter ----
    ae = pd.DataFrame({"debt": 40 + 90 * rng.random(16)})
    ae["yield"] = 0.8 + 0.012 * ae["debt"] + 0.3 * rng.normal(size=16)
    ae["group"], ae["name"] = "Advanced", [f"Advanced {i + 1}" for i in range(16)]
    em = pd.DataFrame({"debt": 20 + 70 * rng.random(14)})
    em["yield"] = 3.0 + 0.055 * em["debt"] + 0.7 * rng.normal(size=14)
    em["group"], em["name"] = "Emerging", [f"Emerging {i + 1}" for i in range(14)]
    sc = pd.concat([em, ae], ignore_index=True)
    slope = lambda g: np.polyfit(g["debt"], g["yield"], 1)[0] * 1000
    out["scatter"] = lambda b: mcm_scatterplot(
        sc, "debt", "yield", group="group", label="name", backend=b,
        colors={"Emerging": "c2", "Advanced": "c1"},
        xaxis={"name": "Gross public debt, % of GDP"}, yaxis={"name": "Yield, %"},
        title={"main": f"Yields rise {slope(em):.0f}bp per 10pp of debt in emerging markets, against "
                       f"{slope(ae):.0f}bp in advanced economies",
               "sub": "10-year government bond yields and public debt, 30 economies, latest"},
        notes=[ILL, "lines are least-squares fits"])

    # ---- stacked columns with a total line ----
    qc = q[q >= "2022-01-01"]
    contrib = pd.DataFrame({n: _ar(rng, len(qc), mu, phi, sd) for n, mu, phi, sd in (
        ("Cons.", 1.3, 0.5, 0.35), ("Inv.", 0.5, 0.5, 0.45), ("Govt", 0.3, 0.4, 0.2),
        ("Net exp.", -0.2, 0.4, 0.4))}, index=qc)
    share = contrib.loc["2025", "Cons."].sum() / contrib.loc["2025"].sum().sum()
    out["columns_stacked"] = lambda b: mcm_barplot(
        contrib, stacked=True, total=True, forecast_from="2026-01-01", yfmt="+.1f", backend=b,
        colors=["c1", "c5", "c7", "c8"],
        title={"main": f"Consumption supplied {100 * share:.0f}% of Economy A’s growth in 2025",
               "sub": f"Contributions to real GDP growth, pp, q/q saar, to {qlab(qc[-1])}"},
        notes=[ILL, "2026 forecast (lighter shading)"])

    # ---- side-by-side columns (categorical) ----
    g = pd.DataFrame({"2024": 1 + 2.5 * rng.random(6)}, index=list("ABCDEF"))
    g["2025"] = g["2024"] + 0.6 * rng.normal(size=6)
    g["2026"] = g["2025"] + 0.6 * rng.normal(size=6)
    g.index.name = "Economy"
    acc = g["2026"] - g["2024"]
    out["columns_grouped"] = lambda b: mcm_barplot(
        g, colors=["c7", "c5", "c1"], xaxis={"name": "Economy"}, yfmt=".1f", backend=b,
        title={"main": f"Economy {acc.idxmax()} accelerates most, by {acc.max():.1f}pp "
                       "between 2024 and 2026", "sub": "Real GDP growth by economy, %"},
        notes=[ILL, "2026 forecast"])

    # ---- areas: stacked and overlapping (narrow canvas, side by side) ----
    t = np.arange(len(yrs))
    e = lambda sd=0.6: np.maximum(0.5, _ar(rng, len(yrs), 0, 0.6, sd))
    hold = pd.DataFrame({
        "CB": 4 + 10 * (t >= 9) + 12 * (t >= 20) - 0.8 * np.clip(t - 22, 0, None) + e() - 0.5,
        "Banks": 15 + 0.15 * t + e() - 0.5, "Non-banks": 18 + 0.5 * t + e() - 0.5,
        "Foreign": 12 + 0.9 * np.minimum(t, 12) - 0.4 * np.clip(t - 12, 0, None) + e() - 0.5}, index=yrs)
    fsh = 100 * hold["Foreign"] / hold.sum(axis=1)
    out["area_stacked"] = lambda b: mcm_areaplot(
        hold, size="narrow", colors=["c1", "c5", "c7", "c8"], yfmt=".0f", backend=b,
        title={"main": f"Foreign holders’ share has fallen to {fsh.iloc[-1]:.0f}% from "
                       f"{fsh.max():.0f}% in {fsh.idxmax().year}",
               "sub": "Government debt by holder, % of GDP"}, notes=[ILL])
    trade = pd.DataFrame({"Exp.": 25 + 0.3 * t + 0.5 * rng.normal(size=len(t)),
                          "Imp.": 22 + 0.55 * t + 0.5 * rng.normal(size=len(t))}, index=yrs)
    above = (trade["Imp."] > trade["Exp."])[::-1].cummin()[::-1]
    first = above[above].index.min()
    out["area_overlap"] = lambda b: mcm_areaplot(
        trade, stacked=False, size="narrow", colors=["c5", "c4"], yfmt=".0f", backend=b,
        title={"main": (f"Imports have exceeded exports every year since {first.year}"
                        if above.any() else f"Exports exceeded imports in {yrs[-1].year}"),
               "sub": "Exports and imports, % of GDP"}, notes=[ILL])

    # ---- horizontal bars: stacked with a net marker, and side by side ----
    ec = [f"Economy {c}" for c in "ABCDEFGH"]
    debt = pd.DataFrame({"Primary deficit": 2 + 4 * rng.random(8), "Interest–growth": 2.4 * rng.normal(size=8),
                         "Other": 1.2 * rng.normal(size=8)}, index=ec)
    net = debt.sum(axis=1)
    up = debt[net > 0]
    kp = int((up["Primary deficit"] >= up[["Interest–growth", "Other"]].max(axis=1)).sum())
    out["bars_stacked"] = lambda b: mcm_barplot(
        debt, horizontal=True, stacked=True, total=True, colors=["c1", "c5", "c8"], yfmt="+.1f", backend=b,
        title={"main": f"Primary deficits were the largest source of debt increases in {kp} of the "
                       f"{len(up)} economies where debt rose",
               "sub": "Contributions to change in public debt, 2019–26, pp of GDP"}, notes=[ILL])
    rates = pd.DataFrame({"End-2024": 2.5 + 3 * rng.random(8)}, index=ec)
    rates["End-2026"] = np.maximum(0.1, rates["End-2024"] - 1 + 0.7 * rng.normal(size=8))
    kl = int((rates["End-2026"] < rates["End-2024"]).sum())
    out["bars_grouped"] = lambda b: mcm_barplot(
        rates, cols=["End-2026", "End-2024"], horizontal=True, colors=["c1", "c5"], yfmt=".2f", backend=b,
        title={"main": "Policy rates end 2026 lower than at end-2024 in "
                       + (f"all {kl}" if kl == len(rates) else f"{kl} of {len(rates)}") + " economies",
               "sub": "Policy rates, %"}, notes=[ILL, "2026 forecast"])

    # ---- stacked panels ----
    yr = np.array([ts.year + (ts.month - 1) / 12 for ts in q])
    path = np.where(yr < 2020, 1.2 + 0.4 * (yr - 2015), np.where(yr < 2021.5, 0.2, np.where(
        yr < 2023.5, 0.2 + 2.3 * (yr - 2021.5), 4.8 - 0.5 * (yr - 2023.5))))
    yc = pd.DataFrame({"2-year": path + 0.12 * rng.normal(size=len(q))}, index=q)
    yc["10-year"] = 1.8 + 0.5 * path + 0.15 * rng.normal(size=len(q))
    sl = (yc["10-year"] - yc["2-year"]).to_frame("Slope")
    tr = sl["Slope"].idxmin()
    steep = 100 * (sl["Slope"].iloc[-1] - sl["Slope"].min())
    out["panels_line_area"] = lambda b: mcm_panelplot(
        [{"df": yc, "weight": 2},
         {"df": sl, "kind": "area", "title": "Slope (10y less 2y), pp", "colors": ["c5"]}],
        recessions=rec, backend=b,
        title={"main": f"The curve has steepened by {steep:.0f}bp since its {qlab(tr)} trough",
               "sub": "2- and 10-year government bond yields, %, quarterly"},
        notes=[ILL, "shading marks recession"])
    jobs = np.where(yr < 2022.5, 220, np.where(yr < 2024.5, 180, 120)) + 40 * rng.normal(size=len(q))
    for when, v in (("2020-04-01", -3200), ("2020-07-01", 1400), ("2020-10-01", 900)):
        jobs[q.get_loc(when)] = v
    ur = np.where(yr < 2020, 4.6 - 0.25 * (yr - 2015), np.where(yr < 2020.5, 13, np.where(
        yr < 2022, 13 - 6.2 * (yr - 2020.5), np.where(yr < 2024, 3.7, 3.7 + 0.3 * (yr - 2024)))))
    lab = pd.DataFrame({"Job gains": np.round(jobs), "Unemployment": ur}, index=q)
    rise = lab["Unemployment"].iloc[-1] - lab.loc["2022":, "Unemployment"].min()
    out["panels_column_line"] = lambda b: mcm_panelplot(
        [{"df": lab[["Job gains"]], "kind": "column", "title": "Job gains, thousands a month",
          "yfmt": ".0f"},
         {"df": lab[["Unemployment"]], "title": "Unemployment rate, %", "yfmt": ".1f"}], backend=b,
        title={"main": f"Unemployment has risen {rise:.1f}pp from its low as job gains slowed to "
                       f"{lab['Job gains'].iloc[-4:].mean():.0f}k a month",
               "sub": f"Labour market, quarterly averages, to {qlab(q[-1])}"}, notes=[ILL])

    # ---- a pie was asked for: sorted bars with shares ----
    holders = pd.Series({"Central bank": 27, "Domestic banks": 19, "Pension funds": 15,
                         "Foreign official": 13, "Insurers": 11, "Foreign private": 9, "Households": 6})
    top3 = holders.sort_values(ascending=False).iloc[:3].sum()
    out["pie_alternative"] = lambda b: mcm_pieplot(
        holders, yfmt=lambda v: f"{v:.0f}%", backend=b,
        title={"main": f"The three largest holders own {top3:.0f}% of government debt",
               "sub": "Share of government debt by holder, %"}, notes=[ILL])
    return out


if __name__ == "__main__":
    import matplotlib
    matplotlib.use("Agg")
    outdir = sys.argv[1] if len(sys.argv) > 1 else "."
    for name, make in charts().items():
        fig = make("matplotlib")
        fig.savefig(f"{outdir}/mcm_{name}.png")
        print("wrote", f"{outdir}/mcm_{name}.png")
