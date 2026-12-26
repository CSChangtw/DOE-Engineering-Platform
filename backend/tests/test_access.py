import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app import cli
from app.agents import master_agent
from app.db.base import utc_now
from app.db.session import init_db
from app.main import app
from app.models import AuditLog, AuthToken, ResponseValue, User
from app.services import accounts
from tests.conftest import PASSWORD
from tests.helpers import fails, ok

NEW_PASSWORD = "another good one 7"
PUBLIC = {
    "/health", "/capabilities", "/doe/methods", "/doe/catalog", "/auth/status", "/auth/token", "/auth/session",
}
WEB = {"X-Requested-With": "doe-web"}


def sign_in(client, username, password=PASSWORD):
    """A new client with its own bearer token."""
    body = {"username": username, "password": password}
    other = TestClient(app, base_url="http://test/api/v1/", raise_server_exceptions=False)
    token = ok(client.post("auth/token", json=body))["access_token"]
    other.headers["Authorization"] = f"Bearer {token}"
    return other


@pytest.fixture
def people(client, engine, project):
    """Signed-in clients: a member of each role, and someone outside the project."""
    result = {}
    for role in ("owner", "editor", "viewer", "outsider"):
        body = {"username": role, "display_name": f"{role} 先生女士", "password": PASSWORD}
        ok(client.post("users", json=body), 201)
        if role != "outsider":
            member = {"username": role, "role": role}
            ok(client.put(f"projects/{project}/members", json=member))
    with Session(engine) as session:
        session.execute(update(User).values(must_change_password=False))
        session.commit()
    for role in ("owner", "editor", "viewer", "outsider"):
        result[role] = sign_in(client, role)
    return result


@pytest.fixture
def records(client, project, monkeypatch):
    """One of everything, each with ID number 1."""
    for name in "ab":
        ok(client.post(f"projects/{project}/factors", json={"name": name, "low": 0, "high": 1}), 201)
    design = {"project_id": project, "method": "ccd"}
    runs = ok(client.post("designs", json=design), 201)["design_matrix"]
    rows = [
        {"run_order": r["run_order"], "batch": "B1", "specimen": "S1",
         "value": 50 + 3 * r["coded"]["a"] - 5 * r["coded"]["b"] ** 2 + (i * 5 % 7) * 0.1}
        for i, r in enumerate(runs)
    ]
    values = {"design_id": "DSN-0001", "response": "y", "rows": rows}
    ok(client.post("responses/import", json=values), 201)
    analysis = {"design_id": "DSN-0001", "response": "y"}
    ok(client.post("analysis", json=analysis), 201)
    goal = {"analysis_id": "ANL-0001", "goal": "maximize", "low": 0, "high": 99}
    optimization = {"design_id": "DSN-0001", "criteria": [goal]}
    ok(client.post("optimization", json=optimization), 201)
    ok(client.post("confirmations", json={"optimization_id": "OPT-0001"}), 201)
    measured = {"analysis_id": "ANL-0001",
                "rows": [{"batch": "B1", "specimen": "S1", "value": 50}]}
    ok(client.post("confirmations/CNF-0001/values", json=measured), 201)
    second = ok(client.post("designs", json=design | {"method": "full_factorial"}), 201)
    rows = [{"run_order": r["run_order"], "batch": "B1", "specimen": "S1", "value": 9 + i}
            for i, r in enumerate(second["design_matrix"])]
    values2 = {"design_id": "DSN-0002", "response": "y", "rows": rows}
    ok(client.post("responses/import", json=values2), 201)
    signal = {"design_id": "DSN-0002", "response": "y", "goal": "larger"}
    ok(client.post("signal-to-noise", json=signal), 201)
    limit = {"terms": {"a": 1, "b": 1}, "high": 5}
    ok(client.post("projects/PRJ-0001/constraints", json=limit), 201)
    report = {"design_id": "DSN-0001"}
    ok(client.post("reports", json=report), 201)
    # Nothing is sent to the AI service.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("AGENT_MODEL", "test")
    monkeypatch.setattr(master_agent, "start", lambda session, task: None)
    question = {"project_id": "PRJ-0001", "message": "?"}
    ok(client.post("agent/tasks", json=question), 202)
    mix = {"actual": {"a": 0.5, "b": 0.5}, "batch": "B9"}
    fix = {"value": 1, "reason": "r"}
    # Valid bodies, so a refusal can only come from the access check.
    return {
        ("POST", "/signal-to-noise"): signal,
        ("POST", "/projects/{project_id}/factors"): {"name": "z", "low": 0, "high": 1},
        ("DELETE", "/projects/{project_id}/factors/{factor_id}"): None,
        ("POST", "/projects/{project_id}/constraints"): {"terms": {"a": 1, "b": 2}, "high": 2},
        ("DELETE", "/projects/{project_id}/constraints/{constraint_id}"): None,
        ("POST", "/doe/recommend"): {"project_id": "PRJ-0001", "purpose": "prediction"},
        ("POST", "/designs/preview"): design,
        ("POST", "/designs"): design,
        ("POST", "/experiments"): {"design_id": "DSN-0001", "run_order": 1},
        ("POST", "/responses/import"): values | {"response": "z"},
        ("POST", "/responses/{response_id}/corrections"): fix,
        ("POST", "/mixes/import"): {"design_id": "DSN-0001", "rows": [mix | {"run_order": 1}]},
        ("POST", "/analysis"): analysis,
        ("POST", "/analysis/{analysis_id}/surface"): {"x": "a", "y": "b"},
        ("POST", "/optimization"): optimization,
        ("POST", "/optimization/{optimization_id}/evaluate"): {"settings": {"a": 0.5, "b": 0.5}},
        ("POST", "/confirmations"): {"optimization_id": "OPT-0001"},
        ("POST", "/confirmations/{confirmation_id}/mixes"): {"rows": [mix]},
        ("POST", "/confirmations/{confirmation_id}/values"): measured,
        ("POST", "/confirmations/values/{value_id}/corrections"): fix,
        ("POST", "/reports"): report,
        ("POST", "/agent/tasks"): question,
        ("POST", "/agent/tasks/{task_id}/messages"): {"message": "?"},
        ("PUT", "/projects/{project_id}/members"): {"username": "viewer", "role": "viewer"},
        ("DELETE", "/projects/{project_id}/members/{user_id}"): None,
    }


