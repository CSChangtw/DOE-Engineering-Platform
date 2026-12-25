import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.db.session import get_session, init_db, make_engine
from app.main import app
from app.models import DesignRun

WB = {"name": "水膠比", "low": 0.35, "high": 0.50}
SLAG = {"name": "爐石粉取代率", "low": 0.20, "high": 0.60, "unit": "比例"}
CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]}


@pytest.fixture
def engine(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(engine)
    return engine


@pytest.fixture
def client(engine):
    def session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session
    yield TestClient(app, base_url="http://test/api/v1/", raise_server_exceptions=False)
    app.dependency_overrides.clear()


@pytest.fixture
def project(client):
    return ok(client.post("projects", json={"name": "爐石粉混凝土"}), 201)["project_id"]


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def fails(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    return error


def create(client, project, method="ccd", options=None, **body):
    payload = {"project_id": project, "method": method, "design_options": options or {}, **body}
    return client.post("designs", json=payload)


def test_projects(client, project):
    assert project == "PRJ-0001"
    second = ok(client.post("projects", json={"name": " UHPC ", "description": "測試"}), 201)
    assert second["name"] == "UHPC"
    assert ok(client.get("projects/PRJ-0002")) == second
    assert [p["project_id"] for p in ok(client.get("projects"))] == ["PRJ-0001", "PRJ-0002"]
    assert ok(client.get("projects?limit=1&offset=1")) == [second]


@pytest.mark.parametrize("value", ["PRJ-0009", "PRJ-00001", "1", "DSN-0001", "PRJ-" + "9" * 30])
def test_unknown_project(client, project, value):
    fails(client.get(f"projects/{value}"), 404, "DOE_NOT_FOUND")
    fails(client.get(f"projects/{value}/factors"), 404, "DOE_NOT_FOUND")
    fails(create(client, value, factors=[WB, SLAG]), 404, "DOE_NOT_FOUND")


def test_factors(client, project):
    url = f"projects/{project}/factors"
    added = [ok(client.post(url, json=body), 201) for body in (WB, SLAG, CURING)]
    assert added[0]["factor_id"] == "FAC-0001"
    assert added[1]["unit"] == "比例"
    assert added[2]["levels"] == ["水養", "蒸養"]
    assert ok(client.get(url)) == added
    error = fails(client.post(url, json=WB), 409, "DOE_CONFLICT")
    assert error["details"] == {"factor": "水膠比"}
    other = ok(client.post("projects", json={"name": "其他"}), 201)["project_id"]
    ok(client.post(f"projects/{other}/factors", json=WB), 201)


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (WB | {"low": 0.5, "high": 0.35}, "DOE_INVALID_FACTOR_RANGE"),
        (WB | {"limit_min": 0.4}, "DOE_INVALID_FACTOR_RANGE"),
        ({"name": "A"}, "DOE_INVALID_FACTOR_RANGE"),
        ({"name": "A", "levels": [1, 2], "low": 1}, "DOE_INVALID_FACTOR_RANGE"),
        ({"name": "A", "levels": [1]}, "DOE_INVALID_INPUT"),
        ({"name": "A", "levels": [1, "2"]}, "DOE_INVALID_INPUT"),
        ({"name": "  ", "low": 1, "high": 2}, "DOE_INVALID_INPUT"),
        (WB | {"low": "0.35"}, "DOE_INVALID_INPUT"),
        (WB | {"lwo": 1}, "DOE_INVALID_INPUT"),
        (CURING | {"low": 1}, "DOE_INVALID_INPUT"),
        (CURING | {"type": "mixture"}, "DOE_INVALID_INPUT"),
    ],
)
def test_invalid_factor(client, project, body, code):
    fails(client.post(f"projects/{project}/factors", json=body), 422, code)
    assert ok(client.get(f"projects/{project}/factors")) == []


def test_design_from_srs_example(client, project):
    options = {
        "center_points": 5, "alpha": "rotatable", "randomize": True, "random_seed": 20261225,
    }
    design = ok(create(client, project, options=options, model_order=2, factors=[WB, SLAG]), 201)
    assert design["design_id"] == "DSN-0001"
    assert (design["method_id"], design["method"]) == ("D10", "central_composite")
    assert design["design_size"] == len(design["design_matrix"]) == 13
    assert design["random_seed"] == 20261225
    assert design["created_at"].endswith("Z")
    assert len(design["warnings"]) == 2
    assert ok(client.get("designs/DSN-0001")) == design

    summary = ok(client.get(f"designs?project_id={project}"))
    assert [d["design_id"] for d in summary] == ["DSN-0001"]
    assert "design_matrix" not in summary[0]


