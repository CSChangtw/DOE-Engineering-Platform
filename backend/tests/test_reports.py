import hashlib
import html
import io
import json
import re

import pytest
from docx import Document
from pypdf import PdfReader
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import ReportFile
from app.reporting import fonts
from app.reporting.content import num
from app.reporting.document import Table, clean
from tests.helpers import fails, ok


def word_text(content):
    word = Document(io.BytesIO(content))
    parts = [p.text for p in word.paragraphs]
    parts += [cell.text for t in word.tables for row in t.rows for cell in row.cells]
    return "\n".join(parts)


def pdf_text(content):
    """All text without spaces and line breaks, which depend on the layout."""
    pages = PdfReader(io.BytesIO(content)).pages
    return re.sub(r"\s", "", "".join(page.extract_text() for page in pages))


def download(client, report_id):
    files = {}
    for kind in ("docx", "pdf", "html"):
        response = client.get(f"reports/{report_id}/files/{kind}")
        assert response.status_code == 200
        assert response.headers["content-disposition"].endswith(f'"{report_id}.{kind}"')
        files[kind] = response.content
    return word_text(files["docx"]), pdf_text(files["pdf"]), files


@pytest.fixture
def design(client, project):
    for name, unit, low, high in (("水膠比", None, 0.35, 0.5), ("強塑劑", "kg/m³", 3, 7)):
        body = {"name": name, "unit": unit, "low": low, "high": high}
        ok(client.post(f"projects/{project}/factors", json=body), 201)
    body = {"project_id": project, "method": "ccd", "design_options": {"random_seed": 7}}
    return ok(client.post("designs", json=body), 201)


@pytest.fixture
def measured(client, design):
    rows = [
        {"run_order": r["run_order"], "batch": "B1", "specimen": f"S{s}",
         "value": round(48 - 5 * r["coded"]["水膠比"] - 2 * r["coded"]["強塑劑"] ** 2
                        + (i * 5 % 7) * 0.2 + s * 0.1, 2)}
        for i, r in enumerate(design["design_matrix"]) for s in (1, 2)
    ]
    body = {"design_id": "DSN-0001", "response": "抗壓強度", "unit": "MPa", "age_days": 28}
    ok(client.post("responses/import", json=body | {"rows": rows}), 201)
    return design


@pytest.fixture
def complete(client, measured):
    ok(client.post("analysis", json={"design_id": "DSN-0001", "response": "抗壓強度"}), 201)
    goal = {"analysis_id": "ANL-0001", "goal": "maximize", "low": 40, "high": 60, "unit": "MPa"}
    body = {"design_id": "DSN-0001", "criteria": [goal]}
    ok(client.post("optimization", json=body), 201)
    ok(client.post("confirmations", json={"optimization_id": "OPT-0001"}), 201)
    return measured


def test_report_shows_the_stored_results(client, complete):
    values = [{"batch": b, "specimen": "S1", "value": 12.5} for b in ("B1", "B2", "B3")]
    body = {"analysis_id": "ANL-0001", "rows": values}
    checks = ok(client.post("confirmations/CNF-0001/values", json=body), 201)["checks"]
    request = {"design_id": "DSN-0001", "organization": "材料試驗室", "notes": "送審用"}
    report = ok(client.post("reports", json=request), 201)
    assert report["report_id"] == "RPT-0001" and report["created_by"] == "管理員"
    assert (report["analysis_ids"], report["optimization_ids"], report["confirmation_ids"]) == (
        ["ANL-0001"], ["OPT-0001"], ["CNF-0001"],
    )
    word, pdf, files = download(client, "RPT-0001")
    for file in report["files"]:
        content = files[file["format"]]
        assert (len(content), hashlib.sha256(content).hexdigest()) == (file["size"], file["sha256"])

    result = ok(client.get("analysis/ANL-0001"))["result"]
    solution = ok(client.get("optimization/OPT-0001"))["solution"]
    expected = ["材料試驗室", "送審用", "亂數種子為 7", "強塑劑（kg/m³）", "確認未通過", "模型預測值"]
    expected += [num(row["estimate"]) for row in result["coefficients"]]
    expected += [num(row["ss"]) for row in result["anova"]]
    expected += [num(result["summary"]["adjusted_r2"], 3)]
    expected += [num(value) for value in solution["settings"].values()]
    expected += [num(checks[0]["predicted"]), num(checks[0]["measured"]), "RPT-0001"]
    for text in expected:
        assert text in word or text == "RPT-0001", text
        assert re.sub(r"\s", "", text) in pdf, text
    assert "另有" not in word
    # Fonts are embedded, so the file looks the same everywhere.
    page = PdfReader(io.BytesIO(files["pdf"])).pages[0]
    for font in page["/Resources"]["/Font"].values():
        descriptor = font.get_object()["/DescendantFonts"][0].get_object()["/FontDescriptor"]
        assert "/FontFile2" in descriptor


