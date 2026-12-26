"""Interpretations: the wording must follow from the numbers, whatever the design."""

import copy
from types import SimpleNamespace

import numpy as np
import pytest

from app.services.interpretation import interpret
from tests.helpers import fails, ok
from tests.test_new_design_flows import design, measure, report_text

WB = {"name": "水膠比", "low": 0.35, "high": 0.5}
SLAG = {"name": "爐石粉", "unit": "%", "low": 20, "high": 60}
SP = {"name": "強塑劑", "low": 2, "high": 8}
_ERRORS = np.random.RandomState(5).normal(scale=0.4, size=200)
CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養", "氣乾"]}


def noise(i, b=0):
    return float(_ERRORS[i + 50 * b])


def z(x):
    """Coded settings."""
    return (x["水膠比"] - 0.425) / 0.075, (x["爐石粉"] - 40) / 20


def read(client, project, method, factors, value, model=None, options=None, **data):
    made = design(client, project, method, factors, **(options or {}))
    measure(client, made, value, **data)
    body = {"design_id": made["design_id"], "response": "y"}
    analysis = ok(client.post("analysis", json=body | ({"model": model} if model else {})), 201)
    return ok(client.get(f"analysis/{analysis['analysis_id']}/interpretation")), analysis


def texts(points, kind=None):
    return "".join(p["text"] for p in points if kind in (None, p["kind"]))


def dome(x, i, b, s):
    a, c = z(x)
    return 50 - 1 * a - 5 * a**2 - 3 * c - 4 * c**2 + noise(i)


def test_a_good_quadratic_model(client, project):
    reading, _ = read(client, project, "ccd", [WB, SLAG, SP], dome, options={"alpha": "face"})
    assert reading["level"] == "usable"
    assert "估計可解釋新試驗" in texts(reading["reliability"], "good")
    effects = texts(reading["effects"])
    # The larger effect first; both have their top inside the range (-0.1 and -0.375 coded).
    assert effects.index("爐石粉由 20 % 增加到 60 %") < effects.index("水膠比由 0.35 增加到 0.5")
    assert effects.count("先升後降") == 2 and "約在 3" in effects
    assert "強塑劑：在試驗範圍內沒有足夠證據" in effects
    assert any("強塑劑可考慮" in step for step in reading["next_steps"])
    assert "最佳化" in reading["next_steps"][-1]


def test_linear_effects_and_their_size(client, project):
    def plane(x, i, b, s):
        a, c = z(x)
        return 40 - 6 * a + 2 * c + noise(i)

    model = {"type": "linear", "include_interactions": False}
    reading, analysis = read(client, project, "D08", [WB, SLAG], plane, model,
                             {"stage": "first_order"})
    estimates = {r["term"]: r["estimate"] for r in analysis["result"]["coefficients"]}
    effects = texts(reading["effects"])
    assert f"水膠比由 0.35 增加到 0.5，預測值約降低 {-2 * estimates['水膠比']:.4g}。" in effects
    assert f"爐石粉由 20 % 增加到 60 %，預測值約提高 {2 * estimates['爐石粉']:.4g}。" in effects
    assert any("改善方向" in step for step in reading["next_steps"])


def test_interaction_is_read_at_both_ends(client, project):
    def twisted(x, i, b, s):
        a, c = z(x)
        return 40 - 3 * a + 5 * a * c + noise(i)

    reading, analysis = read(client, project, "D08", [WB, SLAG], twisted, {"type": "linear"},
                             {"stage": "first_order"})
    e = {r["term"]: r["estimate"] for r in analysis["result"]["coefficients"]}
    low, high = (2 * (e["水膠比"] + c * e["水膠比×爐石粉"]) for c in (-1, 1))
    assert (
        f"爐石粉 20 % 時預測值降低 {-low:.4g}；爐石粉 60 % 時預測值提高 {high:.4g}。" in texts(reading["effects"])
    )


def test_categorical_factor_and_its_interaction(client, project):
    shift = {"水養": 6, "蒸養": 0, "氣乾": -6}

    def value(x, i, b, s):
        a = (x["水膠比"] - 0.425) / 0.075
        slope = 4 if x["養護"] == "氣乾" else -4
        return 40 + shift[x["養護"]] + slope * a + noise(i, b)

    reading, analysis = read(client, project, "D01", [WB, CURING], value, {"type": "linear"},
                             batches=2)
    effects = texts(reading["effects"])
    line = next(p["text"] for p in reading["effects"] if p["text"].startswith("養護："))
    assert line.index("水養") < line.index("蒸養") < line.index("氣乾")
    # At the average setting of a balanced design the prediction is the average of the data.
    for level in shift:
        rows = [r["mean"] for r in analysis["data"] if r["actual"]["養護"] == level]
        shown = float(line.split(f"{level} ")[1].split("、")[0].split("，")[0])
        assert shown == pytest.approx(sum(rows) / len(rows), abs=0.006)
    assert "水膠比與養護有交互作用" in effects and "氣乾 時預測值提高" in effects


def test_pure_noise_is_not_explained(client, project):
    scatter = [3, -4, 1, 5, -2, -5, 2, 4, -3, 0, -1, 5, -4]
    reading, _ = read(client, project, "ccd", [WB, SLAG], lambda x, i, b, s: 40 + scatter[i])
    assert reading["level"] == "not_usable"
    assert "未達統計顯著" in texts(reading["reliability"], "problem")
    assert "增加到" not in texts(reading["effects"])
    assert not any("最佳化" in step for step in reading["next_steps"])


