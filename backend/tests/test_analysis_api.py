import pytest
from sqlalchemy.orm import Session

from app.models import ResponseValue
from tests.helpers import fails, ok
from tests.test_statistics import CHEM_Y, A, B, chem

FACTORS = [{"name": "a", "low": 80, "high": 90}, {"name": "b", "low": 170, "high": 180}]
NAME = "strength"


@pytest.fixture
def design(client, project):
    """Rotatable CCD, 13 runs, kept in standard order."""
    body = {
        "project_id": project, "method": "ccd", "factors": FACTORS,
        "design_options": {"randomize": False, "alpha": 1.414},
    }
    return ok(client.post("designs", json=body), 201)


def surface(run, noise=0.0):
    a, b = run["coded"].values()
    return 50 + 3 * a - 2 * b + a * b - 4 * a**2 + noise


def rows_for(design, batches=1, specimens=3):
    """Made-up data with a fixed batch-to-batch and specimen-to-specimen pattern."""
    return [
        {
            "run_order": run["run_order"],
            "batch": f"B{b}",
            "specimen": f"S{s}",
            "value": surface(run, [0.4, -0.7, 0.5, -0.1][(run["run_order"] * 3 + b) % 4] + 0.2 * s),
        }
        for run in design["design_matrix"]
        for b in range(batches)
        for s in range(specimens)
    ]


def load(client, rows, status=201, **extra):
    body = {"design_id": "DSN-0001", "response": NAME, "unit": "MPa", "age_days": 28, "rows": rows}
    return client.post("responses/import", json=body | extra)


def analyse(client, **extra):
    return client.post("analysis", json={"design_id": "DSN-0001", "response": NAME} | extra)


def anova(analysis):
    return {row["source"]: row for row in analysis["result"]["anova"]}


# --- Data entry ---


def test_experiments(client, design):
    body = {"design_id": "DSN-0001", "run_order": 2, "date": "2026-12-25", "notes": "晴"}
    created = ok(client.post("experiments", json=body), 201)
    assert created == {"experiment_id": "EXP-0001", "batches": [], **body}
    fails(client.post("experiments", json=body), 409, "DOE_CONFLICT")
    fails(client.post("experiments", json=body | {"run_order": 99}), 404, "DOE_NOT_FOUND")
    fails(client.post("experiments", json=body | {"date": "25/12"}), 422, "DOE_INVALID_INPUT")
    ok(load(client, rows_for(design)[:6]), 201)
    listed = ok(client.get("experiments?design_id=DSN-0001"))
    assert [(e["run_order"], e["date"], e["batches"]) for e in listed] == [
        (1, None, ["B0"]), (2, "2026-12-25", ["B0"]),
    ]


def test_import_and_list(client, design):
    rows = rows_for(design, batches=2)
    first = ok(load(client, rows[:12]), 201)
    assert (first["imported"], first["new_batches"], first["new_specimens"]) == (12, 4, 12)
    assert first["runs_without_data"] == list(range(3, 14))
    # The same specimens tested at another age reuse their batch and specimen records.
    later = ok(load(client, rows[:12], age_days=56), 201)
    assert (later["new_batches"], later["new_specimens"]) == (0, 0)
    listed = ok(client.get(f"responses?design_id=DSN-0001&response={NAME}&age_days=28"))
    keys = ("run_order", "batch", "specimen", "value")
    assert [{key: row[key] for key in keys} for row in listed] == rows[:12]
    assert len(ok(client.get("responses?design_id=DSN-0001"))) == 24


def test_failed_import_stores_nothing(client, design):
    rows = rows_for(design)
    ok(load(client, rows[:1]), 201)
    error = fails(load(client, rows), 409, "DOE_CONFLICT")
    assert error["details"]["count"] == 1
    fails(load(client, [rows[1], rows[1]]), 409, "DOE_CONFLICT")
    fails(load(client, [rows[1], rows[2] | {"run_order": 14}]), 422, "DOE_INVALID_INPUT")
    fails(load(client, rows[1:], unit="psi"), 422, "DOE_INVALID_INPUT")
    fails(load(client, [rows[1] | {"value": "31.5"}]), 422, "DOE_INVALID_INPUT")
    fails(load(client, []), 422, "DOE_INVALID_INPUT")
    fails(load(client, rows, design_id="DSN-0002"), 404, "DOE_NOT_FOUND")
    assert len(ok(client.get("responses?design_id=DSN-0001"))) == 1


