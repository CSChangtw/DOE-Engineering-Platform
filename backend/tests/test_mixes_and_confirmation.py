import numpy as np
import pytest
from scipy import stats
from sqlalchemy.orm import Session

from app.models import BatchMix, Confirmation, ConfirmationMix, ConfirmationValue
from tests.helpers import fails, ok
from tests.test_analysis_api import FACTORS, NAME, load
from tests.test_optimization import stored
from tests.test_statistics import MIXED_Y, G, X, mixed, reference

A0, B0 = 85, 175  # design center; one coded unit is 5 for both factors


@pytest.fixture
def design(client, project):
    body = {
        "project_id": project, "method": "ccd", "factors": FACTORS,
        "design_options": {"randomize": False},
    }
    return ok(client.post("designs", json=body), 201)


def truth(a, b):
    a, b = (a - A0) / 5, (b - B0) / 5
    return 50 + 4 * a - 3 * b - 5 * a**2 - 4 * b**2 + a * b


def mixed_batches(design, size=0.6):
    """What was really batched: every run off target by a fixed pattern."""
    return [
        {
            "run_order": run["run_order"],
            "batch": "B1",
            "actual": {
                "a": run["actual"]["a"] + size * ((i * 3) % 5 - 2),
                "b": run["actual"]["b"] + size * ((i * 7) % 5 - 2),
            },
        }
        for i, run in enumerate(design["design_matrix"])
    ]


def rows(mixes, scatter=0.05):
    return [
        {"run_order": m["run_order"], "batch": "B1", "specimen": "S1",
         "value": truth(**m["actual"]) + scatter * ((i * 5) % 7 - 3)}
        for i, m in enumerate(mixes)
    ]


def record(client, mixes, **extra):
    return client.post("mixes/import", json={"design_id": "DSN-0001", "rows": mixes} | extra)


def analyse(client, **extra):
    return client.post("analysis", json={"design_id": "DSN-0001", "response": NAME} | extra)


# --- Actual proportions ---


def test_mix_versions(client, design):
    mixes = mixed_batches(design)
    assert ok(record(client, mixes[:3]), 201) == {"imported": 3, "warnings": []}
    fails(record(client, mixes[2:5]), 409, "DOE_CONFLICT")
    listed = ok(client.get("mixes?design_id=DSN-0001"))
    assert [m["run_order"] for m in listed] == [1, 2, 3]  # nothing of the refused import

    changed = mixes[0] | {"actual": {"a": 80, "b": 170}}
    ok(record(client, [changed], reason="秤重單抄錯"), 201)
    current = ok(client.get("mixes?design_id=DSN-0001"))
    assert (current[0]["actual"], current[0]["version"]) == ({"a": 80, "b": 170}, 2)
    everything = ok(client.get("mixes?design_id=DSN-0001&include_superseded=true"))
    assert len(everything) == 4 and everything[0]["actual"] == mixes[0]["actual"]


def test_mix_input_is_checked(client, design):
    good = {"run_order": 1, "batch": "B1", "actual": {"a": 80, "b": 170}}
    for bad in (
        [good | {"run_order": 99}],
        [good | {"actual": {"a": 80}}],
        [good | {"actual": {"a": 80, "b": 170, "c": 1}}],
        [good | {"actual": {"a": "80", "b": 170}}],
        [good, good],
        [],
    ):
        fails(record(client, bad), 422, "DOE_INVALID_INPUT")
    typo = good | {"actual": {"a": 800, "b": 170}}
    warnings = ok(record(client, [typo]), 201)["warnings"]
    assert len(warnings) == 1 and "800" in warnings[0]


