from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import json
import pytest
import requests
from sqlalchemy import text
from src import mcp
from src import services as s
from src.db import migrate
from src.recommend import gemini
from src.seed import seed

GROUP = dict(
    title="Граници",
    description="Учим граници на функции",
    course_id="math",
    is_open=True,
)


def future():
    return (datetime.now(timezone.utc) + timedelta(days=4)).isoformat()


def ac(name):
    return pytest.mark.parametrize("criterion", [name], ids=[name])


@ac("AC-1")
def test_register_login_logout_and_migration(criterion, app):
    client = app.test_client()
    data = {"email": " Student@Example.org ", "password": "test password with spaces "}
    uid = client.post("/api/auth/register", json=data).json["id"]
    assert client.get("/api/me").json["user"] == dict(
        id=uid, email="student@example.org"
    )
    assert client.post("/api/auth/register", json=data).status_code == 409
    engine = app.extensions["db"]
    migrate(engine)
    with engine.connect() as c:
        stored = c.execute(text("select password_hash from users")).scalar_one()
        assert stored != data["password"] and s.check_password_hash(
            stored, data["password"]
        )
    bearer = client.get_cookie("study_session").value
    assert client.post("/api/auth/logout", json={}).status_code == 200
    assert (
        client.get(
            "/api/groups", headers={"Authorization": "Bearer " + bearer}
        ).status_code
        == 401
    )
    assert client.post("/api/auth/login", json=data).json["id"] == uid
    assert (
        client.post("/api/auth/login", json=dict(data, password="wrong")).status_code
        == 401
    )
    for changes in [
        dict(email="bad"),
        dict(password="short"),
        dict(password=3),
        dict(email=" "),
    ]:
        assert client.post("/api/auth/register", json=data | changes).status_code == 400
    assert client.post("/api/auth/other", json={}).status_code == 404
    assert client.post("/api/groups", json=[]).status_code == 400
    assert client.post("/api/groups", data="x").status_code == 415
    assert (
        client.post(
            "/api/groups", json=GROUP, headers={"Origin": "https://elsewhere.invalid"}
        ).status_code
        == 403
    )
    assert client.get("/missing").status_code == 404
    assert client.get("/health").json["status"] == "ok"


@ac("AC-2")
def test_verified_google_and_explicit_link(criterion, app, people, monkeypatch):
    client = people[0]
    uid = client.get("/api/me").json["user"]["id"]
    provider = app.extensions["google_provider"]
    claims = {"email": "owner@example.org", "email_verified": True, "sub": "opaque-sub"}
    monkeypatch.setattr(
        provider, "authorize_access_token", lambda: {"userinfo": claims}
    )
    other = app.test_client()
    assert other.get("/auth/google/callback").location.endswith("auth=link")
    assert client.get("/auth/google/callback").location == "/"
    assert other.get("/auth/google/callback").location == "/"
    assert other.get("/api/me").json["user"]["id"] == uid
    claims.update(email="new@example.org", sub="new-sub", email_verified=False)
    assert other.get("/auth/google/callback").location.endswith("denied")
    claims["email_verified"] = True
    assert other.get("/auth/google/callback").location == "/"
    assert other.get("/api/me").json["user"]["email"] == "new@example.org"
    assert other.get("/auth/google").location.endswith("unavailable")
    app.config.update(GOOGLE_CLIENT_ID="test-id", GOOGLE_CLIENT_SECRET="test-only")
    monkeypatch.setattr(
        provider, "authorize_redirect", lambda callback: "Google redirect " + callback
    )
    assert b"/auth/google/callback" in client.get("/auth/google").data


