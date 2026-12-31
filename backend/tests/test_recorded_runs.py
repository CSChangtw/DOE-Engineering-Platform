"""Finished experiments entered by the user, and level order, ties and p = 0.05 (made-up data)."""

import pytest

from app.doe_engine.base import DesignRequest
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import RECORDED, generate_design
from app.services.interpretation import RULES_VERSION
from app.statistics.signal_to_noise import analyse_levels
from app.statistics.significance import is_significant
from tests.helpers import fails, ok

WB, SAND, CURE = "水膠比", "砂率", "養護"
# Level 1 is the highest ratio, as in many published tables.
FACTORS = [
    {"name": WB, "type": "continuous", "levels": [0.24, 0.22, 0.20]},
    {"name": "摻合料", "type": "continuous", "unit": "kg", "levels": [170, 190, 210]},
    {"name": SAND, "type": "continuous", "unit": "%", "levels": [32, 34, 36]},
]
CODES = [(1, 1, 1), (1, 2, 2), (1, 3, 3), (2, 1, 2), (2, 2, 3), (2, 3, 1), (3, 1, 3), (3, 2, 1), (3, 3, 2)]
RUNS = [
    {f["name"]: f["levels"][code - 1] for f, code in zip(FACTORS, row, strict=True)}
    for row in CODES
]


def make(factors=FACTORS, runs=RUNS, constraints=(), **options):
    request = DesignRequest(factors, {"runs": runs} | options, None, list(constraints))
    return generate_design(RECORDED, request)


def test_runs_are_kept_as_given():
    result = make()
    assert [run["actual"] for run in result.runs] == RUNS
    assert [run["run_order"] for run in result.runs] == list(range(1, 10))
    assert result.runs[0]["coded"] == {WB: 1, "摻合料": -1, SAND: -1}
    assert result.metadata["random_seed"] is None
    # Squares leave only two residual degrees of freedom, so a linear model comes first.
    assert result.metadata["suggested_model"] == {"type": "linear", "include_interactions": False}
    assert len(result.metadata["warnings"]) == 1


def test_repeats_and_model():
    runs = [{WB: a, SAND: b} for a in (0.2, 0.3, 0.4) for b in (30, 35, 40)] + [{WB: 0.3, SAND: 35}] * 2
    result = make([{"name": WB, "low": 0.2, "high": 0.4}, {"name": SAND, "low": 30, "high": 40}], runs)
    assert [run["replicate"] for run in result.runs[-2:]] == [2, 3]
    assert result.metadata["suggested_model"] == {"type": "quadratic", "include_interactions": True}


@pytest.mark.parametrize(
    ("runs", "text"),
    [
        (None, "至少"),
        (RUNS[:1], "至少"),
        ([RUNS[0], {WB: 0.2}], "第 2 組"),
        ([RUNS[0], RUNS[1] | {SAND: "34"}], "第 2 組的「砂率」必須是數值"),
        ([RUNS[0], RUNS[1] | {SAND: True}], "必須是數值"),
        ([RUNS[0], RUNS[1] | {"其他": 1}], "其他欄位"),
        (RUNS[:3], "「水膠比」在所有試驗中都相同"),
    ],
)
def test_bad_runs(runs, text):
    with pytest.raises(DOEError, match=text) as caught:
        make(runs=runs)
    assert caught.value.code == "DOE_INVALID_INPUT"


def test_categories_must_be_known():
    factors = [{"name": CURE, "type": "categorical", "levels": ["水養", "蒸養"]}]
    with pytest.raises(DOEError, match="不是已設定的水準"):
        make(factors, [{CURE: "水養"}, {CURE: "氣養"}])
    with pytest.raises(DOEError):
        make([{"name": "水泥", "type": "mixture", "low": 0, "high": 1}], [{"水泥": 0}, {"水泥": 1}])
    with pytest.raises(DOEError, match="設計選項"):
        make(replicates=2)


def test_warnings_for_confounding_range_and_limits():
    # The two factors always move together.
    runs = [{WB: x, SAND: 1000 * x} for x in (0.2, 0.3, 0.4, 0.5)]
    factors = [{"name": WB, "low": 0.2, "high": 0.4}, {"name": SAND, "low": 200, "high": 500}]
    limit = {"terms": {WB: 1000, SAND: 1}, "low": None, "high": 900}
    result = make(factors, runs, [limit])
    text = " ".join(result.metadata["warnings"])
    assert "互相混淆" in text and "第 4 組的「水膠比」超出" in text and "1 種登錄的組合不符合限制" in text
    assert result.metadata["outside_constraints"] == 1 and len(result.runs) == 4