def test_analysis_uses_actual_proportions(client, design):
    mixes = mixed_batches(design)
    ok(record(client, mixes), 201)
    ok(load(client, rows(mixes, scatter=0.01)), 201)

    actual = ok(analyse(client), 201)["result"]
    planned = ok(analyse(client, use_actual_settings=False), 201)["result"]
    assert (actual["measured_batches"], planned["measured_batches"]) == (13, 0)
    # Only the actual proportions recover the surface the data came from.
    expected = [50, 4, -3, 1, -5, -4]
    found = [c["estimate"] for c in actual["coefficients"]]
    assert found == pytest.approx(expected, abs=0.05)
    assert planned["summary"]["rmse"] > 10 * actual["summary"]["rmse"]
    # Center points that differ are no longer replicates, and the user is told.
    assert planned["lack_of_fit"]["pure_error"]["df"] == 4
    assert any("純誤差自由度" in w for w in actual["warnings"])

    data = ok(client.get("analysis/ANL-0001"))["data"][0]
    assert data["actual"] == mixes[0]["actual"] and data["mix_id"] == "MIX-0001"
    assert data["planned"]["actual"] == design["design_matrix"][0]["actual"]
    ok(client.post("analysis/ANL-0001/surface", json={"x": "a", "y": "b"}))


def test_exact_batching_changes_nothing(client, design):
    ok(load(client, rows(mixed_batches(design))), 201)
    before = ok(analyse(client), 201)["result"]
    ok(record(client, mixed_batches(design, size=0)), 201)
    after = ok(analyse(client), 201)["result"]
    assert (before.pop("measured_batches"), after.pop("measured_batches")) == (0, 13)
    assert after == before


def test_deviations_do_not_make_a_term_estimable(client, project):
    """A two-level design cannot support squares, however imprecise the batching."""
    body = {
        "project_id": project, "method": "D01", "factors": FACTORS,
        "design_options": {"replicates": 3, "randomize": False},
    }
    mixes = mixed_batches(ok(client.post("designs", json=body), 201))
    ok(record(client, mixes), 201)
    ok(load(client, rows(mixes)), 201)
    fails(analyse(client), 422, "DOE_RANK_DEFICIENT")
    ok(analyse(client, model={"type": "linear"}), 201)


# --- Confirmation tests ---


@pytest.fixture
def optimization(client, design):
    ok(load(client, rows(mixed_batches(design, size=0), scatter=0.2)), 201)
    ok(analyse(client), 201)
    criteria = [
        {"analysis_id": "ANL-0001", "goal": "maximize", "low": 45, "high": 60, "unit": "MPa"},
        {"name": "成本", "formula": "[a] * 2", "goal": "minimize", "low": 150, "high": 180},
    ]
    body = {"design_id": "DSN-0001", "criteria": criteria}
    return ok(client.post("optimization", json=body), 201)


def plan(client, **extra):
    return client.post("confirmations", json={"optimization_id": "OPT-0001"} | extra)


def enter(client, values, key="CNF-0001"):
    """values: {batch: [specimen values]}"""
    body = {
        "analysis_id": "ANL-0001",
        "rows": [
            {"batch": batch, "specimen": f"S{i}", "value": value}
            for batch, specimens in values.items()
            for i, value in enumerate(specimens, start=1)
        ],
    }
    return client.post(f"confirmations/{key}/values", json=body)


def test_confirmed(client, optimization):
    settings = {"a": 86, "b": 174}
    planned = ok(plan(client, settings=settings), 201)
    assert planned["status"] == "pending" and planned["planned_batches"] == 3
    assert planned["settings"] == settings and planned["values"] == []
    frozen = planned["planned"]["criteria"][0]

    target = frozen["value"]
    partial = ok(enter(client, {"B1": [target - 0.1, target + 0.1], "B2": [target]}), 201)
    assert partial["status"] == "pending"
    done = ok(enter(client, {"B3": [target + 0.1]}), 201)
    assert done["status"] == "confirmed" and done["warnings"] == []
    check = done["checks"][0]
    assert check["inside"] and check["meets_goal"]
    assert check["predicted"] == pytest.approx(target)
    # Batched exactly as planned, the interval is the one promised beforehand.
    assert check["interval"] == pytest.approx(frozen["confirmation_interval"])
    assert check["measured"] == pytest.approx(target + 0.1 / 3)
    assert [b["specimens"] for b in check["batches"]] == [2, 1, 1]
    assert done["checks"][1]["measured"] is None
    assert done["planned"] == planned["planned"]
    listed = ok(client.get("confirmations?design_id=DSN-0001"))
    assert [(c["confirmation_id"], c["status"]) for c in listed] == [("CNF-0001", "confirmed")]


