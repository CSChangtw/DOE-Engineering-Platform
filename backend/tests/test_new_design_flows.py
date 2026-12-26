"""Fractional, Taguchi and mixture designs from data entry to the report."""

import io

import numpy as np
import pytest
from pypdf import PdfReader

from tests.helpers import fails, ok

close = pytest.approx


def design(client, project, method, factors, **options):
    body = {"project_id": project, "method": method, "factors": factors,
            "design_options": {"random_seed": 1, **options}}
    return ok(client.post("designs", json=body), 201)


def measure(client, made, value, response="y", specimens=1, batches=1):
    rows = [
        {"run_order": run["run_order"], "batch": f"B{b}", "specimen": f"S{s}",
         "value": value(run["actual"], i, b, s)}
        for i, run in enumerate(made["design_matrix"])
        for b in range(batches)
        for s in range(specimens)
    ]
    body = {"design_id": made["design_id"], "response": response, "rows": rows}
    ok(client.post("responses/import", json=body), 201)


def noise(i, b=0, s=0):
    return ((i * 7 + b * 5 + s * 3) % 11 - 5) * 0.05


COMPONENTS = [
    {"name": "水泥", "type": "mixture", "unit": "kg", "low": 200, "high": 360},
    {"name": "爐石粉", "type": "mixture", "unit": "kg", "low": 40, "high": 200},
    {"name": "飛灰", "type": "mixture", "unit": "kg", "low": 0, "high": 100},
]


@pytest.fixture
def mixture(client, project):
    made = design(client, project, "mixture", COMPONENTS, design="extreme_vertices", total=400)

    def strength(mix, i, b, s):
        x = [mix["水泥"] / 400, mix["爐石粉"] / 400, mix["飛灰"] / 400]
        return 60 * x[0] + 40 * x[1] + 20 * x[2] + 50 * x[0] * x[1] + noise(i)

    measure(client, made, strength)
    return made


def test_mixture_flow(client, mixture):
    code = mixture["design_id"]
    body = {"design_id": code, "response": "y", "model": {"type": "quadratic"}}
    analysis = ok(client.post("analysis", json=body), 201)
    assert analysis["result"]["mixture"] == {"total": 400}
    assert [row["source"] for row in analysis["result"]["anova"]][:2] == ["模型", "線性混合"]
    assert ok(client.post(f"designs/{code}/validate"))["passed"]

    surface = ok(client.post("analysis/ANL-0001/surface", json={"x": "水泥", "y": "爐石粉"}))
    assert surface["balance"] == "飛灰" and surface["fixed"] == {}
    for j, slag in enumerate(surface["y"]):
        for i, cement in enumerate(surface["x"]):
            ash = 400 - cement - slag
            assert (surface["predicted"][j][i] is not None) == (-1e-6 <= ash <= 100 + 1e-6)

    cost = {"formula": "2.8*[水泥]+1.2*[爐石粉]+0.6*[飛灰]", "name": "成本", "goal": "minimize",
            "low": 700, "high": 1000}
    strong = {"analysis_id": "ANL-0001", "goal": "maximize", "low": 45, "high": 65}
    request = {"design_id": code, "criteria": [strong, cost]}
    found = ok(client.post("optimization", json=request), 201)
    for item in [found["solution"], *found["pareto"]]:
        mix = item["settings"]
        assert sum(mix.values()) == close(400, abs=1e-5)
        assert all(c["low"] - 1e-6 <= mix[c["name"]] <= c["high"] + 1e-6 for c in COMPONENTS)
    # No mix on a fine grid is better.
    best = found["solution"]["desirability"]
    estimates = [row["estimate"] for row in analysis["result"]["coefficients"]]
    coding = analysis["result"]["coding"]
    cement, slag = np.meshgrid(np.linspace(200, 360, 161), np.linspace(40, 200, 161))
    ash = 400 - cement - slag
    z = [(v - coding[c["name"]]["center"]) / coding[c["name"]]["unit"]
         for v, c in zip((cement, slag, ash), COMPONENTS, strict=True)]
    y = (sum(b * v for b, v in zip(estimates, z, strict=False)) + estimates[3] * z[0] * z[1]
         + estimates[4] * z[0] * z[2] + estimates[5] * z[1] * z[2])
    price = 2.8 * cement + 1.2 * slag + 0.6 * ash
    d = np.sqrt(np.clip((y - 45) / 20, 0, 1) * np.clip((1000 - price) / 300, 0, 1))
    d[(ash < 0) | (ash > 100)] = 0
    assert best >= d.max() - 1e-6

    url = "optimization/OPT-0001/evaluate"
    ok(client.post(url, json={"settings": {"水泥": 280, "爐石粉": 100, "飛灰": 20}}))
    wrong = {"settings": {"水泥": 280, "爐石粉": 100, "飛灰": 30}}
    assert "410" in fails(client.post(url, json=wrong), 422, "DOE_INVALID_INPUT")["message"]
    limits = {"水泥": {"high": 210}, "爐石粉": {"high": 50}}
    fails(client.post("optimization", json=request | {"factor_limits": limits}), 422,
          "DOE_INFEASIBLE_DESIGN")

    planned = {"optimization_id": "OPT-0001", "batches": 1,
               "settings": {"水泥": 280, "爐石粉": 100, "飛灰": 20}}
    ok(client.post("confirmations", json=planned), 201)
    # Weighed amounts need not add up to exactly the total; proportions count.
    weighed = {"rows": [{"batch": "B1", "actual": {"水泥": 280.5, "爐石粉": 100.4, "飛灰": 20.1}}]}
    ok(client.post("confirmations/CNF-0001/mixes", json=weighed), 201)
    value = {"analysis_id": "ANL-0001", "rows": [{"batch": "B1", "specimen": "S1", "value": 61.7}]}
    assert ok(client.post("confirmations/CNF-0001/values", json=value), 201)["checks"][0]["inside"]
    text = report_text(client, code)
    assert "Scheffé" in text and "極端頂點" in text and "補足配方總量" in text


