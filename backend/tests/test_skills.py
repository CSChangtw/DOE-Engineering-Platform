"""Skills shipped with the platform must describe it as it is, and administrators can only
publish versions that do."""

import hashlib
import importlib
import json
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.agents import skills as registry
from app.agents.skill_checks import check, examples, listed_options, run_table
from app.agents.skills import next_version, shipped
from app.db.session import init_db, make_engine
from app.doe_engine.base import DesignRequest
from app.doe_engine.registry import ENGINES, RECORDED, generate_design, resolve_method
from app.models import AgentTask, Skill, SkillVersion
from tests.fake_ai import use
from tests.helpers import fails, ok
from tests.test_access import people, records  # noqa: F401  (fixtures)
from tests.test_agent import actions, ai, ask, results, say  # noqa: F401

DESIGN = {name: skill for name, skill in shipped().items() if skill.category == "doe-design"}
URL = "skills/S15"


def method_of(skill):
    return resolve_method(json.loads(examples(skill.text)[0][0])["method"])


# --- The files ---


def test_all_seventeen():
    assert sorted(skill.id for skill in shipped().values()) == [f"S{i:02}" for i in range(17)]
    for skill in shipped().values():
        assert skill.engine == "none" or importlib.import_module(skill.engine)
        assert len(skill.text) < 4000


@pytest.mark.parametrize("name", shipped())
def test_shipped_skills_pass_the_checks(name):
    skill = shipped()[name]
    assert check(skill.category, skill.engine, skill.description, skill.text) == ()


def test_text_never_changes_without_a_new_version():
    """Servers keep the text of a version they know. After an edit raise `version` in the
    SKILL.md and add the line this test prints to skill_versions.json; never change old lines."""
    known = json.loads((Path(__file__).parent / "skill_versions.json").read_text())
    for skill in shipped().values():
        digest = hashlib.sha256(f"{skill.description}\n{skill.text}".encode()).hexdigest()[:16]
        assert known[skill.name].get(skill.version) == digest, (
            f'{skill.name}: "{skill.version}": "{digest}"'
        )


def test_every_method_has_a_skill():
    assert {method_of(skill) for skill in DESIGN.values()} == set(ENGINES) - {RECORDED}
    text = shipped()["doe-method-selection"].text
    lines = re.findall(r"^- `(\w+)`（([\w-]+)）：", text, re.MULTILINE)
    assert {resolve_method(method) for method, _ in lines} == set(ENGINES) - {RECORDED}
    for method, name in lines:
        assert method_of(DESIGN[name]) == resolve_method(method)


def test_only_real_skills_are_mentioned():
    for skill in shipped().values():
        text = re.sub(r"```.*?```", "", skill.text, flags=re.DOTALL)
        assert set(re.findall(r"\b[a-z]+(?:-[a-z]+)+\b", text)) <= set(shipped()), skill.name


def test_numbers_quoted_in_the_text():
    five = [{"name": f"f{i}", "type": "continuous", "low": 1, "high": 2} for i in range(5)]
    design = generate_design("ccd", DesignRequest(five, {"fraction": 1}, random_seed=1))
    assert "`fraction` 1 時是 31 次" in DESIGN["ccd"].text and len(design.runs) == 31
    options = {"construction": "optimized", "runs": 12}
    design = generate_design("uniform", DesignRequest(five[:3], options, random_seed=1))
    # The platform calls a design a U table only when it is one.
    assert "U" not in str(design.metadata["uniformity"].get("table") or "")


# --- The checks ---


def test_checks_find_what_is_wrong():
    good = DESIGN["ccd"]

    def problems(text, description="說明"):
        return " ".join(check(good.category, good.engine, description, text))

    assert run_table(good.text) and "alpha" in listed_options(good.text)
    assert "範例 1 寫 20 次試驗，實際為 19 次" in problems(good.text.replace("共 19 次", "共 20 次"))
    assert "寫 3 個因子 18 次，實際為 19 次" in problems(good.text.replace("| 3 | 19 |", "| 3 | 18 |"))
    assert "不支援這個因子數" in problems(good.text.replace("| 3 | 19 |", "| 30 | 19 |"))
    assert "alpha_x 不存在" in problems(good.text.replace("- `alpha`", "- `alpha_x`"))
    assert "propose_nothing 不存在" in problems(good.text + "\n用 propose_nothing。")
    assert "不屬於" in problems(good.text.replace('"method": "ccd"', '"method": "bbd"'))
    assert "無法產生設計" in problems(good.text.replace('"alpha": "face"', '"alpha": "x"'))
    assert "格式錯誤" in problems(good.text.replace('{"method"', '{method'))
    assert "至少要有一個" in problems("# 沒有範例")
    assert "一行" in problems(good.text, "a\nb")


