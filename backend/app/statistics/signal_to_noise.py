"""Taguchi analysis: signal-to-noise ratios, level averages and their ANOVA."""

from collections.abc import Sequence
from itertools import product
from typing import Any

import numpy as np
from scipy import stats

from app.doe_engine.errors import DOEError

GOALS = ("larger", "smaller", "nominal")


def signal_to_noise(values: Sequence[float], goal: str) -> float:
    """Decibels; higher is better for every goal. `nominal` compares mean with scatter."""
    y = np.asarray(values, dtype=float)
    if goal == "larger":
        if (y <= 0).any():
            raise DOEError("DOE_INVALID_INPUT", "望大特性的數據必須都大於 0。")
        return float(-10 * np.log10(np.mean(1 / y**2)))
    if goal == "smaller":
        if (y < 0).any() or not y.any():
            raise DOEError("DOE_INVALID_INPUT", "望小特性的數據不可為負值，也不可全部為 0。")
        return float(-10 * np.log10(np.mean(y**2)))
    if len(y) < 2:
        raise DOEError("DOE_INVALID_INPUT", "望目特性的每個組合至少需要兩筆重複數據。")
    variance = y.var(ddof=1)
    if y.mean() == 0 or variance <= 1e-24 * y.mean() ** 2:
        raise DOEError(
            "DOE_INVALID_INPUT", "有組合的重複數據完全相同或平均為 0，無法計算望目特性。"
        )
    return float(10 * np.log10(y.mean() ** 2 / variance))


def analyse_levels(
    names: list[str], settings: list[dict[str, Any]], groups: list[list[float]], goal: str
) -> dict[str, Any]:
    """`settings` are the distinct combinations of an orthogonal design, `groups` their data."""
    ratios = np.array([signal_to_noise(group, goal) for group in groups])
    means = np.array([np.mean(group) for group in groups])
    n, grand = len(ratios), float(ratios.mean())
    total = float(((ratios - grand) ** 2).sum())

    levels, masks = {}, {}
    for name in names:
        column = [row[name] for row in settings]
        levels[name] = list(dict.fromkeys(column))
        if all(isinstance(level, (int, float)) for level in levels[name]):
            levels[name].sort()
        masks[name] = [np.array([v == level for v in column]) for level in levels[name]]
    # Level averages are comparable only if other factors are balanced within every level.
    for i, first in enumerate(names):
        for second in names[i + 1 :]:
            expected = [
                abs((a & b).sum() - a.sum() * b.sum() / n) < 1e-9
                for a, b in product(masks[first], masks[second])
            ]
            if not all(expected):
                raise DOEError(
                    "DOE_RANK_DEFICIENT",
                    "數據的因子水準不平衡，各水準的平均無法公平比較；請補齊試驗，或改用迴歸分析。",
                    factors=[first, second],
                )

    factors, rows, used = [], [], 0
    for name in names:
        averages = [float(ratios[mask].mean()) for mask in masks[name]]
        ss = sum(
            float(mask.sum()) * (average - grand) ** 2
            for mask, average in zip(masks[name], averages, strict=True)
        )
        best = int(np.argmax(averages))
        factors.append(
            {
                "name": name,
                "levels": [
                    {"level": level, "signal_to_noise": average, "mean": float(means[mask].mean())}
                    for level, average, mask in zip(
                        levels[name], averages, masks[name], strict=True
                    )
                ],
                "delta": max(averages) - min(averages),
                "best": levels[name][best],
            }
        )
        df = len(averages) - 1
        used += df
        rows.append({"source": name, "df": df, "ss": ss, "ms": ss / df})
    order = sorted(factors, key=lambda factor: -factor["delta"])
    for factor in factors:
        factor["rank"] = order.index(factor) + 1

    error_df = n - 1 - used
    error_ss = max(total - sum(row["ss"] for row in rows), 0.0)
    exact = error_ss <= 1e-12 * max(total, 1e-300)
    error_ms = error_ss / error_df if error_df and not exact else None
    for row in rows:
        f = row["ms"] / error_ms if error_ms else None
        row["f"] = f
        row["p"] = float(stats.f.sf(f, row["df"], error_df)) if f is not None else None
        row["contribution"] = row["ss"] / total * 100 if total else None
    rows.append(
        {"source": "殘差", "df": error_df, "ss": error_ss,
         "ms": error_ss / error_df if error_df else None, "f": None, "p": None,
         "contribution": error_ss / total * 100 if total else None}
    )
    rows.append(
        {"source": "總和（校正）", "df": n - 1, "ss": total, "ms": None, "f": None, "p": None,
         "contribution": None}
    )

    best = {factor["name"]: factor["best"] for factor in factors}
    chosen = [
        next(level for level in factor["levels"] if level["level"] == factor["best"])
        for factor in factors
    ]
    base = float(np.mean(means))
    return {
        "runs": [
            {
                "settings": row,
                "values": list(group),
                "mean": float(mean),
                "std": float(np.std(group, ddof=1)) if len(group) > 1 else None,
                "signal_to_noise": float(ratio),
            }
            for row, group, mean, ratio in zip(settings, groups, means, ratios, strict=True)
        ],
        "factors": factors,
        "anova": rows,
        "optimum": {
            "settings": best,
            # Additive prediction: every factor contributes its own gain over the average.
            "signal_to_noise": grand + sum(level["signal_to_noise"] - grand for level in chosen),
            "mean": base + sum(level["mean"] - base for level in chosen),
            "tested": best in settings,
        },
    }