@ac("AC-3")
def test_create_edit_validation_and_visibility(criterion, people):
    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]
    assert {course["id"] for course in member.get("/api/courses").json} == {
        "math",
        "web",
        "java",
        "vision",
    }
    assert member.get("/api/groups").json[0]["members"] == 1
    assert owner.get("/api/groups?mine=1").json[0]["joined"] == 1
    assert member.get("/api/groups?mine=1").json == []
    assert member.patch("/api/groups/" + gid, json=GROUP).status_code == 403
    for edit in [dict(title=""), dict(course_id="unknown"), dict(is_open="1")]:
        assert owner.patch("/api/groups/" + gid, json=GROUP | edit).status_code == 400
    assert (
        owner.patch(
            "/api/groups/" + gid, json=GROUP | dict(title="Ново име", is_open=False)
        ).status_code
        == 200
    )
    assert member.get("/api/groups").json == []
    assert owner.get("/api/groups").json[0]["title"] == "Ново име"


@ac("AC-4")
def test_membership_is_idempotent_and_requires_open_group(criterion, people):
    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]
    for _ in range(2):
        assert member.post(f"/api/groups/{gid}/join", json={}).status_code == 200
    assert owner.get("/api/groups").json[0]["members"] == 2
    owner.patch("/api/groups/" + gid, json=GROUP | dict(is_open=False))
    assert member.get("/api/groups?mine=1").json[0]["is_open"] == 0
    assert member.post(f"/api/groups/{gid}/join", json={}).status_code == 409


@ac("AC-5")
def test_meetings_visible_to_members_and_owner_only_writes(criterion, people):
    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]
    path = f"/api/groups/{gid}/sessions"
    data = dict(topic="Лимити", starts_at=future())
    for bad in ["yesterday", "2000-01-01T10:00:00+00:00", "2030-01-01T10:00"]:
        assert owner.post(path, json=data | dict(starts_at=bad)).status_code == 400
    assert member.post(path, json=data).status_code == 403
    assert owner.post(path, json=data).status_code == 201
    assert owner.post(path, json=data).status_code == 409
    assert member.get("/api/sessions").json == []
    member.post(f"/api/groups/{gid}/join", json={})
    assert member.get("/api/sessions").json[0]["topic"] == "Лимити"


@ac("AC-6")
def test_model_validates_and_rechecks_after_provider(criterion, app, people):
    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]

    def ask():
        return member.post("/api/recommendations", json={"goal": "граници"}).json

    def choose(goal, candidates):
        assert set(candidates[0]) == {"id", "title", "description", "course"}
        assert goal == "граници"
        return gid

    app.extensions["choose"] = choose
    assert ask()["group"]["id"] == gid and ask()["source"] == "model"

    def close(*_):
        owner.patch("/api/groups/" + gid, json=GROUP | dict(is_open=False))
        return gid

    app.extensions["choose"] = close
    assert ask() == {"group": None, "source": "fallback"}
    assert ask() == {"group": None, "source": "empty"}


@ac("AC-7")
def test_provider_failures_are_safe(criterion, app, people, monkeypatch):
    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]
    for fail in [
        requests.Timeout(),
        requests.HTTPError("429"),
        ValueError("bad json"),
        KeyError("candidates"),
    ]:
        app.extensions["choose"] = Mock(side_effect=fail)
        result = member.post("/api/recommendations", json={"goal": "граници"}).json
        assert result["source"] == "fallback" and result["group"]["id"] == gid
    app.extensions["choose"] = lambda *_: "invented"
    assert member.post(
        "/api/recommendations", json={"goal": "астрономия"}
    ).json == dict(group=None, source="fallback")
    app.extensions["choose"] = lambda *_: None
    assert member.post("/api/recommendations", json={"goal": "math"}).json == dict(
        group=None, source="model"
    )
    with pytest.raises(ValueError):
        gemini("", "test")("abc", [])
    response = Mock()
    response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": json.dumps({"id": gid})}]}}]
    }
    provider = Mock(return_value=response)
    monkeypatch.setattr(requests, "post", provider)
    assert gemini("fake", "test")("граници", []) == gid
    assert provider.call_args.kwargs["timeout"] == (2, 6)


