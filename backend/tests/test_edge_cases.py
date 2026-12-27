"""Problems found when the whole code base was reviewed, each with the case that showed it."""

import io
import threading
from types import SimpleNamespace

import numpy as np
import pytest
from docx import Document as open_word
from docx.oxml.ns import qn
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app import backup
from app.doe_engine.base import DesignRequest
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import generate_design
from app.models import DesignRun, User
from app.reporting import charts
from app.reporting.content import _test
from app.reporting.document import Bullets, Document
from app.reporting.word import render_word
from tests.helpers import fails, ok
from tests.test_access import people  # noqa: F401
from tests.test_analysis_api import FACTORS, NAME
from tests.test_backup import database  # noqa: F401
from tests.test_mixes_and_confirmation import truth


@pytest.fixture
def design(client, project):
    body = {
        "project_id": project, "method": "ccd", "factors": FACTORS,
        "design_options": {"randomize": False},
    }
    return ok(client.post("designs", json=body), 201)


@pytest.mark.parametrize(
    ("levels", "limit"), [((0.3, 0.4, 1), 1.2661), ((0.5, 0.7, 2), 11.25)]
)
def test_limits_that_leave_too_few_levels_are_explained(levels, limit):
    """Rounding made the squared term look independent, and the search then broke down."""
    wide = {"name": "a", "low": -5, "high": 25} if limit > 2 else {
        "name": "a", "low": 0.001, "high": 1.001}
    factors = [wide, {"name": "b", "levels": list(levels)}]
    constraints = [{"terms": {"a": 1, "b": 1}, "low": None, "high": limit}]
    if limit < 2:
        factors.append({"name": "c", "type": "categorical", "levels": ["x", "y", "z"]})
    with pytest.raises(DOEError, match="不足以估計指定的模型"):
        generate_design("D05", DesignRequest(factors, {"candidate_levels": 2}, 5, constraints))


def fitted(terms, coding):
    rows = [{"term": term, "estimate": size} for term, size in terms.items()]
    return SimpleNamespace(result={"coefficients": rows, "coding": {name: {} for name in coding}})


def test_surfaces_are_ranked_by_whole_factor_names():
    terms = {"截距": 50, "水": 0.1, "水膠比": 9, "砂": 2, "漿": 3, "水膠比²": 1, "水×砂": 0.2}
    analysis = fitted(terms, ["水", "水膠比", "砂", "漿"])
    assert charts.surface_pairs(analysis)[0] == ("水膠比", "漿")
    assert set(charts.surface_pairs(analysis)[-1]) == {"水", "砂"}
    squared = fitted({"a": 1, "b": 2, "c": 3, "a²": 8, "b×c": 4}, "abc")
    assert charts.surface_pairs(squared)[0][0] == "a"


def test_surfaces_without_a_feasible_combination_are_left_out(monkeypatch):
    analysis = fitted({"a": 1, "b": 2, "c": 3}, "abc")

    def refuse(_analysis, x, y, _fixed):
        if "a" in (x, y):
            raise DOEError("DOE_INVALID_INPUT", "固定這些值後，沒有符合限制的組合。")
        axis = [0.0, 1.0, 2.0]
        grid = np.add.outer(axis, axis).tolist()
        return {"x": axis, "y": axis, "fixed": {}, "balance": None, "predicted": grid}

    monkeypatch.setattr(charts, "response_surface", refuse)
    labels = {name: name for name in "abc"}
    assert len(charts.surfaces(analysis, labels, "強度")[1]) == 1
    del labels["c"]
    assert charts.surfaces(fitted({"a": 1, "b": 2}, "ab"), labels, "強度") is None


def test_small_p_values_in_sentences():
    assert "：p < 0.0001，" in _test("常態性", {"test": "SW", "p": 1e-9}, "有問題")
    assert "：p = 0.2000，" in _test("常態性", {"test": "SW", "p": 0.2}, "有問題")


def test_word_warnings_follow_the_order_the_format_requires():
    content = render_word(Document("標題", "作者", [Bullets(["注意"], warning=True)]), "RPT-0001")
    paragraph = next(p for p in open_word(io.BytesIO(content)).paragraphs if p.text == "注意")
    tags = [child.tag for child in paragraph._p.pPr]
    assert tags.index(qn("w:shd")) < tags.index(qn("w:spacing"))


