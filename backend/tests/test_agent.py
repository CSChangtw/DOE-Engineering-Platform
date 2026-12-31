import json
import time

import anthropic
import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import instructions, master_agent
from app.agents.tools import TOOLS
from app.models import AgentMessage, AgentTask, Design, ResponseValue
from tests import fake_ai
from tests.fake_ai import use
from tests.helpers import fails, ok
from tests.test_access import people, records  # noqa: F401  (fixtures)

FACTORS = [{"name": "水膠比", "low": 0.35, "high": 0.5}, {"name": "爐石粉", "unit": "%", "low": 20, "high": 60}]


START = master_agent.start


@pytest.fixture
def ai(monkeypatch):
    """Load replies with ai.replies; read what was sent from ai.requests."""
    script = fake_ai.Script()

    def handle(request):
        status, body = script.answer(request.content)
        return httpx2.Response(status, json=body)

    service = anthropic.Anthropic(
        api_key="test", max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)),
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("AGENT_MODEL", "test-model")
    monkeypatch.setattr(master_agent, "client", lambda: service)
    monkeypatch.setattr(master_agent, "start", START)  # `records` turns it off
    return script


def settle(client, task):
    for _ in range(600):
        task = ok(client.get(f"agent/tasks/{task['task_id']}"))
        if task["status"] != "running":
            return task
        time.sleep(0.05)
    raise AssertionError("still running")


def ask(client, message="請幫我規劃", project="PRJ-0001"):
    body = {"project_id": project, "message": message}
    return settle(client, ok(client.post("agent/tasks", json=body), 202))


def say(client, task, message):
    url = f"agent/tasks/{task['task_id']}/messages"
    return settle(client, ok(client.post(url, json={"message": message} if message else {}), 202))


def decide(client, task, action, choice="confirm"):
    url = f"agent/tasks/{task['task_id']}/actions/{action['action_id']}/{choice}"
    return settle(client, ok(client.post(url)))


def actions(task):
    return [action for entry in task["entries"] for action in entry["actions"]]


def results(request):
    """The tool results in the last message of a request."""
    return [block for block in request["messages"][-1]["content"] if block["type"] == "tool_result"]


