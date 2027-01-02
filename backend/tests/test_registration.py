from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import auth, services
from app.config import Settings
from app.main import create_app
from app.models import User, Vendor, Workspace, WorkspaceMembership

from tests.conftest import TEST_EMAIL, TEST_PASSWORD

STRONG_PASSWORD = "StrongPass123"


def _register(client: TestClient, **overrides):
    payload = {
        "full_name": "Asha Rao",
        "email": "asha@acme.com",
        "business_name": "Acme Exports",
        "password": STRONG_PASSWORD,
    }
    payload.update(overrides)
    return client.post("/api/auth/register", json=payload)


def test_register_creates_account_workspace_and_session(anon_client, app):
    response = _register(anon_client)
    assert response.status_code == 201, response.text
    assert response.json() == {"email": "asha@acme.com"}
    assert STRONG_PASSWORD not in response.text
    assert "password_hash" not in response.text
    set_cookie = response.headers.get("set-cookie", "")
    assert "pf_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/" in set_cookie
    assert "SameSite=lax" in set_cookie.lower().replace("samesite=lax", "SameSite=lax")

    me = anon_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"email": "asha@acme.com"}
    # New account starts with an empty, isolated workspace.
    assert anon_client.get("/api/vendors").json() == []
    assert anon_client.get("/api/invoices").json() == []
    assert anon_client.get("/api/summary").json()["total_invoices"] == 0

    database = app.state.database
    with database.session_scope() as session:
        user = session.scalar(select(User).where(User.email == "asha@acme.com"))
        assert user is not None
        assert user.full_name == "Asha Rao"
        assert user.password_hash != STRONG_PASSWORD
        assert user.password_hash.startswith("$argon2")
        workspace = session.scalar(
            select(Workspace)
            .join(WorkspaceMembership)
            .where(WorkspaceMembership.user_id == user.id)
        )
        assert workspace is not None
        assert workspace.name == "Acme Exports"
        assert workspace.slug != services.DEMO_WORKSPACE_SLUG
        membership = session.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.user_id == user.id,
                WorkspaceMembership.workspace_id == workspace.id,
            )
        )
        assert membership is not None and membership.role == "owner"
        assert session.scalar(select(func.count(Vendor.id))) == 0


def test_registered_user_can_logout_and_log_back_in(anon_client):
    assert _register(anon_client).status_code == 201
    assert anon_client.post("/api/auth/logout").status_code == 200
    assert anon_client.get("/api/auth/me").status_code == 401

    wrong = anon_client.post(
        "/api/auth/login",
        json={"email": "asha@acme.com", "password": "WrongPass123"},
    )
    assert wrong.status_code == 401
    assert "pf_session" not in wrong.headers.get("set-cookie", "")

    login = anon_client.post(
        "/api/auth/login",
        json={"email": "  ASHA@ACME.COM ", "password": STRONG_PASSWORD},
    )
    assert login.status_code == 200, login.text
    assert login.json() == {"email": "asha@acme.com"}
    assert "pf_session=" in login.headers.get("set-cookie", "")
    assert anon_client.get("/api/auth/me").json() == {"email": "asha@acme.com"}


def test_duplicate_registration_is_rejected_without_partial_records(anon_client, app):
    assert _register(anon_client).status_code == 201
    database = app.state.database
    with database.session_scope() as session:
        counts_before = {
            "users": session.scalar(select(func.count(User.id))),
            "workspaces": session.scalar(select(func.count(Workspace.id))),
            "memberships": session.scalar(select(func.count(WorkspaceMembership.id))),
        }

    duplicate = _register(
        anon_client,
        email="  ASHA@ACME.COM ",
        business_name="Another Business",
        full_name="Another Name",
    )
    assert duplicate.status_code == 409
    assert duplicate.headers.get("set-cookie") is None

    with database.session_scope() as session:
        assert session.scalar(select(func.count(User.id))) == counts_before["users"]
        assert session.scalar(select(func.count(Workspace.id))) == counts_before["workspaces"]
        assert (
            session.scalar(select(func.count(WorkspaceMembership.id)))
            == counts_before["memberships"]
        )
        assert session.scalar(select(Workspace).where(Workspace.name == "Another Business")) is None


