import time
from types import SimpleNamespace

import numpy as np
import pytest

from app.doe_engine.errors import DOEError
from app.optimization.desirability import Goal, overall
from app.optimization.formula import parse_formula
from app.optimization.search import nondominated
from app.services.prediction import FittedModel
from tests.helpers import fails, ok
from tests.test_statistics import CHEM_Y, MIXED_Y, A, B, G, X, chem, mixed, reference

COST = "2 * [a] + 0.5 * [b] - 100"


# --- Formulas ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("165 / [水膠比] * 2 + 60", 165 / 0.4 * 2 + 60),
        ("-[W/B] ** 2 + (1 - [水膠比])", -9 + 0.6),
        ("7", 7),
        (" [ 水膠比 ] ", 0.4),
    ],
)
def test_formula(text, expected):
    settings = {"水膠比": np.array([0.4, 0.4]), "W/B": np.array([3.0, 3.0])}
    values = parse_formula(text, list(settings))(settings)
    assert values.shape == (2,) and values[0] == pytest.approx(expected)


@pytest.mark.parametrize(
    "text",
    [
        "", "[a] +", "a + 1", "[c]", "[a](1)", "[a].real", "[a][0]", "__import__('os')",
        "abs([a])", "lambda: 1", "[a] if 1 else 2", "'x'", "True", "1j", "[a] < 2", "[a] // 2",
        "factor_0", "factor_1 + [a]", "[a]; 1", "(" * 400 + "1" + ")" * 400, "1+" * 600 + "1",
    ],
)
def test_unsafe_or_invalid_formula_is_rejected(text):
    with pytest.raises(DOEError) as caught:
        parse_formula(text, ["a", "b"])
    assert caught.value.code == "DOE_INVALID_INPUT"


def test_formula_cannot_consume_unbounded_time():
    started = time.monotonic()
    values = parse_formula("9 ** 9 ** 9 ** 9", ["a"])({"a": np.array([1.0])})
    assert np.isinf(values[0]) and time.monotonic() - started < 1


# --- Desirability and Pareto ---


def test_desirability():
    x = np.array([0.0, 10, 15, 20, 30])
    assert Goal("maximize", 10, 20).desirability(x) == pytest.approx([0, 0, 0.5, 1, 1])
    assert Goal("minimize", 10, 20).desirability(x) == pytest.approx([1, 1, 0.5, 0, 0])
    assert Goal("target", 10, 30, 15).desirability(x) == pytest.approx([0, 0, 1, 2 / 3, 0])
    goals = [Goal("maximize", 0, 1, importance=3), Goal("minimize", 0, 1), Goal("range", 0, 1)]
    assert overall(goals, np.array([[0.5, 0.2, 9]])) == pytest.approx([(0.5**3 * 0.8) ** 0.25])


def test_nondominated():
    losses = np.array([[1, 5], [2, 2], [5, 1], [3, 3], [2, 2], [2, 6]])
    assert nondominated(losses).tolist() == [True, True, True, False, True, False]


# --- Uncertainty, against R ---


def stored(result, actual, coding, y, blocks=None):
    """The parts of a stored analysis that predictions use."""
    names = list(actual)
    data = [
        {
            "actual": dict(zip(names, row, strict=True)),
            "coded": {name: value for name, value in zip(names, row, strict=True)
                      if name in coding},
            "block": block,
            "mean": value,
        }
        for row, value, block in zip(
            zip(*actual.values(), strict=True), y, blocks or [None] * len(y), strict=True
        )
    ]
    request = {"model": {"type": "quadratic", "include_interactions": True}}
    return FittedModel(
        SimpleNamespace(data=data, request=request, result=result | {"coding": coding})
    )


def interval(model, settings, extra):
    from scipy import stats

    settings = {key: np.array([value]) for key, value in settings.items()}
    half = stats.t.ppf(0.975, model.residual_df) * model.rmse
    half *= np.sqrt(model.leverage(settings)[0] + extra)
    fit = model.predict(settings)[0]
    return fit, fit - half, fit + half