def test_not_set_up(client, project, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("AGENT_MODEL", "x")
    assert ok(client.get("agent/status"))["configured"] is False
    fails(client.post("agent/tasks", json={"project_id": project, "message": "hi"}), 503, "DOE_NOT_CONFIGURED")


def test_from_question_to_saved_design(client, project, ai):
    ai.replies = [
        [use("load_skill", name="research-planning"), use("get_project")],
        [use("propose_factors", factors=FACTORS)],
        "已提出兩個因子，請確認。",
        [use("propose_design", method="ccd", design_options={"center_points": 5})],
        "已提出中央合成設計。",
        "設計 DSN-0001 已建立。",
    ]
    task = ask(client)
    assert task["status"] == "idle" and task["pending"] == 1
    skill, _, proposal = actions(task)
    assert (skill["status"], skill["summary"]) == ("done", "載入 Skill research-planning 1.1.0")
    assert proposal["status"] == "pending" and "水膠比（0.35 至 0.5）" in proposal["summary"]
    assert ok(client.get(f"projects/{project}/factors")) == []  # nothing without a person

    task = decide(client, task, proposal)  # the assistant goes on by itself
    assert [f["name"] for f in ok(client.get(f"projects/{project}/factors"))] == ["水膠比", "爐石粉"]
    proposal = actions(task)[-1]
    assert "建立中央合成設計（CCD）：13 次試驗" in proposal["summary"]
    assert ok(client.get(f"designs?project_id={project}")) == []

    task = decide(client, task, proposal)
    design = ok(client.get("designs/DSN-0001"))
    assert actions(task)[-1]["status"] == "confirmed" and actions(task)[-1]["result_id"] == "DSN-0001"
    assert design["random_seed"] == proposal["input"]["design_options"]["random_seed"]
    assert task["entries"][-1]["text"] == "設計 DSN-0001 已建立。"

    log = ok(client.get(f"projects/{project}/audit"))
    assert [line["operation"] for line in log if line["object_type"] == "agent_tasks"] == [
        "agent_confirm", "agent_confirm", "create"
    ]


def test_what_is_sent(client, project, ai):
    ai.replies = [[use("get_project")], "好。", "再見。"]
    task = ask(client)
    say(client, task, "謝謝")
    first, second, third = ai.requests
    assert first["model"] == "test-model" and first["fallbacks"] == "default"
    assert "temperature" not in first and "tool_choice" not in first
    # Append-only: earlier turns come back unchanged, including the hidden reasoning.
    for request, later in ((first, second), (second, third)):
        assert later["messages"][: len(request["messages"])] == request["messages"]
        assert (later["system"], later["tools"]) == (first["system"], first["tools"])
    assert second["messages"][1]["content"][0]["type"] == "thinking"
    assert results(second)[0]["tool_use_id"] == second["messages"][1]["content"][1]["id"]
    assert "管理員" not in json.dumps(ai.requests, ensure_ascii=False)
    assert ok(client.get("agent/status"))["tokens_this_month"] == 3 * 150


def test_reasoning_is_dropped_after_an_update(client, project, ai, monkeypatch):
    ai.replies = [[use("get_project")], "好。", "再見。"]
    task = ask(client)
    system, tools, _ = instructions.instructions(())
    monkeypatch.setattr(master_agent, "instructions", lambda _: (system + "新", tools, "new"))
    say(client, task, "謝謝")
    kinds = [b["type"] for m in ai.requests[-1]["messages"] for b in m["content"]]
    assert kinds == ["text", "tool_use", "tool_result", "text", "text"]


def test_reading_and_analysis(client, records, ai):  # noqa: F811
    ai.replies = [
        [use("get_design", design_id="DSN-0001", include_runs=True),
         use("get_analysis", analysis_id="ANL-0001"),
         use("get_optimization", optimization_id="OPT-0001"),
         use("predict_settings", optimization_id="OPT-0001", settings={"a": 0.5, "b": 0.5}),
         use("recommend_methods", purpose="prediction", max_runs=20),
         use("preview_design", method="bbd"),
         use("propose_analysis", design_id="DSN-0001", response="y", model={"type": "linear"}),
         use("propose_optimization", design_id="DSN-0001",
             criteria=[{"analysis_id": "ANL-0001", "goal": "maximize", "low": 10, "high": 60}]),
         use("propose_report", design_id="DSN-0001", title="報告"),
         use("propose_constraint", terms={"a": 1, "b": 1}, high=1.5)],
        "完成。", "都執行了。",
    ]
    task = ask(client)
    found = actions(task)
    assert [a["status"] for a in found] == ["done"] * 5 + ["error"] + ["pending"] * 4, found
    sent = [json.loads(r["content"]) for r in results(ai.requests[1])]
    design, analysis = sent[:2]
    runs = len(design["runs"])
    assert design["measurements"] == [
        {"response": "y", "age_days": 0.0, "specimens": runs, "batches": runs, "runs_without_data": []}
    ]
    stored = ok(client.get("analysis/ANL-0001"))
    assert analysis["result"]["summary"]["r2"] == pytest.approx(stored["result"]["summary"]["r2"], rel=1e-5)
    assert analysis["interpretation"]["verdict"] and "data" not in analysis
    assert "預測值" in sent[2]["note"] and sent[3]["settings"] == {"a": 0.5, "b": 0.5}
    assert results(ai.requests[1])[5]["is_error"] is True  # BBD needs three factors

    # The analyses are independent, so confirming goes in any order; it goes on after the last.
    for action in found[6:]:
        task = decide(client, task, action)
    assert [a["result_id"] for a in actions(task)[6:]] == ["ANL-0002", "OPT-0002", "RPT-0002", None]
    assert len(ai.requests) == 3 and task["entries"][-1]["text"] == "都執行了。"
    events = [m["content"][0]["text"] for m in ai.requests[-1]["messages"][-4:]]
    assert all(text.startswith("[平台通知]") and "已確認並執行" in text for text in events)


def test_bad_calls_are_explained_to_the_assistant(client, project, ai):
    ai.replies = [
        [use("delete_everything"), use("propose_factors", factors=[{"name": "a", "low": 2, "high": 1}]),
         use("get_design", design_id="DSN-0001"), use("get_project", extra=1),
         use("propose_design", method="ccd", factor_names=["無"]), use("load_skill", name="../x")],
        "抱歉。",
    ]
    task = ask(client)
    assert {a["status"] for a in actions(task)} == {"error"} and task["pending"] == 0
    codes = [json.loads(r["content"])["code"] for r in results(ai.requests[1])]
    assert codes == ["DOE_NOT_FOUND", "DOE_INVALID_FACTOR_RANGE", "DOE_NOT_FOUND", "DOE_INVALID_INPUT",
                     "DOE_NOT_FOUND", "DOE_NOT_FOUND"]


def test_only_this_project(client, records, ai):  # noqa: F811
    other = ok(client.post("projects", json={"name": "別的"}), 201)["project_id"]
    ai.replies = [
        [use("get_design", design_id="DSN-0001"), use("get_analysis", analysis_id="ANL-0001"),
         use("propose_report", design_id="DSN-0001")],
        "找不到。",
    ]
    assert {a["status"] for a in actions(ask(client, project=other))} == {"error"}


def test_what_can_be_written():
    writing = {name for name, tool in TOOLS.items() if tool.carry_out}
    assert writing == {"propose_factors", "propose_constraint", "propose_design", "propose_analysis",
                       "propose_signal_analysis", "propose_optimization", "propose_report",
                       # Only what the person typed: see test_agent_confirmation.
                       "propose_confirmation", "propose_confirmation_values",
                       "propose_confirmation_mixes"}
    assert "exclude" not in TOOLS["propose_analysis"].model.model_fields


def test_reading_tools_store_nothing(client, engine, records, ai):  # noqa: F811
    def count():
        with Session(engine) as session:
            return [len(session.scalars(select(m.id)).all()) for m in (Design, ResponseValue)]

    before = count()
    ai.replies = [[use("preview_design", method="ccd"), use("propose_design", method="ccd")], "好。"]
    ask(client)
    assert count() == before


def test_reject_and_replace(client, project, ai):
    ai.replies = [
        [use("propose_factors", factors=FACTORS[:1])], "請確認。",
        [use("propose_factors", factors=FACTORS)], "已修改。", "了解。",
    ]
    task = say(client, ask(client), "加上爐石粉")
    old, new = actions(task)
    assert (old["status"], new["status"]) == ("replaced", "pending")
    url = f"agent/tasks/{task['task_id']}/actions/{old['action_id']}/confirm"
    fails(client.post(url), 409, "DOE_CONFLICT")
    task = decide(client, task, new, "reject")
    assert actions(task)[1]["status"] == "rejected" and len(ai.requests) == 4  # waits for the user
    assert ok(client.get(f"projects/{project}/factors")) == []
    say(client, task, "先不要")
    texts = [b["text"] for m in ai.requests[-1]["messages"][-2:] for b in m["content"]]
    assert "不採用" in texts[0] and texts[1] == "先不要"


def test_a_confirmed_proposal_can_still_fail(client, project, ai):
    ai.replies = [[use("propose_factors", factors=FACTORS)], "請確認。", "已有同名因子。"]
    task = ask(client)
    ok(client.post(f"projects/{project}/factors", json=FACTORS[0]), 201)
    task = decide(client, task, actions(task)[0])
    assert actions(task)[0]["status"] == "failed" and "同名" in actions(task)[0]["notes"][0]
    assert len(ok(client.get(f"projects/{project}/factors"))) == 1  # none of them, not some
    assert "執行失敗" in ai.requests[-1]["messages"][-1]["content"][0]["text"]


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        ((401, fake_ai.error("authentication_error", "bad")), "金鑰"),
        ((404, fake_ai.error("not_found_error", "bad")), "模型"),
        ((429, fake_ai.error("rate_limit_error", "bad")), "稍後"),
        ((400, fake_ai.error("invalid_request_error", "credit balance")), "credit balance"),
        ((529, fake_ai.error("overloaded_error", "bad")), "暫時無法使用"),
        ((200, fake_ai.message([use("propose_factors", factors=FACTORS)], 1, "max_tokens")), "過長"),
        ((200, fake_ai.message([fake_ai.text("x")], 1, "refusal")), "拒絕"),
    ],
)
def test_service_errors_can_be_retried(client, project, ai, reply, words):
    ai.replies = [reply, "這次可以了。"]
    task = ask(client)
    assert task["status"] == "failed" and words in task["error"]
    assert actions(task) == []  # nothing from an unfinished answer is used
    task = say(client, task, None)
    assert task["status"] == "idle" and task["error"] is None
    assert ai.requests[1]["messages"] == ai.requests[0]["messages"]
    url = f"agent/tasks/{task['task_id']}/messages"
    fails(client.post(url, json={}), 422, "DOE_INVALID_INPUT")