def test_whole_flow(client):
    ok(client.post("projects", json={"name": "既有"}), 201)
    for factor in FACTORS:
        ok(client.post("projects/PRJ-0001/factors", json=factor), 201)
    body = {"project_id": "PRJ-0001", "method": "recorded", "design_options": {"runs": RUNS}}
    shown = ok(client.post("designs/preview", json=body))
    made = ok(client.post("designs", json=body), 201)
    assert made["design_matrix"] == shown["design_matrix"] and made["method_id"] == "D00"
    assert ok(client.post("designs/DSN-0001/validate"))["passed"]
    assert client.get("designs/DSN-0001/worksheet").status_code == 200
    # The ten design methods are still ten.
    assert len(ok(client.get("capabilities"))["design_methods"]) == 10

    values = [31, 34, 30, 36, 38, 35, 44, 40, 41]
    rows = [{"run_order": i, "batch": "B1", "specimen": "S1", "value": v} for i, v in enumerate(values, 1)]
    ok(client.post("responses/import", json={
        "design_id": "DSN-0001", "response": "y", "unit": "MPa", "age_days": 28, "rows": rows}), 201)
    signal = ok(client.post("signal-to-noise", json={
        "design_id": "DSN-0001", "response": "y", "goal": "larger"}), 201)["result"]
    assert signal["factors"][0]["best"] == 0.2 and signal["factors"][0]["rank"] == 1
    analysis = ok(client.post("analysis", json={
        "design_id": "DSN-0001", "response": "y",
        "model": {"type": "linear", "include_interactions": False}}), 201)
    ok(client.post(f"analysis/{analysis['analysis_id']}/surface", json={"x": WB, "y": SAND}))
    read = ok(client.get(f"analysis/{analysis['analysis_id']}/interpretation"))
    assert read["rules_version"] == RULES_VERSION
    ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)


def test_taguchi_keeps_the_listed_level_order(client):
    ok(client.post("projects", json={"name": "田口"}), 201)
    options = {"array": "L9(3^4)", "randomize": False}
    body = {"project_id": "PRJ-0001", "method": "D03", "factors": FACTORS, "design_options": options}
    made = ok(client.post("designs", json=body), 201)
    assert [run["actual"] for run in made["design_matrix"]] == RUNS
    assert made["design_matrix"][0]["coded"][WB] == 1
    assert ok(client.post("designs/DSN-0001/validate"))["passed"]
    # Designs saved before the option existed are regenerated with sorted levels, as they were made.
    old = generate_design("D03", DesignRequest(FACTORS, options))
    assert old.runs[0]["actual"][WB] == 0.20
    body["design_options"] = options | {"level_order": "sorted"}
    assert ok(client.post("designs", json=body), 201)["design_matrix"][0]["actual"][WB] == 0.20
    body["design_options"] = options | {"level_order": "random"}
    fails(client.post("designs", json=body), 422, "DOE_INVALID_INPUT")


def test_text_levels_keep_their_order_and_ties_are_named(client):
    ok(client.post("projects", json={"name": "並列"}), 201)
    factors = [
        {"name": "A", "type": "categorical", "levels": ["低", "中", "高"]},
        {"name": "B", "type": "categorical", "levels": ["甲", "乙", "丙"]},
    ]
    body = {"project_id": "PRJ-0001", "method": "D03", "factors": factors,
            "design_options": {"array": "L9(3^4)", "random_seed": 1}}
    design = ok(client.post("designs", json=body), 201)
    assert design["design_matrix"][0]["actual"]["A"] != "低"  # The run order is not the level order.
    value = {"低": 20, "中": 10, "高": 20}
    rows = [{"run_order": r["run_order"], "batch": "1", "specimen": "1", "value": value[r["actual"]["A"]]}
            for r in design["design_matrix"]]
    ok(client.post("responses/import", json={
        "design_id": "DSN-0001", "response": "y", "unit": "mm", "age_days": 0, "rows": rows}), 201)
    result = ok(client.post("signal-to-noise", json={
        "design_id": "DSN-0001", "response": "y", "goal": "larger"}), 201)["result"]
    a, b = result["factors"]
    assert [x["level"] for x in a["levels"]] == ["低", "中", "高"]
    assert [x["level"] for x in b["levels"]] == ["甲", "乙", "丙"]
    assert a["ties"] == ["低", "高"] and b["ties"] == ["甲", "乙", "丙"]
    assert result["optimum"]["tested"]
    text = " ".join(result["warnings"])
    assert "低、高 並列最佳" in text and "「B」各水準的 S/N 比相同" in text
    report = ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    assert report["files"]


def test_equal_effects_share_a_rank():
    settings = [{"A": a, "B": b} for a in (1, 2) for b in (1, 2)]
    result = analyse_levels(["A", "B"], settings, [[1], [10], [10], [100]], "larger")
    assert [f["rank"] for f in result["factors"]] == [1, 1]
    assert [f["ties"] for f in result["factors"]] == [[], []]


def test_exactly_the_limit_is_not_significant():
    assert not is_significant(0.04999999999999998)
    assert not is_significant(0.05) and not is_significant(None)
    assert is_significant(0.0499) and is_significant(0.0)
