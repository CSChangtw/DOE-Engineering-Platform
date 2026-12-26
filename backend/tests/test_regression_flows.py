"""D04, D05, D07 and D08 from data entry to the report."""

import pytest

from tests.helpers import fails, ok
from tests.test_new_design_flows import design, measure, noise, report_text

close = pytest.approx
WB = {"name": "水膠比", "low": 0.35, "high": 0.5}
SLAG = {"name": "爐石粉", "unit": "%", "low": 20, "high": 60}
CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]}


def analyse(client, made, **model):
    suggested = made["details"]["suggested_model"]
    body = {"design_id": made["design_id"], "response": "y", "model": suggested | model}
    return client.post("analysis", json=body)


def peak(x, i, b, s):
    """A dome with its top at 0.42 and 38 %."""
    return 55 - 900 * (x["水膠比"] - 0.42) ** 2 - 0.02 * (x["爐石粉"] - 38) ** 2 + noise(i)


@pytest.mark.parametrize(
    ("method", "options", "text"),
    [
        ("orthogonal_regression", {}, "二次迴歸正交設計，軸點距離 1.147"),
        ("polynomial_regression", {"criterion": "I"}, "以 I-optimal 準則"),
        ("uniform", {"runs": 15}, "標準 U"),
        ("rsm", {"design": "ccd_face"}, "面心中央合成"),
    ],
)
def test_second_order_flow(client, project, method, options, text):
    made = design(client, project, method, [WB, SLAG], **options)
    assert ok(client.post("designs/DSN-0001/validate"))["passed"]
    measure(client, made, peak)
    result = ok(analyse(client, made), 201)["result"]
    top = result["canonical"]
    assert top["nature"] == "maximum" and top["inside"]
    assert top["settings"] == close({"水膠比": 0.42, "爐石粉": 38}, rel=0.05)
    assert top["predicted"] == close(55, abs=0.5)
    assert "steepest" not in result
    # The surface prediction agrees at the stationary point.
    surface = ok(client.post("analysis/ANL-0001/surface", json={"x": "水膠比", "y": "爐石粉"}))
    best = max(v for row in surface["predicted"] for v in row if v is not None)
    assert best == close(top["predicted"], abs=0.02)
    report = report_text(client, "DSN-0001").replace("\n", "")
    assert text in report and "駐點為最大值" in report


def test_first_order_flow(client, project):
    limited = SLAG | {"limit_max": 70}
    made = design(client, project, "D08", [WB, limited], stage="first_order")
    measure(client, made, lambda x, i, b, s: 40 - 60 * x["水膠比"] + 0.2 * x["爐石粉"] + noise(i))
    result = ok(analyse(client, made, include_interactions=False), 201)["result"]
    path = result["steepest"]
    assert path["base_factor"] == "水膠比" and path["significant"]
    last = path["ascent"][-1]["settings"]
    assert last["水膠比"] < 0.35 and last["爐石粉"] <= 70
    values = [point["predicted"] for point in path["ascent"]]
    assert values == sorted(values) and len(values) < 7
    text = report_text(client, "DSN-0001").replace("\n", "")
    assert "反應曲面法第一階段" in text and "最陡上升與下降路徑" in text


def test_cubic_model(client, project):
    factor = {"name": "水膠比", "low": 0.3, "high": 0.6}
    made = design(client, project, "D05", [factor, CURING], model="cubic", runs=14)

    def cubic(x, i, b, s):
        z = (x["水膠比"] - 0.45) / 0.15
        return 50 - 4 * z - 6 * z**2 + 5 * z**3 + (2 if x["養護"] == "水養" else -2) + noise(i)

    measure(client, made, cubic)
    result = ok(analyse(client, made), 201)["result"]
    assert result["terms"] == ["水膠比", "養護", "水膠比×養護", "水膠比²", "水膠比³"]
    estimates = {row["term"]: row["estimate"] for row in result["coefficients"]}
    assert estimates["水膠比³"] == close(5, abs=1)
    assert "canonical" not in result and "steepest" not in result

    # The optimiser reads the same cubic from the stored analysis.
    goal = {"analysis_id": "ANL-0001", "goal": "maximize", "low": 40, "high": 60}
    found = ok(client.post("optimization", json={"design_id": "DSN-0001", "criteria": [goal]}), 201)
    z = (found["solution"]["settings"]["水膠比"] - 0.45) / 0.15
    first = next(r["term"] for r in result["coefficients"] if r["term"].startswith("養護["))
    side = 1 if first == f"養護[{found['solution']['settings']['養護']}]" else -1
    crossed = next(v for k, v in estimates.items() if k.startswith("水膠比×"))
    expected = (
        estimates["截距"] + estimates["水膠比"] * z + estimates[first] * side
        + crossed * z * side + estimates["水膠比²"] * z**2 + estimates["水膠比³"] * z**3
    )
    assert found["solution"]["criteria"][0]["value"] == close(expected)
    assert "三次迴歸模型" in report_text(client, "DSN-0001")


def test_surfaces_that_depend_on_a_category_are_not_summarised(client, project):
    made = design(client, project, "D05", [WB, SLAG, CURING])
    measure(client, made, peak)
    assert ok(analyse(client, made), 201)["result"]["canonical"] is None
    pairs = {"interactions": [["水膠比", "爐石粉"]]}
    assert ok(analyse(client, made, **pairs), 201)["result"]["canonical"]["nature"] == "maximum"


def test_cubic_needs_four_levels_and_no_mixture(client, project):
    made = design(client, project, "ccd", [WB, SLAG], alpha="face")
    measure(client, made, peak)
    body = {"design_id": "DSN-0001", "response": "y", "model": {"type": "cubic"}}
    fails(client.post("analysis", json=body), 422, "DOE_RANK_DEFICIENT")
    parts = [{"name": n, "type": "mixture", "low": 0, "high": 1} for n in "abc"]
    made = design(client, project, "mixture", parts)
    measure(client, made, lambda x, i, b, s: 10 + 5 * x["a"] + noise(i))
    fails(client.post("analysis", json=body | {"design_id": "DSN-0002"}), 422, "DOE_MODEL_INVALID")
