import os
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.cli import seed_demo
from app.config import Settings
from app.db import Base, configure_database
from app.main import create_app
from app import services

TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(
    not TEST_POSTGRES_URL,
    reason="Set TEST_POSTGRES_URL to run PostgreSQL integration tests",
)


def _pg_settings() -> Settings:
    return Settings(
        database_url=TEST_POSTGRES_URL,
        mcp_bearer_token="pg-test-token",
        mcp_allowed_hosts="127.0.0.1:*,localhost:*,testserver",
        mcp_allowed_origins="http://127.0.0.1:*,http://localhost:*,http://testserver",
        session_secret="pg-test-session-secret-0123456789abcdef",
        demo_user_email="demo@pg.test",
        demo_user_password="pg-demo-password",
        cookie_secure=False,
        cookie_samesite="lax",
        cors_origins="http://localhost:5173,http://testserver",
        trusted_hosts="127.0.0.1,localhost,testserver",
    )


def _reset_database(database):
    Base.metadata.drop_all(database.engine)
    with database.engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")


def test_postgres_auth_rest_and_mcp():
    settings = _pg_settings()
    app = create_app(settings)
    database = app.state.database
    _reset_database(database)

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "database": "ok"}

        assert client.get("/api/vendors").status_code == 401
        assert client.post(
            "/api/auth/login", json={"email": "demo@pg.test", "password": "wrong"}
        ).status_code == 401
        login = client.post(
            "/api/auth/login",
            json={"email": "demo@pg.test", "password": "pg-demo-password"},
        )
        assert login.status_code == 200
        assert "HttpOnly" in login.headers.get("set-cookie", "")

        vendor = client.post("/api/vendors", json={"name": "Postgres Vendor"})
        assert vendor.status_code == 201
        vendor_id = vendor.json()["id"]

        invoice = client.post(
            "/api/invoices",
            json={
                "vendor_id": vendor_id,
                "invoice_number": "PG-001",
                "amount": "1234.56",
                "issue_date": "2026-01-01",
                "due_date": "2026-01-31",
            },
        )
        assert invoice.status_code == 201
        invoice_id = invoice.json()["id"]

        updated = client.patch(
            f"/api/invoices/{invoice_id}/status", json={"status": "pending_approval"}
        )
        assert updated.status_code == 200
        summary = client.get("/api/summary").json()
        assert summary["total_payable_amount"] == "1234.56"

        init_body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "pg-test", "version": "1.0"},
            },
        }
        headers = {
            "Authorization": "Bearer pg-test-token",
            "Accept": "application/json, text/event-stream",
        }
        assert client.post("/mcp/", json=init_body).status_code == 401
        mcp = client.post("/mcp/", json=init_body, headers=headers)
        assert mcp.status_code == 200, mcp.text

    _reset_database(database)
    database.dispose()


def test_postgres_init_and_seed_idempotent():
    settings = _pg_settings()
    database = configure_database(settings)
    _reset_database(database)

    today = date(2026, 3, 15)
    first = seed_demo(settings, today=today)
    assert first["vendors_created"] == 3
    assert first["invoices_created"] == 6

    second = seed_demo(settings, today=today)
    assert second["vendors_created"] == 0
    assert second["invoices_created"] == 0

    with database.session_scope() as session:
        workspace = services.get_or_create_demo_workspace(session)
        summary = services.get_payables_summary(session, workspace.id, today=today)
        assert summary["total_payable_amount"] == "139499.50"
        assert summary["overdue_amount"] == "18999.50"
        assert summary["paid_amount"] == "56000.00"

    _reset_database(database)
    database.dispose()
