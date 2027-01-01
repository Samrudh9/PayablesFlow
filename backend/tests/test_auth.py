import json
import logging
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


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_mcp_requires_authorization(anon_client, path):
    for headers in [
        {},
        {"Authorization": "Bearer wrong-token"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer"},
        {"Authorization": TEST_TOKEN},
    ]:
        response = anon_client.post(path, json={}, headers=headers)
        assert response.status_code == 401, (headers, response.status_code, response.text)
        assert response.headers.get("www-authenticate") == "Bearer"


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_mcp_accepts_valid_token_past_auth(anon_client, path):
    response = anon_client.post(
        path,
        json=INIT_BODY,
        headers={
            "Authorization": f"Bearer {TEST_TOKEN}",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_mcp_auth_applies_to_all_methods(anon_client, path):
    for method in ["GET", "DELETE"]:
        response = anon_client.request(method, path)
        assert response.status_code == 401
        assert response.headers.get("www-authenticate") == "Bearer"


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_mcp_transport_security_rejects_invalid_origin_without_redirect(anon_client, path):
    response = anon_client.post(
        path,
        json=INIT_BODY,
        headers={
            "Authorization": f"Bearer {TEST_TOKEN}",
            "Accept": "application/json, text/event-stream",
            "Origin": "https://evil.example",
        },
    )
    assert response.status_code == 403
    assert response.headers.get("location") is None
    assert response.text == "Invalid Origin header"


def test_mcp_transport_security_rejects_invalid_host_without_redirect(settings, tmp_path):
    mcp_settings = settings.model_copy(
        update={
            "database_url": f"sqlite:///{tmp_path / 'mcp-host.db'}",
            "trusted_hosts": "unlisted.example",
            "mcp_allowed_hosts": "allowed.example",
        }
    )
    with TestClient(create_app(mcp_settings), base_url="http://unlisted.example") as client:
        for path in ["/mcp", "/mcp/"]:
            response = client.post(
                path,
                json=INIT_BODY,
                headers={
                    "Authorization": f"Bearer {TEST_TOKEN}",
                    "Accept": "application/json, text/event-stream",
                },
            )
            assert response.status_code == 421
            assert response.headers.get("location") is None
            assert response.text == "Invalid Host header"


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


def test_unicode_demo_email_login_and_protected_requests(settings, tmp_path):
    unicode_email = "démo@payablesflow.app"
    unicode_settings = settings.model_copy(
        update={
            "database_url": f"sqlite:///{tmp_path / 'unicode-auth.db'}",
            "demo_user_email": unicode_email,
        }
    )
    with TestClient(create_app(unicode_settings)) as client:
        login = client.post(
            "/api/auth/login", json={"email": unicode_email, "password": TEST_PASSWORD}
        )
        assert login.status_code == 200, login.text
        for path in ["/api/auth/me", "/api/summary", "/api/invoices"]:
            response = client.get(path)
            assert response.status_code == 200, (path, response.status_code, response.text)


def test_login_normalizes_configured_email_and_immediately_authenticates(settings, tmp_path):
    normalized_settings = Settings.model_validate(
        {
            **settings.model_dump(),
            "database_url": f"sqlite:///{tmp_path / 'normalized-auth.db'}",
            "demo_user_email": "  DéMo@PayablesFlow.App  ",
        }
    )
    assert normalized_settings.demo_user_email == "DéMo@PayablesFlow.App"
    with TestClient(create_app(normalized_settings)) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": "démo@payablesflow.app", "password": TEST_PASSWORD},
        )
        assert login.status_code == 200, login.text
        assert login.json() == {"email": "DéMo@PayablesFlow.App"}
        for path in ["/api/auth/me", "/api/summary", "/api/invoices"]:
            response = client.get(path)
            assert response.status_code == 200, (path, response.status_code, response.text)


def test_session_token_is_valid_across_backend_instances_with_same_config(
    settings, tmp_path, caplog
):
    first_settings = Settings.model_validate(
        {
            **settings.model_dump(),
            "database_url": f"sqlite:///{tmp_path / 'instance-a.db'}",
            "demo_user_email": f" {TEST_EMAIL} ",
            "session_secret": f" {TEST_SESSION_SECRET} ",
        }
    )
    second_settings = Settings.model_validate(
        {
            **settings.model_dump(),
            "database_url": f"sqlite:///{tmp_path / 'instance-b.db'}",
            "demo_user_email": TEST_EMAIL,
            "session_secret": TEST_SESSION_SECRET,
        }
    )
    assert first_settings.demo_user_email == TEST_EMAIL
    assert first_settings.session_secret == TEST_SESSION_SECRET
    assert auth.session_secret_id(first_settings.session_secret) == auth.session_secret_id(
        second_settings.session_secret
    )

    with caplog.at_level(logging.INFO, logger="app.auth"):
        app_a = create_app(first_settings)
        app_b = create_app(second_settings)
    with TestClient(app_a) as client_a, TestClient(app_b) as client_b:
        login = client_a.post(
            "/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
        )
        assert login.status_code == 200, login.text
        token = client_a.cookies[auth.SESSION_COOKIE_NAME]
        response = client_b.get(
            "/api/auth/me", headers={"Cookie": f"{auth.SESSION_COOKIE_NAME}={token}"}
        )
        assert response.status_code == 200, response.text

    assert "secret_id=" in caplog.text
    assert TEST_SESSION_SECRET not in caplog.text
    assert token not in caplog.text


def test_mismatched_session_secret_logs_invalid_signature_and_secret_id(
    settings, tmp_path, caplog
):
    other_settings = settings.model_copy(
        update={
            "database_url": f"sqlite:///{tmp_path / 'other-secret.db'}",
            "session_secret": "different-session-secret-0123456789abcdef",
        }
    )
    assert auth.session_secret_id(settings.session_secret) != auth.session_secret_id(
        other_settings.session_secret
    )
    token = auth.create_session_token(TEST_EMAIL, settings)
    with TestClient(create_app(other_settings)) as client:
        with caplog.at_level(logging.WARNING, logger="app.auth"):
            response = client.get(
                "/api/auth/me",
                headers={"Cookie": f"{auth.SESSION_COOKIE_NAME}={token}"},
            )
    assert response.status_code == 401
    assert "reason=invalid_signature" in caplog.text
    assert f"secret_id={auth.session_secret_id(other_settings.session_secret)}" in caplog.text
    assert settings.session_secret not in caplog.text
    assert other_settings.session_secret not in caplog.text
    assert token not in caplog.text


def test_session_configuration_self_check(settings):
    assert auth.validate_session_configuration(settings) == (True, "ok")


def test_samesite_none_requires_secure_cookie(settings):
    with pytest.raises(ValueError, match="COOKIE_SAMESITE=none requires COOKIE_SECURE=true"):
        Settings.model_validate(
            {
                **settings.model_dump(),
                "cookie_secure": False,
                "cookie_samesite": "none",
            }
        )


def test_secure_cross_site_cookie_authenticates_protected_requests(settings, tmp_path):
    origin = "https://payablesflow-web.up.railway.app"
    api_host = "api.up.railway.app"
    prod_settings = settings.model_copy(
        update={
            "database_url": f"sqlite:///{tmp_path / 'secure-auth.db'}",
            "cookie_secure": True,
            "cookie_samesite": "none",
            "cors_origins": origin,
            "trusted_hosts": api_host,
        }
    )
    with TestClient(create_app(prod_settings), base_url=f"https://{api_host}") as client:
        login = client.post(
            "/api/auth/login",
            json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
            headers={"Origin": origin},
        )
        assert login.status_code == 200, login.text
        assert login.headers.get("access-control-allow-origin") == origin
        assert login.headers.get("access-control-allow-credentials") == "true"
        set_cookie = login.headers.get("set-cookie", "")
        assert "pf_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "Secure" in set_cookie
        assert "SameSite=none" in set_cookie
        assert "Partitioned" in set_cookie
        for path in ["/api/auth/me", "/api/summary", "/api/invoices"]:
            response = client.get(path, headers={"Origin": origin})
            assert response.status_code == 200, (path, response.status_code, response.text)
            assert response.headers.get("access-control-allow-origin") == origin
            assert response.headers.get("access-control-allow-credentials") == "true"
        logout = client.post("/api/auth/logout", headers={"Origin": origin})
        assert logout.status_code == 200
        assert "Partitioned" in logout.headers.get("set-cookie", "")


def test_auth_failure_logs_reason_without_exposing_secrets(anon_client, settings, caplog):
    valid_token = auth.create_session_token(TEST_EMAIL, settings)
    tampered_token = valid_token[:-1] + ("0" if valid_token[-1] != "0" else "1")

    expired_payload = auth._b64encode(
        json.dumps({"sub": TEST_EMAIL, "exp": int(time.time()) - 60}).encode("utf-8")
    )
    expired_token = f"{expired_payload}.{auth._sign(expired_payload, TEST_SESSION_SECRET)}"

    wrong_subject_token = auth.create_session_token("someone-else@example.test", settings)

    malformed_payload = auth._b64encode(b"not-json")
    malformed_payload_token = (
        f"{malformed_payload}.{auth._sign(malformed_payload, TEST_SESSION_SECRET)}"
    )

    cases = [
        ({}, "missing_cookie", []),
        ({"Cookie": f"{auth.SESSION_COOKIE_NAME}=not-a-token"}, "malformed_token", ["not-a-token"]),
        ({"Cookie": f"{auth.SESSION_COOKIE_NAME}={tampered_token}"}, "invalid_signature", [tampered_token]),
        ({"Cookie": f"{auth.SESSION_COOKIE_NAME}={expired_token}"}, "expired", [expired_token]),
        (
            {"Cookie": f"{auth.SESSION_COOKIE_NAME}={wrong_subject_token}"},
            "subject_mismatch",
            [wrong_subject_token],
        ),
        (
            {"Cookie": f"{auth.SESSION_COOKIE_NAME}={malformed_payload_token}"},
            "malformed_payload",
            [malformed_payload_token],
        ),
    ]

    for headers, expected_reason, sensitive_values in cases:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.auth"):
            response = anon_client.get("/api/auth/me", headers=headers)
        assert response.status_code == 401
        assert f"reason={expected_reason}" in caplog.text
        assert TEST_SESSION_SECRET not in caplog.text
        assert "pf_session=" not in caplog.text
        for sensitive in sensitive_values:
            assert sensitive not in caplog.text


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
