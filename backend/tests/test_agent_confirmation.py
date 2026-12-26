"""The assistant may enter confirmation results, but only numbers the person typed."""

import json

import pytest

from app.agents.quoted import not_quoted
from tests.fake_ai import use
from tests.helpers import ok
from tests.test_access import records  # noqa: F401  (fixture)
from tests.test_agent import actions, ai, ask, decide, results, say  # noqa: F401

CNF = "confirmations/CNF-0002"


@pytest.mark.parametrize(
    ("values", "text", "missing"),
    [
        ([48.2, 47], "第一盤48.2、47MPa", []),
        ([48.2], "第一盤 ４８．２", []),
        ([48.3], "第一盤 48.2", [48.3]),
        ([4.73], "48.2 kgf", [4.73]),
        ([42, 42, 42], "三個都是 42", [42, 42]),
        ([42, 42], "42, 42", []),
        ([421, 435, 440], "421,435,440", []),
        ([1234.5], "通過電量 1,234.5 庫侖", []),
        ([1], "B1 拌次", [1]),
        ([40, 42], "40-42", []),
        ([-42], "40-42", [-42]),
        ([-5], "溫度 -5 度", []),
    ],
)
def test_numbers_must_be_the_persons(values, text, missing):
    assert not_quoted(values, text) == missing


def rows(*batches):
    return [
        {"batch": f"B{b}", "specimen": f"S{s}", "value": value}
        for b, batch in enumerate(batches, start=1) for s, value in enumerate(batch, start=1)
    ]


def test_from_plan_to_result(client, records, ai):  # noqa: F811
    ai.replies = [
        [use("propose_confirmation", optimization_id="OPT-0001", batches=2)], "請確認。", "請提供數據。",
    ]
    task = ask(client, "請安排確認試驗，做 2 盤")
    plan = actions(task)[0]
    assert plan["status"] == "pending" and "2 個獨立拌次" in plan["summary"]
    assert len(ok(client.get("confirmations?design_id=DSN-0001"))) == 1
    task = decide(client, task, plan)
    assert actions(task)[0]["result_id"] == "CNF-0002"
    best = ok(client.get("optimization/OPT-0001"))["solution"]["settings"]
    assert ok(client.get(CNF))["settings"] == best  # exact, although the assistant saw it rounded

    seen = {name: float(f"{value:.6g}") for name, value in best.items()}
    ai.replies = [
        [use("propose_confirmation_values", confirmation_id="CNF-0002", analysis_id="ANL-0001",
             rows=rows([52.1, 51.6], [50.9, 52.4])),
         use("propose_confirmation_mixes", confirmation_id="CNF-0002",
             rows=[{"batch": "B1", "actual": seen | {"a": 0.93}}])],
        "請核對。", "已登錄。", "完成。",
    ]
    task = say(client, task, "第一盤 52.1、51.6；第二盤50.9、52.4。第一盤的 a 實際是 0.93")
    values, mix = actions(task)[1:]
    assert values["status"] == mix["status"] == "pending", (values, mix)
    assert "2 個拌次共 4 筆" in values["summary"] and "拌次 B1：S1 = 52.1、S2 = 51.6" in values["notes"]
    assert "b與預定值相同" in mix["notes"][1]
    assert ok(client.get(CNF))["values"] == []

    task = decide(client, decide(client, task, values), mix)
    stored = ok(client.get(CNF))
    assert [v["value"] for v in stored["values"]] == [52.1, 51.6, 50.9, 52.4]
    assert stored["values"][0]["created_by"] == "管理員" and stored["status"] != "pending"
    assert stored["mixes"][0]["actual"] == best | {"a": 0.93}
    # The assistant is told batch averages and labels, not single specimens.
    event = ai.requests[-1]["messages"][-1]["content"][0]["text"]
    assert "ANL-0001/B1/S1" in event and "52.1" not in event


def test_refused_before_anyone_is_asked(client, records, ai):  # noqa: F811
    base = {"confirmation_id": "CNF-0001", "analysis_id": "ANL-0001"}
    ai.replies = [
        [use("propose_confirmation_values", **base, rows=[{"batch": "B2", "specimen": "S1", "value": 52.3}]),
         use("propose_confirmation_values", **base, rows=[{"batch": "B1", "specimen": "S1", "value": 52.1}]),
         use("propose_confirmation_values", **base | {"analysis_id": "ANL-0009"},
             rows=[{"batch": "B2", "specimen": "S1", "value": 52.1}]),
         use("propose_confirmation_mixes", confirmation_id="CNF-0001",
             rows=[{"batch": "B1", "actual": {"a": 0.77, "b": 0.5}}]),
         use("propose_confirmation", optimization_id="OPT-0001", settings={"a": 9, "b": 0.5}),
         use("get_confirmation", confirmation_id="CNF-0001")],
        "請再確認。",
    ]
    task = ask(client, "第二盤是 52.1")
    assert [a["status"] for a in actions(task)] == ["error"] * 5 + ["done"]
    first, taken = [json.loads(r["content"]) for r in results(ai.requests[1])][:2]
    assert first["details"]["values"] == [52.3] and taken["code"] == "DOE_CONFLICT"
    # Numbers in the assistant's own answers do not count as typed by the person.
    ai.replies = [
        "是 52.3 嗎？",
        [use("propose_confirmation_values", **base, rows=[{"batch": "B2", "specimen": "S1", "value": 52.3}])],
        "抱歉。",
    ]
    task = say(client, say(client, task, "看一下"), "對")
    assert actions(task)[-1]["status"] == "error"
    assert len(ok(client.get("confirmations/CNF-0001"))["values"]) == 1


def test_only_this_project(client, records, ai):  # noqa: F811
    other = ok(client.post("projects", json={"name": "別的"}), 201)["project_id"]
    ai.replies = [
        [use("get_confirmation", confirmation_id="CNF-0001"),
         use("propose_confirmation", optimization_id="OPT-0001"),
         use("propose_confirmation_values", confirmation_id="CNF-0001", analysis_id="ANL-0001",
             rows=[{"batch": "B2", "specimen": "S1", "value": 5}])],
        "找不到。",
    ]
    assert {a["status"] for a in actions(ask(client, "5", project=other))} == {"error"}