def test_intervals_match_r():
    unit = {"center": 0, "unit": 1}
    model = stored(mixed(), {"g": G, "x": X}, {"x": unit}, MIXED_Y)
    expected = reference("intervals")
    for name, extra in (("mean", 0), ("batch", 1), ("three", 1 / 3)):
        fit, low, high = interval(model, {"g": "Q", "x": 0.5}, extra)
        assert fit == pytest.approx(expected["fit"])
        assert low == pytest.approx(expected[f"{name}_low"])
        assert high == pytest.approx(expected[f"{name}_high"])

    blocks = [1] * 7 + [2] * 7
    model = stored(chem(), {"a": A, "b": B}, {"a": unit, "b": unit}, CHEM_Y, blocks)
    expected = reference("block_intervals")
    assert interval(model, {"a": 0.5, "b": -0.5}, 0) == pytest.approx(
        (expected["fit"], expected["mean_low"], expected["mean_high"])
    )


# --- API ---


def strength(a, b):
    return 50 + 4 * a - 3 * b - 5 * a**2 - 4 * b**2 + a * b


def slump(a, b):
    return 18 - 2 * a + 3 * b


@pytest.fixture
def analyses(client, project):
    """CCD with two responses whose true surfaces are known, plus a little fixed scatter."""
    factors = [{"name": "a", "low": 80, "high": 90}, {"name": "b", "low": 170, "high": 180}]
    body = {
        "project_id": project, "method": "ccd", "factors": factors,
        "design_options": {"randomize": False},
    }
    runs = ok(client.post("designs", json=body), 201)["design_matrix"]
    for name, surface, scale, model in (
        ("強度", strength, 0.05, "quadratic"), ("坍度", slump, 0.02, "linear"),
    ):
        rows = [
            {"run_order": r["run_order"], "batch": "1", "specimen": "1",
             "value": surface(*r["coded"].values()) + scale * ((i * 5) % 7 - 3)}
            for i, r in enumerate(runs)
        ]
        data = {"design_id": "DSN-0001", "response": name, "age_days": 28, "rows": rows}
        ok(client.post("responses/import", json=data), 201)
        ok(client.post("analysis", json={
            "design_id": "DSN-0001", "response": name, "model": {"type": model},
        }), 201)


STRENGTH = {"analysis_id": "ANL-0001", "goal": "maximize", "low": 40, "high": 55}
SLUMP = {"analysis_id": "ANL-0002", "goal": "range", "low": 19, "high": 21}
CHEAP = {"name": "成本", "formula": COST, "goal": "minimize", "low": 120, "high": 180}


def optimize(client, criteria, **extra):
    return client.post(
        "optimization", json={"design_id": "DSN-0001", "criteria": criteria} | extra
    )


def grid(client, criteria, size=121):
    """Brute-force best desirability over the tested region, from the public surface API."""
    x = {}
    for key in ("ANL-0001", "ANL-0002"):
        analysis = ok(client.get(f"analysis/{key}"))
        x[key] = [c["estimate"] for c in analysis["result"]["coefficients"]]
    axis = np.linspace(-(2**0.5), 2**0.5, size)
    a, b = (m.ravel() for m in np.meshgrid(axis, axis))
    inside = a**2 + b**2 <= 2
    a, b = a[inside], b[inside]
    q, s = x["ANL-0001"], x["ANL-0002"]
    values = {
        "ANL-0001": q[0] + q[1] * a + q[2] * b + q[3] * a * b + q[4] * a**2 + q[5] * b**2,
        "ANL-0002": s[0] + s[1] * a + s[2] * b + s[3] * a * b,
        None: 2 * (85 + 5 * a) + 0.5 * (175 + 5 * b) - 100,
    }
    goals = [
        Goal(c["goal"], c.get("low"), c.get("high"), c.get("target"), c.get("importance", 1))
        for c in criteria
    ]
    table = np.column_stack([values[c.get("analysis_id")] for c in criteria])
    score = overall(goals, table)
    for goal, column in zip(goals, table.T, strict=True):
        if not goal.is_objective:
            score = np.where(goal.violation(column) > 0, 0, score)
    return score.max()


