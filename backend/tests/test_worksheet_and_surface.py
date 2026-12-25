import io

import pytest
from openpyxl import Workbook, load_workbook

from tests.helpers import fails, ok
from tests.test_analysis_api import FACTORS, analyse, design, load, rows_for, surface  # noqa: F401

URL = "designs/DSN-0001/worksheet"


def form(client, query="?batches=2&specimens=2"):
    response = client.get(URL + query)
    assert response.status_code == 200
    return load_workbook(io.BytesIO(response.content))


def upload(client, workbook):
    output = io.BytesIO()
    workbook.save(output)
    return client.post(f"{URL}/read", content=output.getvalue())


# --- Design preview and factor removal ---


def test_preview_is_not_saved_and_can_be_reproduced(client, project):
    body = {"project_id": project, "method": "ccd", "factors": FACTORS}
    preview = ok(client.post("designs/preview", json=body))
    assert ok(client.get(f"designs?project_id={project}")) == []
    body["design_options"] = {"random_seed": preview["random_seed"]}
    saved = ok(client.post("designs", json=body), 201)
    assert saved["design_matrix"] == preview["design_matrix"]


def test_delete_factor(client, project):
    url = f"projects/{project}/factors"
    body = {"name": "A", "levels": [1, 2, 3]}
    factor = ok(client.post(url, json=body), 201)["factor_id"]
    other = ok(client.post("projects", json={"name": "x"}), 201)["project_id"]
    fails(client.delete(f"projects/{other}/factors/{factor}"), 404, "DOE_NOT_FOUND")
    assert client.delete(f"{url}/{factor}").status_code == 204
    assert ok(client.get(url)) == []
    ok(client.post(url, json=body), 201)


# --- Excel form ---


def test_form_round_trip(client, design):  # noqa: F811
    workbook = form(client)
    sheet = workbook.active
    assert [c.value for c in sheet[1]] == [
        "試驗順序", "因子：a", "因子：b", "拌次", "試體", "量測值",
    ]
    assert sheet.max_row == 1 + 13 * 2 * 2
    for row in range(2, 10):
        sheet.cell(row, 6, 40 + row / 10)
    sheet.cell(2, 4, 1)  # typed as a number in Excel
    data = ok(upload(client, workbook))
    assert len(data["rows"]) == 8 and data["blank_rows"] == 44
    assert data["rows"][0] == {"run_order": 1, "batch": "1", "specimen": "S1", "value": 40.2}
    assert ok(client.get("responses?design_id=DSN-0001")) == []
    ok(load(client, data["rows"]), 201)


def test_form_problems_are_listed_by_row(client, design):  # noqa: F811
    workbook = form(client)
    sheet = workbook.active
    for row in range(2, 8):
        sheet.cell(row, 6, 40)
    sheet.cell(2, 6, "約40")
    sheet.cell(3, 1, 99)
    sheet.cell(4, 2, 12345)
    sheet.cell(5, 4).value = None
    sheet.cell(7, 5, "S1")
    error = fails(upload(client, workbook), 422, "DOE_INVALID_INPUT")
    assert [item["row"] for item in error["details"]["errors"]] == [2, 3, 4, 5, 7]


def test_unusable_files_are_rejected(client, design):  # noqa: F811
    fails(client.post(f"{URL}/read", content=b"not excel"), 422, "DOE_INVALID_INPUT")
    fails(client.post(f"{URL}/read", content=b""), 422, "DOE_INVALID_INPUT")
    fails(client.post(f"{URL}/read", content=b"0" * (5 * 2**20 + 1)), 422, "DOE_INVALID_INPUT")
    fails(upload(client, Workbook()), 422, "DOE_INVALID_INPUT")
    fails(upload(client, form(client)), 422, "DOE_INVALID_INPUT")
    fails(client.get(URL + "?batches=0"), 422, "DOE_INVALID_INPUT")


def test_factor_name_cannot_become_a_formula(client, project):
    factors = [
        {"name": "A", "type": "categorical", "levels": ["=1+1", "x"]},
        {"name": "B", "low": 1, "high": 2},
    ]
    body = {"project_id": project, "method": "D01", "factors": factors}
    ok(client.post("designs", json=body), 201)
    cells = [cell for row in form(client).active for cell in row]
    assert any(cell.value == "=1+1" for cell in cells)
    assert not any(cell.data_type == "f" for cell in cells)