def test_correction_keeps_the_original(client, design):
    ok(load(client, rows_for(design)[:1]), 201)
    original = ok(client.get("responses?design_id=DSN-0001"))[0]
    url = f"responses/{original['response_id']}/corrections"
    fails(client.post(url, json={"value": 40}), 422, "DOE_INVALID_INPUT")
    corrected = ok(client.post(url, json={"value": 40, "reason": "抄寫錯誤"}), 201)
    assert (corrected["value"], corrected["version"]) == (40, 2)
    assert ok(client.get("responses?design_id=DSN-0001")) == [corrected]
    history = ok(client.get("responses?design_id=DSN-0001&include_superseded=true"))
    assert history == [original, corrected]
    fails(client.post(url, json={"value": 41, "reason": "再改"}), 409, "DOE_CONFLICT")


def test_raw_values_cannot_be_changed_or_deleted(client, engine, design):
    ok(load(client, rows_for(design)[:1]), 201)
    with Session(engine) as session:
        session.get(ResponseValue, 1).value = 99
        with pytest.raises(RuntimeError):
            session.commit()
    with Session(engine) as session:
        session.delete(session.get(ResponseValue, 1))
        with pytest.raises(RuntimeError):
            session.commit()


# --- Analysis ---


def test_specimens_are_not_counted_as_replicates(client, design):
    ok(load(client, rows_for(design, batches=1, specimens=3)), 201)
    analysis = ok(analyse(client, model={"type": "quadratic", "include_interactions": True}), 201)
    result = analysis["result"]
    assert analysis["age_days"] == 28
    assert result["summary"]["observations"] == 13  # not 39
    assert anova(analysis)["殘差"]["df"] == 7
    assert result["lack_of_fit"]["pure_error"]["df"] == 4
    assert result["descriptive"]["specimens"] == 39
    assert result["descriptive"]["within_batch_df"] == 26
    assert result["terms"] == ["a", "b", "a×b", "a²", "b²"]
    assert ok(client.get("analysis/ANL-0001")) == analysis
    assert [a["analysis_id"] for a in ok(client.get("analysis?design_id=DSN-0001"))] == ["ANL-0001"]


def test_independent_batches_add_degrees_of_freedom(client, design):
    ok(load(client, rows_for(design, batches=2)), 201)
    result = ok(analyse(client), 201)["result"]
    assert result["summary"]["observations"] == 26
    assert result["lack_of_fit"]["pure_error"]["df"] == 17


def test_coding_converts_coefficients_to_actual_units(client, design):
    ok(load(client, rows_for(design)), 201)
    coding = ok(analyse(client), 201)["result"]["coding"]
    assert coding["a"] == pytest.approx({"center": 85, "unit": 5})
    assert coding["b"] == pytest.approx({"center": 175, "unit": 5})


def test_blocked_design_matches_reference_model(client, project):
    """ChemReact data entered through the API gives the result checked against R."""
    options = {
        "replicates": 2, "blocking": "replicate", "randomize": False,
        "alpha": 1.414, "center_points": 3,
    }
    body = {"project_id": project, "method": "ccd", "factors": FACTORS, "design_options": options}
    runs = ok(client.post("designs", json=body), 201)["design_matrix"]
    rows, used = [], set()
    for a, b, block, y in zip(A, B, [1] * 7 + [2] * 7, CHEM_Y, strict=True):
        run = next(
            r for r in runs
            if r["block"] == block and r["run_order"] not in used
            and r["coded"] == {"a": a, "b": b}
        )
        used.add(run["run_order"])
        rows.append({"run_order": run["run_order"], "batch": "1", "specimen": "1", "value": y})
    ok(load(client, rows), 201)
    analysis = ok(analyse(client), 201)
    expected = {row["source"]: row for row in chem()["anova"]}
    actual = anova(analysis)
    assert set(actual) == set(expected)
    for source, row in expected.items():
        assert actual[source]["ss"] == pytest.approx(row["ss"], rel=1e-7, abs=1e-9)
        assert actual[source]["df"] == row["df"]
    assert len(analysis["result"]["missing_runs"]) == 8


