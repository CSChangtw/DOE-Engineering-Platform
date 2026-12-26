"""Mixture components and process factors in one design, from planning to the report."""

from itertools import product

import numpy as np
import pytest

from app.doe_engine.base import DesignRequest
from app.doe_engine.combined import generate_combined, model_terms
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import generate_design
from app.services.recommendation import Recommender
from app.statistics.regression import FactorData, fit_model
from tests.helpers import fails, ok
from tests.test_new_design_flows import design, measure, noise, report_text
from tests.test_new_designs import reference

PARTS = [
    {"name": "水泥", "type": "mixture", "unit": "%", "low": 40, "high": 100},
    {"name": "爐石", "type": "mixture", "unit": "%", "low": 0, "high": 50},
    {"name": "飛灰", "type": "mixture", "unit": "%", "low": 0, "high": 30},
]
WB = {"name": "水膠比", "low": 0.35, "high": 0.5}
SP = {"name": "強塑劑", "low": 2, "high": 8}
CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養", "氣乾"]}
NAMES = [p["name"] for p in PARTS]


def make(factors, constraints=(), **options):
    request = DesignRequest(factors, {"total": 100} | options, 1, list(constraints))
    return generate_design("D06", request)


# --- The model ---


def test_model_matches_r():
    mixes = [*np.eye(3), [0.5, 0.5, 0], [0.5, 0, 0.5], [0, 0.5, 0.5], [1 / 3] * 3]
    n = np.arange(42)
    blends = np.array([mixes[i % 7] for i in n])
    z = np.repeat([-1, 0, 1, 1, -1, 0], 7).astype(float)
    g = (n + 1 + n // 7) % 3
    g1, g2 = np.array([1, 0, -1])[g], np.array([0, 1, -1])[g]
    a, b, c = blends.T
    y = (40 * a + 30 * b + 22 * c + 25 * a * b - 3 * z * a - 6 * z * c - 2 * z**2
         + 2 * g1 - g2 + 1.5 * z * g1) + np.sin((n + 1) * 2.3) * 1.2
    # The last level is coded -1, and levels are taken in order of appearance.
    order = sorted(range(42), key=lambda i: (g[i], i))
    factors = [
        FactorData("a", a[order], component=True), FactorData("b", b[order], component=True),
        FactorData("c", c[order], component=True), FactorData("z", z[order]),
        FactorData("g", ["PQR"[g[i]] for i in order], categorical=True),
    ]
    cells = [str((i % 7, z[i], g[i])) for i in order]
    result = fit_model(factors, y[order], cells, mixture="quadratic")
    expected = reference("combined")
    rows = result["coefficients"]
    close = pytest.approx
    assert [r["estimate"] for r in rows] == close([expected[f"coef{i + 1}"] for i in range(18)])
    assert [r["std_error"] for r in rows] == close([expected[f"se{i + 1}"] for i in range(18)])
    assert [r["term"] for r in rows][6:12] == ["a×z", "b×z", "c×z", "a×g[P]", "a×g[Q]", "b×g[P]"]
    anova = {r["source"]: r for r in result["anova"]}
    for source, key in {
        "模型": "model", "線性混合": "linear", "z": "z", "配方×z": "mix_z", "g": "g",
        "配方×g": "mix_g", "z×g": "zg", "z²": "zz",
    }.items():
        row = anova[source]
        assert (row["ss"], row["df"], row["p"]) == close(
            tuple(expected[f"{key}_{x}"] for x in ("ss", "df", "p")), rel=1e-6
        )
    plain = fit_model(factors, y[order], cells, mixture="quadratic", interactions=False)
    expected = reference("combined_plain")
    assert [r["estimate"] for r in plain["coefficients"]] == close(
        [expected[f"coef{i + 1}"] for i in range(10)]
    )


# --- Designs ---


@pytest.mark.parametrize("model", ["linear", "quadratic", "special_cubic"])
@pytest.mark.parametrize("interactions", [True, False])
@pytest.mark.parametrize("process", [[WB], [WB, SP], [CURING], [CURING, WB]])
def test_designs_are_feasible_and_estimable(model, interactions, process):
    factors = [*process, *PARTS]  # any order
    result = make(factors, model=model, interactions=interactions)
    terms = model_terms(factors, model, interactions)
    diagnostics = result.metadata["diagnostics"]
    assert diagnostics["model_terms"] == diagnostics["rank"] == terms
    assert len(result.runs) == terms + 6 and diagnostics["pure_error_df"] >= 3
    for run in result.runs:
        actual = run["actual"]
        assert list(actual) == [f["name"] for f in factors]
        assert sum(actual[n] for n in NAMES) == pytest.approx(100)
        assert sum(run["coded"][n] for n in NAMES) == pytest.approx(1)
        assert all(p["low"] <= actual[p["name"]] <= p["high"] for p in PARTS)
        assert "養護" not in run["coded"]
    assert result.metadata["mixture"] == {"total": 100.0, "components": NAMES}
    assert result.runs == make(factors, model=model, interactions=interactions).runs


def test_far_fewer_runs_than_crossing_and_nearly_as_informative():
    """Per run, the chosen points beat crossing all corners and the center with three levels."""
    from app.doe_engine.combined import model_columns

    result = make([*PARTS, WB, SP], runs=24)
    coded = [run["coded"] for run in result.runs]

    def information(blends, wb, sp):
        x = model_columns(NAMES, np.array(blends), ["w", "s"], [list(wb), list(sp)],
                          [False, False], "quadratic", True)
        return np.linalg.slogdet(x.T @ x / len(x))[1]

    chosen = information([[c[n] for n in NAMES] for c in coded],
                         [c["水膠比"] for c in coded], [c["強塑劑"] for c in coded])
    corners = [(1, 0, 0), (0.5, 0, 0.5), (1 / 6, 5 / 6, 0), (1 / 6, 1 / 3, 0.5)]
    corners = [*corners, tuple(np.mean(corners, axis=0)), (7 / 12, 5 / 12, 0), (1 / 6, 7 / 12, 0.25)]
    full = list(product(corners, (-1, 0, 1), (-1, 0, 1)))
    crossed = information(*zip(*full, strict=True))
    assert len(full) == 63 and chosen > crossed


def test_i_optimal_predicts_better_on_average():
    variance = {
        c: make([*PARTS, WB], criterion=c).metadata["optimality"]["average_variance"]
        for c in "DI"
    }
    assert variance["I"] <= variance["D"] < 1


def test_limits_on_components_and_on_process_factors():
    additions = {"terms": {"爐石": 1, "飛灰": 1}, "high": 50}
    wet = {"terms": {"水膠比": 20, "強塑劑": 1}, "high": 15}
    result = make([*PARTS, WB, SP], [additions, wet])
    for run in result.runs:
        x = run["actual"]
        assert x["爐石"] + x["飛灰"] <= 50 + 1e-9 and 20 * x["水膠比"] + x["強塑劑"] <= 15 + 1e-9
    assert any(x["actual"]["爐石"] + x["actual"]["飛灰"] == pytest.approx(50) for x in result.runs)
    assert len(result.metadata["constraints"]) == 2


@pytest.mark.parametrize(
    ("factors", "options", "code"),
    [
        (PARTS, {"design": "combined"}, "DOE_INVALID_INPUT"),
        ([*PARTS[:2], WB, SP], {}, "DOE_INVALID_INPUT"),
        ([*PARTS, WB], {"design": "extreme_vertices"}, "DOE_INVALID_INPUT"),
        ([*PARTS, WB], {"degree": 2}, "DOE_INVALID_INPUT"),
        ([*PARTS, WB], {"runs": 12}, "DOE_INFEASIBLE_DESIGN"),
        ([*PARTS, {"name": "w", "levels": [1, 2]}], {}, "DOE_RANK_DEFICIENT"),
        ([*PARTS, WB], {"total": 60}, "DOE_INVALID_FACTOR_RANGE"),
    ],
)
def test_refusals(factors, options, code):
    with pytest.raises(DOEError) as caught:
        make(factors, **options)
    assert caught.value.code == code


def test_two_levels_are_enough_for_a_linear_model():
    factors = [*PARTS, {"name": "w", "levels": [1, 2]}]
    assert {r["actual"]["w"] for r in make(factors, model="linear").runs} == {1, 2}


def test_large_problems_drop_inner_candidates():
    parts = [{"name": f"c{i}", "type": "mixture", "low": 0, "high": 0.5} for i in range(5)]
    process = [{"name": f"p{i}", "low": 0, "high": 1} for i in range(3)]
    request = DesignRequest([*parts, *process], {"model": "linear"}, 1)
    assert len(generate_combined(request).runs) == model_terms(request.factors, "linear", True) + 6


# --- Recommendations ---


def test_recommendation():
    result = Recommender([*PARTS, WB, CURING], "prediction", mixture_total=100).run()
    [item] = result["recommendations"]
    assert item["method_id"] == "D06" and item["design_options"]["interactions"] is True
    made = make([*PARTS, WB, CURING], **item["design_options"])
    assert len(made.runs) == item["design_size"]
    small = Recommender([*PARTS, WB, CURING], "prediction", mixture_total=100, max_runs=16).run()
    [item] = small["recommendations"]
    assert item["design_size"] <= 16 and item["design_options"]["interactions"] is False
    assert any("交互作用" in text for text in item["limitations"])
    assert Recommender([*PARTS, WB], "robustness", mixture_total=100).run()["recommendations"] == []


# --- Through the API ---


def strength(x, i, b, s):
    """Fly ash suffers more from a high water-binder ratio; steam curing adds a little."""
    wb = (x["水膠比"] - 0.425) / 0.075
    ash, slag = x["飛灰"] / 100, x["爐石"] / 100
    steam = {"水養": 0, "蒸養": 3, "氣乾": -5}[x.get("養護", "水養")]
    return (50 - 20 * ash + 5 * slag + 40 * slag * (1 - slag - ash) - 5 * wb - 25 * wb * ash
            - 1.5 * wb**2 + steam + 0.3 * noise(i, b))


@pytest.fixture
def combined(client, project):
    made = design(client, project, "D06", [WB, *PARTS, CURING], total=100)
    measure(client, made, strength)
    body = {"design_id": made["design_id"], "response": "y"}
    return made, ok(client.post("analysis", json=body), 201)


def test_analysis_and_surfaces(client, combined):
    made, analysis = combined
    code, key = made["design_id"], analysis["analysis_id"]
    assert ok(client.post(f"designs/{code}/validate"))["passed"]
    result = analysis["result"]
    sources = {row["source"]: row["p"] for row in result["anova"]}
    assert sources["配方×水膠比"] < 0.01 and sources["養護"] < 0.01 and sources["爐石×飛灰"] > 0.01
    assert result["mixture"]["components"] == NAMES

    def surface(**body):
        return client.post(f"analysis/{key}/surface", json=body)

    both = ok(surface(x="爐石", y="飛灰", fixed={"水膠比": 0.35, "養護": "蒸養"}))
    assert both["balance"] == "水泥"
    mixed = ok(surface(x="水膠比", y="飛灰", fixed={"爐石": 20}))
    assert mixed["balance"] == "水泥" and mixed["fixed"] == {"爐石": 20, "養護": mixed["fixed"]["養護"]}
    predicted = np.array(mixed["predicted"], dtype=float)
    assert np.isfinite(predicted).all()
    truth = np.array([[strength({"水膠比": w, "飛灰": f, "爐石": 20, "養護": mixed["fixed"]["養護"]}, 0, 0, 0)
                       for w in mixed["x"]] for f in mixed["y"]])
    assert np.abs(predicted - truth).max() < 2
    fails(surface(x="水膠比", y="飛灰", balance="水膠比"), 422, "DOE_INVALID_INPUT")
    fails(surface(x="水膠比", y="飛灰", fixed={"爐石": 20}, balance="養護"), 422, "DOE_INVALID_INPUT")

    reading = ok(client.get(f"analysis/{key}/interpretation"))
    effects = "".join(p["text"] for p in reading["effects"])
    assert "水膠比由 0.35 增加到 0.5，預測值約降低" in effects and "配方取平均" in effects
    assert "水膠比的影響隨配方不同" in effects and "養護：預測值由高到低為 蒸養" in effects
    assert "爐石最高" in effects or "水泥最高" in effects


def test_fitted_values_are_reproduced(client, combined):
    """The prediction module builds the same columns as the regression."""
    from app.services.prediction import FittedModel

    _, analysis = combined

    class Stored:
        data, result, request = analysis["data"], analysis["result"], analysis["request"]

    model = FittedModel(Stored)
    settings = {
        n: np.array([row["coded" if n in model.coding else "actual"][n] for row in Stored.data])
        for n in model.names
    }
    checks = Stored.result["diagnostics"]["observations"]
    assert model.predict(settings) == pytest.approx([r["fitted"] for r in checks])
    assert model.leverage(settings) == pytest.approx([r["leverage"] for r in checks])


@pytest.mark.parametrize("model", [
    {"type": "linear"}, {"type": "quadratic", "include_interactions": False},
    {"type": "linear", "include_interactions": False},
])
def test_simpler_models(client, combined, model):
    from app.services.prediction import FittedModel

    body = {"design_id": combined[0]["design_id"], "response": "y", "model": model}
    analysis = ok(client.post("analysis", json=body), 201)

    class Stored:
        data, result, request = analysis["data"], analysis["result"], analysis["request"]

    fitted = FittedModel(Stored)
    settings = {
        n: np.array([row["coded" if n in fitted.coding else "actual"][n] for row in Stored.data])
        for n in fitted.names
    }
    checks = Stored.result["diagnostics"]["observations"]
    assert fitted.predict(settings) == pytest.approx([r["fitted"] for r in checks])
    ok(client.get(f"analysis/{analysis['analysis_id']}/interpretation"))


def test_model_rules(client, combined):
    body = {"design_id": combined[0]["design_id"], "response": "y"}
    for model in ({"type": "cubic"}, {"interactions": [["水膠比", "養護"]]}):
        fails(client.post("analysis", json=body | {"model": model}), 422, "DOE_MODEL_INVALID")


def test_optimization_to_report(client, combined):
    made, analysis = combined
    code, key = made["design_id"], analysis["analysis_id"]
    cost = {"name": "成本", "formula": "2.8*[水泥]+1.2*[爐石]+0.6*[飛灰]-100*[水膠比]",
            "goal": "minimize", "low": 80, "high": 260}
    strong = {"analysis_id": key, "goal": "maximize", "low": 40, "high": 60}
    found = ok(client.post("optimization", json={"design_id": code, "criteria": [strong, cost]}), 201)
    for item in [found["solution"], *found["pareto"]]:
        mix = item["settings"]
        assert sum(mix[n] for n in NAMES) == pytest.approx(100, abs=1e-5)
        assert 0.35 - 1e-9 <= mix["水膠比"] <= 0.5 + 1e-9
        assert all(p["low"] - 1e-6 <= mix[p["name"]] <= p["high"] + 1e-6 for p in PARTS)
    assert len(found["pareto"]) > 10
    url = f"optimization/{found['optimization_id']}/evaluate"

    # No setting on a grid does better.
    from app.services.prediction import FittedModel

    class Stored:
        data, result, request = analysis["data"], analysis["result"], analysis["request"]

    model = FittedModel(Stored)
    slag, ash, wb = (g.ravel() for g in np.meshgrid(
        np.linspace(0, 50, 41), np.linspace(0, 30, 31), np.linspace(0.35, 0.5, 31)))
    actual = {"水泥": 100 - slag - ash, "爐石": slag, "飛灰": ash, "水膠比": wb}
    allowed = actual["水泥"] >= 40
    price = 2.8 * actual["水泥"] + 1.2 * slag + 0.6 * ash - 100 * wb
    best = 0.0
    for curing in CURING["levels"]:
        coded = {n: (v - model.coding[n]["center"]) / model.coding[n]["unit"]
                 for n, v in actual.items()} | {"養護": np.full(len(wb), curing)}
        y = model.predict(coded)
        d = np.sqrt(np.clip((y - 40) / 20, 0, 1) * np.clip((260 - price) / 180, 0, 1))
        best = max(best, d[allowed].max())
    assert found["solution"]["desirability"] >= best - 1e-6
    assert found["solution"]["desirability"] < best + 0.02

    mix = {"水泥": 60, "爐石": 30, "飛灰": 10, "水膠比": 0.4, "養護": "蒸養"}
    ok(client.post(url, json={"settings": mix}))
    error = fails(client.post(url, json={"settings": mix | {"水泥": 65}}), 422, "DOE_INVALID_INPUT")
    assert "105" in error["message"]
    fails(client.post(url, json={"settings": mix | {"水膠比": 0.6}}), 422, "DOE_INVALID_INPUT")

    planned = {"optimization_id": found["optimization_id"], "batches": 1, "settings": mix}
    ok(client.post("confirmations", json=planned), 201)
    weighed = {n: v for n, v in mix.items() if n != "養護"} | {"水泥": 60.2, "水膠比": 0.405}
    rows = {"rows": [{"batch": "B1", "actual": weighed}]}
    ok(client.post("confirmations/CNF-0001/mixes", json=rows), 201)
    scale = 100 / 100.2  # the weighed amounts are read as proportions
    truth = strength(mix | {n: weighed[n] * scale for n in NAMES} | {"水膠比": 0.405}, 5, 0, 0)
    value = {"analysis_id": key, "rows": [{"batch": "B1", "specimen": "S1", "value": truth}]}
    assert ok(client.post("confirmations/CNF-0001/values", json=value), 201)["checks"][0]["inside"]
    text = "".join(report_text(client, code).split())
    for words in ("配方與製程合併", "成分水泥、爐石、飛灰合計固定為100", "加上其他因子，含交互作用",
                  "配方×水膠比", "平方和有重疊", "補足配方總量"):
        assert words in text


def test_actual_mixes_scale_only_the_components(client, combined):
    made, _ = combined
    run = made["design_matrix"][0]
    numbers = {n: v for n, v in run["actual"].items() if n != "養護"}
    weighed = {n: v * 1.003 if n in NAMES else v for n, v in numbers.items()}
    row = {"run_order": run["run_order"], "batch": "B0", "actual": weighed}
    ok(client.post("mixes/import", json={"design_id": made["design_id"], "rows": [row]}), 201)
    body = {"design_id": made["design_id"], "response": "y"}
    analysis = ok(client.post("analysis", json=body), 201)
    used = next(r for r in analysis["data"] if r["run_order"] == run["run_order"])["actual"]
    assert {n: used[n] for n in numbers} == pytest.approx(numbers)
    wrong = row | {"batch": "B1", "actual": numbers | {"水泥": numbers["水泥"] + 5}}
    fails(client.post("mixes/import", json={"design_id": made["design_id"], "rows": [wrong]}), 422,
          "DOE_INVALID_INPUT")
