"""Static charts for reports."""

import io
from itertools import combinations
from typing import Any

import matplotlib
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

from app.doe_engine.errors import DOEError
from app.models import Analysis, SignalAnalysis
from app.reporting.document import Surface
from app.reporting.fonts import font_files
from app.services.prediction import response_surface

BLUE, INK, MUTED, GRID, AXIS = "#257de0", "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUES = LinearSegmentedColormap.from_list(
    "blues", ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
)
MAX_SURFACES = 3
_ready = False


def _use_fonts() -> None:
    global _ready
    if _ready:
        return
    names = []
    for path in font_files():
        font_manager.fontManager.addfont(path)
        names.append(font_manager.FontProperties(fname=path).get_name())
    matplotlib.rcParams.update({"font.family": names, "axes.unicode_minus": True, "font.size": 9})
    _ready = True


def _figure(panels: int) -> tuple[Figure, list[Any]]:
    _use_fonts()
    figure = Figure(figsize=(7.1, 2.75 if panels > 1 else 3.6), dpi=200, layout="constrained")
    FigureCanvasAgg(figure)
    axes = list(np.atleast_1d(figure.subplots(1, panels)))
    for axis in axes:
        axis.set_axisbelow(True)
        axis.tick_params(colors=MUTED, labelsize=8, length=0)
        axis.spines[["top", "right"]].set_visible(False)
        axis.spines[["left", "bottom"]].set_color(AXIS)
        axis.locator_params(nbins=5)
    return figure, axes


def _png(figure: Figure) -> bytes:
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", facecolor="white")
    return buffer.getvalue()


def _label(axis: Any, title: str, x: str, y: str) -> None:
    axis.set_title(title, fontsize=10, color=INK, loc="left")
    # User text may contain "$", which would otherwise start a formula.
    axis.set_xlabel(x, color=INK, fontsize=9, parse_math=False)
    axis.set_ylabel(y, color=INK, fontsize=9, parse_math=False)


def diagnostics(analysis: Analysis, unit: str) -> bytes:
    observations = analysis.result["diagnostics"]["observations"]
    measured = np.array([row["mean"] for row in analysis.data])
    fitted, residual, score = (
        np.array([row[key] for row in observations], dtype=float)
        for key in ("fitted", "residual", "normal_score")
    )
    figure, axes = _figure(3)
    for axis in axes:
        axis.grid(color=GRID, linewidth=0.8)
    style = {"s": 26, "color": BLUE, "edgecolor": "white", "linewidth": 0.8, "zorder": 3}
    both = np.concatenate([measured, fitted])
    axes[0].plot([both.min(), both.max()], [both.min(), both.max()], color=MUTED, linewidth=1)
    axes[0].scatter(fitted, measured, **style)
    _label(axes[0], "實測值與模型預測值", f"模型預測值{unit}", f"實測平均{unit}")
    axes[1].axhline(0, color=MUTED, linewidth=1)
    axes[1].scatter(fitted, residual, **style)
    _label(axes[1], "殘差與模型預測值", f"模型預測值{unit}", f"殘差{unit}")
    # Line through the quartiles, as R's qqline draws it.
    q = np.percentile(residual, [25, 75])
    s = np.percentile(score, [25, 75])
    if s[1] > s[0]:
        slope = (q[1] - q[0]) / (s[1] - s[0])
        ends = np.array([score.min(), score.max()])
        axes[2].plot(ends, q[0] + slope * (ends - s[0]), color=MUTED, linewidth=1)
    axes[2].scatter(score, residual, **style)
    _label(axes[2], "殘差常態機率圖", "常態分數", f"殘差{unit}")
    return _png(figure)


def surface_pairs(analysis: Analysis) -> list[tuple[str, str]]:
    """Pairs of continuous factors, the ones with the largest coefficients first."""
    names = list(analysis.result["coding"])
    size = dict.fromkeys(names, 0.0)
    for row in analysis.result["coefficients"]:
        factors = {part.rstrip("²³") for part in row["term"].split("×")}
        for name in names:
            if name in factors or row["term"] in (f"{name}²", f"{name}³", name):
                size[name] = max(size[name], abs(row["estimate"]))
    # The coefficients of a mixture's components matter only relative to each other.
    components = analysis.result.get("mixture", {}).get("components", [])
    level = {
        row["term"]: row["estimate"]
        for row in analysis.result["coefficients"]
        if row["term"] in components
    }
    for name in components:
        others = [abs(row["estimate"]) for row in analysis.result["coefficients"]
                  if name in row["term"].split("×") and row["term"] != name]
        size[name] = max([abs(level[name] - np.mean(list(level.values()))), *others])
    ranked = sorted(names, key=lambda name: -size[name])
    return sorted(combinations(ranked, 2), key=lambda pair: -size[pair[0]] - size[pair[1]])