def test_not_confirmed(client, optimization):
    target = ok(plan(client), 201)["planned"]["criteria"][0]["value"]
    # Acceptable in itself, but the model did not predict it.
    high = ok(enter(client, {b: [target + 5] for b in ("1", "2", "3")}), 201)
    assert high["status"] == "not_confirmed"
    assert not high["checks"][0]["inside"] and high["checks"][0]["meets_goal"]
    # Predicted, but one batch misses the requirement.
    ok(plan(client, settings={"a": 80.5, "b": 175}), 201)
    value = ok(client.get("confirmations/CNF-0002"))["planned"]["criteria"][0]["value"]
    assert value < 45
    low = ok(enter(client, {b: [value] for b in ("1", "2", "3")}, "CNF-0002"), 201)
    assert low["status"] == "not_confirmed"
    assert low["checks"][0]["inside"] and not low["checks"][0]["meets_goal"]


def test_failing_batch_is_reported(client, optimization):
    ok(plan(client, settings={"a": 85, "b": 175}), 201)
    result = ok(enter(client, {"B1": [44], "B2": [53], "B3": [53]}), 201)
    assert [b["meets_goal"] for b in result["checks"][0]["batches"]] == [False, True, True]
    assert any("拌次 B1 不符合" in w for w in result["warnings"])


def test_prediction_follows_actual_proportions(client, optimization):
    ok(plan(client, settings={"a": 86, "b": 174}, batches=2), 201)
    made = [{"a": 87.0, "b": 173.5}, {"a": 86.2, "b": 175.0}]
    body = {"rows": [{"batch": f"B{i}", "actual": m} for i, m in enumerate(made, start=1)]}
    url = "confirmations/CNF-0001/mixes"
    ok(client.post(url, json=body), 201)
    values = [truth(**m) for m in made]
    result = ok(enter(client, {f"B{i}": [v] for i, v in enumerate(values, start=1)}), 201)

    # Independent calculation from the raw design matrix.
    analysis = ok(client.get("analysis/ANL-0001"))
    def terms(a, b):
        a, b = (a - A0) / 5, (b - B0) / 5
        return [1, a, b, a * b, a**2, b**2]
    x = np.array([terms(**row["actual"]) for row in analysis["data"]])
    y = np.array([row["mean"] for row in analysis["data"]])
    beta = np.linalg.solve(x.T @ x, x.T @ y)
    s2 = ((y - x @ beta) ** 2).sum() / 7
    new = np.mean([terms(**m) for m in made], axis=0)
    half = stats.t.ppf(0.975, 7) * np.sqrt(s2 * (new @ np.linalg.inv(x.T @ x) @ new + 1 / 2))
    check = result["checks"][0]
    assert check["predicted"] == pytest.approx(new @ beta)
    assert check["interval"] == pytest.approx([new @ beta - half, new @ beta + half])
    assert result["checks"][1]["predicted"] == pytest.approx(2 * 86.6)
    assert result["status"] == "confirmed"

    fails(client.post(url, json=body), 409, "DOE_CONFLICT")
    outside = {"rows": [{"batch": "B1", "actual": {"a": 99, "b": 174}}], "reason": "更正"}
    result = ok(client.post(url, json=outside), 201)
    assert [m["superseded"] for m in result["mixes"]] == [True, False, False]
    assert any("外插" in w for w in result["warnings"])
    assert any("差距很大" in w for w in result["warnings"])


