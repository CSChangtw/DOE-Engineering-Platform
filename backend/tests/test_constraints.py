"""Limits on combinations of factors, from the project to the recommended mix."""

from itertools import combinations_with_replacement, product

import numpy as np
import pytest

from app.doe_engine.base import DesignRequest
from app.doe_engine.constraints import crossings, parse_constraint, polytope_vertices
from app.doe_engine.errors import DOEError
from app.doe_engine.mixture import constrained_region, edge_midpoints, extreme_vertices
from app.doe_engine.registry import generate_design
from app.services.recommendation import Recommender
from tests.helpers import fails, ok
from tests.test_new_design_flows import measure, noise, report_text

WB = {"name": "水膠比", "low": 0.35, "high": 0.5}
SLAG = {"name": "爐石粉", "unit": "%", "low": 0, "high": 50}
ASH = {"name": "飛灰", "unit": "%", "low": 0, "high": 30}
CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]}
SUM = {"terms": {"爐石粉": 1, "飛灰": 1}, "high": 60}
THREE = [WB, SLAG, ASH]
MIX = [
    {"name": "水泥", "type": "mixture", "low": 40, "high": 100},
    {"name": "爐石", "type": "mixture", "low": 0, "high": 50},
    {"name": "飛灰", "type": "mixture", "low": 0, "high": 30},
]
MIX_LIMIT = {"terms": {"爐石": 1, "飛灰": 1}, "high": 50}


def make(method, factors, constraints, **options):
    return generate_design(method, DesignRequest(factors, options, 1, constraints))


def rows(result, *names):
    return [tuple(run["actual"][n] for n in names) for run in result.runs]


def refuse(*args, **options):
    with pytest.raises(DOEError) as caught:
        make(*args, **options)
    return caught.value


# --- The rule itself ---


@pytest.mark.parametrize(
    ("terms", "low", "high", "label"),
    [
        ({"a": 1, "b": 1}, None, 60, "a + b ≤ 60"),
        ({"a": 1, "b": -2}, None, 0, "a − 2 × b ≤ 0"),
        ({"a": -1, "b": 0.5}, 0.1, None, "−a + 0.5 × b ≥ 0.1"),
        ({"a": 1, "b": 1}, 20, 60, "20 ≤ a + b ≤ 60"),
    ],
)
def test_labels(terms, low, high, label):
    assert parse_constraint({"terms": terms, "low": low, "high": high}).label == label


@pytest.mark.parametrize(
    "data",
    [
        {"terms": {"a": 1}, "high": 1},
        {"terms": {"a": 1, "b": 0}, "high": 1},
        {"terms": {"a": 1, "b": float("nan")}, "high": 1},
        {"terms": {"a": 1, "b": 1}},
        {"terms": {"a": 1, "b": 1}, "low": 2, "high": 2},
        {"terms": {"a": 1, "b": 1}, "high": float("inf")},
    ],
)
def test_bad_constraints(data):
    with pytest.raises(DOEError):
        parse_constraint(data)


def test_rounding_does_not_break_a_limit():
    limit = parse_constraint({"terms": {"a": 1, "b": 1}, "high": 0.3})
    assert limit.holds({"a": 0.1, "b": 0.2})  # 0.30000000000000004
    assert not limit.holds({"a": 0.1, "b": 0.2001})
    both = limit.holds({"a": np.array([0.1, 0.2]), "b": np.array([0.2, 0.2])})
    assert both.tolist() == [True, False]


def test_corners_where_two_limits_meet():
    limits = [
        parse_constraint({"terms": {"a": 1, "b": 1}, "high": 1.5}),
        parse_constraint({"terms": {"a": 1, "b": -1}, "low": -0.5}),
    ]
    points = crossings(limits, ["a", "b"], [0, 1], [[0, 1], [0, 1]])
    found = {tuple(p) for p in points.round(9).tolist()}
    assert {(0.5, 1.0), (1.0, 0.5), (0.0, 0.5)} <= found


# --- Designs ---