# --- Response surface ---


def test_surface_matches_the_generating_model(client, design):  # noqa: F811
    rows = [
        {"run_order": run["run_order"], "batch": "1", "specimen": "1", "value": surface(run)}
        for run in design["design_matrix"]
    ]
    ok(load(client, rows), 201)
    ok(analyse(client), 201)
    result = ok(client.post("analysis/ANL-0001/surface", json={"x": "a", "y": "b"}))
    assert result["x"][0] == pytest.approx(85 - 5 * 1.414)
    count = 0
    for y, line in zip(result["y"], result["predicted"], strict=True):
        for x, value in zip(result["x"], line, strict=True):
            a, b = (x - 85) / 5, (y - 175) / 5
            if value is None:
                assert a**2 + b**2 > 1.99
                continue
            count += 1
            assert value == pytest.approx(surface({"coded": {"a": a, "b": b}}), abs=1e-6)
    assert 0 < count < 61 * 61


def test_surface_reproduces_fitted_values_with_categories_and_blocks(client, project):
    factors = [
        {"name": "養護", "type": "categorical", "levels": ["水", "蒸", "乾"]},
        {"name": "a", "levels": [0, 1, 2]},
        {"name": "b", "low": 10, "high": 20},
    ]
    body = {
        "project_id": project, "method": "D01", "factors": factors,
        "design_options": {"replicates": 2, "blocking": "replicate"},
    }
    runs = ok(client.post("designs", json=body), 201)["design_matrix"]
    rows = [
        {"run_order": r["run_order"], "batch": "1", "specimen": "1",
         "value": r["std_order"] * 0.7 % 5 + r["block"] * 3 + len(r["actual"]["養護"])}
        for r in runs
    ]
    ok(load(client, rows), 201)
    fails(analyse(client), 422, "DOE_RANK_DEFICIENT")  # b has two levels: no squared term
    analysis = ok(analyse(client, model={"type": "linear"}), 201)
    url = "analysis/ANL-0001/surface"
    grids = {
        level: ok(client.post(url, json={"x": "a", "y": "b", "fixed": {"養護": level}}))
        for level in ("水", "蒸", "乾")
    }
    fitted = {}
    observations = analysis["result"]["diagnostics"]["observations"]
    for row, observation in zip(analysis["data"], observations, strict=True):
        key = tuple(row["actual"].values())
        fitted.setdefault(key, []).append(observation["fitted"])
    for (level, a, b), values in fitted.items():
        predicted = grids[level]["predicted"][0 if b == 10 else -1][int(a) * 30]
        assert predicted == pytest.approx(sum(values) / 2)  # average over the two blocks

    for bad in (
        {"x": "a", "y": "a"}, {"x": "a", "y": "養護"}, {"x": "a", "y": "b", "fixed": {"a": 1}},
        {"x": "a", "y": "b", "fixed": {"養護": "風"}},
    ):
        fails(client.post(url, json=bad), 422, "DOE_INVALID_INPUT")


def test_surface_fixed_value_must_be_inside_the_tested_range(client, project):
    factors = [{"name": n, "low": 0, "high": 10} for n in "abc"]
    body = {"project_id": project, "method": "bbd", "factors": factors}
    made = ok(client.post("designs", json=body), 201)
    rows = [
        {"run_order": r["run_order"], "batch": "1", "specimen": "1", "value": r["std_order"] % 7}
        for r in made["design_matrix"]
    ]
    ok(load(client, rows), 201)
    ok(analyse(client), 201)
    url = "analysis/ANL-0001/surface"
    assert ok(client.post(url, json={"x": "a", "y": "b"}))["fixed"] == {"c": 5}
    ok(client.post(url, json={"x": "a", "y": "b", "fixed": {"c": 10}}))
    for value in (11, "5"):
        bad = {"x": "a", "y": "b", "fixed": {"c": value}}
        fails(client.post(url, json=bad), 422, "DOE_INVALID_INPUT")
