from datetime import date

from sqlalchemy import select

from app import services
from app.cli import init_db, seed_demo
from app.config import normalize_database_url
from app.db import get_database
from app.models import Invoice, InvoiceStatus, Vendor


def test_database_url_normalization():
    assert normalize_database_url("postgres://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_database_url("postgresql://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert (
        normalize_database_url("postgresql+psycopg://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )
    assert normalize_database_url("sqlite:///./test.db") == "sqlite:///./test.db"


def test_init_db_is_idempotent(settings):
    init_db(settings)
    init_db(settings)
    with get_database().session_scope() as session:
        assert session.scalars(select(Vendor)).all() == []
        assert session.scalars(select(Invoice)).all() == []
    get_database().dispose()


def test_seed_demo_is_safe_and_idempotent(settings):
    today = date(2026, 3, 15)
    first = seed_demo(settings, today=today)
    assert first == {
        "vendors_created": 3,
        "vendors_existing": 0,
        "invoices_created": 6,
        "invoices_existing": 0,
    }

    second = seed_demo(settings, today=today)
    assert second == {
        "vendors_created": 0,
        "vendors_existing": 3,
        "invoices_created": 0,
        "invoices_existing": 6,
    }

    with get_database().session_scope() as session:
        vendors = session.scalars(select(Vendor)).all()
        invoices = session.scalars(select(Invoice)).all()
        assert len(vendors) == 3
        assert len(invoices) == 6
        assert sorted(invoice.status for invoice in invoices) == sorted(
            [
                InvoiceStatus.DRAFT.value,
                InvoiceStatus.PENDING_APPROVAL.value,
                InvoiceStatus.PENDING_APPROVAL.value,
                InvoiceStatus.APPROVED.value,
                InvoiceStatus.REJECTED.value,
                InvoiceStatus.PAID.value,
            ]
        )
        workspace = services.get_or_create_demo_workspace(session)
        summary = services.get_payables_summary(session, workspace.id, today=today)
        assert summary["total_payable_amount"] == "139499.50"
        assert summary["overdue_amount"] == "18999.50"
        assert summary["overdue_count"] == 1
        assert summary["paid_amount"] == "56000.00"
        assert summary["counts_by_status"] == {
            "draft": 1,
            "pending_approval": 2,
            "approved": 1,
            "rejected": 1,
            "paid": 1,
        }
    get_database().dispose()