@pytest.mark.parametrize("criterion", ["D", "I"])
@pytest.mark.parametrize("factors", [THREE, [*THREE, CURING]])
def test_polynomial_design_stays_inside_and_uses_the_edge(criterion, factors):
    result = make("D05", factors, [SUM], criterion=criterion)
    totals = [a + b for a, b in rows(result, "爐石粉", "飛灰")]
    assert max(totals) == pytest.approx(60)
    assert result.metadata["constraints"][0]["label"] == "爐石粉 + 飛灰 ≤ 60"
    assert result.metadata["diagnostics"]["residual_df"] >= 3
    for run in result.runs:
        assert run["coded"]["爐石粉"] == pytest.approx((run["actual"]["爐石粉"] - 25) / 25)


def test_polynomial_design_is_the_best_one():
    """Compared with every design of 5 points from the same candidates."""
    factors = [SLAG, ASH]
    result = make("D05", factors, [SUM], model="linear", interactions=False, runs=5, repeats=0)
    grid = [p for p in product((0, 25, 50), (0, 15, 30)) if sum(p) <= 60]
    grid += [(45, 15), (30, 30), (50, 10)]

    def merit(points):
        x = np.array([(1, (a - 25) / 25, (b - 15) / 15) for a, b in points])
        return np.linalg.det(x.T @ x)

    best = max(merit(chosen) for chosen in combinations_with_replacement(grid, 5))
    assert merit(rows(result, "爐石粉", "飛灰")) == pytest.approx(best)


def test_given_levels_are_kept():
    slag = {"name": "爐石粉", "levels": [0, 20, 40]}
    result = make("D05", [WB, slag, ASH], [SUM | {"high": 50}])
    points = rows(result, "爐石粉", "飛灰")
    assert {a for a, _ in points} <= {0, 20, 40}
    assert all(a + b <= 50 + 1e-9 for a, b in points)
    assert any(a == 40 and b == pytest.approx(10) for a, b in points)


@pytest.mark.parametrize("factors", [THREE, [*THREE, CURING]])
def test_uniform_design(factors):
    result = make("D07", factors, [SUM], runs=12)
    points = rows(result, *(f["name"] for f in factors))
    assert len(set(points)) == 12
    assert all(p[1] + p[2] <= 60 + 1e-9 for p in points)
    spread = result.metadata["uniformity"]
    assert spread["construction"] == "constrained"
    assert 0 < spread["energy_distance"] < 0.5 * spread["random_energy_distance"]
    if CURING in factors:
        assert 5 <= sum(p[3] == "水養" for p in points) <= 7


def test_uniform_table_is_kept_when_nothing_is_ruled_out():
    plain = make("D07", THREE, [])
    most = max(a + b for a, b in rows(plain, "爐石粉", "飛灰"))
    loose = make("D07", THREE, [SUM | {"high": most}])
    assert loose.metadata["uniformity"]["construction"] != "constrained"
    assert loose.runs == plain.runs
    assert "均勻設計" in refuse("D07", THREE, [SUM], construction="u_table").message


def test_mixture_region_agrees_with_the_known_algorithm():
    low, high = np.array([0.2, 0.1, 0, 0.05]), np.array([0.7, 0.6, 0.25, 0.5])
    names = list("abcd")
    never = [parse_constraint({"terms": {"a": 1, "b": 1}, "high": 5})]
    vertices, edges = constrained_region(names, low, high, 1, never)
    known = extreme_vertices(low, high, 1)
    assert vertices == pytest.approx(known)
    expected = edge_midpoints(known, low, high, 1)
    assert edges[np.lexsort(edges.round(8).T)] == pytest.approx(
        expected[np.lexsort(expected.round(8).T)]
    )


