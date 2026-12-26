"""Method recommendations: every one must be a design that can really be made and analysed."""

import pytest

from app.doe_engine.base import DesignRequest
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import generate_design
from app.services.recommendation import FIT, WEIGHTS, Recommender
from tests.helpers import fails, ok

WB = {"name": "水膠比", "low": 0.35, "high": 0.50}
SLAG = {"name": "爐石粉取代率", "low": 0.20, "high": 0.60}
SP = {"name": "強塑劑用量", "low": 2.0, "high": 8.0}
CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養", "氣乾"]}
THREE = [WB, SLAG, SP]
PURPOSES = ("screening", "comparison", "prediction", "optimization", "exploration", "robustness")


def many(k):
    return [{"name": f"x{i}", "low": 10, "high": 20} for i in range(k)]


def parts(*bounds):
    return [
        {"name": n, "type": "mixture", "low": low, "high": high}
        for n, (low, high) in zip("abcdefgh", bounds, strict=False)
    ]


def ask(factors, purpose="prediction", **options):
    return Recommender(factors, purpose, **options).run()


def ranked(result):
    return [r["method_id"] for r in result["recommendations"]]


def why_not(result):
    return {row["method_id"]: row["reason"] for row in result["excluded"]}


def test_the_srs_example():
    result = ask(THREE, max_runs=30)
    assert set(ranked(result)[:2]) == {"D09", "D10"}
    assert all(r["design_size"] <= 30 for r in result["recommendations"])
    top = result["recommendations"][0]
    assert top["reason"] and top["limitations"]


@pytest.mark.parametrize(
    ("factors", "purpose", "options", "best"),
    [
        (many(8), "screening", {}, "D02"),
        (THREE, "comparison", {}, "D01"),
        (THREE, "exploration", {}, "D07"),
        (THREE, "robustness", {}, "D03"),
        (THREE, "optimization", {"region_known": False}, "D08"),
        ([WB, SLAG], "optimization", {}, "D10"),
        ([*THREE[:2], CURING], "prediction", {}, "D05"),
        (THREE, "prediction", {"max_runs": 12}, "D05"),
        (parts((0.4, 1), (0, 0.6), (0, 0.6)), "optimization", {}, "D06"),
        (parts((0.4, 0.8), (0, 0.5), (0, 0.3)), "prediction", {}, "D06"),
    ],
)
def test_the_expected_method_comes_first(factors, purpose, options, best):
    assert ranked(ask(factors, purpose, **options))[0] == best


CASES = [
    THREE,
    [WB],
    [WB, SLAG, CURING],
    [CURING, CURING | {"name": "砂"}],
    [{"name": "齡期", "levels": [7, 28, 91]}, WB],
    many(7),
    many(10),
    parts((0.4, 0.8), (0, 0.5), (0, 0.3)),
]


@pytest.mark.parametrize("factors", CASES, ids=range(len(CASES)))
@pytest.mark.parametrize("purpose", PURPOSES)
def test_every_recommendation_can_be_made(factors, purpose):
    result = ask(factors, purpose, max_runs=60)
    methods = ranked(result) + list(why_not(result))
    assert sorted(methods) == [f"D{i:02d}" for i in range(1, 11)]  # nothing is left unexplained
    assert all(why_not(result).values())
    assert result["advice"] or result["recommendations"]
    scores = [r["score"] for r in result["recommendations"]]
    assert scores == sorted(scores, reverse=True)
    for row in result["recommendations"]:
        made = generate_design(row["method_id"], DesignRequest(factors, row["design_options"], 1))
        assert len(made.runs) == row["design_size"] <= 60
        total = sum(c["weight"] * c["score"] for c in row["criteria"])
        assert row["score"] == pytest.approx(total, abs=2e-3) and 0 < total <= 1


def test_scoring_tables():
    assert sum(WEIGHTS.values()) == pytest.approx(1)
    assert all(max(row.values()) == 1 for row in FIT.values())


