"""Signal-to-noise analysis of stored responses."""

import json
from typing import Any

from app.doe_engine.errors import DOEError
from app.models import Design
from app.statistics.signal_to_noise import analyse_levels

METHODS = ("D00", "D01", "D02", "D03")


def analyse_signal(
    design: Design, observations: list[dict[str, Any]], goal: str
) -> dict[str, Any]:
    """`observations` are batches with their specimens, at the design's settings."""
    if design.method_id not in METHODS:
        raise DOEError(
            "DOE_METHOD_NOT_SUPPORTED",
            "S/N 比分析只適用於田口、全因子、部分因子設計與登錄的既有試驗。",
            method=design.method_id,
        )
    warnings = []
    planned = {
        json.dumps(run.actual, sort_keys=True): run.actual
        for run in design.runs
        if run.point_type in ("factorial", "recorded")
    }
    batches: dict[str, list[dict[str, Any]]] = {key: [] for key in planned}
    centers = 0
    for row in observations:
        key = json.dumps(row["actual"], sort_keys=True)
        if key in batches:
            batches[key].append(row)
        else:
            centers += 1
    missing = sum(not rows for rows in batches.values())
    if missing:
        raise DOEError(
            "DOE_INVALID_INPUT",
            f"有 {missing} 個因子組合沒有數據，各水準的平均無法公平比較；"
            "請補齊試驗，或改用迴歸分析。",
            missing=missing,
        )
    if centers:
        warnings.append(f"未納入中心點的 {centers} 個拌次。")

    # Repeats must be independent batches where possible: specimens share their batch's error.
    if all(len(rows) > 1 for rows in batches.values()):
        unit = "batch"
        groups = [[row["mean"] for row in rows] for rows in batches.values()]
    else:
        if any(len(rows) > 1 for rows in batches.values()):
            warnings.append("部分組合只有一個拌次，因此改以全部試體計算變異。")
        unit = "specimen"
        groups = [
            [specimen["value"] for row in rows for specimen in row["specimens"]]
            for rows in batches.values()
        ]
        if all(len(group) > 1 for group in groups):
            warnings.append(
                "每個組合沒有重複拌次，S/N 比只反映同拌次試體之間的變異，不包含拌次之間的變異，"
                "可能高估製程的穩定性。"
            )
        else:
            unit = "none"
            warnings.append(
                "有組合只有一筆數據，S/N 比只是平均值的轉換，不含任何變異資訊。"
            )
    if len({len(group) for group in groups}) > 1:
        warnings.append("各組合的重複次數不同，S/N 比的可靠程度不一。")
    if any(row["block"] is not None for row in observations):
        warnings.append("設計有區集；區集之間的差異會計入 S/N 比的變異。")

    names = [factor["name"] for factor in design.factors]
    # Text levels are shown in the order the user listed them, not the random run order.
    order = {f["name"]: f["levels"] for f in design.factors if f.get("type") == "categorical"}
    result = analyse_levels(names, list(planned.values()), groups, goal, order)
    for factor in result["factors"]:
        if len(factor["ties"]) == len(factor["levels"]):
            warnings.append(f"「{factor['name']}」各水準的 S/N 比相同，不能據此選擇水準。")
        elif factor["ties"]:
            tied = "、".join(x if isinstance(x, str) else f"{x:g}" for x in factor["ties"])
            warnings.append(
                f"「{factor['name']}」的 {tied} 並列最佳，請依成本或施工性選擇。"
            )
    if not result["anova"][-2]["df"]:
        warnings.append("沒有誤差自由度，無法做 F 檢定；請以變異量（Δ）與貢獻率判斷。")
    if design.method_id != "D01":
        warnings.append("分析假設因子之間沒有明顯的交互作用。")
    if not result["optimum"]["tested"]:
        warnings.append("建議組合沒有實際試驗過，預測值以各因子效應相加估計，請做確認試驗。")
    return {"goal": goal, "replication": unit, **result, "warnings": warnings}
