"""README figures, drawn only from the committed tables."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
NAMES = {"closed": "Closed or blocked", "revolver": "Revolver", "not_activated": "Never used",
         "dormant": "Dormant", "paying_down": "Paying down", "transactor": "Transactor"}
PLAYS = {"activate": "Activate never used", "reactivate": "Reactivate dormant",
         "retain": "Retain top 20% at risk"}

plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": GRID, "axes.axisbelow": True})


def finish(fig, ax, title, path, grid="x"):
    ax.set_title(title, loc="left", fontsize=12, pad=26 if ax.get_legend() else 12)
    ax.grid(axis=grid, color=GRID, linewidth=0.8)
    ax.tick_params(length=0)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def legend_on_top(ax):
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, frameon=False, borderaxespad=0.2)


def states(t, out):
    t = t.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    for off, col, color, label in [(.2, "card_share", BLUE, "Share of cards"),
                                   (-.2, "charge_share", ORANGE, "Share of 12 month charges")]:
        pos = [i + off for i in range(len(t))]
        ax.barh(pos, t[col] * 100, height=0.36, color=color, label=label)
        for y, v in zip(pos, t[col] * 100):
            ax.text(v + 0.8, y, f"{v:.0f}%", va="center", color=INK, fontsize=9)
    ax.set_yticks(range(len(t)), [NAMES[s] for s in t.state])
    ax.set_xlabel("Percent of the portfolio at the snapshot month")
    legend_on_top(ax)
    finish(fig, ax, "A quarter of cards bring in two thirds of the charges", out / "states.png")


def activation(t, out):
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(t.months_on_file, t.activated_share * 100, color=BLUE, linewidth=2)
    for k in [0, 2, 12, 24]:
        v = t.set_index("months_on_file").activated_share[k] * 100
        ax.plot(k, v, "o", color=BLUE, markersize=8, markeredgecolor="white")
        ax.annotate(f"{v:.0f}%", (k, v), xytext=(2, -16), textcoords="offset points", color=INK)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Months since the card first appears (0 = first month)")
    ax.set_ylabel("Cards used at least once (%)")
    finish(fig, ax, "Most cards that will ever be used are used in the first three months",
           out / "activation.png", grid="y")


def model(t, out):
    t = t.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 2.9))
    y, v = range(len(t)), t.capture_top20 * 100
    ax.errorbar(v, y, xerr=[v - t.capture_low * 100, t.capture_high * 100 - v], fmt="o",
                color=BLUE, markersize=8, linewidth=2)
    for i, x in zip(y, v):
        ax.annotate(f"{x:.1f}%", (x, i), xytext=(0, 9), textcoords="offset points", ha="center", color=INK)
    ax.axvline(20, color=MUTED, linewidth=1)
    ax.text(20.4, len(t) - 0.55, "Random", color=MUTED, fontsize=9)
    ax.set_yticks(y, [{"rule": "Recency rule", "logistic": "Logistic regression",
                       "gbt": "Gradient boosted trees"}[s] for s in t.score])
    ax.set_ylim(-0.5, len(t) - 0.3)
    ax.set_xlim(15, 55)
    ax.set_xlabel("Share of lapsing cards found in the top 20% (95% interval)")
    finish(fig, ax, "The tree model finds more lapsing cards than the rule", out / "model.png")


def sizing(t, out):
    wide = t.pivot(index="play", columns="scenario", values="break_even_cost_per_contact").loc[list(PLAYS)[::-1]]
    fig, ax = plt.subplots(figsize=(8, 3))
    for i, (_, r) in enumerate(wide.iterrows()):
        ax.plot([r.low, r.high], [i, i], color=BLUE, linewidth=2, alpha=0.45)
        ax.plot(r.base, i, "o", color=BLUE, markersize=9)
        ax.annotate(f"{r.base:,.0f}", (r.base, i), xytext=(0, 9), textcoords="offset points",
                    ha="center", color=INK)
        for x, ha, dx in [(r.low, "right", -5), (r.high, "left", 5)]:
            ax.annotate(f"{x:,.0f}", (x, i), xytext=(dx, 0), textcoords="offset points",
                        ha=ha, va="center", color=MUTED, fontsize=9)
    ax.set_xscale("log")
    ax.set_xlim(20, 7000)
    ax.set_ylim(-0.5, len(wide) - 0.4)
    ax.set_yticks(range(len(wide)), [PLAYS[p] for p in wide.index])
    ax.set_xlabel("Break-even cost per contact, currency units of the file, log scale (low, base, high)")
    finish(fig, ax, "The order of the three actions holds, the amounts do not", out / "sizing.png")


def run(cfg):
    tables, out = Path(cfg["paths"]["tables"]), Path(cfg["paths"]["figures"])
    out.mkdir(parents=True, exist_ok=True)
    states(pd.read_csv(tables / "state_snapshot.csv"), out)
    activation(pd.read_csv(tables / "activation_curve.csv"), out)
    model(pd.read_csv(tables / "model_results.csv"), out)
    sizing(pd.read_csv(tables / "sizing.csv"), out)
