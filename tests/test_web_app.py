"""Tests for the Flask backend-for-frontend, with the remote API mocked."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web_app"))
import app as webapp


@pytest.fixture
def client():
    webapp.app.config.update(TESTING=True, SECRET_KEY="test")
    return webapp.app.test_client()


def api_response(status: int, body: dict) -> MagicMock:
    resp = MagicMock(status_code=status)
    resp.json.return_value = body
    return resp


def login_session(client, role: str = "admin") -> None:
    with client.session_transaction() as s:
        s[webapp.TOKEN_SESSION_KEY] = "jwt"
        s[webapp.USER_SESSION_KEY] = {"role": role}


def test_protected_page_redirects_to_login(client):
    r = client.get("/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_login_rejects_external_next_url(client, monkeypatch):
    monkeypatch.setattr(
        webapp.requests, "post", lambda *a, **k: api_response(200, {"token": "t", "user": {}})
    )
    r = client.post("/login?next=https://evil.example", data={"username": "u", "password": "p"})
    assert r.status_code == 302 and r.headers["Location"] == "/"


def test_login_follows_safe_next_url(client, monkeypatch):
    monkeypatch.setattr(
        webapp.requests, "post", lambda *a, **k: api_response(200, {"token": "t", "user": {}})
    )
    r = client.post("/login?next=/admin", data={"username": "u", "password": "p"})
    assert r.headers["Location"] == "/admin"


def test_login_reports_unreachable_api(client, monkeypatch):
    def boom(*a, **k):
        raise requests.exceptions.ConnectionError("down")

    monkeypatch.setattr(webapp.requests, "post", boom)
    r = client.post("/login", data={"username": "u", "password": "p"})
    assert r.status_code == 503


def test_admin_page_forbidden_for_non_admin(client):
    login_session(client, role="readonly")
    assert client.get("/admin").status_code == 403


def test_proxy_forwards_json_and_jwt(client, monkeypatch):
    login_session(client)
    calls = {}

    def fake_request(method, url, **kwargs):
        calls.update(method=method, url=url, headers=kwargs["headers"], timeout=kwargs["timeout"])
        return api_response(200, {"items": [1, 2]})

    monkeypatch.setattr(webapp.requests, "request", fake_request)
    r = client.get("/api/proxy/noeuds?limit=5")
    assert r.status_code == 200 and r.get_json() == {"items": [1, 2]}
    assert calls["url"].endswith("/noeuds") and calls["headers"]["Authorization"] == "Bearer jwt"
    assert calls["timeout"] == webapp.REQUEST_TIMEOUT_S


def test_proxy_expired_token_clears_session_and_returns_401(client, monkeypatch):
    login_session(client)
    monkeypatch.setattr(webapp.requests, "request", lambda *a, **k: api_response(401, {}))
    assert client.get("/api/proxy/noeuds").status_code == 401
    with client.session_transaction() as s:
        assert webapp.TOKEN_SESSION_KEY not in s


def test_proxy_unreachable_api_returns_503(client, monkeypatch):
    login_session(client)

    def boom(*a, **k):
        raise requests.exceptions.Timeout()

    monkeypatch.setattr(webapp.requests, "request", boom)
    assert client.get("/api/proxy/noeuds").status_code == 503


def test_model_training_reaches_reported_accuracy():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ml"))
    import train_model

    _, metrics = train_model.train()
    assert metrics["accuracy"] > 0.95