def test_mixture_design_with_a_limit():
    result = make("D06", MIX, [MIX_LIMIT], total=100, design="extreme_vertices", center_points=1)
    found = {(r["point_type"], *r["actual"].values()) for r in result.runs}
    assert found == {
        ("vertex", 100, 0, 0), ("vertex", 70, 0, 30), ("vertex", 50, 50, 0), ("vertex", 50, 20, 30),
        ("edge", 85, 0, 15), ("edge", 75, 25, 0), ("edge", 60, 10, 30), ("edge", 50, 35, 15),
        ("center", 67.5, 17.5, 15),
    }
    lattice = [{**f, "low": 0, "high": 100} for f in MIX]
    error = refuse("D06", lattice, [MIX_LIMIT], total=100)
    assert "極端頂點" in error.message
    tight = {"terms": {"水泥": 1, "爐石": 1}, "high": 70}
    assert "沒有可調整的空間" in refuse(
        "D06", MIX, [tight], total=100, design="extreme_vertices"
    ).message


def test_empty_region():
    square = np.array([[1, 0], [-1, 0], [0, 1], [0, -1]])
    assert polytope_vertices(square, np.array([1, -2, 1, 0])) is None
    assert len(polytope_vertices(square, np.array([1, 0, 1, 0]))) == 4


@pytest.mark.parametrize("method", ["D01", "D02", "D03", "D04", "D08", "D09", "D10"])
def test_fixed_designs_refuse_instead_of_dropping_runs(method):
    error = refuse(method, THREE, [SUM | {"high": 45}])
    assert error.code == "DOE_INFEASIBLE_DESIGN"
    assert "爐石粉 + 飛灰 ≤ 45" in error.message and "多項式迴歸" in error.message
    assert "爐石粉" in error.details["example"]
    # A limit that no run breaks changes nothing.
    loose = make(method, THREE, [SUM | {"high": 200}])
    assert loose.runs == make(method, THREE, []).runs


def test_infeasible_limits():
    one = {"terms": {"爐石粉": 1, "飛灰": 1}, "low": 70}
    two = {"terms": {"爐石粉": 1, "飛灰": -1}, "high": -10}
    for method in ("D05", "D07"):
        assert refuse(method, THREE, [one, two]).code == "DOE_INFEASIBLE_DESIGN"
    # A line's worth of room is not enough for a quadratic model.
    narrow = {"terms": {"爐石粉": 1, "飛灰": 1}, "low": 80}
    assert refuse("D05", THREE, [narrow]).code == "DOE_RANK_DEFICIENT"


# --- Recommendations ---


def test_recommendations_respect_the_limits():
    result = Recommender(THREE, "prediction", constraints=[SUM]).run()
    assert {r["method_id"] for r in result["recommendations"]} == {"D05", "D07"}
    for item in result["recommendations"]:
        assert "限制" in "".join(item["reason"])
        made = make(item["method_id"], THREE, [SUM], **item["design_options"])
        assert len(made.runs) == item["design_size"]
    reasons = {row["method_id"]: row["reason"] for row in result["excluded"]}
    assert "爐石粉 + 飛灰 ≤ 60" in reasons["D10"]
    mixed = Recommender(MIX, "prediction", mixture_total=100, constraints=[MIX_LIMIT]).run()
    assert mixed["recommendations"][0]["design_options"]["design"] == "extreme_vertices"


# --- Through the API ---


def add(client, project, *factors):
    for factor in factors:
        ok(client.post(f"projects/{project}/factors", json=factor), 201)


def limit(client, project, body, status=201):
    return client.post(f"projects/{project}/constraints", json=body)


def test_project_constraints(client, project):
    add(client, project, *THREE, CURING, MIX[0])
    made = ok(limit(client, project, SUM), 201)
    assert made["label"] == "爐石粉 + 飛灰 ≤ 60" and made["missing_factors"] == []
    fails(limit(client, project, SUM), 409, "DOE_CONFLICT")
    for body in (
        {"terms": {"爐石粉": 1, "沒有": 1}, "high": 1},
        {"terms": {"爐石粉": 1, "養護": 1}, "high": 1},
        {"terms": {"爐石粉": 1, "水泥": 1}, "high": 1},
    ):
        fails(limit(client, project, body), 422, "DOE_INVALID_INPUT")
    error = fails(limit(client, project, SUM | {"high": -1}), 422, "DOE_INFEASIBLE_DESIGN")
    assert "0 與 80" in error["message"]

    # Changing a factor means deleting it and adding it again; the limit waits for it.
    path = f"projects/{project}/factors"
    ash = next(f for f in ok(client.get(path)) if f["name"] == "飛灰")
    assert client.delete(f"{path}/{ash['factor_id']}").status_code == 204
    assert ok(client.get(f"projects/{project}/constraints"))[0]["missing_factors"] == ["飛灰"]
    add(client, project, ASH)
    assert ok(client.get(f"projects/{project}/constraints"))[0]["missing_factors"] == []

    history = ok(client.get(f"projects/{project}/audit"))
    assert any(
        row["object_type"] == "factor_constraints"
        and row["details"] == {"name": "爐石粉 + 飛灰 ≤ 60"}
        for row in history
    )
    path = f"projects/{project}/constraints/{made['constraint_id']}"
    assert client.delete(path).status_code == 204
    assert ok(client.get(f"projects/{project}/constraints")) == []