def test_report_discloses_what_is_missing_or_outdated(client, complete):
    linear = {"design_id": "DSN-0001", "response": "抗壓強度", "model": {"type": "linear"}}
    ok(client.post("analysis", json=linear), 201)
    fix = {"value": 41.25, "reason": "抄寫錯誤"}
    old = ok(client.get("responses?design_id=DSN-0001"))[0]
    ok(client.post(f"responses/{old['response_id']}/corrections", json=fix), 201)
    choice = {"design_id": "DSN-0001", "analysis_ids": ["ANL-0001"], "optimization_ids": [],
              "confirmation_ids": []}
    ok(client.post("reports", json=choice), 201)
    word, pdf, _ = download(client, "RPT-0001")
    for text in (
        "ANL-0001：所用的數據後來有更正，請重新分析。",
        "另有「抗壓強度（28 天）」的分析 ANL-0002 未納入本報告。",
        "另有最佳化 OPT-0001 未納入本報告。",
        "另有確認試驗 CNF-0001（數據未齊全）未納入本報告。",
        "抄寫錯誤", num(old["value"], 6), "41.25",
    ):
        assert text in word
        assert text.replace(" ", "") in pdf


def test_analyses_behind_an_optimization_are_included(client, complete):
    ok(client.post("analysis", json={"design_id": "DSN-0001", "response": "抗壓強度"}), 201)
    report = ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    assert report["analysis_ids"] == ["ANL-0001", "ANL-0002"]
    only = {"design_id": "DSN-0001", "analysis_ids": [], "optimization_ids": [],
            "confirmation_ids": ["CNF-0001"]}
    assert ok(client.post("reports", json=only), 201)["analysis_ids"] == ["ANL-0001"]


def test_issued_reports_do_not_change(client, engine, complete):
    ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    before = client.get("reports/RPT-0001/files/pdf").content
    fix = {"value": 1, "reason": "x"}
    ok(client.post("responses/RSP-0001/corrections", json=fix), 201)
    assert client.get("reports/RPT-0001/files/pdf").content == before
    assert [r["report_id"] for r in ok(client.get("reports?design_id=DSN-0001"))] == ["RPT-0001"]
    with Session(engine) as session, pytest.raises(RuntimeError):
        session.get(ReportFile, 1).content = b"x"
        session.commit()


def test_report_before_any_data(client, design):
    report = ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    assert report["analysis_ids"] == []
    assert "尚無試驗數據" in download(client, "RPT-0001")[0]


def test_reduced_analysis_and_categorical_factors(client, project):
    factors = [
        {"name": "水泥", "type": "categorical", "levels": ["一型", "二型", "三型"]},
        {"name": "用量", "low": 300, "high": 400},
    ]
    options = {"replicates": 2}
    body = {"project_id": project, "method": "D01", "factors": factors, "design_options": options}
    design = ok(client.post("designs", json=body), 201)
    rows = [
        {"run_order": r["run_order"], "batch": "B1", "specimen": "S1", "value": 30.0 + i * 7 % 11}
        for i, r in enumerate(design["design_matrix"])
    ]
    data = {"design_id": "DSN-0001", "response": "y", "rows": rows}
    ok(client.post("responses/import", json=data), 201)
    off = dict.fromkeys(
        ("anova", "residual_diagnostics", "lack_of_fit", "vif", "cross_validation"), False
    )
    ok(client.post("analysis", json={
        "design_id": "DSN-0001", "response": "y", "analysis_options": off,
        "model": {"type": "linear", "include_interactions": False},
    }), 201)
    ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    word, pdf, _ = download(client, "RPT-0001")
    assert "三型" in word and "三型" in pdf


def test_awkward_text(client, complete):
    """Control characters, formulas, markup, rare characters and long words."""
    title = "$x^2$ <b>粗體</b> **堃喆** \x0b" + "A" * 150
    body = {"design_id": "DSN-0001", "title": title, "notes": "行一\n行二 & \x01 ₂ ≥ 🙂"}
    ok(client.post("reports", json=body), 201)
    word, pdf, _ = download(client, "RPT-0001")
    assert clean(title).split()[0] in word and "**堃喆**" in pdf and "<b>粗體</b>" in pdf