def test_another_model_taking_over(client, project, ai):
    blocks = [use("get_project"), fake_ai.text("前半"),
              {"type": "fallback", "from": {"model": "a"}, "to": {"model": "b"}}, use("get_project")]
    ai.replies = [blocks, "好。"]
    assert len(actions(ask(client))) == 1
    kinds = [b["type"] for b in ai.requests[1]["messages"][1]["content"]]
    assert kinds == ["text", "fallback", "tool_use"]


def test_limits(client, project, ai, monkeypatch):
    ai.replies = [[use("get_project")]] * 30
    task = ask(client)
    assert task["status"] == "failed" and "步驟" in task["error"] and len(ai.requests) == 20
    monkeypatch.setenv("AGENT_MONTHLY_TOKENS", "3000")
    url = f"agent/tasks/{task['task_id']}/messages"
    fails(client.post(url, json={"message": "繼續"}), 409, "DOE_CONFLICT")


def test_one_thing_at_a_time_and_restarts(client, engine, project, ai):
    ai.replies = [[use("propose_factors", factors=FACTORS)], "請確認。"]
    task = ask(client)
    with Session(engine) as session:
        session.get(AgentTask, 1).status = "running"
        session.commit()
    url = f"agent/tasks/{task['task_id']}"
    fails(client.post(f"{url}/messages", json={"message": "x"}), 409, "DOE_CONFLICT")
    fails(client.post(f"{url}/actions/ACT-0001/confirm"), 409, "DOE_CONFLICT")
    master_agent.recover_interrupted(engine)
    task = ok(client.get(url))
    assert task["status"] == "failed" and task["pending"] == 1