def test_designs_keep_the_constraints_they_used(client, project):
    add(client, project, *THREE)
    made = ok(limit(client, project, SUM), 201)
    body = {"project_id": project, "method": "D05"}
    preview = ok(client.post("designs/preview", json=body))
    client.delete(f"projects/{project}/constraints/{made['constraint_id']}")
    # What was previewed is what is saved, even if the project changed in between.
    seed = {"random_seed": preview["random_seed"]}
    again = body | {"constraints": preview["constraints"], "design_options": seed}
    saved = ok(client.post("designs", json=again), 201)
    assert saved["design_matrix"] == preview["design_matrix"]
    assert saved["details"]["constraints"][0]["label"] == "爐石粉 + 飛灰 ≤ 60"
    assert ok(client.post(f"designs/{saved['design_id']}/validate"))["passed"]
    assert ok(client.post("designs/preview", json=body))["constraints"] == []


def test_a_limit_on_an_unselected_factor_is_reported(client, project):
    add(client, project, *THREE)
    ok(limit(client, project, SUM), 201)
    body = {"project_id": project, "method": "ccd", "factors": [WB, SLAG]}
    made = ok(client.post("designs", json=body), 201)
    assert "飛灰" in made["warnings"][0] and "constraints" not in made["details"]
    advice = {"project_id": project, "purpose": "prediction", "factors": [WB, SLAG]}
    assert "飛灰" in ok(client.post("doe/recommend", json=advice))["advice"][0]
    unrelated = {"terms": {"x": 1, "y": 1}, "high": 1}
    fails(client.post("designs", json=body | {"constraints": [unrelated]}), 422, "DOE_INVALID_INPUT")


def richer(x, i, b, s):
    """Strength that keeps rising with both additions, so the limit decides the best mix."""
    wb, slag, ash = (x["水膠比"] - 0.425) / 0.075, x["爐石粉"] / 50, x["飛灰"] / 30
    return 40 - 4 * wb - 2 * wb**2 + 6 * slag + 5 * ash + noise(i) * 0.3