def test_next_version():
    versions = ["1.2.3", "1.10.0", "1.9.9"]
    assert [next_version(versions, c) for c in ("patch", "minor", "major")] == ["1.10.1", "1.11.0", "2.0.0"]


# --- Managing ---


def draft(client, text="# 本公司規定\n先試拌。", change="minor", url=URL, **extra):
    body = {"description": "公司的混凝土規定。", "text": text, "change": change, "note": "公司規定"}
    return ok(client.post(f"{url}/versions", json=body | extra), 201)


def test_publish_and_go_back(client):
    before = ok(client.get(URL))
    assert (before["version"], before["origin"], before["enabled"]) == ("1.0.0", "platform", True)
    row = draft(client)
    assert (row["version"], row["status"], row["current"]) == ("1.1.0", "draft", False)
    assert row["problems"] == [] and "+先試拌。" in row["diff"]
    assert ok(client.get(URL))["version"] == "1.0.0"  # a draft changes nothing

    url = f"{URL}/versions/{row['version_id']}"
    edit = {"description": "d", "text": "新內容", "change": "major", "note": ""}
    row = ok(client.put(url, json=edit))
    assert (row["version"], row["text"]) == ("2.0.0", "新內容")
    after = ok(client.post(f"{url}/publish"))
    assert (after["version"], after["origin"], after["description"]) == ("2.0.0", "custom", "d")
    # What was published stays as it was.
    fails(client.put(url, json=edit), 409, "DOE_CONFLICT")
    fails(client.delete(url), 409, "DOE_CONFLICT")
    fails(client.post(f"{url}/archive"), 409, "DOE_CONFLICT")

    first = f"{URL}/versions/{before['versions'][0]['version_id']}"
    assert ok(client.post(f"{first}/publish"))["version"] == "1.0.0"
    archived = ok(client.post(f"{url}/archive"))
    assert [v["status"] for v in archived["versions"]] == ["archived", "published"]

    gone = draft(client)
    assert gone["version"] == "2.1.0"
    assert client.delete(f"{URL}/versions/{gone['version_id']}").status_code == 204
    assert len(ok(client.get(URL))["versions"]) == 2

    log = [(line["operation"], line["details"]["name"]) for line in ok(client.get("audit"))
           if line["object_type"] == "skill_versions"]
    assert log == [
        ("delete", "concrete-materials 2.1.0（自訂）"), ("create", "concrete-materials 2.1.0（自訂）"),
        ("skill_archive", "concrete-materials 2.0.0（自訂）"),
        ("skill_publish", "concrete-materials 1.0.0"),
        ("skill_publish", "concrete-materials 2.0.0（自訂）"),
        ("update", "concrete-materials 2.0.0（自訂）"), ("create", "concrete-materials 1.1.0（自訂）"),
    ]


def test_a_wrong_version_cannot_be_published(client):
    row = draft(client, DESIGN["ccd"].text.replace("共 19 次", "共 20 次"), url="skills/S11")
    assert len(row["problems"]) == 1
    url = f"skills/S11/versions/{row['version_id']}"
    error = fails(client.post(f"{url}/publish"), 422, "DOE_SKILL_VERSION_ERROR")
    assert "實際為 19 次" in error["details"]["problems"][0]
    assert ok(client.get("skills/S11"))["origin"] == "platform"
    fails(client.get(f"{URL}/versions/{row['version_id']}"), 404, "DOE_NOT_FOUND")  # another skill's
    fails(client.get("skills/S99"), 404, "DOE_NOT_FOUND")


def test_who_may_manage(client, people):  # noqa: F811
    row = draft(client)
    version = f"{URL}/versions/{row['version_id']}"
    body = {"description": "d", "text": "t", "change": "patch"}
    person = people["owner"]
    assert len(ok(person.get("skills"))) == 17
    assert len(ok(person.get(URL))["versions"]) == 1  # not the draft
    fails(person.get(version), 404, "DOE_NOT_FOUND")
    ok(person.get(f"{URL}/versions/{ok(person.get(URL))['versions'][0]['version_id']}"))
    for response in (
        person.patch(URL, json={"enabled": False}), person.post(f"{URL}/versions", json=body),
        person.put(version, json=body), person.delete(version), person.post(f"{version}/publish"),
        person.post(f"{version}/archive"),
    ):
        fails(response, 403, "DOE_PERMISSION_DENIED")


def test_published_text_is_final_in_the_database(engine):
    with Session(engine) as session:
        session.get(SkillVersion, 1).text = "x"
        with pytest.raises(RuntimeError):
            session.commit()
        session.rollback()
        session.delete(session.get(SkillVersion, 1))
        with pytest.raises(RuntimeError):
            session.commit()