def test_who_may_go_on(people, records, ai):  # noqa: F811
    ai.replies = [[use("propose_factors", factors=FACTORS)], "請確認。"]
    task = ask(people["editor"])
    url = f"agent/tasks/{task['task_id']}"
    assert task["can_continue"] is True
    for name in ("owner", "viewer"):
        assert ok(people[name].get(url))["can_continue"] is False
        fails(people[name].post(f"{url}/actions/ACT-0001/confirm"), 403, "DOE_PERMISSION_DENIED")
        fails(people[name].post(f"{url}/messages", json={"message": "x"}), 403, "DOE_PERMISSION_DENIED")
    fails(people["outsider"].get(url), 404, "DOE_NOT_FOUND")
    # Losing the right to edit also stops a proposal made earlier.
    ok(people["owner"].put("projects/PRJ-0001/members", json={"username": "editor", "role": "viewer"}))
    fails(people["editor"].post(f"{url}/actions/ACT-0001/confirm"), 403, "DOE_PERMISSION_DENIED")


def test_messages_are_append_only(client, engine, project, ai):
    ai.replies = ["好。"]
    ask(client)
    with Session(engine) as session:
        session.scalars(select(AgentMessage)).first().source = "x"
        with pytest.raises(RuntimeError):
            session.commit()


def test_signal_analysis(client, project, ai):
    factors = [{"name": n, "levels": [1, 2, 3]} for n in "ab"]
    body = {"project_id": project, "method": "taguchi", "factors": factors, "design_options": {"replicates": 2}}
    design = ok(client.post("designs", json=body), 201)
    rows = [{"run_order": r["run_order"], "batch": f"B{r['run_order']}", "specimen": "1",
             "value": 40 + 3 * r["actual"]["a"] + 0.1 * r["run_order"]} for r in design["design_matrix"]]
    data = {"design_id": "DSN-0001", "response": "y", "unit": "MPa", "age_days": 28, "rows": rows}
    ok(client.post("responses/import", json=data), 201)
    ai.replies = [
        [use("propose_signal_analysis", design_id="DSN-0001", response="y", goal="larger")], "請確認。",
        [use("get_signal_analysis", signal_id="SNR-0001")], "完成。",
    ]
    task = ask(client)
    assert "望大" in actions(task)[0]["summary"]
    assert ok(client.get("signal-to-noise?design_id=DSN-0001")) == []
    task = decide(client, task, actions(task)[0])
    assert actions(task)[0]["result_id"] == "SNR-0001" and actions(task)[1]["status"] == "done"
    sent = json.loads(results(ai.requests[-1])[0]["content"])["result"]
    assert sent["replication"] == "batch" and sent["optimum"]


def test_finished_runs_are_entered_by_the_user(client, project, ai):
    runs = {"runs": [{"水膠比": 0.35, "爐石粉": 20}, {"水膠比": 0.5, "爐石粉": 60}]}
    ok(client.post(f"projects/{project}/factors", json=FACTORS[0]), 201)
    ok(client.post(f"projects/{project}/factors", json=FACTORS[1]), 201)
    ai.replies = [
        [use("preview_design", method="D00", design_options=runs),
         use("propose_design", method="recorded", design_options=runs)],
        "請在網頁登錄。",
    ]
    task = ask(client)
    assert [action["status"] for action in actions(task)] == ["error", "error"]
    assert ok(client.get(f"designs?project_id={project}")) == []