IDS = {
    "project_id": "PRJ-0001", "factor_id": "FAC-0001", "constraint_id": "LIM-0001",
    "design_id": "DSN-0001",
    "response_id": "RSP-0001", "analysis_id": "ANL-0001", "optimization_id": "OPT-0001",
    "signal_id": "SNR-0001", "confirmation_id": "CNF-0001", "value_id": "CVL-0001", "report_id": "RPT-0001", "format": "pdf", "user_id": "USR-0004",
    "skill_id": "S15", "version_id": "SKV-0001", "task_id": "AGT-0001", "action_id": "ACT-0001",
}
# Collections without a project in the path take it as a query parameter.
QUERY = {"/designs": "project_id=PRJ-0001", "/agent/tasks": "project_id=PRJ-0001"} | dict.fromkeys(
    ("/experiments", "/responses", "/mixes", "/analysis", "/optimization", "/confirmations",
     "/reports", "/signal-to-noise"),
    "design_id=DSN-0001",
)


def routes():
    """Every endpoint of the API, however FastAPI nests its routers."""
    found = set()
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/v1"):
            found |= {(method.upper(), path.removeprefix("/api/v1")) for method in methods}
    return sorted(found)


def call(client, method, path, body=None):
    url = path.lstrip("/").format(**IDS)
    if method == "GET" and path in QUERY:
        url += "?" + QUERY[path]
    return client.request(method, url, json=body)


PROJECT_ROUTES = [
    (method, path)
    for method, path in routes()
    if path not in PUBLIC
    and not path.startswith(("/auth", "/users", "/audit", "/system", "/skills"))
    and path not in ("/projects", "/agent/status")
]
READS = {"/doe/recommend", "/designs/preview", "/designs/{design_id}/validate", "/analysis/{analysis_id}/surface",
         "/designs/{design_id}/worksheet/read", "/optimization/{optimization_id}/evaluate"}


def test_the_route_list_is_complete():
    assert len(routes()) >= 45 and len(PROJECT_ROUTES) >= 30


def test_everything_needs_a_sign_in(anonymous):
    for method, path in routes():
        if path in PUBLIC and (method, path) != ("DELETE", "/auth/session"):
            continue
        response = call(anonymous, method, path, {})
        assert response.status_code == 401, (method, path, response.text)
        assert response.json()["error"]["code"] == "DOE_AUTH_REQUIRED"


