"""Regression cases found while preparing for deployment."""
import pytest
from unittest.mock import Mock
from src import mcp
from src.web import create_app


def test_ac7_testing_ignores_provider_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-environment-value")
    request = Mock(side_effect=AssertionError("tests must never call a paid model"))
    monkeypatch.setattr("src.recommend.requests.post", request)
    app = create_app({
        "TESTING": True,
        "DATABASE_URL": "sqlite:///" + str(tmp_path / "offline"),
        "SECRET_KEY": "test-key",
    })
    with pytest.raises(ValueError, match="missing key"):
        app.extensions["choose"]("math", [])
    request.assert_not_called()


def test_ac8_mcp_refuses_cleartext_remote_token(monkeypatch):
    monkeypatch.setenv("STUDY_SESSION_TOKEN", "dummy-session")
    monkeypatch.setenv("STUDY_API_URL", "http://example.org")
    request = Mock(side_effect=AssertionError("no token on plaintext remote connections"))
    with pytest.raises(ValueError, match="HTTPS"):
        mcp.call_tool("my_groups", {}, request=request)
    request.assert_not_called()


def test_ac7_refuse_wrong_provider_response_type(people, app):
    owner, student = people
    owner.post("/api/groups", json=dict(title="Math", course_id="math", description="Math"))
    app.extensions["choose"] = lambda *_: {"id": None}
    result = student.post("/api/recommendations", json={"goal": "Math"})
    assert result.json["source"] == "fallback"
    assert result.json["group"]["title"] == "Math"


def test_render_origin_and_secure_session(monkeypatch, tmp_path):
    origin = "https://study.example.org"
    monkeypatch.setenv("RENDER_EXTERNAL_URL", origin + "/")
    monkeypatch.delenv("PUBLIC_ORIGIN", raising=False)
    app = create_app({
        "TESTING": True,
        "DATABASE_URL": "sqlite:///" + str(tmp_path / "render"),
        "SECRET_KEY": "test-key",
    })
    client = app.test_client()
    fields = {"email": "demo@example.org", "password": "unshared-test-password"}
    path = "/api/auth/register"
    assert client.post(path, headers={"Origin": "https://other.example.org"}, json=fields).status_code == 403
    response = client.post(path, headers={"Origin": origin}, json=fields)
    assert response.status_code == 200
    assert "Secure" in response.headers["Set-Cookie"]
    assert app.config["PUBLIC_ORIGIN"] == origin


def test_google_credentials_with_pasted_line_endings(monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client.apps.googleusercontent.com\n")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret\r\n")
    app = create_app({
        "TESTING": True,
        "DATABASE_URL": "sqlite:///" + str(tmp_path / "oauth"),
        "SECRET_KEY": "test-key",
    })
    google = app.extensions["google_provider"]
    assert google.client_id == "client.apps.googleusercontent.com"
    assert google.client_secret == "test-secret"
