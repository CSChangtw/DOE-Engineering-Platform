"""Compose a report from stored records.

Every number comes from a record or its stored result; nothing is recalculated here. Measured
values, model predictions and recommended settings are always named as such.
"""

import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import as_utc
from app.doe_engine.registry import RECORDED
from app.models import Analysis, Design, Project, SignalAnalysis
from app.reporting import charts
from app.reporting.document import (
    Bullets,
    Document,
    Figure,
    Heading,
    PageBreak,
    Paragraph,
    Table,
)
from app.schemas.confirmation import ConfirmationRead
from app.schemas.mix import MixRead
from app.schemas.optimization import OptimizationRead
from app.services.interpretation import interpret
from app.statistics.regression import BLEND
from app.statistics.significance import ALPHA, is_significant

TIMEZONE = ZoneInfo(os.getenv("REPORT_TIMEZONE", "Asia/Taipei"))
SPECIMENS_PER_ROW = 12

METHODS = {
    "D00": "登錄的既有試驗",
    "D01": "全因子設計",
    "D02": "部分因子設計",
    "D03": "田口式設計",
    "D04": "迴歸正交設計",
    "D05": "多項式迴歸設計",
    "D06": "配方設計",
    "D07": "均勻設計",
    "D08": "反應曲面法",
    "D09": "Box-Behnken 設計",
    "D10": "中央合成設計（CCD）",
}
FACTOR_TYPES = {"categorical": "類別", "mixture": "配方成分"}
MIXTURE_DESIGNS = {
    "simplex_lattice": "單體格子",
    "simplex_centroid": "單體形心",
    "extreme_vertices": "極端頂點",
    "combined": "配方與製程合併",
}
MODELS = {"linear": "一次", "quadratic": "二次", "cubic": "三次", "special_cubic": "特殊三次"}
SIGNAL_GOALS = {"larger": "望大", "smaller": "望小", "nominal": "望目"}
REPLICATION = {
    "batch": "獨立拌次的平均值",
    "specimen": "同一組合的各試體",
    "none": "單一數據（沒有變異資訊）",
}
POINT_TYPES = {
    "factorial": "因子點",
    "axial": "軸點",
    "center": "中心點",
    "edge": "邊點",
    "vertex": "頂點",
    "blend": "混合點",
    "optimal": "最適點",
    "uniform": "均勻點",
    "recorded": "登錄的組合",
}
GOALS = {"maximize": "越高越好", "minimize": "越低越好", "target": "接近目標值", "range": "限制範圍"}
CONSTRUCTIONS = {
    "u_table": "標準 U 表構造",
    "u_star": "標準 U* 表構造",
    "optimized": "自行搜尋產生，不是標準 U 表",
    "constrained": "在符合限制的範圍內搜尋產生，不是標準 U 表",
}
RSM_DESIGNS = {"ccd": "可旋轉中央合成", "ccd_face": "面心中央合成", "bbd": "Box-Behnken"}
NATURE = {"maximum": "最大值", "minimum": "最小值", "saddle": "鞍點（往不同方向會升高或降低）"}
STATUS = {"pending": "數據未齊全", "confirmed": "確認通過", "not_confirmed": "確認未通過"}
ROMAN = {3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X"}
TOTALS = ("區集", "模型", "殘差", "總和（校正）")


@dataclass
class Measurement:
    name: str
    age_days: float
    unit: str | None
    run_order: int
    batch: str
    specimen: str
    value: float
    version: int
    superseded: bool
    reason: str | None
    created_at: datetime
    created_by: str | None


@dataclass
class ReportData:
    project: Project
    design: Design
    ids: dict[str, str]  # "project" and "design"
    author: str
    created_at: datetime
    title: str
    organization: str | None
    notes: str | None
    measurements: list[Measurement]
    mixes: list[MixRead]
    analyses: dict[str, Analysis]
    signals: dict[str, SignalAnalysis]
    optimizations: list[OptimizationRead]
    confirmations: list[ConfirmationRead]
    outdated: dict[str, list[str]] = field(default_factory=dict)
    omitted: list[str] = field(default_factory=list)


def num(value: float | str | None, digits: int = 4) -> str:
    """The same rounding as the web interface."""
    if value is None:
        return "—"
    if isinstance(value, str):
        return value
    size = abs(value)
    if size == 0:
        return "0"
    if size >= 1e6 or size < 1e-4:
        return f"{value:.2e}"
    return f"{float(f'{value:.{6 if size >= 1000 else digits}g}'):.10g}"


def p_value(p: float | None) -> str:
    return "—" if p is None else "<0.0001" if p < 0.0001 else f"{p:.4f}"


def when(moment: datetime) -> str:
    return moment.astimezone(TIMEZONE).strftime("%Y-%m-%d %H:%M")


def age(days: float) -> str:
    return f"{days:g} 天" if days else "新拌"


def between(interval: list[float] | None) -> str:
    return f"{num(interval[0])} 至 {num(interval[1])}" if interval else "—"


def with_unit(name: str, unit: str | None) -> str:
    return f"{name}（{unit}）" if unit else name


class Report:
    def __init__(self, data: ReportData):
        self.data = data
        self.factor_units = {f["name"]: f.get("unit") for f in data.design.factors}
        self.units = {(m.name, m.age_days): m.unit for m in data.measurements if m.unit}
        self.document = Document(data.title, data.author)
        self.add = self.document.add

    def build(self) -> Document:
        self._cover()
        self._summary()
        self._design()
        self._measurements()
        self._analyses()
        self._optimizations()
        self._confirmations()
        self._trace()
        self._appendix()
        return self.document

    # --- Helpers ---

    def _factor(self, name: str) -> str:
        return with_unit(name, self.factor_units.get(name))

    def _name(self, analysis: Analysis | SignalAnalysis) -> str:
        return f"{analysis.response}（{age(analysis.age_days)}）"

    def _unit(self, analysis: Analysis | SignalAnalysis) -> str | None:
        return self.units.get((analysis.response, analysis.age_days))

    def _settings(self, settings: dict[str, float | str]) -> str:
        return "、".join(f"{self._factor(k)} {num(v)}" for k, v in settings.items())

    def _warnings(self, items: list[str]) -> None:
        if items:
            self.add(Paragraph("注意事項："), Bullets(items, warning=True))

    # --- Sections ---

    def _cover(self) -> None:
        data = self.data
        rows = [
            ["專案", f"{data.project.name}（{data.ids['project']}）"],
            ["實驗設計", f"{METHODS[data.design.method_id]}（{data.ids['design']}）"],
            ["報告日期", when(data.created_at)],
            ["製作人", data.author],
        ]
        if data.organization:
            rows.insert(0, ["單位", data.organization])
        self.add(Table(None, ["項目", "內容"], rows))
        if data.project.description:
            self.add(Paragraph(f"專案說明：{data.project.description}"))
        if data.notes:
            self.add(Paragraph(f"備註：{data.notes}"))
        self.add(
            Table(None, ["製作", "審核", "核准"], [["\n\n\n"] * 3]),
            Paragraph(
                "本報告由系統依保存的紀錄自動彙整。「實測值」為使用者輸入的試驗數據；"
                "「模型預測值」由迴歸模型計算，不是實測結果；「最佳化建議值」為依使用者"
                "設定的要求計算出的配比，須經確認試驗驗證。",
                "note",
            ),
        )

    def _summary(self) -> None:
        data = self.data
        current = [m for m in data.measurements if not m.superseded]
        batches = {(m.run_order, m.batch) for m in current}
        runs = {m.run_order for m in current}
        lines = [
            (f"採用{METHODS[data.design.method_id]}，{len(data.design.factors)} 個因子、"
            f"{data.design.design_size} 次試驗；已有 {len(runs)} 個試驗組合、"
            f"{len(batches)} 個獨立拌次的實測數據。")
        ]
        for analysis in data.analyses.values():
            result = analysis.result
            text = (
                f"{self._name(analysis)}：模型的調整 R² 為 "
                f"{num(result['summary']['adjusted_r2'], 3)}"
            )
            if "cross_validation" in result:
                text += f"，預測 R² 為 {num(result['cross_validation']['predicted_r2'], 3)}"
            if "anova" in result:
                terms = [
                    row["source"]
                    for row in result["anova"]
                    if row["source"] not in TOTALS and is_significant(row["p"])
                ]
                text += (
                    f"；達統計顯著（p < {ALPHA}）的項目："
                    + ("、".join(terms) if terms else "無")
                )
            lines.append(text + "。")
        for signal in data.signals.values():
            result = signal.result
            ranked = sorted(result["factors"], key=lambda factor: factor["rank"])
            lines.append(
                f"{self._name(signal)} S/N 比（{SIGNAL_GOALS[result['goal']]}）：影響由大到小為"
                f"{'、'.join(factor['name'] for factor in ranked)}；S/N 比最高的水準組合："
                f"{self._settings(result['optimum']['settings'])}。"
            )
        for item in data.optimizations:
            solution = item.solution
            met = all(row.satisfied for row in solution.criteria)
            lines.append(
                f"最佳化（{item.optimization_id}）"
                + ("建議配比：" if met else "找不到符合所有要求的配比，最接近的結果為：")
                + self._settings(solution.settings)
                + "。"
            )
        for item in data.confirmations:
            lines.append(f"確認試驗（{item.confirmation_id}）：{STATUS[item.status]}。")
        if data.optimizations and not data.confirmations:
            lines.append("本報告沒有納入確認試驗，建議配比尚待驗證。")
        self.add(Heading("1. 摘要"), Bullets(lines))
        notes = [f"{key}：{note}。" for key, items in data.outdated.items() for note in items]
        notes += data.omitted
        self._warnings(notes)

    def _design(self) -> None:
        design = self.data.design
        rows = []
        for factor in design.factors:
            levels = factor.get("levels")
            limits = [
                f"{label} {num(factor[key])}"
                for key, label in (("limit_min", "下限"), ("limit_max", "上限"))
                if factor.get(key) is not None
            ]
            rows.append(
                [
                    factor["name"],
                    FACTOR_TYPES.get(factor.get("type"), "連續"),
                    factor.get("unit") or "—",
                    num(factor.get("low")),
                    num(factor.get("high")),
                    "、".join(num(level) for level in levels) if levels else "—",
                    "、".join(limits) or "—",
                ]
            )
        points = Counter(run.point_type for run in design.runs)
        seed = design.details["random_seed"]
        self.add(
            Heading("2. 實驗設計"),
            Table(
                "因子與水準",
                ["因子", "類型", "單位", "#低水準", "#高水準", "指定水準", "可行界限"],
                rows,
            ),
            Paragraph(
                (
                    "試驗組合由使用者登錄，不是系統產生"
                    if design.method_id == RECORDED
                    else f"設計方法為{METHODS[design.method_id]}"
                )
                + f"，共 {design.design_size} 次試驗，包含"
                + "、".join(f"{POINT_TYPES.get(k, k)} {n} 次" for k, n in points.items())
                + (f"。試驗順序已隨機化，亂數種子為 {seed}" if seed is not None else "")
                + "。完整試驗矩陣見附錄 A。"
            ),
        )
        constraints = design.details.get("constraints", [])
        if constraints:
            self.add(
                Paragraph(
                    "因子之間的限制（部分登錄的組合不符合，見注意事項）："
                    if design.details.get("outside_constraints")
                    else "因子之間的限制（所有試驗組合都符合）："
                ),
                Bullets([item["label"] for item in constraints]),
            )
        self._method_details()
        self._warnings(design.details["warnings"])

    def _method_details(self) -> None:
        details = self.data.design.details
        if "alias_chains" in details:
            shared = [" ＝ ".join(chain) for chain in details["alias_chains"] if len(chain) > 1]
            self.add(
                Paragraph(
                    f"為 1/{2 ** details['fraction']} 部分因子設計，解析度 "
                    f"{ROMAN.get(details['resolution'], details['resolution'])}。產生方式："
                    + "；".join(details["generators"])
                    + "。"
                )
            )
            if shared:
                self.add(
                    Paragraph("互相混淆、無法分辨的效應（只列主效應與二因子交互作用）："),
                    Bullets(shared),
                )
        if "stage" in details:
            first = details["stage"] == "first_order"
            self.add(
                Paragraph(
                    "反應曲面法第一階段：以二水準設計與中心點估計改善方向並檢查曲率。"
                    if first
                    else f"反應曲面法第二階段：採用{RSM_DESIGNS[details['design']]}設計，"
                    "估計二次反應曲面。"
                )
            )
        if "orthogonality" in details:
            check = details["orthogonality"]
            self.add(
                Paragraph(
                    f"{'一' if details['order'] == 1 else '二'}次迴歸正交設計"
                    + (f"，軸點距離 {num(details['alpha'])}" if details["order"] == 2 else "")
                    + f"。{len(check['terms'])} 個模型項兩兩"
                    + ("正交" if check["orthogonal"] else "不完全正交")
                    + f"（標準化 XᵀX 的最大非對角項為 {num(check['max_off_diagonal'])}），"
                    f"矩陣秩 {check['rank']}，條件數 {num(check['condition_number'])}。"
                    + ("平方項以扣除平均後計算。" if details["order"] == 2 else "")
                )
            )
        if "optimality" in details:
            choice, model = details["optimality"], details["suggested_model"]
            self.add(
                Paragraph(
                    f"以 {choice['criterion']}-optimal 準則，從 {choice['candidates']} 個候選組合中"
                    f"選出，目標模型為{MODELS[model['type']]}模型"
                    + ("，含交互作用" if model["include_interactions"] else "，不含交互作用")
                    + f"；其中 {choice['repeats']} 次為重複點。D 效率 "
                    f"{num(choice['d_efficiency'], 3)}%，平均預測變異 "
                    f"{num(choice['average_variance'], 3)}（以單一拌次的誤差變異為 1）。"
                )
            )
        if "uniformity" in details:
            spread = details["uniformity"]
            self.add(
                Paragraph(
                    f"設計來源：{CONSTRUCTIONS[spread['construction']]}"
                    + (
                        f"，{spread['table']}，生成元 "
                        + "、".join(map(str, spread["generators"]))
                        if spread["table"]
                        else ""
                    )
                    + (
                        f"。與可行範圍的能量距離 {num(spread['energy_distance'])}（隨機設計平均 "
                        f"{num(spread['random_energy_distance'])}，越小越均勻）"
                        if spread["construction"] == "constrained"
                        else f"。中心化 L2 偏差 {num(spread['centered_l2'])}（隨機設計平均 "
                        f"{num(spread['random_centered_l2'])}，越小越均勻）"
                    )
                    + f"，因子間最大相關係數 {num(spread['max_correlation'], 3)}。"
                )
            )
        if "array" in details:
            self.add(
                Paragraph(
                    f"使用直交表 {details['array']}；因子配置："
                    + "、".join(f"{k} 第 {v} 欄" for k, v in details["columns"].items())
                    + "。"
                )
            )
        if "mixture" in details:
            total = num(details["mixture"]["total"])
            components = details["mixture"].get("components")
            self.add(
                Paragraph(
                    f"配方類型為{MIXTURE_DESIGNS[details['design']]}，"
                    + (f"成分{'、'.join(components)}" if components else "各成分")
                    + f"合計固定為 {total}，設計用於估計{MODELS[details['model']]} Scheffé 模型"
                    + ("加上其他因子。" if components else "。")
                )
            )

    def _measurements(self) -> None:
        data = self.data
        self.add(Heading("3. 試驗數據（實測值）"))
        groups: dict[tuple[str, float], list[Measurement]] = {}
        for item in data.measurements:
            if not item.superseded:
                groups.setdefault((item.name, item.age_days), []).append(item)
        if not groups:
            self.add(Paragraph("尚無試驗數據。"))
            return
        rows = []
        for (name, days), items in groups.items():
            values = [item.value for item in items]
            rows.append(
                [
                    name,
                    age(days),
                    items[0].unit or "—",
                    f"{len({i.run_order for i in items})}／{data.design.design_size}",
                    len({(i.run_order, i.batch) for i in items}),
                    len(items),
                    num(min(values)),
                    num(max(values)),
                ]
            )
        corrected = sum(item.superseded for item in data.measurements)
        self.add(
            Table(
                "實測數據概況",
                ["量測項目", "齡期", "單位", "#完成組合", "#獨立拌次", "#試體", "#最小值", "#最大值"],
                rows,
            ),
            Paragraph(
                "各試體的實測值見附錄 B。同一拌次的試體先取平均，以拌次為分析單位。"
                + (f"有 {corrected} 筆數據經過更正，原值與原因見附錄 C。" if corrected else "")
            ),
        )
        latest = {(mix.run_order, mix.batch): mix for mix in data.mixes}
        if latest:
            names = list(next(iter(latest.values())).actual)
            planned = {run.run_order: run.actual for run in data.design.runs}
            self.add(
                Table(
                    "實際配比（秤料後的實測值；括號內為設計值）",
                    ["#試驗順序", "拌次", *(f"#{self._factor(name)}" for name in names)],
                    [
                        [
                            order,
                            batch,
                            *(
                                f"{num(mix.actual[n], 6)}（{num(planned[order][n], 6)}）"
                                for n in names
                            ),
                        ]
                        for (order, batch), mix in sorted(latest.items())
                    ],
                )
            )

    def _analyses(self) -> None:
        self.add(Heading("4. 統計分析"))
        if not self.data.analyses and not self.data.signals:
            self.add(Paragraph("本報告沒有納入統計分析。"))
        for number, (key, analysis) in enumerate(self.data.analyses.items(), 1):
            self._analysis(f"4.{number}", key, analysis)
        for number, (key, signal) in enumerate(self.data.signals.items(), 1):
            self._signal(f"4.{len(self.data.analyses) + number}", key, signal)

    def _model(self, analysis: Analysis) -> str:
        model = analysis.request["model"]
        if "mixture" in analysis.result:
            text = f"{MODELS[model['type']]} Scheffé 配方模型"
            if "components" not in analysis.result["mixture"]:
                return text
            crossed = "含" if model["include_interactions"] else "不含"
            return f"{text}加上其他因子，{crossed}交互作用"
        text = f"{MODELS[model['type']]}迴歸模型，"
        if not model["include_interactions"]:
            return text + "不含二因子交互作用"
        if model.get("interactions") is None:
            return text + "含二因子交互作用"
        pairs = "、".join("×".join(pair) for pair in model["interactions"])
        return text + (f"含交互作用 {pairs}" if pairs else "不含二因子交互作用")

    def _signal(self, number: str, key: str, signal: SignalAnalysis) -> None:
        result = signal.result
        name, unit = self._name(signal), self._unit(signal)
        depth = max(len(factor["levels"]) for factor in result["factors"])
        self.add(
            Heading(f"{number} {name} S/N 比分析（{SIGNAL_GOALS[result['goal']]}特性）", 2),
            Paragraph(
                f"以{REPLICATION[result['replication']]}計算 S/N 比（dB），數值越高越好。"
                f"分析編號 {key}，{when(as_utc(signal.created_at))}"
                + (f"，{signal.author}" if signal.author else "")
                + "。"
            ),
            Table(
                f"{name}各水準的平均 S/N 比（dB）",
                ["因子", *(f"#水準 {i + 1}" for i in range(depth)), "#變異量 Δ", "#排名",
                 "最佳水準"],
                [
                    [
                        self._factor(factor["name"]),
                        *(
                            f"{num(level['signal_to_noise'])}（{num(level['level'])}）"
                            for level in factor["levels"]
                        ),
                        *[""] * (depth - len(factor["levels"])),
                        num(factor["delta"]),
                        factor["rank"],
                        _best(factor),
                    ]
                    for factor in result["factors"]
                ],
            ),
            Paragraph("括號內為因子的水準值。變異量 Δ 是各水準平均的最大值減最小值。", "note"),
            Figure(
                f"{name}各因子水準的平均 S/N 比。",
                charts.level_averages(signal, self.factor_units),
            ),
            Table(
                f"{name} S/N 比變異數分析",
                ["來源", "#自由度", "#平方和", "#均方", "#F 值", "#p 值", "#貢獻率（%）"],
                [
                    [row["source"], row["df"], num(row["ss"]), num(row["ms"]), num(row["f"]),
                     p_value(row["p"]), num(row["contribution"], 3)]
                    for row in result["anova"]
                ],
            ),
            Paragraph(
                f"S/N 比最高的水準組合：{self._settings(result['optimum']['settings'])}。"
                f"預測 S/N 比 {num(result['optimum']['signal_to_noise'])} dB、預測平均 "
                f"{with_unit(num(result['optimum']['mean']), unit)}（模型預測值，非實測）。"
            ),
        )
        self._warnings(
            [f"{note}。" for note in self.data.outdated.get(key, [])]
            + [
                f"依使用者指定排除 {item['response_id']}：{item['reason']}"
                for item in signal.request["exclude"]
            ]
            + result["warnings"]
        )

    def _analysis(self, number: str, key: str, analysis: Analysis) -> None:
        result = analysis.result
        name, unit = self._name(analysis), self._unit(analysis)
        summary, coding = result["summary"], result["coding"]
        self.add(
            Heading(f"{number} {with_unit(name, unit)}", 2),
            Paragraph(
                f"{self._model(analysis)}；"
                f"以 {summary['observations']} 個獨立拌次、{result['descriptive']['specimens']} "
                f"個試體分析。分析編號 {key}，{when(as_utc(analysis.created_at))}"
                + (f"，{analysis.author}" if analysis.author else "")
                + "。"
            ),
        )
        cv = result.get("cross_validation")
        self.add(
            Table(
                f"{name}模型摘要",
                ["#R²", "#調整 R²", "#預測 R²", "#模型標準誤", "#實測平均", "#拌次間標準差"],
                [
                    [
                        num(summary["r2"], 3),
                        num(summary["adjusted_r2"], 3),
                        num(cv["predicted_r2"], 3) if cv else "—",
                        num(summary["rmse"], 3),
                        num(result["descriptive"]["mean"]),
                        num(result["descriptive"]["std"], 3),
                    ]
                ],
            )
        )
        self._reading(analysis)
        if "anova" in result:
            self._anova(name, result)
        coefficients = result["coefficients"]
        self.add(
            Table(
                f"{name}迴歸係數（編碼值）",
                ["模型項", "#係數", "#標準誤", "#t 值", "#p 值", "#95% 信賴區間", "#VIF"],
                [
                    [
                        row["term"],
                        num(row["estimate"]),
                        num(row["std_error"]),
                        num(row["t"]),
                        p_value(row["p"]),
                        between([row["ci_low"], row["ci_high"]])
                        if row["ci_low"] is not None
                        else "—",
                        num(row.get("vif"), 3),
                    ]
                    for row in coefficients
                ],
            )
        )
        if coding:
            self.add(
                Paragraph(
                    "編碼方式："
                    + "；".join(
                        f"{n} = {num(c['center'])} + {num(c['unit'])} × 編碼值"
                        for n, c in coding.items()
                    )
                    + "。",
                    "note",
                )
            )
        labels = {n: self._factor(n) for n in coding}
        plots = None
        if len(coding) >= 2:
            plots = charts.surfaces(analysis, labels, with_unit(name, unit))
        if plots:
            png, fixed, balances, values = plots
            held = [
                f"{'左中右'[i] if len(fixed) == 3 else '左右'[i]}圖固定 {self._settings(f)}"
                if len(fixed) > 1
                else f"固定 {self._settings(f)}"
                for i, f in enumerate(fixed)
                if f
            ]
            more = len(coding) * (len(coding) - 1) // 2 - len(fixed)
            caption = f"{name}反應曲面（模型預測值，非實測）"
            if balances[0]:
                caption += "。各圖依序由" + "、".join(balances) + "補足配方總量"
            if held:
                caption += "。" + "；".join(held)
            if more:
                caption += f"。只列影響最大的 {len(fixed)} 組因子，另有 {more} 組未列出"
            caption += "。不可行的配方留白。" if balances[0] else "。離試驗點太遠的區域留白。"
            self.add(Figure(caption, png, values))
        self._surface_reading(name, unit, result)
        if "diagnostics" in result:
            diagnostics = result["diagnostics"]
            suffix = f"（{unit}）" if unit else ""
            self.add(Figure(f"{name}模型診斷圖。", charts.diagnostics(analysis, suffix)))
            self.add(
                Bullets(
                    [
                        _test("殘差常態性", diagnostics["normality"], "殘差可能不符合常態分布"),
                        _test(
                            "等變異性", diagnostics["equal_variance"], "變異可能隨預測值改變"
                        ),
                    ]
                )
            )
        excluded = [
            f"依使用者指定排除 {item['response_id']}：{item['reason']}"
            for item in analysis.request["exclude"]
        ]
        self._warnings(
            [f"{note}。" for note in self.data.outdated.get(key, [])]
            + excluded
            + result["warnings"]
        )

    def _reading(self, analysis: Analysis) -> None:
        design = self.data.design
        reading = interpret(analysis, design.factors, design.method_id)
        marks = {"caution": "注意：", "problem": "問題："}

        def lines(points: list[dict[str, str]]) -> list[str]:
            return [marks.get(point["kind"], "") + point["text"] for point in points]

        self.add(Paragraph(f"結果解讀（依固定規則產生）：{reading['verdict']}"))
        for title, items in (
            ("模型是否可信：", lines(reading["reliability"])),
            ("因子的影響（模型預測值，非實測）：", lines(reading["effects"])),
            ("建議的下一步：", reading["next_steps"]),
        ):
            if items:
                self.add(Paragraph(title), Bullets(items))

    def _surface_reading(self, name: str, unit: str | None, result: dict[str, Any]) -> None:
        """The stationary point of a quadratic model, or the steepest path of a linear one."""
        if canonical := result.get("canonical"):
            text = (
                f"正準分析：二次曲面的駐點為{NATURE[canonical['nature']]}，位於"
                f"{self._settings(canonical['settings'])}，預測值 "
                f"{with_unit(num(canonical['predicted']), unit)}（模型預測值，非實測）；特徵值為 "
                + "、".join(num(axis["eigenvalue"]) for axis in canonical["axes"])
                + "。"
            )
            if canonical["ridge"]:
                text += "有方向的曲率接近零，沿該方向改變配比時預測值變化不大。"
            if not canonical["inside"]:
                text += "駐點在試驗範圍外，屬於外插，不可直接採用。"
            self.add(Paragraph(text))
        if path := result.get("steepest"):
            names = list(path["ascent"][0]["settings"])
            rows = [
                [
                    label,
                    *(num(point["settings"][n]) for n in names),
                    num(point["predicted"]),
                    "範圍內" if point["inside"] else "外插",
                ]
                for label, key in (("上升", "ascent"), ("下降", "descent"))
                for point in path[key][1:]
            ]
            if rows:
                self.add(
                    Table(
                        f"{name}的最陡上升與下降路徑（模型預測值，非實測）",
                        ["方向", *(f"#{self._factor(n)}" for n in names), "#預測值", "試驗範圍"],
                        rows,
                    )
                )
            if not path["significant"]:
                self.add(Paragraph("沒有因子的主效應達統計顯著，路徑方向不可靠。", "note"))

    def _anova(self, name: str, result: dict[str, Any]) -> None:
        lack = result.get("lack_of_fit") or {}
        rows = []
        for row in result["anova"]:
            rows.append(row)
            if row["source"] == "殘差":
                if lack.get("lack_of_fit"):
                    rows.append(lack["lack_of_fit"])
                if lack.get("pure_error"):
                    rows.append({"source": "純誤差", **lack["pure_error"]})
        self.add(
            Table(
                f"{name}變異數分析（調整後平方和）",
                ["來源", "#自由度", "#平方和", "#均方", "#F 值", "#p 值", f"判讀（α = {ALPHA}）"],
                [
                    [
                        row["source"] if row["source"] in TOTALS else f"　{row['source']}",
                        row["df"],
                        num(row["ss"]),
                        num(row.get("ms")),
                        num(row.get("f")),
                        p_value(row.get("p")),
                        ""
                        if row.get("p") is None
                        else "顯著"
                        if is_significant(row["p"])
                        else "不顯著",
                    ]
                    for row in rows
                ],
            )
        )
        if lack.get("note"):
            self.add(Paragraph(f"失適性：{lack['note']}", "note"))
        if any(row["source"].startswith(f"{BLEND}×") for row in result["anova"]):
            self.add(
                Paragraph(
                    "其他因子的列檢定它在所有配方下的影響；「配方×因子」檢定這個影響是否隨配方改變。"
                    "兩列的平方和有重疊，不可相加。",
                    "note",
                )
            )
        self.add(
            Paragraph(
                "統計顯著表示不太可能是隨機誤差，不代表影響大到有工程意義，請同時看係數大小。",
                "note",
            )
        )

    def _optimizations(self) -> None:
        self.add(Heading("5. 多目標最佳化"))
        if not self.data.optimizations:
            self.add(Paragraph("本報告沒有納入最佳化。"))
        for number, item in enumerate(self.data.optimizations, 1):
            solution, request = item.solution, item.request
            met = all(row.satisfied for row in solution.criteria)
            self.add(
                Heading(f"5.{number} {'、'.join(item.criteria)}", 2),
                Paragraph(
                    f"以滿意度函數在試驗範圍內尋找最佳組合。編號 {item.optimization_id}，"
                    f"{when(item.created_at)}"
                    + (f"，{item.created_by}" if item.created_by else "")
                    + "。"
                ),
                Table(
                    "使用者設定的要求",
                    ["項目", "依據", "要求", "#下限", "#目標", "#上限", "#重要性"],
                    [
                        [
                            with_unit(row.name, row.unit),
                            c["analysis_id"] or f"公式 {c['formula']}",
                            GOALS[c["goal"]],
                            num(c["low"]),
                            num(c["target"]),
                            num(c["high"]),
                            "—" if c["goal"] == "range" else num(c["importance"]),
                        ]
                        for row, c in zip(solution.criteria, request["criteria"], strict=True)
                    ],
                ),
            )
            limits = [
                f"{name} "
                + (
                    "、".join(limit["levels"])
                    if limit["levels"]
                    else f"{num(limit['low'])} 至 {num(limit['high'])}"
                )
                for name, limit in request["factor_limits"].items()
            ]
            if limits:
                self.add(Paragraph("另外限制的因子範圍：" + "；".join(limits) + "。"))
            constraints = item.trace.get("constraints", [])
            if constraints:
                self.add(
                    Paragraph(
                        "搜尋時遵守的因子限制：" + "；".join(c["label"] for c in constraints) + "。"
                    )
                )
            batches = request["confirmation_batches"]
            self.add(
                Table(
                    "最佳化建議值" if met else "最接近的結果（未符合所有要求）",
                    ["因子", "#建議值"],
                    [[self._factor(k), num(v)] for k, v in solution.settings.items()],
                ),
                Table(
                    "此配比的模型預測值（非實測）",
                    ["項目", "#預測值", "#單一拌次 95% 預測區間", f"#{batches} 拌次平均 95% 預測區間",
                     "預測值是否符合"],
                    [
                        [
                            with_unit(row.name, row.unit),
                            num(row.value),
                            between(row.batch_interval),
                            between(row.confirmation_interval),
                            "符合" if row.satisfied else "不符合",
                        ]
                        for row in solution.criteria
                    ],
                ),
                Paragraph(
                    f"整體滿意度 {num(solution.desirability, 3)}（0 至 1）。「符合」指預測值符合"
                    "要求，不保證每一拌次都合格。公式項目依公式計算，沒有預測區間。",
                    "note",
                ),
            )
            self._warnings(item.warnings)

    def _confirmations(self) -> None:
        self.add(Heading("6. 確認試驗"))
        if not self.data.confirmations:
            self.add(Paragraph("本報告沒有納入確認試驗。"))
        for number, item in enumerate(self.data.confirmations, 1):
            made = max((len(check.batches) for check in item.checks), default=0)
            self.add(
                Heading(f"6.{number} {item.confirmation_id}：{STATUS[item.status]}", 2),
                Paragraph(
                    f"依據最佳化 {item.optimization_id}；{when(item.created_at)} 建立"
                    + (f"，{item.created_by}" if item.created_by else "")
                    + f"。預定配比：{self._settings(item.settings)}。預定 {item.planned_batches} "
                    f"個獨立拌次，已有 {made} 個拌次的實測值。"
                ),
            )
            if item.notes:
                self.add(Paragraph(f"備註：{item.notes}"))
            yes_no = {True: "是", False: "否", None: "—"}
            self.add(
                Table(
                    "確認試驗判定",
                    ["項目", "#模型預測值", "#95% 預測區間", "#實測平均", "在區間內", "符合要求"],
                    [
                        [
                            with_unit(check.name, check.unit),
                            num(check.predicted),
                            between(check.interval),
                            num(check.measured) if check.source == "model" else "依公式計算",
                            yes_no[check.inside],
                            yes_no[check.meets_goal],
                        ]
                        for check in item.checks
                    ],
                )
            )
            if any(check.batches for check in item.checks):
                values = [v for v in item.values if not v.superseded]
                self.add(
                    Table(
                        "確認試驗實測值",
                        ["項目", "拌次", "試體實測值", "#平均"],
                        [
                            [
                                check.name,
                                batch.batch,
                                "、".join(
                                    f"{v.specimen}：{num(v.value, 6)}"
                                    for v in values
                                    if v.batch == batch.batch
                                    and v.analysis_id == check.analysis_id
                                ),
                                num(batch.mean),
                            ]
                            for check in item.checks
                            for batch in check.batches
                        ],
                    )
                )
            mixes = [mix for mix in item.mixes if not mix.superseded]
            if mixes:
                names = list(mixes[0].actual)
                self.add(
                    Table(
                        "確認試驗的實際配比",
                        ["拌次", *(f"#{self._factor(n)}" for n in names)],
                        [[mix.batch, *(num(mix.actual[n], 6) for n in names)] for mix in mixes],
                    )
                )
            self.add(
                Paragraph(
                    "判定標準：每項實測平均都在 95% 預測區間內，且符合所有要求，才算通過。"
                    "通過只代表此配比的結果與模型一致，不代表模型在其他配比也準確。",
                    "note",
                )
            )
            self._warnings(item.warnings)

    def _trace(self) -> None:
        data = self.data
        rows = [["設計", data.ids["design"], f"設計引擎 {data.design.engine_version}"]]
        for key, analysis in (data.analyses | data.signals).items():
            trace = analysis.trace
            packages = "、".join(f"{k} {v}" for k, v in trace["packages"].items())
            rows.append(
                [
                    "分析" if key in data.analyses else "S/N 比",
                    key,
                    (f"分析程式 {trace['analysis_version']}；Python {trace['python']}；{packages}\n"
                    f"數據雜湊 {trace['input_data_hash']}"),
                ]
            )
        for item in data.optimizations:
            rows.append(
                [
                    "最佳化",
                    item.optimization_id,
                    (f"最佳化程式 {item.trace['optimization_version']}；"
                    f"亂數種子 {item.trace['random_seed']}"),
                ]
            )
        rows += [["確認試驗", item.confirmation_id, "—"] for item in data.confirmations]
        self.add(
            Heading("7. 紀錄追溯"),
            Table("本報告使用的紀錄", ["類別", "編號", "版本與數據"], rows),
        )

    def _appendix(self) -> None:
        data, design = self.data, self.data.design
        names = [factor["name"] for factor in design.factors]
        blocked = any(run.block is not None for run in design.runs)
        self.add(
            PageBreak(),
            Heading("附錄 A　試驗矩陣（設計值）"),
            Table(
                None,
                ["#順序", "類型", *(["#區集"] if blocked else []),
                 *(f"#{self._factor(n)}" for n in names)],
                [
                    [
                        run.run_order,
                        POINT_TYPES.get(run.point_type, run.point_type),
                        *([run.block] if blocked else []),
                        *(num(run.actual[n], 6) for n in names),
                    ]
                    for run in design.runs
                ],
            ),
        )
        groups: dict[tuple[str, float], dict[tuple[int, str], list[Measurement]]] = {}
        for item in data.measurements:
            if not item.superseded:
                group = groups.setdefault((item.name, item.age_days), {})
                group.setdefault((item.run_order, item.batch), []).append(item)
        if groups:
            self.add(Heading("附錄 B　各試體實測值"))
        for (name, days), batches in groups.items():
            rows = []
            for (order, batch), items in batches.items():
                mean = sum(item.value for item in items) / len(items)
                authors = "、".join(dict.fromkeys(i.created_by for i in items if i.created_by))
                for start in range(0, len(items), SPECIMENS_PER_ROW):
                    part = items[start : start + SPECIMENS_PER_ROW]
                    text = "、".join(f"{i.specimen}：{num(i.value, 6)}" for i in part)
                    rows.append(
                        [order, batch, text, "" if start else num(mean),
                         "" if start else authors or "—"]
                    )
            unit = next((i.unit for group in batches.values() for i in group if i.unit), None)
            self.add(
                Table(
                    with_unit(f"{name} {age(days)}", unit),
                    ["#順序", "拌次", "試體實測值", "#平均", "填寫人"],
                    rows,
                )
            )
        rows = self._corrections()
        if rows:
            self.add(
                Heading("附錄 C　數據更正紀錄"),
                Table(None, ["項目", "位置", "原值", "更正後", "原因", "更正人", "時間"], rows),
            )

    def _corrections(self) -> list[list[object]]:
        rows: list[list[object]] = []

        def collect(items: list[tuple], text) -> None:
            """`items` are (identity, label, place, record), older versions first."""
            previous: dict[Any, Any] = {}
            for identity, label, place, record in items:
                if identity in previous:
                    rows.append(
                        [label, place, text(previous[identity]), text(record),
                         getattr(record, "reason", None) or record.correction_reason or "—",
                         record.created_by or "—", when(record.created_at)]
                    )
                previous[identity] = record

        def mix_text(mix: Any) -> str:
            return "、".join(f"{k} {num(v, 6)}" for k, v in mix.actual.items())

        collect(
            [
                ((m.name, m.age_days, m.run_order, m.batch, m.specimen),
                 f"{m.name}（{age(m.age_days)}）",
                 f"順序 {m.run_order}／{m.batch}／{m.specimen}", m)
                for m in self.data.measurements
            ],
            lambda m: num(m.value, 6),
        )
        collect(
            [((m.run_order, m.batch), "實際配比", f"順序 {m.run_order}／{m.batch}", m)
             for m in self.data.mixes],
            mix_text,
        )
        for item in self.data.confirmations:
            key = item.confirmation_id
            collect(
                [((v.analysis_id, v.batch, v.specimen), f"確認試驗數據（{v.analysis_id}）",
                  f"{key}／{v.batch}／{v.specimen}", v) for v in item.values],
                lambda v: num(v.value, 6),
            )
            collect(
                [(m.batch, "確認試驗實際配比", f"{key}／{m.batch}", m) for m in item.mixes],
                mix_text,
            )
        return rows


def _best(factor: dict[str, Any]) -> str:
    """Level(s) with the highest ratio; analyses made before ties were noted have no `ties`."""
    ties = factor.get("ties") or [factor["best"]]
    if len(ties) == len(factor["levels"]):
        return "無差異"
    return "、".join(num(level) for level in ties) + ("（並列）" if len(ties) > 1 else "")


def _test(name: str, test: dict[str, Any] | None, concern: str) -> str:
    if not test:
        return f"{name}：無法檢定。"
    verdict = concern if is_significant(test["p"]) else "沒有發現明顯問題"
    p = p_value(test["p"])
    return f"{name}（{test['test']}）：p {p.replace('<', '< ') if '<' in p else f'= {p}'}，{verdict}。"