def test_outsiders_cannot_tell_that_records_exist(people, records):
    for method, path in PROJECT_ROUTES:
        response = call(people["outsider"], method, path, records.get((method, path)))
        assert response.status_code == 404, (method, path, response.text)
        assert response.json()["error"]["message"] == "找不到指定的資料。"
    assert ok(people["outsider"].get("projects")) == []


def test_viewers_can_read_but_not_write(people, records):
    owner_only = {"/projects/{project_id}/audit"}
    for method, path in PROJECT_ROUTES:
        response = call(people["viewer"], method, path, records.get((method, path)))
        if (method == "GET" and path not in owner_only) or path in READS:
            # Reading a form needs a real file; reaching that check is enough here.
            expected = 422 if path.endswith("worksheet/read") else 200
        else:
            expected = 403
        assert response.status_code == expected, (method, path, response.text)


def test_editors_write_but_do_not_manage(people, records):
    editor = people["editor"]
    for method, path in PROJECT_ROUTES:
        response = call(editor, method, path, records.get((method, path)))
        manage = path.endswith("/audit") or ("/members" in path and method != "GET")
        manage |= path.startswith("/agent/tasks/") and method != "GET"  # someone else's
        assert (response.status_code == 403) == manage, (method, path, response.text)
        assert response.status_code < 500
    assert ok(editor.get("projects"))[0]["role"] == "editor"
    assert ok(editor.get("designs/DSN-0001"))["role"] == "editor"


def test_owners_manage_members(people, project):
    owner, url = people["owner"], f"projects/{project}/members"
    members = ok(owner.put(url, json={"username": "OUTSIDER", "role": "viewer"}))
    assert {m["username"]: m["role"] for m in members} == {
        "admin": "owner", "owner": "owner", "editor": "editor", "viewer": "viewer",
        "outsider": "viewer",
    }
    ok(people["outsider"].get(f"projects/{project}"))
    ok(owner.delete(f"{url}/USR-0005"))
    fails(people["outsider"].get(f"projects/{project}"), 404, "DOE_NOT_FOUND")
    fails(owner.delete(f"{url}/USR-0005"), 404, "DOE_NOT_FOUND")
    fails(owner.put(url, json={"username": "nobody", "role": "viewer"}), 404, "DOE_NOT_FOUND")
    fails(owner.put(url, json={"username": "viewer", "role": "admin"}), 422, "DOE_INVALID_INPUT")
    # The last owner stays.
    ok(owner.delete(f"{url}/USR-0001"))
    fails(owner.delete(f"{url}/USR-0002"), 422, "DOE_INVALID_INPUT")
    fails(owner.put(url, json={"username": "owner", "role": "editor"}), 422, "DOE_INVALID_INPUT")


def test_a_factor_is_only_reachable_through_its_own_project(people, records):
    outsider = people["outsider"]
    ok(outsider.post("projects", json={"name": "自己的"}), 201)
    fails(outsider.delete("projects/PRJ-0002/factors/FAC-0001"), 404, "DOE_NOT_FOUND")


def test_only_administrators_manage_accounts(client, people):
    for person in people.values():
        body = {"username": "x1", "display_name": "x", "password": NEW_PASSWORD}
        for response in (
            person.get("users"), person.get("audit"), person.get("system/backup"), person.post("users", json=body),
            person.patch("users/USR-0003", json={"role": "admin"}),
            person.patch("skills/S15", json={"enabled": False}),
        ):
            fails(response, 403, "DOE_PERMISSION_DENIED")
    assert len(ok(client.get("users"))) == 5
    assert "password" not in client.get("users").text.replace("must_change_password", "")


# --- Signing in ---


def test_browser_session(client, project):
    with TestClient(app, base_url="http://test/api/v1/") as web:
        user = web.post("auth/session", json={"username": " Admin ", "password": PASSWORD})
        cookie = user.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        assert ok(user)["username"] == "admin" and web.cookies["doe_session"] not in user.text
        assert ok(web.get("auth/me"))["display_name"] == "管理員"
        # Another site can make the browser send the cookie, but not this header.
        fails(web.post("projects", json={"name": "偽造"}), 403, "DOE_PERMISSION_DENIED")
        ok(web.post("projects", json={"name": "真的"}, headers=WEB), 201)
        stolen = web.cookies["doe_session"]
        assert web.delete("auth/session", headers=WEB).status_code == 204
        fails(web.get("auth/me"), 401, "DOE_AUTH_REQUIRED")
        web.cookies.set("doe_session", stolen)
        fails(web.get("auth/me"), 401, "DOE_AUTH_REQUIRED")