def test_infeasible_axial_points_are_avoided():
    def ccd(factors, **options):
        result = ask(factors, "optimization", **options)
        return next(r for r in result["recommendations"] if r["method_id"] == "D10")

    # Limits that hold the axial points make the rotatable design the best variant.
    wide = [WB | {"limit_min": 0.25, "limit_max": 0.6}, SLAG | {"limit_min": 0, "limit_max": 0.9}]
    assert ccd(wide)["design_options"]["alpha"] == "rotatable"
    assert ccd(wide)["design_options"]["scaling"] == "circumscribed"
    # Without limits nothing says they can be made, so the design stays inside low/high.
    assert ccd([WB, SLAG])["design_options"]["alpha"] == "face"
    inside = ccd([WB, SLAG], avoid_extremes=True)
    assert inside["design_options"]["scaling"] == "inscribed"


def test_extreme_combinations_are_avoided():
    result = ask(THREE, avoid_extremes=True)
    assert ranked(result)[0] == "D09" and "D05" in why_not(result)
    for row in result["recommendations"]:
        made = generate_design(row["method_id"], DesignRequest(THREE, row["design_options"], 1))
        for run in made.runs:
            assert not all(run["actual"][f["name"]] in (f["low"], f["high"]) for f in THREE)


def test_fixed_levels_are_respected():
    ages = {"name": "齡期", "low": 7, "high": 91, "levels": [7, 28, 91]}
    result = ask([ages, WB])
    assert why_not(result)["D10"] == "齡期：試驗點不在指定的水準上。"
    assert ranked(result)[0] == "D05"


def test_explanations():
    small = why_not(ask(THREE, max_runs=5))
    assert small["D09"] == "此設計需要 15 次試驗，超過上限 5 次。"
    assert small["D05"] == "模型有 10 項，至少需要同樣次數的試驗。"
    assert small["D07"] == "5 次試驗不足以估計模型的 10 項。"
    lots = ask(many(10))
    assert lots["recommendations"] == [] and len(lots["advice"]) == 2
    assert why_not(lots)["D09"] == "此方法適用於 3 至 7 個因子，目前有 10 個。"
    assert why_not(ask([WB, SLAG, CURING]))["D10"] == "養護：此方法只適用於連續因子。"
    assert ask(parts((0, 1), (0, 1), (0, 1)), "robustness")["recommendations"] == []


@pytest.mark.parametrize(
    "factors",
    [[], [WB, WB], [WB | {"high": 0.1}], [CURING | {"levels": ["a"]}]],
)
def test_bad_factors_are_reported_once(factors):
    with pytest.raises(DOEError):
        ask(factors)


def test_two_components_are_too_few_to_combine():
    result = ask([WB, *parts((0, 1), (0, 1))])
    assert result["recommendations"] == [] and "取代率" in why_not(result)["D06"]


def test_api(client, project):
    for factor in THREE:
        ok(client.post(f"projects/{project}/factors", json=factor), 201)
    body = {"project_id": project, "purpose": "prediction", "max_runs": 30}
    result = ok(client.post("doe/recommend", json=body))
    assert result["requires_confirmation"] is True
    assert ok(client.post("doe/recommend", json=body | {"factors": THREE})) == result
    assert ok(client.get(f"designs?project_id={project}")) == []  # nothing is stored
    first = result["recommendations"][0]
    made = {"project_id": project, "method": first["method"],
            "design_options": first["design_options"]}
    assert ok(client.post("designs", json=made), 201)["design_size"] == first["design_size"]
    for bad in ({"purpose": "x"}, {"max_runs": 0}, {"max_runs": 201}, {"objective": "強度"}):
        fails(client.post("doe/recommend", json=body | bad), 422, "DOE_INVALID_INPUT")
    ok(client.post("projects", json={"name": "空的"}), 201)
    empty = {"project_id": "PRJ-0002", "purpose": "prediction"}
    fails(client.post("doe/recommend", json=empty), 422, "DOE_INVALID_INPUT")