def surfaces(
    analysis: Analysis, labels: dict[str, str], quantity: str
) -> tuple[bytes, list[dict[str, Any]], list[str | None], list[Surface]] | None:
    """Contour plots, with the factors held fixed, the balance (in mixtures) and values of each.

    None if every combination in all of the plots would break a constraint.
    """
    pairs, results = [], []
    for x, y in surface_pairs(analysis):
        try:
            results.append(response_surface(analysis, x, y, {}))
        except DOEError:  # nothing feasible at the average of the other factors
            continue
        pairs.append((x, y))
        if len(pairs) == MAX_SURFACES:
            break
    if not pairs:
        return None
    grids = [np.array(r["predicted"], dtype=float) for r in results]
    low = min(np.nanmin(grid) for grid in grids)
    high = max(np.nanmax(grid) for grid in grids)
    if high - low < 1e-9 * max(abs(high), 1):
        low, high = low - 0.5, high + 0.5
    levels = matplotlib.ticker.MaxNLocator(9).tick_values(low, high)
    figure, axes = _figure(len(pairs))
    for axis, (x, y), result, grid in zip(axes, pairs, results, grids, strict=True):
        filled = axis.contourf(result["x"], result["y"], grid, levels=levels, cmap=BLUES)
        axis.contour(
            result["x"], result["y"], grid, levels=levels, colors="white", linewidths=0.6
        )
        _label(axis, "", labels[x], labels[y])
    bar = figure.colorbar(filled, ax=axes, fraction=0.05, pad=0.02)
    bar.set_label(quantity, color=INK, fontsize=9, parse_math=False)
    bar.outline.set_visible(False)
    bar.ax.tick_params(colors=MUTED, labelsize=8, length=0)
    return (
        _png(figure),
        [result["fixed"] for result in results],
        [result["balance"] for result in results],
        [
            Surface((labels[x], labels[y], quantity), r["x"], r["y"], r["predicted"])
            for (x, y), r in zip(pairs, results, strict=True)
        ],
    )


def level_averages(signal: SignalAnalysis, units: dict[str, str | None]) -> bytes:
    """Average signal-to-noise ratio at each level, one group of points per factor."""
    _use_fonts()
    figure = Figure(figsize=(7.1, 3.0), dpi=200, layout="constrained")
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    axis.set_axisbelow(True)
    axis.grid(color=GRID, linewidth=0.8, axis="y")
    axis.spines[["top", "right"]].set_visible(False)
    axis.spines[["left", "bottom"]].set_color(AXIS)
    ratios = [run["signal_to_noise"] for run in signal.result["runs"]]
    axis.axhline(float(np.mean(ratios)), color=MUTED, linewidth=1)
    ticks, texts, start = [], [], 0
    for factor in signal.result["factors"]:
        x = list(range(start, start + len(factor["levels"])))
        y = [level["signal_to_noise"] for level in factor["levels"]]
        axis.plot(x, y, color=BLUE, linewidth=1.6, marker="o", markersize=5,
                  markeredgecolor="white", zorder=3)
        unit = units.get(factor["name"])
        axis.text(
            (x[0] + x[-1]) / 2, 1.02, factor["name"] + (f"（{unit}）" if unit else ""),
            transform=axis.get_xaxis_transform(), ha="center", va="bottom", fontsize=8,
            color=INK, parse_math=False,
        )
        ticks += x
        texts += [f"{v:g}" if isinstance(v, (int, float)) else v
                  for v in (level["level"] for level in factor["levels"])]
        start += len(x) + 1
    axis.set_xticks(ticks, texts)
    for text in axis.get_xticklabels():
        text.set_parse_math(False)
    axis.tick_params(colors=MUTED, labelsize=8, length=0)
    _label(axis, "", "因子水準（橫線為總平均）", "平均 S/N 比（dB）")
    return _png(figure)
