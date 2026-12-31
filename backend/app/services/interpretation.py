"""Plain-language reading of a stored analysis, by fixed rules.

Every number comes from the stored result or the prediction of its model; nothing is refitted
and nothing is saved. The thresholds are conventions that decide the wording, not statistics.
"""

from collections.abc import Callable
from itertools import combinations
from typing import Any

import numpy as np

from app.models import Analysis
from app.services.prediction import FittedModel
from app.statistics.regression import BLEND
from app.statistics.significance import ALPHA, is_significant

RULES_VERSION = "1.3.0"
WEAK_PREDICTION = 0.5  # predicted R² below this: too little of the variation is explained
OVERFIT_GAP = 0.2  # adjusted minus predicted R²
FEW_DF = 3
LARGE_RESIDUAL = 3
INFLUENTIAL = 1  # Cook's distance
LARGE_VIF = 10
SHAPE = 0.1  # an inner extreme must exceed both ends by this share of the range
MANY_TESTS = 20
MAX_INTERACTIONS = 3
GRID = 401
SUMMARY_ROWS = ("區集", "模型", "殘差", "總和（校正）")
LINEAR_BLENDING = "線性混合"

VERDICTS = {
    "usable": "模型可用：可在試驗範圍內做預測。採用任何配比前仍須做確認試驗。",
    "caution": "模型須謹慎使用：請先查核下列標示「注意」的項目，再決定是否用來預測或最佳化。",
    "not_usable": "目前的模型不適合用來預測或最佳化。",
    "unknown": "此分析沒有保存變異數分析，無法判讀；請重新執行分析。",
}


def _num(value: float) -> str:
    text = np.format_float_positional(value, precision=4, fractional=False, trim="-")
    return "0" if text == "-0" else text


def _p(value: float) -> str:
    return "p < 0.0001" if value < 1e-4 else f"p = {value:.4f}"


def _runs(orders: list[int]) -> str:
    listed = sorted(set(orders))
    more = f" 等 {len(listed)} 個" if len(listed) > 5 else ""
    return "、".join(map(str, listed[:5])) + more


