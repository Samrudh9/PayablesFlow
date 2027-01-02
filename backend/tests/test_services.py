from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app import services
from app.models import InvoiceStatus
from app.schemas import InvoiceCreate, InvoiceUpdate, VendorCreate


def _workspace_id(session):
    return services.get_or_create_demo_workspace(session).id


def _vendor(session, name="Acme Supplies"):
    return services.create_vendor(session, _workspace_id(session), VendorCreate(name=name))


def _invoice(session, vendor_id, number="INV-001", amount="25000.00", issue=None, due=None):
    issue = issue or date(2026, 1, 1)
    due = due or date(2026, 1, 31)
    return services.create_invoice(
        session,
        _workspace_id(session),
        InvoiceCreate(
            vendor_id=vendor_id,
            invoice_number=number,
            amount=amount,
            issue_date=issue,
            due_date=due,
        ),
    )


def test_create_and_list_vendors(db_session):
    vendor = _vendor(db_session)
    assert vendor.id is not None
    assert vendor.name == "Acme Supplies"
    vendors = services.list_vendors(db_session, _workspace_id(db_session))
    assert [v.id for v in vendors] == [vendor.id]


def test_create_invoice_defaults_and_amount_precision(db_session):
    vendor = _vendor(db_session)
    invoice = _invoice(db_session, vendor.id, amount="19.99")
    assert invoice.amount_paise == 1999
    assert invoice.currency == "INR"
    assert invoice.status == InvoiceStatus.DRAFT.value
    assert invoice.vendor_id == vendor.id


def test_invoice_requires_existing_vendor(db_session):
    with pytest.raises(services.NotFoundError):
        _invoice(db_session, 999)


def test_invoice_due_date_cannot_precede_issue_date(db_session):
    vendor = _vendor(db_session)
    with pytest.raises(services.BusinessRuleError):
        _invoice(
            db_session,
            vendor.id,
            issue=date(2026, 2, 10),
            due=date(2026, 2, 9),
        )


def test_invoice_number_unique_per_vendor(db_session):
    vendor_a = _vendor(db_session, "A")
    vendor_b = _vendor(db_session, "B")
    _invoice(db_session, vendor_a.id, "INV-001")
    with pytest.raises(services.DuplicateError):
        _invoice(db_session, vendor_a.id, "INV-001")
    other = _invoice(db_session, vendor_b.id, "INV-001")
    assert other.vendor_id == vendor_b.id


def test_invoice_rejects_invalid_amounts(db_session):
    vendor = _vendor(db_session)
    for amount in ["-1.00", "10.999", "abc"]:
        with pytest.raises((ValidationError, services.BusinessRuleError)):
            _invoice(db_session, vendor.id, amount=amount)
    with pytest.raises(services.BusinessRuleError):
        _invoice(db_session, vendor.id, amount="0.00")


def test_valid_status_transitions(db_session):
    vendor = _vendor(db_session)
    invoice = _invoice(db_session, vendor.id)
    invoice = services.update_invoice_status(
        db_session, _workspace_id(db_session), invoice.id, InvoiceStatus.PENDING_APPROVAL
    )
    assert invoice.status == "pending_approval"
    invoice = services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, InvoiceStatus.APPROVED)
    invoice = services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, InvoiceStatus.PAID)
    assert invoice.status == "paid"


def test_rejection_is_terminal(db_session):
    vendor = _vendor(db_session)
    invoice = _invoice(db_session, vendor.id)
    services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, InvoiceStatus.PENDING_APPROVAL)
    services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, InvoiceStatus.REJECTED)
    for status in InvoiceStatus:
        with pytest.raises(services.InvalidTransitionError):
            services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, status)


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ([], InvoiceStatus.APPROVED),
        ([], InvoiceStatus.REJECTED),
        ([], InvoiceStatus.PAID),
        ([], InvoiceStatus.DRAFT),
        ([InvoiceStatus.PENDING_APPROVAL], InvoiceStatus.PENDING_APPROVAL),
        ([InvoiceStatus.PENDING_APPROVAL], InvoiceStatus.DRAFT),
        ([InvoiceStatus.PENDING_APPROVAL], InvoiceStatus.PAID),
        ([InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED], InvoiceStatus.REJECTED),
        ([InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED, InvoiceStatus.PAID], InvoiceStatus.APPROVED),
    ],
)
def test_forbidden_status_transitions(db_session, path, target):
    vendor = _vendor(db_session)
    invoice = _invoice(db_session, vendor.id)
    for step in path:
        services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, step)
    with pytest.raises(services.InvalidTransitionError):
        services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, target)