def test_varied_batches_match_r():
    model = stored(mixed(), {"g": G, "x": X}, {"x": {"center": 0, "unit": 1}}, MIXED_Y)
    new = {"g": np.array(["Q"] * 3), "x": np.array([0.5, 0.62, 0.35])}
    expected = reference("varied_batches")
    fit = model.predict(new).mean()
    half = stats.t.ppf(0.975, model.residual_df) * model.rmse
    half *= np.sqrt(model.mean_leverage(new) + 1 / 3)
    assert (fit, fit - half, fit + half) == pytest.approx(
        (expected["fit"], expected["low"], expected["high"])
    )


def test_corrections_and_conflicts(client, optimization):
    ok(plan(client, batches=1), 201)
    ok(enter(client, {"B1": [50, 51]}), 201)
    fails(enter(client, {"B1": [50], "B2": [50]}), 409, "DOE_CONFLICT")
    url = "confirmations/values/CVL-0002/corrections"
    result = ok(client.post(url, json={"value": 53, "reason": "讀錯"}), 201)
    assert result["checks"][0]["measured"] == pytest.approx(51.5)
    assert [v["superseded"] for v in result["values"]] == [False, True, False]
    fails(client.post(url, json={"value": 1, "reason": "x"}), 409, "DOE_CONFLICT")
    fails(client.post(url, json={"value": 1}), 422, "DOE_INVALID_INPUT")


def test_confirmation_input_is_checked(client, optimization):
    fails(plan(client, optimization_id="OPT-0009"), 404, "DOE_NOT_FOUND")
    for bad in ({"a": 85}, {"a": 120, "b": 175}, {"a": 85, "b": "x"}):
        fails(plan(client, settings=bad), 422, "DOE_INVALID_INPUT")
    fails(plan(client, batches=0), 422, "DOE_INVALID_INPUT")
    ok(plan(client), 201)
    row = {"batch": "B1", "specimen": "S1", "value": 1}
    ok(analyse(client), 201)
    body = {"analysis_id": "ANL-0002", "rows": [row]}
    fails(client.post("confirmations/CNF-0001/values", json=body), 422, "DOE_INVALID_INPUT")
    mix = {"rows": [{"batch": "B1", "actual": {"a": 85}}]}
    fails(client.post("confirmations/CNF-0001/mixes", json=mix), 422, "DOE_INVALID_INPUT")


def test_confirmation_data_stays_out_of_the_analysis(client, optimization):
    before = ok(client.get("responses?design_id=DSN-0001"))
    ok(plan(client), 201)
    ok(enter(client, {"B1": [50]}), 201)
    assert ok(client.get("responses?design_id=DSN-0001")) == before


def test_new_mix_after_analysis_gives_a_warning(client, design, optimization):
    ok(record(client, mixed_batches(design)[:1]), 201)
    request = optimization["request"]
    body = {"design_id": "DSN-0001", "criteria": request["criteria"]}
    result = ok(client.post("optimization", json=body), 201)
    assert any("實際配比有新增或更正" in w for w in result["warnings"])
    ok(analyse(client), 201)
    body["criteria"][0]["analysis_id"] = "ANL-0002"
    result = ok(client.post("optimization", json=body), 201)
    assert not any("實際配比" in w for w in result["warnings"])


def test_records_are_append_only(client, engine, design, optimization):
    ok(record(client, mixed_batches(design)[:1]), 201)
    ok(plan(client), 201)
    ok(enter(client, {"B1": [50]}), 201)
    body = {"rows": [{"batch": "B1", "actual": {"a": 85, "b": 175}}]}
    ok(client.post("confirmations/CNF-0001/mixes", json=body), 201)
    for model, field in (
        (BatchMix, "actual"), (ConfirmationMix, "actual"), (Confirmation, "planned"),
        (ConfirmationValue, "value"),
    ):
        for change in ("update", "delete"):
            with Session(engine) as session:
                row = session.get(model, 1)
                if change == "delete":
                    session.delete(row)
                else:
                    setattr(row, field, 1 if field == "value" else {})
                with pytest.raises(RuntimeError):
                    session.commit()