def test_wrong_credentials_are_throttled(anonymous, client):
    def attempt(username, password="wrong password"):
        return client.post("auth/token", json={"username": username, "password": password})

    messages = {attempt(name).json()["error"]["message"] for name in ("admin", "nobody")}
    assert messages == {"帳號或密碼不正確。"}
    for _ in range(4):
        fails(attempt("ADMIN"), 401, "DOE_AUTH_REQUIRED")
    blocked = attempt("admin", PASSWORD)
    fails(blocked, 429, "DOE_RATE_LIMITED")
    assert 0 < int(blocked.headers["retry-after"]) <= 301
    fails(attempt("nobody"), 401, "DOE_AUTH_REQUIRED")


def test_expired_and_revoked_tokens(client, engine, people):
    with Session(engine) as session:
        session.execute(
            update(AuthToken).where(AuthToken.user_id == 2)
            .values(expires_at=utc_now() - timedelta(seconds=1))
        )
        session.commit()
    fails(people["owner"].get("projects"), 401, "DOE_AUTH_REQUIRED")
    ok(client.patch("users/USR-0003", json={"active": False}))
    fails(people["editor"].get("projects"), 401, "DOE_AUTH_REQUIRED")
    body = {"username": "editor", "password": PASSWORD}
    fails(client.post("auth/token", json=body), 401, "DOE_AUTH_REQUIRED")
    client.headers["Authorization"] = "Bearer nonsense"
    fails(client.get("projects"), 401, "DOE_AUTH_REQUIRED")


def test_tokens_and_passwords_are_not_stored(client, engine):
    token = client.headers["Authorization"].removeprefix("Bearer ")
    with Session(engine) as session:
        assert session.scalar(select(AuthToken.token_hash)) != token
        assert PASSWORD not in session.scalar(select(User.password_hash))


def test_initial_password_must_be_changed(client, project):
    body = {"username": "new.user", "display_name": "新人", "password": PASSWORD}
    ok(client.post("users", json=body), 201)
    fails(client.post("users", json=body), 409, "DOE_CONFLICT")
    person, elsewhere = sign_in(client, "new.user"), sign_in(client, "new.user")
    error = fails(person.get("projects"), 403, "DOE_PERMISSION_DENIED")
    assert error["details"]["must_change_password"]
    assert ok(person.get("auth/me"))["must_change_password"]

    def change(current, new):
        body = {"current_password": current, "new_password": new}
        return person.post("auth/password", json=body)

    for current, new in (
        ("wrong", NEW_PASSWORD), (PASSWORD, PASSWORD), (PASSWORD, "short"),
        (PASSWORD, "new.user12345"), (PASSWORD, "aaaaaaaaaaaaaa"),
    ):
        fails(change(current, new), 422, "DOE_INVALID_INPUT")
    ok(change(PASSWORD, NEW_PASSWORD))
    assert ok(person.get("projects")) == []
    fails(elsewhere.get("auth/me"), 401, "DOE_AUTH_REQUIRED")
    sign_in(client, "new.user", NEW_PASSWORD)


def test_administrators_cannot_lock_themselves_out(client):
    for body in ({"active": False}, {"role": "member"}, {"password": NEW_PASSWORD}):
        fails(client.patch("users/USR-0001", json=body), 422, "DOE_INVALID_INPUT")
    ok(client.patch("users/USR-0001", json={"display_name": "王主任"}))
    fails(client.patch("users/USR-0099", json={}), 404, "DOE_NOT_FOUND")


# --- Who did what ---


def test_records_show_their_author(client, people, records):
    fix = {"value": 40, "reason": "讀錯"}
    ok(people["editor"].post("responses/RSP-0001/corrections", json=fix), 201)
    rows = ok(client.get("responses?design_id=DSN-0001&include_superseded=true"))
    assert [r["created_by"] for r in rows if r["run_order"] == 1] == ["管理員", "editor 先生女士"]
    for path in ("designs?project_id=PRJ-0001", "analysis?design_id=DSN-0001",
                 "optimization?design_id=DSN-0001", "confirmations?design_id=DSN-0001"):
        assert ok(client.get(path))[0]["created_by"] == "管理員"


