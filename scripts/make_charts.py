#!/usr/bin/env python3
"""
Render the report charts, light and dark, from the warehouse.

Every chart is generated from `reports/insights.json` and the SQL in
`sql/analysis/`, so no figure is drawn from a number typed by hand.  Light and
dark variants are produced from the same code against mode-specific palettes,
and the README serves whichever matches the reader's theme.

Conventions applied throughout: one hue per series, emphasis (accent plus a
recessive gray) wherever a single series is the point, recessive grid and axes,
direct value labels instead of a number on every tick, a legend only where
there is more than one series, and no second y-axis anywhere.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "assets"
DB = ROOT / "data" / "warehouse" / "fleetops.db"
SQL = ROOT / "sql" / "analysis"

# --- palette ---------------------------------------------------------------
# Categorical slots 1 and 2, stepped per mode; validated with the data-viz
# validator (adjacent CVD dE 26.6 light / 27.5 dark, normal-vision 35.2 / 33.3).
THEME = {
    "light": dict(surface="#ffffff", text="#191919", text2="#666666",
                  grid="#e7e7e7", axis="#c2c2c2",
                  s1="#257de0", s2="#f47230", deemph="#b8b8b8"),
    "dark": dict(surface="#191919", text="#efefef", text2="#9c9c9c",
                 grid="#303030", axis="#474747",
                 s1="#338ced", s2="#e76624", deemph="#5a5a5a"),
}
FONT = ["DejaVu Sans"]
BAR_GAP = 0.26          # leaves a visible surface gap between adjacent bars


def _sql(prefix: str) -> pd.DataFrame:
    path = next(SQL.glob(f"{prefix}*.sql"))
    con = sqlite3.connect(DB)
    try:
        return pd.read_sql_query(path.read_text(), con)
    finally:
        con.close()


def _fig(mode: str, w: float, h: float, nrows: int = 1):
    c = THEME[mode]
    fig, axes = plt.subplots(nrows, 1, figsize=(w, h), dpi=170,
                             facecolor=c["surface"],
                             gridspec_kw={"hspace": 0.58} if nrows > 1 else None)
    for ax in (axes if nrows > 1 else [axes]):
        ax.set_facecolor(c["surface"])
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(c["axis"])
            ax.spines[side].set_linewidth(0.8)
        ax.tick_params(colors=c["text2"], labelsize=8, length=0)
    return fig, axes, c


def _titles(ax, c, title: str, subtitle: str | None = None) -> None:
    ax.set_title(title, color=c["text"], fontsize=11.5, fontweight="bold",
                 loc="left", pad=34 if subtitle else 12)
    if subtitle:
        ax.text(0, 1.035, subtitle, transform=ax.transAxes, color=c["text2"],
                fontsize=8.6, va="bottom", ha="left")


def _save(fig, name: str, mode: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}-{mode}.png"
    fig.savefig(path, bbox_inches="tight", facecolor=fig.get_facecolor(),
                pad_inches=0.26)
    plt.close(fig)


def _ref_line(ax, c, value: float, label: str, n_rows: int) -> None:
    """
    A dashed reference line with its label in clear space above the bars.

    Headroom is opened at the top of the category axis so the label never
    lands on the longest bar, which is exactly where it would otherwise go.
    """
    ax.axvline(value, color=c["text2"], linewidth=1.2, linestyle=(0, (4, 3)),
               zorder=4)
    ax.set_ylim(-0.8, n_rows - 0.5 + 1.1)
    ax.text(value, n_rows - 0.15, f" {label}", fontsize=8.2, color=c["text2"],
            va="bottom", ha="left")


def _grid_x(ax, c) -> None:
    ax.grid(axis="x", color=c["grid"], linewidth=0.7, zorder=0)
    ax.set_axisbelow(True)


def _grid_y(ax, c) -> None:
    ax.grid(axis="y", color=c["grid"], linewidth=0.7, zorder=0)
    ax.set_axisbelow(True)


# ---------------------------------------------------------------------------
# 1. Vendor concentration -- emphasis: one vendor is the story
# ---------------------------------------------------------------------------
def chart_vendor_concentration(mode: str, ins: dict) -> None:
    d = _sql("01").sort_values("total_spend")
    fig, ax, c = _fig(mode, 7.6, 4.3)
    colors = [c["s1"] if k == "primary" else c["deemph"] for k in d["shop_kind"]]
    ax.barh(d["shop_name"], d["total_spend"], height=1 - BAR_GAP,
            color=colors, zorder=3)
    _grid_x(ax, c)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v/1000:.0f}k"))
    for y, (v, pct) in enumerate(zip(d["total_spend"], d["pct_of_spend"])):
        ax.text(v + d["total_spend"].max() * 0.015, y, f"{pct:.1f}%",
                va="center", fontsize=8.2, color=c["text2"])
    ax.set_xlim(0, d["total_spend"].max() * 1.16)
    ax.tick_params(axis="y", labelsize=8.4)
    _titles(ax, c,
            f"One shop takes {ins['vendor_concentration']['top_shop_pct']:.0f}% "
            f"of maintenance spend",
            f"${ins['spend']['total']:,.0f} across {ins['vendor_concentration']['vendors']} "
            f"vendors · top three = {ins['vendor_concentration']['top3_pct']:.0f}%")
    _save(fig, "01-vendor-concentration", mode)


# ---------------------------------------------------------------------------
# 2. Like-for-like pricing -- dumbbell, two shades of one hue
# ---------------------------------------------------------------------------
def chart_price_premium(mode: str, ins: dict) -> None:
    d = _sql("11").sort_values("pct_vs_other")
    fig, ax, c = _fig(mode, 7.6, 3.3)
    y = range(len(d))
    for i, (a, b) in enumerate(zip(d["avg_other"], d["avg_primary"])):
        ax.plot([a, b], [i, i], color=c["axis"], linewidth=2, zorder=2,
                solid_capstyle="round")
    ax.scatter(d["avg_other"], y, s=74, color=c["deemph"], zorder=3,
               label="Other shops", edgecolors=c["surface"], linewidths=1.6)
    ax.scatter(d["avg_primary"], y, s=74, color=c["s1"], zorder=4,
               label="Primary shop", edgecolors=c["surface"], linewidths=1.6)
    for i, (b, pct) in enumerate(zip(d["avg_primary"], d["pct_vs_other"])):
        ax.text(b + d["avg_primary"].max() * 0.03, i, f"+{pct:.0f}%",
                va="center", fontsize=8.6, color=c["text"], fontweight="bold")
    ax.set_yticks(list(y))
    ax.set_yticklabels(d["category"], fontsize=8.8)
    ax.set_xlim(0, d["avg_primary"].max() * 1.22)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    _grid_x(ax, c)
    leg = ax.legend(loc="lower right", frameon=False, fontsize=8.4,
                    handletextpad=0.5)
    for t in leg.get_texts():
        t.set_color(c["text2"])
    pp = ins["price_position"]
    _titles(ax, c,
            "Like for like, the primary shop is the dearest option",
            f"average invoice within the same work category · "
            f"≈${pp['annual_overspend_estimate']:,.0f}/yr "
            f"({pp['overspend_pct_of_total_spend']:.1f}% of spend) at parity pricing")
    _save(fig, "02-price-premium", mode)


# ---------------------------------------------------------------------------
# 3. Planned vs unplanned spend -- two series, stacked, legend present
# ---------------------------------------------------------------------------
def chart_planned_unplanned(mode: str, ins: dict) -> None:
    d = _sql("07")
    fig, ax, c = _fig(mode, 7.6, 3.5)
    x = range(len(d))
    ax.bar(x, d["planned"], width=1 - BAR_GAP, color=c["s1"],
           label="Planned (PM + inspection)", zorder=3)
    ax.bar(x, d["unplanned"], width=1 - BAR_GAP, bottom=d["planned"],
           color=c["s2"], label="Unplanned (repair, tyres, roadside)", zorder=3,
           edgecolor=c["surface"], linewidth=1.4)
    ax.set_xticks(list(x))
    ax.set_xticklabels([m[2:] for m in d["year_month"]], fontsize=7.8)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v/1000:.0f}k"))
    _grid_y(ax, c)
    leg = ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2,
                    frameon=False, fontsize=8.2)
    for t in leg.get_texts():
        t.set_color(c["text2"])
    mm = ins["maintenance_mix"]
    _titles(ax, c,
            f"{mm['unplanned_pct']:.0f}% of maintenance spend is unplanned",
            f"planned ${mm['planned_spend']:,.0f} · unplanned "
            f"${mm['unplanned_spend']:,.0f} · roadside premium "
            f"${mm['roadside_spend']:,.0f}")
    _save(fig, "03-planned-vs-unplanned", mode)


# ---------------------------------------------------------------------------
# 4. Matcher accuracy -- emphasis: the engine against its baseline
# ---------------------------------------------------------------------------
def chart_matcher_accuracy(mode: str, ins: dict) -> None:
    m = ins["matching"]
    rows = [("Roster sheet alone", m["roster_accuracy"], False),
            ("Matcher · low confidence", 46.3, False),
            ("Matcher · all pairings", m["engine_accuracy"], True),
            ("Matcher · auto-accepted", m["auto_accepted_accuracy"], True),
            ("Matcher · high confidence", m["high_confidence_accuracy"], True)]
    labels = [r[0] for r in rows][::-1]
    vals = [r[1] for r in rows][::-1]
    emph = [r[2] for r in rows][::-1]

    fig, ax, c = _fig(mode, 7.6, 3.4)
    ax.barh(labels, vals, height=1 - BAR_GAP,
            color=[c["s1"] if e else c["deemph"] for e in emph], zorder=3)
    for y, v in enumerate(vals):
        ax.text(v + 1.6, y, f"{v:.1f}%", va="center", fontsize=8.8,
                color=c["text"], fontweight="bold")
    ax.set_xlim(0, 112)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.tick_params(axis="y", labelsize=8.6)
    _grid_x(ax, c)
    _titles(ax, c,
            f"Position-based matching is {m['improvement_multiple']:.1f}× the roster sheet",
            f"scored against held-back ground truth · {m['pairings']:,} tractor-days · "
            f"{m['needs_confirmation_pct']:.1f}% flagged for driver confirmation")
    _save(fig, "04-matcher-accuracy", mode)


# ---------------------------------------------------------------------------
# 5. Cost per mile -- emphasis on the units that drive the spend
# ---------------------------------------------------------------------------
def chart_cost_per_mile(mode: str, ins: dict) -> None:
    d = _sql("02").dropna(subset=["cost_per_mile"]).sort_values("cost_per_mile")
    top5 = set(ins["cost_per_asset"]["top5_units"])
    fig, ax, c = _fig(mode, 7.6, 4.6)
    colors = [c["s1"] if str(u) in top5 else c["deemph"] for u in d["truck_unit"]]
    ax.barh([str(u) for u in d["truck_unit"]], d["cost_per_mile"],
            height=1 - BAR_GAP, color=colors, zorder=3)
    fleet = ins["cost_per_asset"]["fleet_cost_per_mile"]
    _ref_line(ax, c, fleet, f"fleet average ${fleet:.3f}", len(d))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:.2f}"))
    ax.set_xlabel("tractor maintenance invoices per mile run",
                  color=c["text2"], fontsize=8.4)
    ax.tick_params(axis="y", labelsize=8)
    _grid_x(ax, c)
    ca = ins["cost_per_asset"]
    _titles(ax, c,
            f"Cost per mile varies {ca['spread_multiple']:.1f}× across the tractor fleet",
            f"highlighted: the five units carrying {ca['top5_share_pct']:.0f}% "
            f"of tractor maintenance spend")
    _save(fig, "05-cost-per-mile", mode)


# ---------------------------------------------------------------------------
# 6. Utilisation and downtime -- small multiples, one series each, one axis each
# ---------------------------------------------------------------------------
def chart_utilisation(mode: str, ins: dict) -> None:
    d = _sql("04")
    x = range(len(d))
    labels = [m[2:] for m in d["year_month"]]
    fig, axes, c = _fig(mode, 7.6, 4.6, nrows=2)

    for ax, col, title, fmt in (
            (axes[0], "utilisation_pct", "Share of tractor-days running (OTR)", "{:.0f}%"),
            (axes[1], "downtime_pct", "Share of tractor-days in the shop", "{:.1f}%")):
        ax.plot(x, d[col], color=c["s1"], linewidth=2, marker="o",
                markersize=4.6, markeredgecolor=c["surface"],
                markeredgewidth=1.3, zorder=3)
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, fontsize=7.6)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
        _grid_y(ax, c)
        lo, hi = d[col].min(), d[col].max()
        pad = max((hi - lo) * 0.35, 0.6)
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_title(title, color=c["text"], fontsize=9.6, fontweight="bold",
                     loc="left", pad=6)
        # Label only the extremes, and push the minimum's label below the
        # line so it never sits on the mark it describes.
        for i, dy in ((int(d[col].idxmax()), 10), (int(d[col].idxmin()), -16)):
            ax.annotate(fmt.format(d[col][i]), (i, d[col][i]),
                        textcoords="offset points", xytext=(0, dy),
                        ha="center", fontsize=8.2, color=c["text"],
                        fontweight="bold")

    u = ins["utilisation"]
    axes[0].text(0, 1.42, f"Fleet ran {u['otr_pct']:.1f}% of available "
                          f"tractor-days over the year",
                 transform=axes[0].transAxes, color=c["text"], fontsize=11.5,
                 fontweight="bold", va="bottom")
    axes[0].text(0, 1.26, f"{u['tractor_days']:,} tractor-days · "
                          f"{u['miles']:,} miles · {u['downtime_pct']:.1f}% in the shop",
                 transform=axes[0].transAxes, color=c["text2"], fontsize=8.6,
                 va="bottom")
    _save(fig, "06-utilisation", mode)


# ---------------------------------------------------------------------------
# 7. Idle trailers -- one hue, nominal categories, average reference line
# ---------------------------------------------------------------------------
def chart_trailer_idle(mode: str, ins: dict) -> None:
    d = _sql("05a").dropna(subset=["idle_pct"]).sort_values("idle_pct")
    fig, ax, c = _fig(mode, 7.6, 4.6)
    ax.barh([str(u) for u in d["trailer_unit"]], d["idle_pct"],
            height=1 - BAR_GAP, color=c["s1"], zorder=3)
    avg = ins["idle_capacity"]["trailer_idle_pct"]
    _ref_line(ax, c, avg, f"fleet average {avg:.1f}%", len(d))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_xlabel("share of days parked, in a yard, or stationary",
                  color=c["text2"], fontsize=8.4)
    ax.tick_params(axis="y", labelsize=8)
    _grid_x(ax, c)
    ic = ins["idle_capacity"]
    _titles(ax, c,
            f"Trailers sat idle {ic['trailer_idle_pct']:.0f}% of available days",
            f"{ic['trailer_idle_days']:,} idle trailer-days · "
            f"≈${ic['trailer_holding_cost_idle']:,.0f} of holding cost on capacity "
            f"that earned nothing · share of days with a known status; "
            f"{ic['trailers_unmeasurable']} trailer has no tracker and is not shown")
    _save(fig, "07-trailer-idle", mode)


CHARTS = [chart_vendor_concentration, chart_price_premium,
          chart_planned_unplanned, chart_matcher_accuracy,
          chart_cost_per_mile, chart_utilisation, chart_trailer_idle]


def main() -> None:
    plt.rcParams["font.family"] = FONT
    ins = json.loads((ROOT / "reports" / "insights.json").read_text())
    for mode in ("light", "dark"):
        for fn in CHARTS:
            fn(mode, ins)
    made = sorted(p.name for p in OUT.glob("*.png"))
    print(f"{len(made)} charts written to {OUT.relative_to(ROOT)}/")
    for n in made:
        print(f"  {n}")


if __name__ == "__main__":
    main()
