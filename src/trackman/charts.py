"""Charts for shot data: distances, dispersion scatter, and trends."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402


def plot_distances(shots, path):
    """Horizontal box + strip plot of carry distance per club."""
    clubs = _clubs_by_avg(shots)
    data = [shots.loc[shots["club"] == c, "carry_yd"] for c in clubs]
    fig, ax = plt.subplots(figsize=(9, max(3, 0.7 * len(clubs) + 2)))
    ax.boxplot(data, orientation="horizontal", patch_artist=True,
               boxprops=dict(facecolor="#cfe3f7"), whiskerprops=dict(color="#444"))
    ax.set_yticks(range(1, len(clubs) + 1))
    ax.set_yticklabels(clubs)
    # strip plot: manual horizontal jitter (scatter has no jitter keyword)
    rng = np.random.default_rng(42)
    for i, c in enumerate(clubs, start=1):
        subset = shots[shots["club"] == c]
        ys = i + (rng.random(len(subset)) - 0.5) * 0.4
        ax.scatter(subset["carry_yd"], ys, s=22, color="#1f6fb2", alpha=0.7, zorder=3)
    ax.set_xlabel("Carry (yd)")
    ax.set_title("Carry distance by club")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_dispersion(shots, path):
    """Landing scatter per club: x = side (yd, - left / + right), y = carry."""
    clubs = _clubs_by_avg(shots)
    n = len(clubs)
    cols = min(4, n)
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(4 * cols, 3.6 * rows), squeeze=False,
                             sharex=False)
    for idx, ax in enumerate(axes.flat):
        if idx >= n:
            ax.axis("off")
            continue
        club = clubs[idx]
        subset = shots[shots["club"] == club]
        ax.axvline(0, color="#888", lw=1, ls="--")
        ax.scatter(subset["carry_side_yd"], subset["carry_yd"], s=30,
                   color="#c0392b", alpha=0.75)
        ax.scatter([subset["carry_side_yd"].mean()], [subset["carry_yd"].mean()],
                   marker="x", s=90, color="black", zorder=4)
        ax.set_title(f"{club} (n={len(subset)})")
        ax.set_xlabel("Side (yd)")
        ax.set_ylabel("Carry (yd)")
        ax.grid(alpha=0.3)
    fig.suptitle("Dispersion: landing spots (− left / + right of target)")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_carry_trend(shots, path):
    """Average carry per session over time, one line per club."""
    hist = _history(shots)
    if hist is None:
        return _placeholder(path, "Carry trend: not enough sessions")
    fig, ax = plt.subplots(figsize=(10, 5))
    for club, subset in hist.groupby("club"):
        ax.plot(subset["session_date"], subset["avg_carry"], marker="o", label=club)
    ax.set_ylabel("Avg carry (yd)")
    ax.set_title("Average carry per session over time")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_dispersion_trend(shots, path):
    """Side stdev (dispersion size) per session over time, one line per club."""
    hist = _history(shots)
    if hist is None:
        return _placeholder(path, "Dispersion trend: not enough sessions")
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
    for club, subset in hist.groupby("club"):
        axes[0].plot(subset["session_date"], subset["avg_side"], marker="o", label=club)
        axes[1].plot(subset["session_date"], subset["side_stdev"], marker="o", label=club)
    axes[0].axhline(0, color="#888", lw=1, ls="--")
    axes[0].set_ylabel("Avg side (yd)")
    axes[0].set_title("Bias over time (negative = left tendency)")
    axes[1].set_ylabel("Side stdev (yd)")
    axes[1].set_title("Dispersion size over time (lower = tighter)")
    for ax in axes:
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def _history(shots):
    from .stats import club_history
    hist = club_history(shots)
    if hist["session_date"].nunique() < 2:
        return None
    hist = hist.copy()
    hist["session_date"] = hist["session_date"].astype("datetime64[ns]")
    return hist


def _placeholder(path, message):
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.text(0.5, 0.5, message, ha="center", va="center")
    ax.axis("off")
    fig.savefig(path, dpi=130)
    plt.close(fig)


def _clubs_by_avg(shots):
    order = shots.groupby("club")["carry_yd"].mean().sort_values(ascending=False)
    return list(order.index)