@pytest.mark.parametrize(
    "criteria",
    [
        [STRENGTH],
        [STRENGTH, SLUMP],
        [STRENGTH, CHEAP],
        [STRENGTH | {"importance": 5}, CHEAP, SLUMP],
        [STRENGTH, SLUMP | {"goal": "target", "target": 20}, CHEAP],
    ],
)
def test_solution_is_at_least_as_good_as_brute_force(client, analyses, criteria):
    result = ok(optimize(client, criteria), 201)
    best = grid(client, criteria)
    assert best > 0
    assert best - 1e-6 <= result["desirability"] <= best + 0.01
    assert all(row["satisfied"] for row in result["solution"]["criteria"])
    a, b = result["solution"]["settings"].values()
    assert ((a - 85) / 5) ** 2 + ((b - 175) / 5) ** 2 <= 2 + 1e-6


def test_result_is_stored_and_reproducible(client, analyses):
    first = ok(optimize(client, [STRENGTH, CHEAP]), 201)
    second = ok(optimize(client, [STRENGTH, CHEAP]), 201)
    assert ok(client.get("optimization/OPT-0001")) == first
    assert second["solution"] == first["solution"] and second["pareto"] == first["pareto"]
    listed = ok(client.get("optimization?design_id=DSN-0001"))
    assert [row["optimization_id"] for row in listed] == ["OPT-0001", "OPT-0002"]
    assert set(first["trace"]["input_data_hashes"]) == {"ANL-0001"}


def test_pareto_front(client, analyses):
    result = ok(optimize(client, [STRENGTH, CHEAP, SLUMP]), 201)
    values = np.array([point["values"] for point in result["pareto"]])
    assert 20 <= len(values) <= 60
    assert nondominated(np.column_stack([-values[:, 0], values[:, 1]])).all()
    assert ((values[:, 2] >= 19 - 1e-6) & (values[:, 2] <= 21 + 1e-6)).all()
    # No front point may beat the reported optimum.
    assert max(p["desirability"] for p in result["pareto"]) <= result["desirability"] + 1e-6
    assert ok(optimize(client, [STRENGTH, SLUMP]), 201)["pareto"] == []


def test_uncertainty_and_confirmation(client, analyses):
    many = ok(optimize(client, [STRENGTH, CHEAP], confirmation_batches=10), 201)
    model, formula = many["solution"]["criteria"]
    width = [
        model[key][1] - model[key][0]
        for key in ("mean_interval", "confirmation_interval", "batch_interval")
    ]
    assert width == sorted(width)
    assert formula["batch_interval"] is None and formula["source"] == "formula"


def test_factor_limits(client, analyses):
    limits = {"a": {"low": 84, "high": 84}, "b": {"high": 172}}
    settings = ok(optimize(client, [STRENGTH], factor_limits=limits), 201)["solution"]["settings"]
    assert settings["a"] == pytest.approx(84) and settings["b"] <= 172 + 1e-9
    for bad in ({"a": {"low": 50}}, {"c": {"low": 1}}, {"a": {"levels": ["x"]}}):
        fails(optimize(client, [STRENGTH], factor_limits=bad), 422, "DOE_INVALID_INPUT")
    bad = {"a": {"low": 88, "high": 82}}
    fails(optimize(client, [STRENGTH], factor_limits=bad), 422, "DOE_INVALID_FACTOR_RANGE")


def test_impossible_goals_are_reported(client, analyses):
    for criteria in (
        [STRENGTH | {"low": 90, "high": 99}],
        [STRENGTH, SLUMP | {"low": 90, "high": 99}],
    ):
        error = fails(optimize(client, criteria), 422, "DOE_INFEASIBLE_DESIGN")
        assert len(error["details"]["closest"]) == len(criteria)
    division = CHEAP | {"formula": "1 / ([a] - [a])"}
    fails(optimize(client, [STRENGTH, division]), 422, "DOE_INFEASIBLE_DESIGN")
    assert ok(client.get("optimization?design_id=DSN-0001")) == []


@pytest.mark.parametrize(
    "criteria",
    [
        [],
        [STRENGTH, CHEAP | {"name": None}],
        [SLUMP],
        [STRENGTH | {"low": 60}],
        [STRENGTH | {"target": 50}],
        [STRENGTH | {"goal": "target"}],
        [STRENGTH | {"goal": "target", "target": 60}],
        [STRENGTH, SLUMP | {"low": None, "high": None}],
        [STRENGTH | {"formula": "1"}],
        [STRENGTH, CHEAP | {"formula": "[z]"}],
        [STRENGTH | {"importance": 0}],
    ],
)
def test_invalid_criteria(client, analyses, criteria):
    fails(optimize(client, criteria), 422, "DOE_INVALID_INPUT")