@ac("AC-7")
@pytest.mark.parametrize("wait,expected_calls", [("1", 2), ("30", 1)])
def test_retry_temporary_unavailability(criterion, monkeypatch, wait, expected_calls):
    unavailable = requests.Response()
    unavailable.status_code = 503
    unavailable.headers["Retry-After"] = wait
    ok = Mock(status_code=200)
    ok.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"id":"g"}'}]}}]}
    provider = Mock(side_effect=[unavailable, ok])
    monkeypatch.setattr(requests, "post", provider)
    monkeypatch.setattr("src.recommend.time.sleep", lambda _: None)
    choose = gemini("fake", "test")
    if expected_calls == 2:
        assert choose("граници", [{"id": "g"}]) == "g"
    else:
        with pytest.raises(requests.HTTPError):
            choose("граници", [{"id": "g"}])
    assert provider.call_count == expected_calls


@ac("AC-8")
def test_mcp_tools_use_the_same_real_session(criterion, app, people, monkeypatch):
    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]

    def transport(method, url, headers, json, **_):
        client = app.test_client(use_cookies=False)
        response = client.open(
            "/api/" + url.split("/api/")[1], method=method, headers=headers, json=json
        )
        return Mock(status_code=response.status_code, json=lambda: response.json)

    monkeypatch.setenv("STUDY_SESSION_TOKEN", member.get_cookie("study_session").value)

    def call(name, **args):
        return mcp.call_tool(name, args, request=transport)

    assert call("my_groups") == [] and call("upcoming_sessions") == []
    assert call("recommend_group", goal="граници")["group"]["id"] == gid
    assert call("join_group", group_id=gid)["id"] == gid
    assert call("my_groups")[0]["id"] == gid
    with pytest.raises(ValueError, match="собственик"):
        call("schedule_session", group_id=gid, topic="Граници", starts_at=future())
    monkeypatch.setenv("STUDY_SESSION_TOKEN", owner.get_cookie("study_session").value)
    assert call("schedule_session", group_id=gid, topic="Сесия", starts_at=future())[
        "id"
    ]
    assert call("upcoming_sessions")[0]["topic"] == "Сесия"
    monkeypatch.delenv("STUDY_SESSION_TOKEN")
    with pytest.raises(ValueError):
        call("my_groups")


def test_protocol_and_seed(app):
    def msg(method, params=None):
        return mcp.handle(dict(jsonrpc="2.0", id=1, method=method, params=params or {}))

    assert len(msg("tools/list")["result"]["tools"]) == 7
    assert msg("initialize")["result"]["protocolVersion"] == "2025-11-25"
    assert msg("ping")["result"] == {}
    assert mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert mcp.handle([])["error"]["code"] == -32600
    assert msg("not-supported")["error"]["code"] == -32601
    assert msg("tools/call", {"name": "fake"})["error"]["code"] == -32602
    assert len(mcp.call_tool("list_lectures", {})) == 12
    assert mcp.call_tool("find_lecture", {"number": 5})["number"] == 5
    assert msg("tools/call", dict(name="find_lecture", arguments={"number": 99}))[
        "result"
    ]["isError"]
    assert msg("tools/call", dict(name="find_lecture", arguments={"number": "5"}))[
        "result"
    ]["isError"]
    assert "content" in msg("tools/call", {"name": "list_lectures"})["result"]
    with app.extensions["db"].begin() as c:
        seed(c)
        seed(c)
        assert len(s.groups(c, "catalogue")) == 3


def test_simultaneous_joins_create_one_membership(app, people):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    owner, member = people
    gid = owner.post("/api/groups", json=GROUP).json["id"]
    barrier = Barrier(2)
    token = member.get_cookie("study_session").value

    def attempt(_):
        client = app.test_client(use_cookies=False)
        barrier.wait(timeout=5)
        return client.post(
            f"/api/groups/{gid}/join",
            json={},
            headers={"Authorization": "Bearer " + token},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(attempt, range(2))) == [200, 200]
    assert owner.get("/api/groups").json[0]["members"] == 2