def test_audit_trail(client, people, records):
    editor, owner = people["editor"], people["owner"]
    ok(editor.post("responses/RSP-0001/corrections", json={"value": 40, "reason": "讀錯"}), 201)
    assert editor.delete("projects/PRJ-0001/factors/FAC-0002").status_code == 204
    fails(client.post("auth/token", json={"username": "viewer", "password": "x"}), 401,
          "DOE_AUTH_REQUIRED")
    log = ok(owner.get("projects/PRJ-0001/audit?limit=200"))
    assert (log[0]["operation"], log[0]["object_type"], log[0]["first"], log[0]["user"]) == (
        "delete", "factors", "FAC-0002", "editor 先生女士",
    )
    assert log[0]["details"] == {"name": "b"}
    # Newest first: the first import is the last one listed.
    imported = [r for r in log if r["object_type"] == "responses" and r["count"] > 1][-1]
    assert (imported["first"], imported["last"], imported["count"]) == ("RSP-0001", "RSP-0013", 13)
    assert all(row["project_id"] == "PRJ-0001" for row in log)
    assert {"projects", "project_members", "designs", "analyses", "optimization_results",
            "confirmations", "confirmation_values", "reports"} <= {row["object_type"] for row in log}
    assert not any(row["operation"] == "update" for row in log)

    ok(client.patch("users/USR-0003", json={"password": NEW_PASSWORD, "role": "admin"}))
    everything = ok(client.get("audit?limit=200"))
    assert everything[0]["details"] == {
        "password_hash": "（已變更）", "role": "admin", "must_change_password": True,
    }
    assert {"login", "login_failed"} <= {row["operation"] for row in everything}


def test_audit_rolls_back_with_the_data(client, engine, people, records):
    with Session(engine) as session:
        before = session.query(AuditLog).count()
    body = {"name": "a", "low": 0, "high": 1}
    fails(client.post("projects/PRJ-0001/factors", json=body), 409, "DOE_CONFLICT")
    with Session(engine) as session:
        assert session.query(AuditLog).count() == before
        with pytest.raises(RuntimeError):
            session.delete(session.get(AuditLog, 1))
            session.commit()


# --- Setup and upgrade ---


def test_first_administrator_from_the_command_line(anonymous, engine, monkeypatch):
    assert ok(anonymous.get("auth/status")) == {"setup_required": True}

    def run(command, *lines):
        monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))
        return cli.run(command, engine)

    with pytest.raises(accounts.DOEError):
        run("create-admin", "Boss", "主任", "short")
    run("create-admin", "Boss", "主任", PASSWORD)
    assert ok(anonymous.get("auth/status")) == {"setup_required": False}
    boss = sign_in(anonymous, "boss")
    assert ok(boss.get("users"))[0]["role"] == "admin"
    with pytest.raises(accounts.DOEError):
        run("create-admin", "boss", "x", PASSWORD)
    run("reset-password", "boss", NEW_PASSWORD)
    fails(boss.get("users"), 401, "DOE_AUTH_REQUIRED")
    sign_in(anonymous, "boss", NEW_PASSWORD)


def test_older_database_gains_the_author_column(engine):
    old = ResponseValue.__table__
    with engine.begin() as connection:
        connection.execute(text(f"DROP TABLE {old.name}"))
        connection.execute(text(
            "CREATE TABLE responses (id INTEGER PRIMARY KEY, specimen_id INTEGER NOT NULL, "
            "name VARCHAR(100) NOT NULL, age_days FLOAT NOT NULL, unit VARCHAR(40), "
            "value FLOAT NOT NULL, version INTEGER NOT NULL, correction_reason TEXT, "
            "created_at TIMESTAMP NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO responses VALUES (1, 1, 'y', 28, NULL, 42.5, 1, NULL, "
            "'2026-12-25 00:00:00')"
        ))
    init_db(engine)
    init_db(engine)
    with Session(engine) as session:
        row = session.get(ResponseValue, 1)
        assert (row.value, row.author) == (42.5, None)