def test_formula_alone_needs_an_analysis(client, analyses):
    fails(optimize(client, [CHEAP]), 422, "DOE_INVALID_INPUT")


def test_evaluate_rounded_settings(client, analyses):
    result = ok(optimize(client, [STRENGTH, CHEAP]), 201)
    url = "optimization/OPT-0001/evaluate"
    rounded = {name: round(value) for name, value in result["solution"]["settings"].items()}
    other = ok(client.post(url, json={"settings": rounded}))
    assert other["settings"] == rounded
    assert other["criteria"][1]["value"] == pytest.approx(
        2 * rounded["a"] + 0.5 * rounded["b"] - 100
    )
    assert 0 < other["desirability"] <= result["desirability"] + 1e-6
    for bad in ({"a": 85}, {"a": 85, "b": "x"}, {"a": 50, "b": 175}, {"a": 91, "b": 181}):
        fails(client.post(url, json={"settings": bad}), 422, "DOE_INVALID_INPUT")


def test_warns_when_a_batch_may_miss_a_limit(client, analyses):
    def risks(criteria):
        result = ok(optimize(client, criteria), 201)
        return [w for w in result["warnings"] if "可能不合格" in w]

    # Strength pulls the slump prediction onto its lower limit.
    tight = SLUMP | {"low": 19, "high": None}
    assert len(risks([STRENGTH, tight])) == 1 and "下限 19" in risks([STRENGTH, tight])[0]
    assert risks([STRENGTH, tight | {"low": 5}]) == []


def test_corrected_data_gives_a_warning(client, analyses):
    ok(client.post("responses/RSP-0001/corrections", json={"value": 41, "reason": "更正"}), 201)
    result = ok(optimize(client, [STRENGTH]), 201)
    assert any("後來有更正" in warning for warning in result["warnings"])


def test_analysis_of_another_design_is_rejected(client, project, analyses):
    factors = [{"name": n, "low": 0, "high": 1} for n in "ab"]
    body = {"project_id": project, "method": "ccd", "factors": factors}
    ok(client.post("designs", json=body), 201)
    body = {"design_id": "DSN-0002", "criteria": [STRENGTH]}
    fails(client.post("optimization", json=body), 422, "DOE_INVALID_INPUT")


def test_categorical_factor(client, project):
    factors = [
        {"name": "養護", "type": "categorical", "levels": ["水", "蒸", "乾"]},
        {"name": "x", "levels": [0, 5, 10]},
    ]
    body = {
        "project_id": project, "method": "D01", "factors": factors,
        "design_options": {"replicates": 2},
    }
    runs = ok(client.post("designs", json=body), 201)["design_matrix"]
    gain = {"水": 5, "蒸": 9, "乾": 0}
    rows = [
        {"run_order": r["run_order"], "batch": "1", "specimen": "1",
         "value": 30 + gain[r["actual"]["養護"]] - (r["actual"]["x"] - 6) ** 2 * 0.3
         + r["replicate"] * 0.1}
        for r in runs
    ]
    data = {"design_id": "DSN-0001", "response": "y", "rows": rows}
    ok(client.post("responses/import", json=data), 201)
    ok(client.post("analysis", json={"design_id": "DSN-0001", "response": "y"}), 201)
    goal = {"analysis_id": "ANL-0001", "goal": "maximize", "low": 20, "high": 60}
    best = ok(optimize(client, [goal]), 201)["solution"]["settings"]
    assert best["養護"] == "蒸" and best["x"] == pytest.approx(6, abs=1e-3)
    limited = optimize(client, [goal], factor_limits={"養護": {"levels": ["乾", "水"]}})
    assert ok(limited, 201)["solution"]["settings"]["養護"] == "水"
    bad = CHEAP | {"formula": "[養護] * 2"}
    fails(optimize(client, [goal, bad]), 422, "DOE_INVALID_INPUT")