class Interpreter:
    def __init__(self, analysis: Analysis, factors: list[dict[str, Any]], method_id: str):
        self.analysis = analysis
        self.result = analysis.result
        self.method_id = method_id
        self.type = analysis.request["model"]["type"]
        self.mixture = bool(self.result.get("mixture"))
        self.units = {f["name"]: f.get("unit") for f in factors}
        self.level = "usable"
        self.quality: list[dict[str, str]] = []
        self.effects: list[dict[str, str]] = []
        self.steps: list[str] = []

    def run(self) -> dict[str, Any]:
        if "anova" not in self.result:
            self.level = "unknown"
            return self._output()
        rows = self.result["anova"]
        self.model_row = next(row for row in rows if row["source"] == "模型")
        self.tested = {
            row["source"]: row["p"]
            for row in rows
            if row["source"] not in SUMMARY_ROWS and row["p"] is not None
        }
        self.significant = [name for name, p in self.tested.items() if is_significant(p)]
        self._reliability()
        if is_significant(self.model_row["p"]):
            self.model = FittedModel(self.analysis)
            blend = self.model.blend
            self.components = blend.components if blend else []
            self.process = [n for n in self.model.names if n not in self.components]
            # Without components the center of every continuous factor, coded 0.
            self.middle = {
                name: float(np.mean([row["coded"][name] for row in self.analysis.data]))
                if name in self.components
                else 0.0
                for name in self.model.coding
            }
            if self.level == "not_usable":
                self._effect("模型的預測能力不足，下列數值只供參考，不可用來決定配比。", "caution")
            if self.mixture:
                self._blending()
            if self.process:
                self._factors()
                self._blend_interactions()
                self._interactions()
            if not self.mixture:
                self._stationary_point()
            self._caveats()
        else:
            self._no_effects()
        self._next()
        return self._output()

    def _output(self) -> dict[str, Any]:
        return {
            "rules_version": RULES_VERSION,
            "level": self.level,
            "verdict": VERDICTS[self.level],
            "reliability": self.quality,
            "effects": self.effects,
            "next_steps": list(dict.fromkeys(self.steps)),
        }

    def _say(self, kind: str, text: str) -> None:
        """kind: good, info, caution (worth checking) or problem (the model fails)."""
        self.quality.append({"kind": kind, "text": text})
        if kind == "problem":
            self.level = "not_usable"
        elif kind == "caution" and self.level == "usable":
            self.level = "caution"

    # --- Can the model be trusted? ---

    def _reliability(self) -> None:
        summary, p = self.result["summary"], self.model_row["p"]
        if p is None:
            self._say(
                "problem", "模型與數據完全吻合，無法檢定；請確認輸入的是實測值，不是模型預測值。"
            )
            self.steps.append("核對輸入的數據是否為實測值。")
            return
        if not is_significant(p):
            self._say(
                "problem",
                f"模型整體未達統計顯著（{_p(p)}）：觀察到的差異可能只是試驗誤差。"
                "這不代表因子沒有影響，也可能是試驗次數不足。",
            )
            self.steps.append("先查核拌和與量測的變異，再考慮增加獨立拌次或擴大因子的水準範圍。")
        else:
            self._say("good", f"模型整體達統計顯著（{_p(p)}）。")
        self._prediction(summary)
        self._lack_of_fit()
        self._residuals()
        if summary["residual_df"] < FEW_DF:
            self._say(
                "caution",
                f"殘差自由度只有 {summary['residual_df']}，不容易判定因子是否顯著，"
                "各項檢定也較不可靠。",
            )
            self.steps.append("增加獨立拌次，或減少模型項後重新分析。")
        collinear = [
            row["term"] for row in self.result["coefficients"] if (row.get("vif") or 0) > LARGE_VIF
        ]
        if collinear and not self.mixture:
            self._say(
                "caution",
                f"{'、'.join(collinear[:5])}與其他項目高度相關（VIF 大於 {LARGE_VIF}），"
                "個別係數不宜單獨解讀。",
            )
        if missing := self.result["missing_runs"]:
            self._say("caution", f"有 {len(missing)} 個試驗組合沒有數據，分析未包含這些組合。")
            self.steps.append(f"補齊未完成的試驗（試驗順序 {_runs(missing)}）後重新分析。")

    def _prediction(self, summary: dict[str, Any]) -> None:
        mean = self.result["descriptive"]["mean"]
        error = f"模型標準誤為 {_num(summary['rmse'])}"
        if mean > 0:
            error += f"（平均值的 {summary['rmse'] / mean * 100:.1f}%）"
        error += "，代表拌次平均與模型預測值差異的一般大小"
        self._say("info", error + "；是否夠準請依工程需求判斷。")
        r2 = (self.result.get("cross_validation") or {}).get("predicted_r2")
        if r2 is None:
            self._say("caution", "沒有交叉驗證結果，無法評估模型對新試驗的預測能力。")
        elif r2 <= 0:
            self._say(
                "problem",
                f"預測 R² 為 {r2:.3f}：對沒做過的試驗，預測不比直接用平均值準。",
            )
            self.steps.append("減少模型項或增加試驗後重新分析。")
        elif r2 < WEAK_PREDICTION:
            self._say(
                "caution",
                f"預測 R² 只有 {r2:.3f}，預測新試驗的能力偏弱；較適合用來判斷因子的影響方向。",
            )
            self.steps.append("找出沒有控制的變因，或增加獨立拌次，以提高預測能力。")
        else:
            share = "超過 99%" if r2 > 0.99 else f"約 {r2 * 100:.0f}%"
            self._say("good", f"預測 R² 為 {r2:.3f}：估計可解釋新試驗{share} 的變異。")
        if r2 is not None and r2 > 0 and summary["adjusted_r2"] - r2 > OVERFIT_GAP:
            self._say(
                "caution",
                f"調整 R²（{summary['adjusted_r2']:.3f}）明顯高於預測 R²，"
                "模型可能過度貼合現有數據。",
            )
            self.steps.append("依工程判斷減少交互作用等模型項，重新分析後比較預測 R²。")

    def _lack_of_fit(self) -> None:
        lack = self.result.get("lack_of_fit") or {}
        row = lack.get("lack_of_fit")
        if not row or row["p"] is None:
            self._say("info", "無法檢查模型形式是否合適（失適性），因為重複拌次或試驗點不足。")
            if not lack.get("pure_error"):
                self.steps.append("加做獨立重複的拌次，以估計試驗誤差並檢查模型形式。")
            return
        if not is_significant(row["p"]):
            self._say("good", f"失適性不顯著（{_p(row['p'])}），沒有證據顯示模型形式不合適。")
            return
        self._say(
            "caution",
            f"失適性顯著（{_p(row['p'])}）：模型形式可能不足以描述數據。"
            "重複拌次的差異很小時，輕微偏差也會顯著，請一併看預測誤差是否可接受。",
        )
        if self.type == "linear" and not self.mixture:
            self.steps.append("可能有曲率：改用二次模型；水準不足時，補做含三個以上水準的二次設計。")
        elif not self.mixture:
            self.steps.append("查看殘差圖，考慮縮小因子範圍或採用更高次的模型。")
        else:
            self.steps.append("查看殘差圖，考慮增加配方點並採用較高階的配方模型。")

    def _residuals(self) -> None:
        checks = self.result.get("diagnostics")
        if not checks:
            return
        failed = [
            text
            for key, text in (
                ("normality", "殘差可能不符合常態分布"),
                ("equal_variance", "變異可能隨預測值改變"),
            )
            if checks[key] and is_significant(checks[key]["p"])
        ]
        if failed:
            self._say("caution", f"{'；'.join(failed)}，p 值與預測區間可能不準。")
            self.steps.append("查看殘差圖，確認是否有異常拌次或量測問題。")
        orders = [row["run_order"] for row in self.analysis.data]
        rows = list(zip(orders, checks["observations"], strict=True))
        odd = [n for n, row in rows if abs(row["externally_studentized"] or 0) > LARGE_RESIDUAL]
        strong = [n for n, row in rows if (row["cooks_distance"] or 0) > INFLUENTIAL]
        if odd:
            self._say("caution", f"試驗順序 {_runs(odd)} 的實測值與模型差異特別大。")
            self.steps.append(
                f"查核試驗順序 {_runs(odd)} 的原始紀錄；"
                "只有確認試驗或紀錄錯誤時才排除，不可只因數值偏離就刪除。"
            )
        if strong:
            # Common at the edge of a small design, and no sign of an error by itself.
            self._say("info", f"試驗順序 {_runs(strong)} 對模型的影響較大，建議核對其數據。")
        if not (failed or odd):
            self._say("good", "殘差沒有發現明顯異常。")

    # --- What do the factors do? ---

    def _effect(self, text: str, kind: str = "info") -> None:
        self.effects.append({"kind": kind, "text": text})

    def _no_effects(self) -> None:
        if self.significant and self.model_row["p"] is not None:
            self._effect(
                f"{'、'.join(self.significant)}個別達到顯著，但模型整體不顯著，可能只是偶然，"
                "不宜據此下結論。",
                "caution",
            )
        else:
            self._effect("模型不足以判斷個別因子的影響。")

    def _actual(self, name: str, coded: float) -> str:
        scale = self.model.coding[name]
        text = _num(scale["center"] + scale["unit"] * float(coded))
        unit = self.units.get(name)
        return f"{text} {unit}" if unit else text

    def _at(self, settings: dict[str, Any]) -> np.ndarray:
        """Predictions with the other factors at the center, averaged over categories.

        Components of a mixture stay at the average mix instead.
        """
        size = max(len(np.atleast_1d(value)) for value in settings.values())
        full = {}
        for name in self.model.names:
            if name in settings:
                full[name] = np.broadcast_to(np.atleast_1d(settings[name]), (size,))
            elif name in self.model.coding:
                full[name] = np.full(size, self.middle[name])
            else:
                # No level at all: every sum-to-zero column is 0, the average of the levels.
                full[name] = np.full(size, None, dtype=object)
        return self.model.predict(full)

    def _factors(self) -> None:
        found, silent = [], []
        for name in self.process:
            own = [name, f"{name}²", f"{name}³"]
            joint = [
                f"{a}×{b}"
                for a in self.process
                for b in self.process
                if a != b and name in (a, b)
            ] + [f"{BLEND}×{name}"]
            if not any(term in self.significant for term in own + joint):
                silent.append(name)
                continue
            curved = any(term in self.significant for term in own[1:])
            describe: Callable = (
                self._continuous if name in self.model.coding else self._categorical
            )
            size, text = describe(name, curved)
            if size < self.result["summary"]["rmse"]:
                text += "幅度小於模型標準誤，實務意義有限"
                crossed = any(term in self.significant for term in joint)
                text += "，但會透過交互作用影響結果。" if crossed else "。"
            found.append((size, text))
        found.sort(key=lambda item: -item[0])
        if found:
            mix = "配方取平均，" if self.components else ""
            self._effect(f"以下依影響大小排列（{mix}其他因子固定在中心，類別因子取平均）：")
        for _, text in found:
            self._effect(text)
        if found and self._impossible_ends():
            labels = "」「".join(c.label for c in self.model.constraints)
            self._effect(
                f"上列影響是從低水準到高水準的比較，部分組合不符合限制「{labels}」而做不出來；"
                "請只用來比較影響大小。",
                "caution",
            )
        if silent:
            self._effect(
                f"{'、'.join(silent)}：在試驗範圍內沒有足夠證據顯示有影響。"
                "這不等於證明沒有影響。"
            )
            if self.level == "usable":
                self.steps.append(
                    f"{'、'.join(silent)}可考慮選擇成本較低或施工方便的水準，並以確認試驗驗證。"
                )

    def _impossible_ends(self) -> bool:
        """Whether a factor cannot reach both ends with the others at their centers."""
        coded = [name for name in self.model.names if name in self.model.coding]
        for name in set(coded) - set(self.components):
            settings = {other: np.full(2, self.middle[other]) for other in coded}
            settings[name] = np.array(self.model.bounds[name])
            if not self.model.possible(settings).all():
                return True
        return False

    def _continuous(self, name: str, curved: bool) -> tuple[float, str]:
        low, high = self.model.bounds[name]
        grid = np.linspace(low, high, GRID)
        values = self._at({name: grid})
        size = float(np.ptp(values))
        change = float(values[-1] - values[0])
        ends = f"{name}由 {self._actual(name, low)} 增加到 {self._actual(name, high)}，預測值"
        if curved:
            top, bottom = int(values.argmax()), int(values.argmin())
            peak = values[top] - max(values[0], values[-1]) > SHAPE * size
            valley = min(values[0], values[-1]) - values[bottom] > SHAPE * size
            if peak and valley:
                return size, f"{ends}有升有降，變化幅度約 {_num(size)}；請看反應曲面圖。"
            if peak or valley:
                at = self._actual(name, grid[top if peak else bottom])
                words = "先升後降" if peak else "先降後升"
                extreme = "最高" if peak else "最低"
                return size, f"{ends}{words}，約在 {at} 時{extreme}，變化幅度約 {_num(size)}。"
        if change == 0:
            return size, f"{ends}兩端相同。"
        verb = "提高" if change > 0 else "降低"
        return size, f"{ends}約{verb} {_num(abs(change))}。"

    def _categorical(self, name: str, _: bool) -> tuple[float, str]:
        levels = self.model.levels[name]
        values = self._at({name: np.array(levels, dtype=object)})
        order = np.argsort(-values, kind="stable")
        listed = "、".join(f"{levels[i]} {_num(values[i])}" for i in order[:6])
        size = float(np.ptp(values))
        return size, f"{name}：預測值由高到低為 {listed}，最大差距約 {_num(size)}。"

    def _interactions(self) -> None:
        found = []
        names = self.process
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                if f"{a}×{b}" in self.significant:
                    found.append(self._interaction(a, b))
        found.sort(key=lambda item: -item[0])
        for _, text in found[:MAX_INTERACTIONS]:
            self._effect(text)
        if len(found) > MAX_INTERACTIONS:
            self._effect(f"另有 {len(found) - MAX_INTERACTIONS} 組顯著的交互作用，見變異數分析表。")

    def _interaction(self, a: str, b: str) -> tuple[float, str]:
        """How the effect of `a` changes with the setting of `b`."""
        if a not in self.model.coding:
            a, b = b, a
        lead = f"{a}與{b}有交互作用，不能分開決定："
        if a not in self.model.coding:
            tables = [
                (
                    left,
                    self._at({a: np.array([left], dtype=object),
                              b: np.array([right], dtype=object)})[0],
                    right,
                )
                for left in self.model.levels[a]
                for right in self.model.levels[b]
            ]
            best, worst = max(tables, key=lambda t: t[1]), min(tables, key=lambda t: t[1])
            return best[1] - worst[1], (
                f"{lead}預測值最高的組合是 {best[0]}、{best[2]}（{_num(best[1])}），"
                f"最低的是 {worst[0]}、{worst[2]}（{_num(worst[1])}）。"
            )

        def span(name: str) -> tuple[float, float]:
            # Both factors at their outermost settings can lie outside the tested region.
            low, high = self.model.bounds[name]
            return max(low, -1.0), min(high, 1.0)

        low, high = span(a)
        if b in self.model.coding:
            others = [(f"{b} {self._actual(b, x)}", np.array([x])) for x in span(b)]
        else:
            others = [(str(x), np.array([x], dtype=object)) for x in self.model.levels[b]]
        changes = []
        for label, setting in others:
            first, last = self._at({a: np.array([low, high]), b: setting})
            changes.append((label, float(last - first)))
        listed = "；".join(
            f"{label} 時預測值{'提高' if change >= 0 else '降低'} {_num(abs(change))}"
            for label, change in changes[:6]
        )
        spread = max(c for _, c in changes) - min(c for _, c in changes)
        return spread, (
            f"{lead}{a}由 {self._actual(a, low)} 增加到 {self._actual(a, high)}，{listed}。"
        )

    def _blend_interactions(self) -> None:
        """How the effect of a process factor depends on the mix, shown for two tested mixes."""
        rows = {tuple(r["coded"][n] for n in self.components): r for r in self.analysis.data}
        for name in self.process:
            if f"{BLEND}×{name}" not in self.significant:
                continue
            if name in self.model.coding:
                low, high = self.model.bounds[name]
                ends = [np.array([low, high])]
                lead = f"{name}由 {self._actual(name, low)} 增加到 {self._actual(name, high)}，"
            else:
                levels = self.model.levels[name]
                ends = [np.array([levels[0], other], dtype=object) for other in levels[1:]]
                lead = f"{name}由{levels[0]}改為"
            best = None
            for end in ends:
                changes = []
                for mix, row in rows.items():
                    fixed = {n: np.array([x]) for n, x in zip(self.components, mix, strict=True)}
                    first, last = self._at(fixed | {name: end})
                    changes.append((float(last - first), row["actual"]))
                least = min(changes, key=lambda c: c[0])
                most = max(changes, key=lambda c: c[0])
                spread = most[0] - least[0]
                if best is None or spread > best[0]:
                    label = "" if name in self.model.coding else f"{end[1]}，"
                    best = spread, label, (least, most)
            assert best is not None
            listed = "；".join(
                f"配方（{'、'.join(f'{n} {_num(actual[n])}' for n in self.components)}）"
                f"預測值{'提高' if change >= 0 else '降低'} {_num(abs(change))}"
                for change, actual in best[2]
            )
            self._effect(f"{name}的影響隨配方不同，不能分開決定：{lead}{best[1]}{listed}。")

    def _stationary_point(self) -> None:
        point = self.result.get("canonical")
        if not point:
            return
        if not any(f"{name}²" in self.significant for name in self.model.coding):
            self._effect("二次項都未達顯著，曲面沒有明確的最高或最低點，駐點位置不可靠。", "caution")
            return
        where = "、".join(
            f"{name} {_num(value)}" + (f" {self.units[name]}" if self.units.get(name) else "")
            for name, value in point["settings"].items()
        )
        if point["nature"] == "saddle":
            self._effect("曲面是鞍形，沒有單一的最高或最低點。")
        elif not point["inside"]:
            self._effect("曲面的最高或最低點在試驗範圍外，屬於外插，不可直接採用。", "caution")
            self.steps.append("若目標方向指向範圍外，可朝該方向移動範圍再做一次試驗。")
        else:
            word = "最高" if point["nature"] == "maximum" else "最低"
            self._effect(f"預測值{word}的位置約在{where}，預測值 {_num(point['predicted'])}。")

    def _blending(self) -> None:
        pure = {
            row["term"]: row["estimate"]
            for row in self.result["coefficients"]
            if row["term"] in self.components
        }
        if LINEAR_BLENDING in self.significant:
            high, low = max(pure, key=pure.get), min(pure, key=pure.get)
            self._effect(
                f"成分比例會影響結果。各成分的單獨貢獻以{high}最高、{low}最低"
                "（其他成分取最少用量"
                + ("、其他因子在中心" if self.process else "")
                + "時的推估值）。"
            )
        estimates = {row["term"]: row["estimate"] for row in self.result["coefficients"]}
        products = {
            "×".join(chosen)
            for size in (2, 3)
            for chosen in combinations(self.components, size)
        }
        blends = [term for term in self.significant if term in products]
        for sign, word in ((1, "高於"), (-1, "低於")):
            if group := [term for term in blends if estimates[term] * sign > 0]:
                self._effect(f"{'、'.join(group)}：混合後的預測值{word}按比例平均。")
        if not blends:
            self._effect("沒有足夠證據顯示成分混合後有額外的加成或抵銷。")
        self._effect("成分用量合計固定，增加一種就會減少其他成分，不能視為單一成分的獨立影響。")

    def _caveats(self) -> None:
        design_warning = next(
            (w for w in self.result["warnings"] if w.startswith("部分因子設計無法分辨")), None
        )
        if design_warning:
            self._effect(design_warning, "caution")
            self.steps.append("對重要但互相混淆的效應補做試驗，確認是哪一個造成。")
        elif self.method_id == "D03":
            self._effect("直交表假設交互作用不大；若實際有交互作用，會混入因子的影響。", "caution")
        if len(self.tested) >= MANY_TESTS:
            self._effect(
                f"共檢定 {len(self.tested)} 個項目，即使都沒有影響，平均也會有約 "
                f"{len(self.tested) * ALPHA:.0f} 個達到顯著；p 值接近 {ALPHA} 的請保守看待。",
                "caution",
            )

    # --- What now? ---

    def _next(self) -> None:
        if self.level == "not_usable":
            return
        path = self.result.get("steepest")
        if path and path["significant"]:
            self.steps.append(
                "還沒找到最佳範圍時，依「改善方向」逐步試拌，到結果不再改善處再做二次設計。"
            )
        self.steps.append(
            "用「最佳化」設定強度、成本等要求，在試驗範圍內找出配比，再做確認試驗。"
            if self.level == "usable"
            else "查核上述注意事項後，再決定是否做最佳化；任何配比採用前都要做確認試驗。"
        )


def interpret(
    analysis: Analysis, factors: list[dict[str, Any]], method_id: str
) -> dict[str, Any]:
    return Interpreter(analysis, factors, method_id).run()