def test_categorical_factor(client, project):
    factors = [
        {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]},
        {"name": "W/B", "levels": [0.3, 0.4, 0.5]},
    ]
    body = {
        "project_id": project, "method": "full_factorial", "factors": factors,
        "design_options": {"replicates": 2},
    }
    runs = ok(client.post("designs", json=body), 201)["design_matrix"]
    rows = [
        {"run_order": r["run_order"], "batch": "1", "specimen": "1",
         "value": 60 - 50 * r["actual"]["W/B"] + (r["actual"]["養護"] == "水養") * 4
         + r["replicate"] * 0.3 + (r["std_order"] % 3) * 0.2}
        for r in runs
    ]
    ok(load(client, rows), 201)
    result = ok(analyse(client), 201)["result"]
    assert result["terms"] == ["養護", "W/B", "養護×W/B", "W/B²"]
    assert result["coefficients"][1]["term"] == "養護[" + ("水養" if runs[0]["actual"]["養護"]
                                                       == "水養" else "蒸養") + "]"
    assert set(result["coding"]) == {"W/B"}


def test_analysis_keeps_its_data_after_a_correction(client, design):
    ok(load(client, rows_for(design)), 201)
    before = ok(analyse(client), 201)
    ok(client.post("responses/RSP-0001/corrections", json={"value": 70, "reason": "更正"}), 201)
    after = ok(analyse(client), 201)
    assert ok(client.get("analysis/ANL-0001")) == before
    assert after["trace"]["input_data_hash"] != before["trace"]["input_data_hash"]
    assert after["data"][0]["specimens"][0]["value"] == 70
    assert after["result"]["summary"] != before["result"]["summary"]


def test_exclusions_are_recorded(client, design):
    ok(load(client, rows_for(design)), 201)
    exclude = [{"response_id": "RSP-0001", "reason": "試體破損"}]
    analysis = ok(analyse(client, exclude=exclude), 201)
    assert analysis["request"]["exclude"] == exclude
    assert len(analysis["data"][0]["specimens"]) == 2
    warnings = " ".join(analysis["result"]["warnings"])
    assert "排除 1 筆" in warnings and "試體數不同" in warnings
    unknown = [{"response_id": "RSP-9999", "reason": "x"}]
    fails(analyse(client, exclude=unknown), 422, "DOE_INVALID_INPUT")


def test_optional_sections(client, design):
    ok(load(client, rows_for(design)), 201)
    names = ("anova", "residual_diagnostics", "lack_of_fit", "vif", "cross_validation")
    result = ok(analyse(client, analysis_options=dict.fromkeys(names, False)), 201)["result"]
    assert not {"anova", "diagnostics", "lack_of_fit", "cross_validation"} & set(result)
    assert "vif" not in result["coefficients"][1]


def test_rejected_analysis(client, design):
    rows = rows_for(design)
    fails(analyse(client), 404, "DOE_NOT_FOUND")
    ok(load(client, rows[:12]), 201)
    fails(analyse(client), 422, "DOE_RANK_DEFICIENT")
    ok(load(client, rows, age_days=7), 201)
    error = fails(analyse(client), 422, "DOE_INVALID_INPUT")
    assert error["details"]["available_ages"] == [7, 28]
    ok(analyse(client, age_days=7), 201)
    fails(analyse(client, age_days=3), 404, "DOE_NOT_FOUND")
    fails(analyse(client, project_id="PRJ-0002"), 422, "DOE_INVALID_INPUT")
    fails(analyse(client, model={"type": "cubic"}), 422, "DOE_INVALID_INPUT")