def test_curvature_missed_by_a_linear_model(client, project):
    def steep(x, i, b, s):
        a, c = z(x)
        return 50 + 8 * a + 6 * c - 6 * a**2 + noise(i)

    reading, _ = read(client, project, "D08", [WB, SLAG], steep, {"type": "linear"},
                      {"stage": "first_order"})
    assert reading["level"] != "usable"
    assert "失適性顯著" in texts(reading["reliability"], "caution")
    assert any("二次" in step for step in reading["next_steps"])


def test_outlier_is_named_but_not_deleted(client, project):
    def value(x, i, b, s):
        return dome(x, i, b, s) + (6 if i == 4 else 0)

    reading, analysis = read(client, project, "ccd", [WB, SLAG], value, options={"center_points": 6})
    order = analysis["data"][4]["run_order"]
    assert reading["level"] != "usable"
    assert f"試驗順序 {order} " in texts(reading["reliability"], "caution")
    assert any("不可只因數值偏離就刪除" in step for step in reading["next_steps"])


def test_confounding_designs_say_so(client, project):
    factors = [{"name": n, "low": 0, "high": 1} for n in "abcd"]
    model = {"type": "linear", "interactions": [["a", "b"]]}

    def value(x, i, b, s):
        return 10 + 4 * x["a"] + 3 * x["b"] + 5 * x["a"] * x["b"] + noise(i)

    reading, _ = read(client, project, "D02", factors, value, model, {"center_points": 3})
    assert "c×d" in texts(reading["effects"], "caution")
    plain = {"type": "linear", "include_interactions": False}
    reading, _ = read(client, project, "D03", factors, value, plain, batches=2)
    assert "直交表假設交互作用不大" in texts(reading["effects"], "caution")


def test_mixture(client, project):
    parts = [{"name": n, "type": "mixture", "low": 0, "high": 1} for n in ("水泥", "爐石", "飛灰")]

    def value(x, i, b, s):
        return 60 * x["水泥"] + 40 * x["爐石"] + 20 * x["飛灰"] + 50 * x["水泥"] * x["爐石"] + noise(i)

    reading, _ = read(client, project, "mixture", parts, value, options={"replicates": 2})
    effects = texts(reading["effects"])
    assert "以水泥最高、飛灰最低" in effects
    assert "水泥×爐石：混合後的預測值高於按比例平均" in effects
    assert "合計固定" in effects


def test_missing_runs_and_partial_results(client, project):
    made = design(client, project, "ccd", [WB, SLAG])
    rows = [
        {"run_order": run["run_order"], "batch": "B1", "specimen": "S1",
         "value": dome(run["actual"], i, 0, 0)}
        for i, run in enumerate(made["design_matrix"][:-1])
    ]
    body = {"design_id": made["design_id"], "response": "y"}
    ok(client.post("responses/import", json=body | {"rows": rows}), 201)
    ok(client.post("analysis", json=body), 201)
    reading = ok(client.get("analysis/ANL-0001/interpretation"))
    assert reading["level"] == "caution"
    assert any("補齊未完成的試驗（試驗順序 13）" in step for step in reading["next_steps"])

    # Any section may have been left out of the stored result.
    names = ("anova", "lack_of_fit", "cross_validation", "residual_diagnostics", "vif")
    for number, name in enumerate(names, start=2):
        options = {"analysis_options": {name: False}}
        ok(client.post("analysis", json=body | options), 201)
        reading = ok(client.get(f"analysis/ANL-000{number}/interpretation"))
        assert (reading["level"] == "unknown") == (name == "anova")
    fails(client.get("analysis/ANL-0099/interpretation"), 404, "DOE_NOT_FOUND")


def test_thresholds(client, project):
    """Move one stored statistic at a time across its limit."""
    reading, analysis = read(client, project, "ccd", [WB, SLAG, SP], dome, options={"alpha": "face"})
    assert reading["level"] == "usable", reading["reliability"]

    def level(change):
        result = copy.deepcopy(analysis["result"])
        change(result)
        fake = SimpleNamespace(**{**analysis, "result": result})
        return interpret(fake, [WB, SLAG, SP], "D10")["level"]

    def cross(value):
        return lambda r: r["cross_validation"].update(predicted_r2=value)

    assert level(lambda r: None) == "usable"
    assert [level(cross(v)) for v in (0.85, 0.6, 0.4, 0, None)] == [
        "usable", "caution", "caution", "not_usable", "caution"
    ]
    for key in ("normality", "equal_variance"):
        for p, expected in ((0.06, "usable"), (0.04, "caution")):
            assert level(lambda r, k=key, p=p: r["diagnostics"][k].update(p=p)) == expected
    assert level(lambda r: r["summary"].update(residual_df=2)) == "caution"
    assert level(lambda r: r["coefficients"][1].update(vif=11)) == "caution"


def test_report_contains_the_reading(client, project):
    reading, _ = read(client, project, "ccd", [WB, SLAG], dome)
    text = report_text(client, "DSN-0001").replace("\n", "").replace(" ", "")
    assert reading["verdict"].replace(" ", "") in text
    assert "建議的下一步" in text and "先升後降" in text