def test_design_uses_a_copy_of_project_factors(client, project):
    url = f"projects/{project}/factors"
    for body in (WB, CURING):
        ok(client.post(url, json=body), 201)
    design = ok(create(client, project, "full_factorial"), 201)
    assert design["design_size"] == 4
    assert {tuple(run["actual"].values()) for run in design["design_matrix"]} == {
        (0.35, "水養"), (0.35, "蒸養"), (0.5, "水養"), (0.5, "蒸養"),
    }
    ok(client.post(url, json=SLAG), 201)
    assert ok(client.get("designs/DSN-0001")) == design


@pytest.mark.parametrize(
    ("method", "options"),
    [
        ("ccd", {}),
        ("ccd", {"scaling": "inscribed", "randomize": False}),
        ("bbd", {"replicates": 2, "blocking": "replicate"}),
        ("D01", {"replicates": 2}),
    ],
)
def test_stored_design_validates(client, project, method, options):
    third = {"name": "強塑劑", "low": 2, "high": 8}
    ok(create(client, project, method, options, factors=[WB, SLAG, third]), 201)
    report = ok(client.post("designs/DSN-0001/validate"))
    assert report["passed"], report
    assert (report["diagnostics"] is None) == (method == "D01")


@pytest.mark.parametrize(
    ("change", "failed"),
    [
        (update(DesignRun).where(DesignRun.run_order == 1).values(std_order=99), 1),
        (delete(DesignRun).where(DesignRun.run_order == 1), 2),
    ],
)
def test_validate_detects_altered_runs(client, engine, project, change, failed):
    ok(create(client, project, factors=[WB, SLAG]), 201)
    with Session(engine) as session:
        session.execute(change)
        session.commit()
    report = ok(client.post("designs/DSN-0001/validate"))
    assert not report["passed"]
    assert sum(not check["passed"] for check in report["checks"]) == failed


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"method": "taguchi"}, "DOE_METHOD_NOT_SUPPORTED"),
        ({"model_order": 1}, "DOE_MODEL_INVALID"),
        ({"method": "D01", "model_order": 2}, "DOE_MODEL_INVALID"),
        ({"factors": None}, "DOE_INVALID_INPUT"),
        ({"factors": [WB, WB]}, "DOE_INVALID_INPUT"),
        ({"factors": [WB, SLAG | {"limit_max": 0.6}]}, "DOE_INFEASIBLE_DESIGN"),
        ({"options": {"center_points": 0}}, "DOE_RANK_DEFICIENT"),
        ({"options": {"typo": 1}}, "DOE_INVALID_INPUT"),
        ({"options": {"random_seed": -1}}, "DOE_INVALID_INPUT"),
    ],
)
def test_rejected_design_is_not_stored(client, project, body, code):
    fails(create(client, project, **{"factors": [WB, SLAG], **body}), 422, code)
    assert ok(client.get(f"designs?project_id={project}")) == []


def test_nan_input_is_rejected_cleanly(client, project):
    headers = {"content-type": "application/json"}
    body = '{"name": "A", "low": NaN, "high": 1}'
    response = client.post(f"projects/{project}/factors", content=body, headers=headers)
    fails(response, 422, "DOE_INVALID_INPUT")
    body = (
        '{"project_id": "PRJ-0001", "method": "ccd", "design_options": {"alpha": NaN},'
        '"factors": [{"name": "A", "low": 0, "high": 1}, {"name": "B", "low": 0, "high": 1}]}'
    )
    fails(client.post("designs", content=body, headers=headers), 422, "DOE_INVALID_INPUT")


def test_other_errors_use_the_same_format(client):
    fails(client.get("nope"), 404, "DOE_NOT_FOUND")
    fails(client.delete("projects"), 405, "DOE_INVALID_INPUT")
    fails(client.get("designs/DSN-0001"), 404, "DOE_NOT_FOUND")
    fails(client.get("projects?limit=0"), 422, "DOE_INVALID_INPUT")


def test_unexpected_error_hides_internals(client):
    def broken():
        raise RuntimeError("secret")

    app.dependency_overrides[get_session] = broken
    response = client.get("projects")
    fails(response, 500, "DOE_INTERNAL_ERROR")
    assert "secret" not in response.text


def test_methods(client):
    methods = {m["id"]: m["status"] for m in ok(client.get("doe/methods"))}
    assert len(methods) == 10
    assert [key for key, status in methods.items() if status == "available"] == [
        "D01", "D09", "D10",
    ]
