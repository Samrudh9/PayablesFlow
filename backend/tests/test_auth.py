import json
import time

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import Settings
from app.main import create_app
from tests.conftest import TEST_EMAIL, TEST_PASSWORD, TEST_SESSION_SECRET, TEST_TOKEN

INIT_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1.0"},
    },
}


def test_mcp_requires_authorization(anon_client):
    for headers in [
        {},
        {"Authorization": "Bearer wrong-token"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer"},
        {"Authorization": TEST_TOKEN},
    ]:
        response = anon_client.post("/mcp/", json={}, headers=headers)
        assert response.status_code == 401, (headers, response.status_code, response.text)
        assert response.headers.get("www-authenticate") == "Bearer"


def test_mcp_accepts_valid_token_past_auth(anon_client):
    response = anon_client.post(
        "/mcp/",
        json=INIT_BODY,
        headers={
            "Authorization": f"Bearer {TEST_TOKEN}",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert response.status_code == 200, response.text


def test_mcp_auth_applies_to_all_methods(anon_client):
    for method in ["GET", "DELETE"]:
        response = anon_client.request(method, "/mcp/")
        assert response.status_code == 401
        assert response.headers.get("www-authenticate") == "Bearer"


def test_rest_endpoints_require_authentication(anon_client):
    requests = [
        ("GET", "/api/vendors", None),
        ("POST", "/api/vendors", {"name": "Blocked Vendor"}),
        ("GET", "/api/invoices", None),
        ("POST", "/api/invoices", {}),
        ("GET", "/api/invoices/1", None),
        ("PATCH", "/api/invoices/1", {"amount": "10.00"}),
        ("PATCH", "/api/invoices/1/status", {"status": "pending_approval"}),
        ("GET", "/api/summary", None),
        ("GET", "/api/auth/me", None),
    ]
    for method, path, body in requests:
        response = anon_client.request(method, path, json=body)
        assert response.status_code == 401, (method, path, response.status_code, response.text)


def test_health_endpoints_are_public(anon_client):
    for path in ["/health", "/api/health"]:
        response = anon_client.get(path)
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "database": "ok"}


def test_login_rejects_invalid_credentials(anon_client):
    for payload in [
        {"email": TEST_EMAIL, "password": "wrong-password"},
        {"email": "wrong@example.test", "password": TEST_PASSWORD},
        {"email": "", "password": TEST_PASSWORD},
    ]:
        response = anon_client.post("/api/auth/login", json=payload)
        assert response.status_code in (401, 422)
        assert "pf_session" not in response.cookies
        assert "pf_session" not in response.headers.get("set-cookie", "")


def test_login_sets_httponly_cookie_and_me_works(anon_client):
    response = anon_client.post(
        "/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200
    assert response.json() == {"email": TEST_EMAIL}
    set_cookie = response.headers.get("set-cookie", "")
    assert "pf_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/" in set_cookie
    assert "SameSite=lax" in set_cookie.lower().replace("samesite=lax", "SameSite=lax")
    assert "Secure" not in set_cookie

    me = anon_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"email": TEST_EMAIL}


def test_secure_cookie_flag_when_configured(settings):
    secure_settings = settings.model_copy(update={"cookie_secure": True})
    secure_app = create_app(secure_settings)
    with TestClient(secure_app) as client:
        response = client.post(
            "/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
        )
        assert response.status_code == 200
        set_cookie = response.headers.get("set-cookie", "")
        assert "pf_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "Secure" in set_cookie


def test_logout_clears_session(anon_client):
    login = anon_client.post(
        "/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert login.status_code == 200
    assert anon_client.get("/api/auth/me").status_code == 200

    logout = anon_client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert "pf_session" in logout.headers.get("set-cookie", "")
    assert anon_client.get("/api/auth/me").status_code == 401
    assert anon_client.get("/api/vendors").status_code == 401


def test_tampered_and_expired_cookies_are_rejected(anon_client, settings):
    valid_token = auth.create_session_token(TEST_EMAIL, settings)
    tampered = valid_token[:-1] + ("0" if valid_token[-1] != "0" else "1")
    assert anon_client.get(
        "/api/vendors",
        headers={"Cookie": f"{auth.SESSION_COOKIE_NAME}={tampered}"},
    ).status_code == 401

    payload = auth._b64encode(
        json.dumps({"sub": TEST_EMAIL, "exp": int(time.time()) - 60}).encode("utf-8")
    )
    expired = f"{payload}.{auth._sign(payload, TEST_SESSION_SECRET)}"
    assert anon_client.get(
        "/api/vendors",
        headers={"Cookie": f"{auth.SESSION_COOKIE_NAME}={expired}"},
    ).status_code == 401

    other_secret = auth._sign(payload, "some-other-secret")
    wrong_key = f"{payload}.{other_secret}"
    assert anon_client.get(
        "/api/vendors",
        headers={"Cookie": f"{auth.SESSION_COOKIE_NAME}={wrong_key}"},
    ).status_code == 401


def test_cookie_auth_does_not_authorize_mcp(anon_client):
    login = anon_client.post(
        "/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert login.status_code == 200
    response = anon_client.post("/mcp/", json={})
    assert response.status_code == 401


def test_mcp_bearer_does_not_authorize_rest(anon_client):
    response = anon_client.get(
        "/api/vendors", headers={"Authorization": f"Bearer {TEST_TOKEN}"}
    )
    assert response.status_code == 401


def test_cors_credentials_and_origin_allowlist(anon_client):
    allowed_origin = "http://localhost:5173"
    preflight = anon_client.options(
        "/api/vendors",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == allowed_origin
    assert preflight.headers.get("access-control-allow-credentials") == "true"

    disallowed = anon_client.options(
        "/api/vendors",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert disallowed.status_code == 400
    assert disallowed.headers.get("access-control-allow-origin") is None


def test_trusted_host_rejects_unknown_host(anon_client):
    response = anon_client.get("/api/health", headers={"Host": "evil.example"})
    assert response.status_code == 400


def test_health_reports_503_when_database_unavailable(anon_client, app):
    class BrokenEngine:
        def connect(self):
            raise RuntimeError("database down")

    original_engine = app.state.database.engine
    app.state.database.engine = BrokenEngine()
    try:
        response = anon_client.get("/health")
        assert response.status_code == 503
        assert response.json() == {
            "detail": {"status": "unavailable", "database": "error"}
        }
        assert "database down" not in response.text
    finally:
        app.state.database.engine = original_engine
