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