# --- In conversations ---


def load(ai, *names):  # noqa: F811
    ai.replies = [[use("load_skill", name=name) for name in names], "好。"]


def test_conversations_keep_their_versions(client, project, ai):  # noqa: F811
    load(ai, "concrete-materials")
    task = ask(client)
    row = draft(client)
    ok(client.post(f"{URL}/versions/{row['version_id']}/publish"))

    load(ai, "concrete-materials")
    task = say(client, task, "再看一次")
    assert actions(task)[-1]["summary"] == "載入 Skill concrete-materials 1.0.0"
    assert ai.requests[-1]["system"] == ai.requests[0]["system"]

    load(ai, "concrete-materials")
    task = ask(client)
    assert actions(task)[0]["summary"] == "載入 Skill concrete-materials 1.1.0（自訂）"
    assert "公司的混凝土規定。" in ai.requests[-1]["system"]
    assert "先試拌。" in results(ai.requests[-1])[0]["content"]


def test_turning_off(client, project, ai):  # noqa: F811
    load(ai, "taguchi")
    task = ask(client)
    assert ok(client.patch("skills/S04", json={"enabled": False}))["enabled"] is False
    load(ai, "taguchi", "ccd")
    found = actions(say(client, task, "再看一次"))[-2:]
    assert found[0]["status"] == "error" and "停用" in found[0]["notes"][0]
    assert found[1]["status"] == "done"
    load(ai, "taguchi")
    assert actions(ask(client))[0]["status"] == "error"
    assert "`taguchi`：" not in ai.requests[-1]["system"] and "`ccd`：" in ai.requests[-1]["system"]
    assert ok(client.patch("skills/S04", json={"enabled": True}))["enabled"] is True


def test_a_version_the_platform_has_outgrown(client, engine, project, ai):  # noqa: F811
    row = draft(client)
    ok(client.post(f"{URL}/versions/{row['version_id']}/publish"))
    with Session(engine) as session:  # as if a tool had been removed since
        session.execute(SkillVersion.__table__.update().where(SkillVersion.__table__.c.origin == "custom")
                        .values(text="用 propose_magic。"))
        session.commit()
    load(ai, "concrete-materials")
    assert "不相容" in actions(ask(client))[0]["notes"][0]
    assert json.loads(results(ai.requests[-1])[0]["content"])["code"] == "DOE_SKILL_VERSION_ERROR"


def test_conversations_from_before_versions(client, engine, project, ai):  # noqa: F811
    ai.replies = ["好。"]
    task = ask(client)
    with Session(engine) as session:
        session.execute(AgentTask.__table__.update().values(skills=None))
        session.commit()
    load(ai, "ccd")
    assert actions(say(client, task, "再看一次"))[-1]["status"] == "done"


# --- New releases ---


def release(monkeypatch, version, text="新版內容"):
    old = registry.shipped()["concrete-materials"]
    new = registry.ShippedSkill(old.id, old.name, version, old.category, old.engine, old.description, text)
    monkeypatch.setattr(registry, "shipped", lambda: {old.name: new})


def test_a_release_is_used_unless_an_administrator_chose(client, engine, monkeypatch):
    registry.register(engine)  # again: nothing new
    assert len(ok(client.get(URL))["versions"]) == 1
    release(monkeypatch, "1.1.0")
    registry.register(engine)
    assert ok(client.get(URL))["version"] == "1.1.0"

    row = draft(client)
    ok(client.post(f"{URL}/versions/{row['version_id']}/publish"))
    assert row["version"] == "1.2.0"
    release(monkeypatch, "1.2.0")  # the same number, but the platform's own
    registry.register(engine)
    skill = ok(client.get(URL))
    assert (skill["version"], skill["origin"], skill["newer"]) == ("1.2.0", "custom", "1.2.0")
    ok(client.post(f"{URL}/versions/{skill['versions'][0]['version_id']}/publish"))
    assert ok(client.get(URL))["newer"] is None

    # An older version chosen on purpose stays.
    ok(client.post(f"{URL}/versions/{skill['versions'][-1]['version_id']}/publish"))
    release(monkeypatch, "1.3.0")
    registry.register(engine)
    skill = ok(client.get(URL))
    assert (skill["version"], skill["newer"]) == ("1.0.0", "1.3.0")


def test_databases_from_before_versions(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    init_db(engine)
    with engine.begin() as connection:
        for table in ("skill_versions", "skills"):
            connection.exec_driver_sql(f"DROP TABLE {table}")
        connection.exec_driver_sql("ALTER TABLE agent_tasks DROP COLUMN skills")
    init_db(engine)
    registry.register(engine)
    with Session(engine) as session:
        assert session.query(Skill).count() == 17 and session.query(AgentTask).count() == 0
