import sqlite3
from datetime import datetime, timezone

from sqlalchemy import inspect, select

from app import services
from app.db import Database
from app.models import Invoice, Vendor


def _create_legacy_database(path):
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE vendors (
                id INTEGER NOT NULL PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                email VARCHAR(255),
                phone VARCHAR(50),
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            );
            CREATE TABLE invoices (
                id INTEGER NOT NULL PRIMARY KEY,
                vendor_id INTEGER NOT NULL REFERENCES vendors(id),
                invoice_number VARCHAR(100) NOT NULL,
                amount_paise INTEGER NOT NULL CONSTRAINT ck_invoice_amount_non_negative CHECK (amount_paise >= 0),
                currency VARCHAR(3) NOT NULL,
                issue_date DATE NOT NULL,
                due_date DATE NOT NULL CONSTRAINT ck_invoice_due_after_issue CHECK (due_date >= issue_date),
                description TEXT,
                status VARCHAR(32) NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                CONSTRAINT uq_invoice_vendor_number UNIQUE (vendor_id, invoice_number)
            );
            CREATE INDEX ix_invoices_vendor_id ON invoices (vendor_id);
            """
        )
        now = datetime.now(timezone.utc).isoformat()
        connection.execute(
            "INSERT INTO vendors (id, name, email, phone, created_at, updated_at) "
            "VALUES (7, 'Legacy Vendor', 'legacy@example.test', NULL, ?, ?)",
            (now, now),
        )
        connection.execute(
            "INSERT INTO invoices (id, vendor_id, invoice_number, amount_paise, currency, "
            "issue_date, due_date, description, status, created_at, updated_at) "
            "VALUES (11, 7, 'LEGACY-1', 12345, 'INR', '2026-01-01', '2026-01-31', NULL, "
            "'draft', ?, ?)",
            (now, now),
        )
        connection.commit()
    finally:
        connection.close()


def test_migration_backfills_existing_records_into_demo_workspace(tmp_path):
    db_path = tmp_path / "legacy.db"
    _create_legacy_database(db_path)
    database = Database(f"sqlite:///{db_path}")
    try:
        database.migrate()
        # Running migrations again must be a no-op and preserve all data.
        database.migrate()

        columns = {c["name"] for c in inspect(database.engine).get_columns("vendors")}
        assert "workspace_id" in columns
        invoice_columns = {c["name"] for c in inspect(database.engine).get_columns("invoices")}
        assert "workspace_id" in invoice_columns

        with database.session_scope() as session:
            demo = services.get_workspace_by_slug(session, services.DEMO_WORKSPACE_SLUG)
            assert demo is not None
            vendor = session.get(Vendor, 7)
            invoice = session.get(Invoice, 11)
            assert vendor is not None and vendor.name == "Legacy Vendor"
            assert invoice is not None and invoice.invoice_number == "LEGACY-1"
            assert vendor.workspace_id == demo.id
            assert invoice.workspace_id == demo.id
            assert services.list_vendors(session, demo.id)[0].id == 7
            assert services.list_invoices(session, demo.id)[0].id == 11
    finally:
        database.dispose()


def test_fresh_database_migration_is_idempotent(tmp_path):
    db_path = tmp_path / "fresh.db"
    database = Database(f"sqlite:///{db_path}")
    try:
        database.migrate()
        database.migrate()
        inspector = inspect(database.engine)
        assert {
            "vendors",
            "invoices",
            "workspaces",
            "users",
            "workspace_memberships",
        }.issubset(set(inspector.get_table_names()))
        with database.session_scope() as session:
            assert services.get_workspace_by_slug(
                session, services.DEMO_WORKSPACE_SLUG
            ) is not None
            assert session.scalars(select(Vendor)).all() == []
    finally:
        database.dispose()