def test_actual_mixes_of_a_mixture_design(client, mixture):
    code, run = mixture["design_id"], mixture["design_matrix"][0]
    scaled = {name: value * 1.002 for name, value in run["actual"].items()}
    row = {"run_order": run["run_order"], "batch": "B0", "actual": scaled}
    ok(client.post("mixes/import", json={"design_id": code, "rows": [row]}), 201)
    row = row | {"batch": "B1", "actual": {n: v * 2 for n, v in run["actual"].items()}}
    fails(client.post("mixes/import", json={"design_id": code, "rows": [row]}), 422,
          "DOE_INVALID_INPUT")
    analysis = ok(client.post("analysis", json={"design_id": code, "response": "y"}), 201)
    used = next(r for r in analysis["data"] if r["run_order"] == run["run_order"])
    assert sum(used["actual"].values()) == close(400)
    assert used["actual"] == close(run["actual"])


def test_mixture_model_rules(client, mixture):
    def analyse(**model):
        body = {"design_id": mixture["design_id"], "response": "y", "model": model}
        return client.post("analysis", json=body)

    ok(analyse(type="linear"), 201)
    ok(analyse(type="special_cubic"), 201)
    fails(analyse(type="linear", include_interactions=False), 422, "DOE_MODEL_INVALID")
    fails(analyse(interactions=[["水泥", "飛灰"]]), 422, "DOE_MODEL_INVALID")
    fails(client.post("signal-to-noise",
                      json={"design_id": mixture["design_id"], "response": "y", "goal": "larger"}),
          422, "DOE_METHOD_NOT_SUPPORTED")


def test_mixture_factors_are_stored(client, project):
    url = f"projects/{project}/factors"
    for component in COMPONENTS:
        assert ok(client.post(url, json=component), 201)["type"] == "mixture"
    fails(client.post(url, json=COMPONENTS[0] | {"name": "x", "levels": [1, 2]}), 422,
          "DOE_INVALID_INPUT")
    fails(client.post(url, json=COMPONENTS[0] | {"name": "x", "low": -1}), 422,
          "DOE_INVALID_FACTOR_RANGE")
    body = {"project_id": project, "method": "D06",
            "design_options": {"total": 400, "design": "extreme_vertices"}}
    assert ok(client.post("designs/preview", json=body))["details"]["model"] == "quadratic"
    assert ok(client.post("designs/preview", json=body | {"method": "D06"}))["design_size"] > 6


FOUR = [{"name": n, "low": 0, "high": 1} for n in "ABCD"]


def test_fractional_flow(client, project):
    made = design(client, project, "D02", FOUR, replicates=2)
    measure(client, made, lambda x, i, b, s: 40 + 6 * x["A"] - 3 * x["B"] + 4 * x["A"] * x["B"]
            + noise(i))

    def analyse(**model):
        body = {"design_id": made["design_id"], "response": "y",
                "model": {"type": "linear", **model}}
        return client.post("analysis", json=body)

    # All interactions at once cannot be told apart: A×B = C×D and so on.
    message = fails(analyse(), 422, "DOE_RANK_DEFICIENT")["message"]
    assert all(term in message for term in ("B×C", "B×D", "C×D"))
    result = ok(analyse(interactions=[["B", "A"]]), 201)["result"]
    assert result["terms"] == ["A", "B", "C", "D", "A×B"]
    assert any("A×B 與 C×D" in warning for warning in result["warnings"])
    estimates = {row["term"]: row["estimate"] for row in result["coefficients"]}
    assert estimates["A×B"] == close(1, abs=0.1)

    # Predictions rebuild the same model from the stored record.
    grid = ok(client.post("analysis/ANL-0001/surface", json={"x": "A", "y": "B"}))
    assert grid["predicted"][-1][-1] == close(
        estimates["截距"] + estimates["A"] + estimates["B"] + estimates["A×B"]
    )
    for pairs in ([["A", "A"]], [["A", "Z"]], [["A", "B"], ["B", "A"]]):
        fails(analyse(interactions=pairs), 422, "DOE_MODEL_INVALID")
    fails(analyse(interactions=[["A", "B"]], include_interactions=False), 422, "DOE_MODEL_INVALID")
    fails(analyse(type="special_cubic"), 422, "DOE_MODEL_INVALID")
    text = report_text(client, made["design_id"])
    assert "解析度 IV" in text and "A×B ＝ C×D" in text.replace("\n", "")