def test_registration_rejects_demo_email(anon_client):
    response = _register(anon_client, email=TEST_EMAIL)
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_registration_validation_errors(anon_client):
    invalid_payloads = [
        {"full_name": "A", "email": "valid@example.com", "business_name": "Acme", "password": STRONG_PASSWORD},
        {"full_name": "Asha Rao", "email": "not-an-email", "business_name": "Acme", "password": STRONG_PASSWORD},
        {"full_name": "Asha Rao", "email": "valid@example.com", "business_name": "A", "password": STRONG_PASSWORD},
        {"full_name": "Asha Rao", "email": "valid@example.com", "business_name": "Acme", "password": "short"},
        {"full_name": "Asha Rao", "email": "valid@example.com", "business_name": "Acme", "password": "alllowercase123"},
        {"full_name": "Asha Rao", "email": "valid@example.com", "business_name": "Acme", "password": "ALLUPPERCASE123"},
        {"full_name": "Asha Rao", "email": "valid@example.com", "business_name": "Acme", "password": "NoDigitsHere"},
        {"full_name": "   ", "email": "valid@example.com", "business_name": "Acme", "password": STRONG_PASSWORD},
        {},
    ]
    for payload in invalid_payloads:
        response = anon_client.post("/api/auth/register", json=payload)
        assert response.status_code == 422, (payload, response.status_code, response.text)
        assert "pf_session" not in response.headers.get("set-cookie", "")


def test_registration_rate_limiting(settings):
    limited_settings = settings.model_copy(
        update={"registration_rate_limit_max_attempts": 2, "registration_rate_limit_window_seconds": 60}
    )
    with TestClient(create_app(limited_settings)) as client:
        assert _register(client).status_code == 201
        # Same valid schema, duplicate email consumes an attempt.
        assert _register(client).status_code == 409
        blocked = _register(client, email="other@acme.com")
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1
        assert "pf_session" not in blocked.headers.get("set-cookie", "")


def test_workspaces_are_strictly_isolated(anon_client, app):
    second = TestClient(app)
    assert _register(anon_client, email="one@acme.com", business_name="One Co").status_code == 201
    assert _register(second, email="two@acme.com", business_name="Two Co").status_code == 201

    vendor = anon_client.post("/api/vendors", json={"name": "Alpha Vendor"})
    assert vendor.status_code == 201
    vendor_id = vendor.json()["id"]
    invoice = anon_client.post(
        "/api/invoices",
        json={
            "vendor_id": vendor_id,
            "invoice_number": "ONE-1",
            "amount": "500.00",
            "issue_date": "2026-01-01",
            "due_date": "2026-01-31",
        },
    )
    assert invoice.status_code == 201
    invoice_id = invoice.json()["id"]

    # Second workspace sees none of the first workspace's records.
    assert second.get("/api/vendors").json() == []
    assert second.get("/api/invoices").json() == []
    assert second.get("/api/invoices/" + str(invoice_id)).status_code == 404
    assert second.patch(
        "/api/invoices/" + str(invoice_id), json={"amount": "1.00"}
    ).status_code == 404
    assert second.patch(
        "/api/invoices/" + str(invoice_id) + "/status", json={"status": "pending_approval"}
    ).status_code == 404
    assert second.post(
        "/api/invoices",
        json={
            "vendor_id": vendor_id,
            "invoice_number": "TWO-1",
            "amount": "10.00",
            "issue_date": "2026-01-01",
            "due_date": "2026-01-31",
        },
    ).status_code == 404
    assert second.get("/api/summary").json()["total_vendors"] == 0

    # Its own writes are visible only to it.
    own_vendor = second.post("/api/vendors", json={"name": "Beta Vendor"}).json()
    assert [v["id"] for v in second.get("/api/vendors").json()] == [own_vendor["id"]]
    assert [v["id"] for v in anon_client.get("/api/vendors").json()] == [vendor_id]

    # Demo workspace is isolated from registered workspaces both ways.
    demo = TestClient(app)
    login = demo.post("/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert login.status_code == 200
    assert demo.get("/api/vendors").json() == []
    demo_vendor = demo.post("/api/vendors", json={"name": "Demo Vendor"}).json()
    assert all(v["id"] != demo_vendor["id"] for v in anon_client.get("/api/vendors").json())
    assert all(v["id"] != demo_vendor["id"] for v in second.get("/api/vendors").json())


def test_session_token_for_user_cannot_be_forged_with_other_workspace(anon_client, app, settings):
    assert _register(anon_client).status_code == 201
    database = app.state.database
    with database.session_scope() as session:
        user = session.scalar(select(User).where(User.email == "asha@acme.com"))
        demo = services.get_or_create_demo_workspace(session)
        assert user is not None
        forged = auth.create_session_token(
            user.email, settings, user_id=user.id, workspace_id=demo.id
        )
    response = anon_client.get(
        "/api/vendors", headers={"Cookie": f"{auth.SESSION_COOKIE_NAME}={forged}"}
    )
    assert response.status_code == 401
