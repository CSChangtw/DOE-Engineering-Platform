"""Compare a confirmation test with what the models predict for the batches really made."""

from typing import Any

import numpy as np
from scipy import stats

from app.models import Confirmation
from app.services.mixes import deviation_warnings
from app.services.optimization import DesignOptimizer


def latest(rows: list[Any], *fields: str) -> dict[tuple, Any]:
    """Current version of each row, by its identifying fields."""
    result: dict[tuple, Any] = {}
    for row in sorted(rows, key=lambda row: row.version):
        result[tuple(getattr(row, field) for field in fields)] = row
    return result


def evaluate(
    confirmation: Confirmation, optimizer: DesignOptimizer, analysis_keys: dict[str, int]
) -> dict[str, Any]:
    """`analysis_keys` maps public analysis IDs to primary keys."""
    settings = confirmation.planned["settings"]
    combination = tuple(settings[name] for name in optimizer.levels)
    planned = {name: settings[name] for name in optimizer.continuous}
    mixes = {key[0]: mix.actual for key, mix in latest(confirmation.mixes, "batch").items()}
    values = latest(confirmation.values, "analysis_id", "batch", "specimen").values()
    batches = list(dict.fromkeys([*(value.batch for value in values), *mixes]))

    def points(labels: list[str]) -> np.ndarray:
        return optimizer.points([mixes.get(label, planned) for label in labels])

    checks, complete, passed = [], True, True
    warnings: list[str] = []
    for index, (criterion, goal) in enumerate(
        zip(optimizer.criteria, optimizer.goals, strict=True)
    ):
        check: dict[str, Any] = {
            "name": optimizer.labels[index],
            "unit": criterion.unit,
            "source": "formula" if criterion.analysis_id is None else "model",
            "analysis_id": criterion.analysis_id,
            "goal": criterion.goal,
            **dict.fromkeys(("predicted", "interval", "measured", "inside", "meets_goal")),
            "batches": [],
        }
        checks.append(check)
        if criterion.analysis_id is None:
            if batches:
                predicted = optimizer.values(points(batches), combination)[:, index].mean()
                if np.isfinite(predicted):
                    check["predicted"] = float(predicted)
                    check["meets_goal"] = bool(goal.accepts(np.array([predicted]))[0])
                else:
                    check["meets_goal"] = False
                    warnings.append(f"「{check['name']}」的公式在實際配比下無法計算，視為不符合要求。")
                passed &= check["meets_goal"]
            continue

        grouped: dict[str, list[float]] = {}
        for value in values:
            if value.analysis_id == analysis_keys[criterion.analysis_id]:
                grouped.setdefault(value.batch, []).append(value.value)
        complete &= len(grouped) >= confirmation.batches
        if not grouped:
            continue
        means = np.array([np.mean(group) for group in grouped.values()])
        coded = optimizer.coded(points(list(grouped)), combination)
        model = optimizer.models[criterion.analysis_id]
        predicted = float(model.predict(coded).mean())
        # The batches share the model's error; only their own scatter averages out.
        width = float(np.sqrt(model.mean_leverage(coded) + 1 / len(means)))
        half = float(stats.t.ppf(0.975, model.residual_df)) * model.rmse * width
        measured = float(means.mean())
        accepted = goal.accepts(means)
        check |= {
            "predicted": predicted,
            "interval": [predicted - half, predicted + half],
            "measured": measured,
            "inside": abs(measured - predicted) <= half,
            "meets_goal": bool(goal.accepts(np.array([measured]))[0]),
            "batches": [
                {"batch": label, "mean": float(mean), "specimens": len(group),
                 "meets_goal": bool(ok)}
                for (label, group), mean, ok in zip(
                    grouped.items(), means, accepted, strict=True
                )
            ],
        }
        checks[-1] = check
        passed &= check["inside"] and check["meets_goal"]

    for label, actual in mixes.items():
        warnings += deviation_warnings(f"拌次 {label} ", actual, planned, optimizer.coding)
        if not optimizer.inside(points([label]))[0]:
            warnings.append(f"拌次 {label} 的實際配比超出試驗範圍，預測屬於外插，較不可靠。")
    for check in checks:
        failing = [row["batch"] for row in check["batches"] if not row["meets_goal"]]
        if failing and check["meets_goal"]:
            warnings.append(
                f"「{check['name']}」平均值符合要求，但拌次 {'、'.join(failing)} 不符合。"
            )
    status = "pending" if not complete else "confirmed" if passed else "not_confirmed"
    return {"status": status, "checks": checks, "warnings": warnings}