def test_analysis_and_optimization_stay_inside(client, project):
    add(client, project, *THREE)
    ok(limit(client, project, SUM), 201)
    made = ok(client.post("designs", json={"project_id": project, "method": "D05"}), 201)
    measure(client, made, richer)
    body = {"design_id": made["design_id"], "response": "y"}
    analysis = ok(client.post("analysis", json=body), 201)
    key = analysis["analysis_id"]
    assert not analysis["result"]["canonical"]["inside"]

    surface = ok(client.post(f"analysis/{key}/surface", json={"x": "爐石粉", "y": "飛灰"}))
    for y, line in zip(surface["y"], surface["predicted"], strict=True):
        for x, value in zip(surface["x"], line, strict=True):
            assert value is None or x + y <= 60 + 1e-6
    fixed = {"x": "水膠比", "y": "爐石粉", "fixed": {"飛灰": 30}}
    partly = ok(client.post(f"analysis/{key}/surface", json=fixed))
    assert None in partly["predicted"][-1]

    criterion = {"analysis_id": key, "goal": "maximize", "low": 30, "high": 60}
    request = {"design_id": made["design_id"], "criteria": [criterion]}
    best = ok(client.post("optimization", json=request), 201)
    chosen = best["solution"]["settings"]
    assert chosen["爐石粉"] + chosen["飛灰"] == pytest.approx(60, abs=1e-5)
    assert any("界限上" in w for w in best["warnings"])
    # No feasible point of a grid does better.
    path = f"optimization/{best['optimization_id']}/evaluate"
    value = best["solution"]["criteria"][0]["value"]
    for slag, ash in ((50, 10), (40, 20), (30, 30), (45, 15)):
        for wb in (0.35, 0.37, 0.39):
            settings = {"水膠比": wb, "爐石粉": slag, "飛灰": ash}
            other = ok(client.post(path, json={"settings": settings}))
            assert other["criteria"][0]["value"] <= value + 1e-6
    ok(client.post(path, json={"settings": chosen}))
    outside = {"settings": {"水膠比": 0.4, "爐石粉": 40, "飛灰": 25}}
    assert "爐石粉 + 飛灰 ≤ 60" in fails(
        client.post(path, json=outside), 422, "DOE_INVALID_INPUT"
    )["message"]

    # A limit added to the project later counts as well, and old results do not change.
    ok(limit(client, project, SUM | {"high": 40}), 201)
    later = ok(client.post("optimization", json=request), 201)
    assert later["solution"]["settings"]["爐石粉"] + later["solution"]["settings"]["飛灰"] <= 40.001
    ok(client.post(path, json={"settings": chosen}))

    two = [criterion, {"name": "成本", "formula": "[爐石粉] + 2 * [飛灰]", "goal": "minimize",
                       "low": 0, "high": 200}]
    front = ok(client.post("optimization", json=request | {"criteria": two}), 201)["pareto"]
    assert len(front) > 10
    assert all(p["settings"]["爐石粉"] + p["settings"]["飛灰"] <= 40.001 for p in front)

    flat = "".join(report_text(client, made["design_id"]).split())
    assert "爐石粉+飛灰≤60" in flat and "搜尋時遵守的因子限制" in flat


def test_path_and_reading_stop_at_the_limit(client, project):
    add(client, project, *THREE)
    ok(limit(client, project, SUM), 201)
    model = {"model": "linear", "interactions": False}
    body = {"project_id": project, "method": "D05", "design_options": model}
    made = ok(client.post("designs", json=body), 201)
    measure(client, made, lambda x, i, b, s: 30 + 0.2 * x["爐石粉"] + 0.3 * x["飛灰"] + noise(i))
    request = {"design_id": made["design_id"], "response": "y",
               "model": {"type": "linear", "include_interactions": False}}
    analysis = ok(client.post("analysis", json=request), 201)
    path = analysis["result"]["steepest"]
    assert len(path["descent"]) > len(path["ascent"]) >= 2
    assert all(p["settings"]["爐石粉"] + p["settings"]["飛灰"] <= 60 for p in path["ascent"])
    reading = ok(client.get(f"analysis/{analysis['analysis_id']}/interpretation"))
    assert any("只用來比較" in p["text"] for p in reading["effects"])  # 50 + 15 > 60


def test_mixture_with_a_limit(client, project):
    options = {"total": 100, "design": "extreme_vertices"}
    add(client, project, *MIX)
    ok(limit(client, project, MIX_LIMIT), 201)
    body = {"project_id": project, "method": "D06", "design_options": options}
    made = ok(client.post("designs", json=body), 201)
    measure(client, made, lambda x, i, b, s: 30 + 0.3 * x["爐石"] + 0.4 * x["飛灰"] + noise(i))
    model = {"type": "linear"}
    analysis = ok(client.post("analysis", json={
        "design_id": made["design_id"], "response": "y", "model": model}), 201)
    criterion = {"analysis_id": analysis["analysis_id"], "goal": "maximize", "low": 20, "high": 70}
    best = ok(client.post("optimization", json={
        "design_id": made["design_id"], "criteria": [criterion]}), 201)["solution"]["settings"]
    assert best == pytest.approx({"水泥": 50, "爐石": 20, "飛灰": 30}, abs=1e-3)