def test_a_formula_that_cannot_be_calculated_is_not_a_pass(client, design):
    rows = [
        {"run_order": r["run_order"], "batch": "B1", "specimen": "S1",
         "value": truth(**r["actual"]) + 0.05 * ((i * 5) % 7 - 3)}
        for i, r in enumerate(design["design_matrix"])
    ]
    body = {"design_id": "DSN-0001", "response": NAME, "unit": None, "age_days": 28, "rows": rows}
    ok(client.post("responses/import", json=body), 201)
    ok(client.post("analysis", json={"design_id": "DSN-0001", "response": NAME}), 201)
    criteria = [
        {"analysis_id": "ANL-0001", "goal": "maximize", "low": 30, "high": 60},
        {"name": "比值", "formula": "1 / ([a] - 85)", "goal": "range", "low": -1e9, "high": 1e9},
    ]
    body = {"design_id": "DSN-0001", "criteria": criteria, "confirmation_batches": 1}
    ok(client.post("optimization", json=body), 201)
    ok(client.post("confirmations", json={"optimization_id": "OPT-0001"}), 201)
    mix = {"rows": [{"batch": "B1", "actual": {"a": 85, "b": 175}}]}
    ok(client.post("confirmations/CNF-0001/mixes", json=mix), 201)
    values = [{"batch": "B1", "specimen": "S1", "value": truth(85, 175)}]
    body = {"analysis_id": "ANL-0001", "rows": values}
    result = ok(client.post("confirmations/CNF-0001/values", json=body), 201)
    assert result["checks"][0]["inside"] and result["checks"][0]["meets_goal"]
    assert result["checks"][1]["meets_goal"] is False
    assert result["status"] == "not_confirmed"
    assert any("無法計算" in warning for warning in result["warnings"])


def test_formulas_without_a_result_are_not_taken_for_blanks(client, design):
    url = "designs/DSN-0001/worksheet"
    book = load_workbook(io.BytesIO(client.get(f"{url}?batches=1&specimens=1").content))
    sheet = book.active
    sheet.cell(2, sheet.max_column, 5)
    sheet.cell(4, sheet.max_column, "=5*2")
    output = io.BytesIO()
    book.save(output)
    error = fails(client.post(f"{url}/read", content=output.getvalue()), 422, "DOE_INVALID_INPUT")
    assert [item["row"] for item in error["details"]["errors"]] == [4]
    assert "公式" in error["details"]["errors"][0]["reason"]


def test_the_last_owner_must_be_able_to_sign_in(client, people, project, engine):  # noqa: F811
    admin, url = client, f"projects/{project}/members"
    members = {m["username"]: m for m in ok(admin.get(url))}
    for name, member in members.items():
        if member["role"] == "owner" and name != "owner":
            ok(admin.delete(f"{url}/{member['user_id']}"))
    ok(admin.put(url, json={"username": "editor", "role": "owner"}))
    with Session(engine) as session:
        session.query(User).filter_by(username="editor").one().active = False
        session.commit()
    body = {"username": "owner", "role": "viewer"}
    fails(admin.put(url, json=body), 422, "DOE_INVALID_INPUT")


def test_validation_ignores_the_last_digits(client, design, engine):
    with Session(engine) as session:
        run = session.query(DesignRun).filter_by(run_order=5).one()
        run.actual = {name: value * (1 + 3e-16) for name, value in run.actual.items()}
        session.commit()
    assert ok(client.post("designs/DSN-0001/validate"))["passed"]
    with Session(engine) as session:
        run = session.query(DesignRun).filter_by(run_order=5).one()
        run.actual = {name: value * 1.001 for name, value in run.actual.items()}
        session.commit()
    assert not ok(client.post("designs/DSN-0001/validate"))["passed"]


def test_backups_made_at_the_same_time(database):  # noqa: F811
    failures = []

    def work(number):
        try:
            backup.create(suffix=f"-{number}")
        except backup.BackupError as exc:
            failures.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == []
    directory = backup._directory()
    assert len(list(directory.glob("doe-*.db.gz"))) == 6
    assert list(directory.glob(".partial-*")) == []
    for path in directory.glob("doe-*.db.gz"):
        backup._unpack(path, directory / "check.db")