def test_records_of_another_design_are_refused(client, complete, project):
    ok(client.post("designs", json={"project_id": project, "method": "ccd"}), 201)
    for field, key in (("analysis_ids", "ANL-0001"), ("optimization_ids", "OPT-0001"),
                       ("confirmation_ids", "CNF-0001")):
        body = {"design_id": "DSN-0002", field: [key]}
        fails(client.post("reports", json=body), 422, "DOE_INVALID_INPUT")
    assert ok(client.get("reports?design_id=DSN-0002")) == []
    fails(client.get("reports/RPT-0001"), 404, "DOE_NOT_FOUND")


def test_missing_font_is_explained(client, complete, monkeypatch):
    fonts.font_files.cache_clear()
    monkeypatch.setenv("REPORT_FONT", "/nowhere.ttf")
    monkeypatch.setattr("app.reporting.charts._ready", False)
    try:
        response = client.post("reports", json={"design_id": "DSN-0001"})
        fails(response, 503, "DOE_NOT_CONFIGURED")
    finally:
        fonts.font_files.cache_clear()
    assert ok(client.get("reports?design_id=DSN-0001")) == []


@pytest.mark.parametrize(
    ("value", "text"),
    [(0, "0"), (None, "—"), (0.298866, "0.2989"), (1234.56, "1234.56"), (2.5e6, "2.50e+06"),
     (0.00001, "1.00e-05"), (45.0, "45"), (-3.14159, "-3.142"), ("一型", "一型")],
)
def test_numbers(value, text):
    assert num(value) == text


def test_table_widths_favour_long_text():
    table = Table(None, ["#順序", "原因"], [[1, "很長的說明" * 10]])
    assert table.numeric == [True, False] and table.columns == ["順序", "原因"]
    assert table.widths()[1] > 3 * table.widths()[0]


def html_text(content):
    page = re.sub(r"<(script|style)\b.*?</\1>", "", content.decode(), flags=re.DOTALL)
    return html.unescape(re.sub(r"<[^>]+>", "", page))


def test_html_holds_the_same_content_and_the_surface(client, complete):
    ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    word, _, files = download(client, "RPT-0001")
    text = html_text(files["html"])
    for line in word.splitlines():
        assert line in text, line
    page = files["html"].decode()
    data = json.loads(re.search(r'<script type="application/json">(.*?)</script>', page)[1])
    result = ok(client.post("analysis/ANL-0001/surface", json={"x": "水膠比", "y": "強塑劑"}))
    grid = data["z"]
    if data["labels"][0] != "水膠比":
        grid = [list(row) for row in zip(*grid, strict=True)]
    for shown, row in zip(grid, result["predicted"], strict=True):
        assert shown == [None if v is None else pytest.approx(v, rel=1e-4) for v in row]
    assert data["labels"][2] == "抗壓強度（28 天）（MPa）"
    # Nothing is loaded from elsewhere.
    assert not re.search(r"""(src|href)=["'](?!data:|#)""", page)


def test_html_does_not_run_names(client, project):
    bad = "</script><script>alert(1)</script>"
    for name in (bad, "<img src=x onerror=alert(1)>"):
        ok(client.post(f"projects/{project}/factors", json={"name": name, "low": 0, "high": 1}), 201)
    made = ok(client.post("designs", json={"project_id": project, "method": "ccd"}), 201)
    rows = [{"run_order": r["run_order"], "batch": "1", "specimen": "1", "value": 10 + i % 3}
            for i, r in enumerate(made["design_matrix"])]
    ok(client.post("responses/import", json={"design_id": "DSN-0001", "response": bad, "rows": rows}), 201)
    ok(client.post("analysis", json={"design_id": "DSN-0001", "response": bad}), 201)
    ok(client.post("reports", json={"design_id": "DSN-0001", "title": bad}), 201)
    page = client.get("reports/RPT-0001/files/html").content.decode()
    assert "<script>alert" not in page and "<img src=x" not in page
    assert page.count("<script") == page.count("</script>") == 2  # the values and the viewer


def test_older_reports_have_no_html(client, engine, complete):
    ok(client.post("reports", json={"design_id": "DSN-0001"}), 201)
    with engine.begin() as connection:
        connection.execute(delete(ReportFile.__table__).where(ReportFile.format == "html"))
    fails(client.get("reports/RPT-0001/files/html"), 404, "DOE_NOT_FOUND")
    assert client.get("reports/RPT-0001/files/pdf").status_code == 200
