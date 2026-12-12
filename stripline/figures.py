"""Draw figures/*.svg from results/*.json. Usage: python -m stripline.figures"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .drive import ROOT  # noqa: E402

INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": MUTED,
    "text.color": INK, "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.axisbelow": True, "legend.frameon": False, "figure.facecolor": "white", "svg.hashsalt": "stripline",
})
TITLES = {"rhic": "105 ns bunches, + −", "eic1": "10 ns bunches, + −", "eic4": "10 ns bunches, 4+ 4−",
          "eic16": "10 ns bunches, 16+ 16−"}


def load(name):
    return json.loads((ROOT / "results" / f"{name}.json").read_text())


def save(fig, name):
    (ROOT / "figures").mkdir(exist_ok=True)
    fig.savefig(ROOT / "figures" / f"{name}.svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)


def bias():
    fig, axes = plt.subplots(1, 4, figsize=(12, 3.5), sharey=True)
    series = [("le_walk/none", "raw", BLUE, "o", "-"), ("le_walk/scalar", "one live time per strip", ORANGE, "s", "--"),
              ("le_walk/phase", "live time by spin phase", AQUA, "D", "-")]
    for ax, beam in zip(axes, TITLES):
        pts = load(f"rate_{beam}")["points"]
        x = [p["rate"] / 1e6 for p in pts]
        ax.axhline(1, color=MUTED, lw=1)
        for key, label, color, marker, ls in series:
            ax.errorbar(x, [p[key]["ratio"] for p in pts], [p[key]["err"] for p in pts], color=color, marker=marker,
                        ms=8 if marker == "s" else 5.5, mfc="white" if marker == "s" else color, ls=ls, lw=1.8, label=label,
                        zorder=2 if marker == "s" else 3)
        ax.set_xscale("log")
        ax.set_xticks([0.2, 0.5, 1, 2, 4], ["0.2", "0.5", "1", "2", "4"])
        ax.minorticks_off()
        ax.set_title(TITLES[beam], fontsize=10.5, loc="left")
        ax.set_xlabel("triggers per strip (MHz)")
    axes[0].set_ylabel("measured / true asymmetry")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.1))
    save(fig, "bias")


def timing():
    d = load("timing")
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.5))
    series = [("le", "leading edge", BLUE, "o"), ("le_walk", "leading edge, walk table", ORANGE, "s"),
              ("cfd", "constant fraction", AQUA, "D")]
    x = [(b["amp_lo"] + b["amp_hi"]) / 2 for b in d["bins"]]
    for key, label, color, marker in series:
        axes[0].plot(x, [b[key]["median"] for b in d["bins"]], color=color, marker=marker, ms=5, lw=1.8, label=label)
        axes[1].plot(x, [b[key]["sigma"] for b in d["bins"]], color=color, marker=marker, ms=5, lw=1.8, label=label)
    for ax, t in zip(axes, ("Median time error (ns)", "Spread, half of the central 68% (ns)")):
        ax.set_title(t, fontsize=10.5, loc="left")
        ax.set_xlabel("pulse height (keV)")
    axes[0].axhline(0, color=MUTED, lw=1)
    axes[1].set_ylim(bottom=0)
    axes[0].legend()
    save(fig, "timing")


def pulse_pairs():
    d = load("pulse_pairs")
    x = [r["gap_ns"] for r in d["rows"]]
    fig, ax = plt.subplots(figsize=(6.2, 3.5))
    for key, label, color, marker in [("unseen", "merged into one hit, unseen", BLUE, "o"),
                                      ("flagged", "one hit, pile-up flag", ORANGE, "s"),
                                      ("counted_in_tail", "one hit, second counted", AQUA, "D"),
                                      ("two_hits", "two hits", "#6a4ce2", "^")]:
        ax.plot(x, [r[key] for r in d["rows"]], color=color, marker=marker, ms=5, lw=1.8, label=label)
    ax.set_xlabel("time between the two particles (ns)")
    ax.set_title("Share of pairs on one strip", fontsize=10.5, loc="left")
    ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left")
    save(fig, "pulse_pairs")


if __name__ == "__main__":
    bias(), timing(), pulse_pairs()