def test_only_draft_invoices_can_be_edited(db_session):
    vendor = _vendor(db_session)
    draft = _invoice(db_session, vendor.id, "INV-1")
    updated = services.update_invoice(
        db_session, _workspace_id(db_session), draft.id, InvoiceUpdate(amount="30000.50", description="updated")
    )
    assert updated.amount_paise == 3000050
    assert updated.description == "updated"

    services.update_invoice_status(db_session, _workspace_id(db_session), draft.id, InvoiceStatus.PENDING_APPROVAL)
    with pytest.raises(services.BusinessRuleError):
        services.update_invoice(
            db_session, _workspace_id(db_session), draft.id, InvoiceUpdate(amount="100.00")
        )


def test_update_invoice_validates_dates_and_uniqueness(db_session):
    vendor = _vendor(db_session)
    first = _invoice(db_session, vendor.id, "INV-1")
    _invoice(db_session, vendor.id, "INV-2")

    with pytest.raises(services.BusinessRuleError):
        services.update_invoice(db_session, _workspace_id(db_session), first.id, InvoiceUpdate(due_date=date(2025, 12, 31)))

    with pytest.raises(services.DuplicateError):
        services.update_invoice(db_session, _workspace_id(db_session), first.id, InvoiceUpdate(invoice_number="INV-2"))


def test_transaction_rolls_back_on_failed_update(db_session):
    vendor = _vendor(db_session)
    invoice = _invoice(db_session, vendor.id, amount="1000.00")
    original_issue = invoice.issue_date
    original_paise = invoice.amount_paise

    with pytest.raises(services.BusinessRuleError):
        services.update_invoice(
            db_session,
            _workspace_id(db_session),
            invoice.id,
            InvoiceUpdate(amount="9999.00", issue_date=original_issue + timedelta(days=60)),
        )

    db_session.expire_all()
    reloaded = services.get_invoice(db_session, _workspace_id(db_session), invoice.id)
    assert reloaded.amount_paise == original_paise
    assert services.update_invoice_status(db_session, _workspace_id(db_session), invoice.id, InvoiceStatus.PENDING_APPROVAL)


def test_transaction_rolls_back_on_failed_create(db_session):
    vendor = _vendor(db_session)
    _invoice(db_session, vendor.id, "INV-1")
    count_before = len(services.list_invoices(db_session, _workspace_id(db_session)))
    with pytest.raises(services.DuplicateError):
        _invoice(db_session, vendor.id, "INV-1")
    assert len(services.list_invoices(db_session, _workspace_id(db_session))) == count_before


def test_overdue_detection_and_summary(db_session):
    vendor = _vendor(db_session)
    today = date(2026, 3, 15)
    overdue = _invoice(
        db_session, vendor.id, "INV-1", amount="1000.00", issue=date(2026, 1, 1), due=date(2026, 3, 1)
    )
    services.update_invoice_status(db_session, _workspace_id(db_session), overdue.id, InvoiceStatus.PENDING_APPROVAL)
    upcoming = _invoice(
        db_session, vendor.id, "INV-2", amount="2000.00", issue=date(2026, 3, 1), due=date(2026, 4, 1)
    )
    services.update_invoice_status(db_session, _workspace_id(db_session), upcoming.id, InvoiceStatus.PENDING_APPROVAL)
    services.update_invoice_status(db_session, _workspace_id(db_session), upcoming.id, InvoiceStatus.APPROVED)
    rejected = _invoice(
        db_session, vendor.id, "INV-3", amount="500.00", issue=date(2026, 1, 1), due=date(2026, 2, 1)
    )
    services.update_invoice_status(db_session, _workspace_id(db_session), rejected.id, InvoiceStatus.PENDING_APPROVAL)
    services.update_invoice_status(db_session, _workspace_id(db_session), rejected.id, InvoiceStatus.REJECTED)

    overdue_list = services.list_invoices(db_session, _workspace_id(db_session), overdue=True, today=today)
    assert [inv.id for inv in overdue_list] == [overdue.id]

    summary = services.get_payables_summary(db_session, _workspace_id(db_session), today=today)
    assert summary["total_vendors"] == 1
    assert summary["total_invoices"] == 3
    assert summary["total_payable_amount"] == "3000.00"
    assert summary["overdue_amount"] == "1000.00"
    assert summary["overdue_count"] == 1
    assert summary["paid_amount"] == "0.00"
    assert summary["counts_by_status"] == {
        "draft": 0,
        "pending_approval": 1,
        "approved": 1,
        "rejected": 1,
        "paid": 0,
    }