THREE = [
    {"name": "水膠比", "levels": [0.35, 0.40, 0.45]},
    {"name": "爐石粉", "unit": "%", "levels": [20, 35, 50]},
    {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養", "氣乾"]},
]


def strength(x, i, b, s):
    curing = {"水養": 3, "蒸養": 1, "氣乾": -4}[x["養護"]]
    return 60 - 80 * (x["水膠比"] - 0.35) - 0.05 * (x["爐石粉"] - 20) + curing + noise(i, b, s)


def signal(client, code, **changes):
    body = {"design_id": code, "response": "y", "goal": "larger", **changes}
    return client.post("signal-to-noise", json=body)


def test_taguchi_flow(client, project):
    made = design(client, project, "taguchi", THREE)
    assert made["details"]["array"] == "L9(3^4)"
    code = made["design_id"]
    fails(signal(client, code), 404, "DOE_NOT_FOUND")
    measure(client, made, strength, specimens=3)
    read = ok(signal(client, code), 201)
    result = read["result"]
    assert read["signal_id"] == "SNR-0001" and result["replication"] == "specimen"
    assert any("同拌次試體" in warning for warning in result["warnings"])
    assert result["optimum"]["settings"] == {"水膠比": 0.35, "爐石粉": 20, "養護": "水養"}
    assert ok(client.get("signal-to-noise/SNR-0001")) == read
    listed = ok(client.get(f"signal-to-noise?design_id={code}"))
    assert [row["goal"] for row in listed] == ["larger"]

    # Losing a run unbalances the levels, so it is refused rather than averaged anyway.
    first = [f"RSP-{i:04d}" for i in (1, 2, 3)]
    dropped = [{"response_id": key, "reason": "破損"} for key in first]
    fails(signal(client, code, exclude=dropped), 422, "DOE_INVALID_INPUT")
    ok(signal(client, code, exclude=dropped[:1]), 201)

    # The regression of the same data still works, with main effects only.
    model = {"type": "linear", "include_interactions": False}
    ok(client.post("analysis", json={"design_id": code, "response": "y", "model": model}), 201)
    text = report_text(client, code)
    assert "S/N 比分析（望大特性）" in text and "L9(3^4)" in text
    assert "SNR-0001 未納入" in text.replace("\n", "")
    ok(client.post("responses/RSP-0005/corrections", json={"value": 50, "reason": "誤植"}), 201)
    assert "所用的數據後來有更正" in report_text(client, code).replace("\n", "")


def test_signal_uses_batches_when_repeated(client, project):
    made = design(client, project, "taguchi", THREE, replicates=2)
    measure(client, made, strength, specimens=2)
    result = ok(signal(client, made["design_id"], goal="nominal"), 201)["result"]
    assert result["replication"] == "batch"
    assert all(len(run["values"]) == 2 for run in result["runs"]) and len(result["runs"]) == 9


def test_signal_of_single_values_and_center_points(client, project):
    made = design(client, project, "D02", FOUR, center_points=2)
    measure(client, made, lambda x, i, b, s: 40 + 6 * x["A"] + noise(i))
    result = ok(signal(client, made["design_id"], goal="smaller"), 201)["result"]
    assert result["replication"] == "none" and len(result["runs"]) == 8
    assert any("中心點" in warning for warning in result["warnings"])
    fails(signal(client, made["design_id"], goal="nominal"), 422, "DOE_INVALID_INPUT")


def report_text(client, code):
    made = ok(client.post("reports", json={"design_id": code}), 201)
    content = client.get(f"reports/{made['report_id']}/files/pdf").content
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)


def test_catalog(client):
    catalog = ok(client.get("doe/catalog"))
    assert {"factors": 7, "fraction": 3, "runs": 16, "resolution": 4} in catalog["fractions"]
    assert catalog["arrays"][2] == {"name": "L9(3^4)", "runs": 9, "column_levels": [3] * 4}


def test_signal_ignores_recorded_proportions(client, project):
    made = design(client, project, "taguchi", THREE)
    measure(client, made, strength, specimens=2)
    before = ok(signal(client, made["design_id"]), 201)["result"]
    run = made["design_matrix"][0]
    actual = {"水膠比": run["actual"]["水膠比"] + 0.004, "爐石粉": run["actual"]["爐石粉"]}
    row = {"run_order": run["run_order"], "batch": "B0", "actual": actual}
    ok(client.post("mixes/import", json={"design_id": made["design_id"], "rows": [row]}), 201)
    after = ok(signal(client, made["design_id"]), 201)["result"]
    assert "登錄了實際配比" in after["warnings"].pop()
    assert after == before
