import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ALLOWED_TRANSITIONS,
    Invoice,
    InvoiceStatus,
    User,
    Vendor,
    Workspace,
    WorkspaceMembership,
)
from app.money import AmountError, paise_to_amount, parse_amount_to_paise
from app.schemas import InvoiceCreate, InvoiceUpdate, VendorCreate

DEMO_WORKSPACE_SLUG = "demo"
DEMO_WORKSPACE_NAME = "Demo Workspace"


class ServiceError(Exception):
    pass


@contextmanager
def _transaction(session: Session) -> Iterator[None]:
    try:
        yield
        session.commit()
    except Exception:
        session.rollback()
        raise


class NotFoundError(ServiceError):
    pass


class BusinessRuleError(ServiceError):
    pass


class DuplicateError(ServiceError):
    pass


class InvalidTransitionError(ServiceError):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _workspace_slug(business_name: str) -> str:
    ascii_name = business_name.lower().encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:60] or "workspace"
    return f"{base}-{secrets.token_hex(4)}"


def get_workspace_by_slug(session: Session, slug: str) -> Workspace | None:
    return session.scalar(select(Workspace).where(Workspace.slug == slug))


def get_or_create_demo_workspace(session: Session) -> Workspace:
    workspace = get_workspace_by_slug(session, DEMO_WORKSPACE_SLUG)
    if workspace is not None:
        return workspace
    workspace = Workspace(name=DEMO_WORKSPACE_NAME, slug=DEMO_WORKSPACE_SLUG)
    try:
        with _transaction(session):
            session.add(workspace)
    except IntegrityError:
        workspace = get_workspace_by_slug(session, DEMO_WORKSPACE_SLUG)
        if workspace is None:
            raise
    return workspace


def get_demo_workspace_id(session: Session) -> int:
    return get_or_create_demo_workspace(session).id


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == normalize_email(email)))


def get_primary_workspace_for_user(session: Session, user_id: int) -> Workspace | None:
    return session.scalar(
        select(Workspace)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(WorkspaceMembership.user_id == user_id)
        .order_by(WorkspaceMembership.id)
        .limit(1)
    )


def user_belongs_to_workspace(session: Session, user_id: int, workspace_id: int) -> bool:
    membership_id = session.scalar(
        select(WorkspaceMembership.id).where(
            WorkspaceMembership.user_id == user_id,
            WorkspaceMembership.workspace_id == workspace_id,
        )
    )
    return membership_id is not None


def create_account(
    session: Session,
    *,
    email: str,
    full_name: str,
    business_name: str,
    password_hash: str,
) -> tuple[User, Workspace]:
    normalized_email = normalize_email(email)
    if session.scalar(select(User.id).where(User.email == normalized_email)) is not None:
        raise DuplicateError("An account with this email already exists")

    workspace = Workspace(name=business_name, slug=_workspace_slug(business_name))
    user = User(
        email=normalized_email,
        full_name=full_name,
        password_hash=password_hash,
    )
    membership = WorkspaceMembership(user=user, workspace=workspace, role="owner")
    try:
        with _transaction(session):
            session.add_all([user, workspace, membership])
            session.flush()
    except IntegrityError as exc:
        raise DuplicateError("An account with this email already exists") from exc
    return user, workspace


def create_vendor(session: Session, workspace_id: int, data: VendorCreate) -> Vendor:
    vendor = Vendor(
        workspace_id=workspace_id,
        name=data.name,
        email=data.email,
        phone=data.phone,
    )
    with _transaction(session):
        session.add(vendor)
    return vendor


def list_vendors(session: Session, workspace_id: int) -> list[Vendor]:
    return list(
        session.scalars(
            select(Vendor).where(Vendor.workspace_id == workspace_id).order_by(Vendor.id)
        )
    )


def get_vendor(session: Session, workspace_id: int, vendor_id: int) -> Vendor:
    vendor = session.scalar(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.workspace_id == workspace_id)
    )
    if vendor is None:
        raise NotFoundError(f"Vendor {vendor_id} not found")
    return vendor


def _parse_positive_paise(amount: str) -> int:
    try:
        paise = parse_amount_to_paise(amount)
    except AmountError as exc:
        raise BusinessRuleError(str(exc)) from exc
    if paise <= 0:
        raise BusinessRuleError("Amount must be greater than zero")
    return paise


def _validate_dates(issue_date: date, due_date: date) -> None:
    if due_date < issue_date:
        raise BusinessRuleError("Due date cannot precede issue date")


def _invoice_query():
    return select(Invoice).options(selectinload(Invoice.vendor))


def _load_invoice(session: Session, workspace_id: int, invoice_id: int) -> Invoice:
    invoice = session.scalar(
        _invoice_query().where(
            Invoice.id == invoice_id,
            Invoice.workspace_id == workspace_id,
        )
    )
    if invoice is None:
        raise NotFoundError(f"Invoice {invoice_id} not found")
    return invoice


def create_invoice(session: Session, workspace_id: int, data: InvoiceCreate) -> Invoice:
    paise = _parse_positive_paise(data.amount)
    _validate_dates(data.issue_date, data.due_date)
    try:
        with _transaction(session):
            vendor = session.scalar(
                select(Vendor).where(
                    Vendor.id == data.vendor_id,
                    Vendor.workspace_id == workspace_id,
                )
            )
            if vendor is None:
                raise NotFoundError(f"Vendor {data.vendor_id} not found")
            duplicate = session.scalar(
                select(Invoice.id).where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.vendor_id == data.vendor_id,
                    Invoice.invoice_number == data.invoice_number,
                )
            )
            if duplicate is not None:
                raise DuplicateError(
                    f"Invoice {data.invoice_number} already exists for vendor {data.vendor_id}"
                )
            invoice = Invoice(
                workspace_id=workspace_id,
                vendor_id=data.vendor_id,
                vendor=vendor,
                invoice_number=data.invoice_number,
                amount_paise=paise,
                currency="INR",
                issue_date=data.issue_date,
                due_date=data.due_date,
                description=data.description,
                status=InvoiceStatus.DRAFT.value,
            )
            session.add(invoice)
    except IntegrityError as exc:
        raise DuplicateError(
            f"Invoice {data.invoice_number} already exists for vendor {data.vendor_id}"
        ) from exc
    return invoice


def update_invoice(
    session: Session, workspace_id: int, invoice_id: int, data: InvoiceUpdate
) -> Invoice:
    changes = data.model_dump(exclude_unset=True)
    try:
        with _transaction(session):
            invoice = _load_invoice(session, workspace_id, invoice_id)
            if InvoiceStatus(invoice.status) != InvoiceStatus.DRAFT:
                raise BusinessRuleError("Only draft invoices can be edited")

            if "amount" in changes and changes["amount"] is not None:
                invoice.amount_paise = _parse_positive_paise(changes["amount"])
            if "invoice_number" in changes and changes["invoice_number"] is not None:
                invoice.invoice_number = changes["invoice_number"]
            if "issue_date" in changes and changes["issue_date"] is not None:
                invoice.issue_date = changes["issue_date"]
            if "due_date" in changes and changes["due_date"] is not None:
                invoice.due_date = changes["due_date"]
            if "description" in changes:
                invoice.description = changes["description"]

            _validate_dates(invoice.issue_date, invoice.due_date)

            duplicate = session.scalar(
                select(Invoice.id).where(
                    Invoice.workspace_id == workspace_id,
                    Invoice.vendor_id == invoice.vendor_id,
                    Invoice.invoice_number == invoice.invoice_number,
                    Invoice.id != invoice.id,
                )
            )
            if duplicate is not None:
                raise DuplicateError(
                    f"Invoice {invoice.invoice_number} already exists for vendor {invoice.vendor_id}"
                )
            session.flush()
    except IntegrityError as exc:
        raise DuplicateError("Invoice number must be unique per vendor") from exc
    return invoice


def update_invoice_status(
    session: Session, workspace_id: int, invoice_id: int, new_status: InvoiceStatus
) -> Invoice:
    with _transaction(session):
        invoice = _load_invoice(session, workspace_id, invoice_id)
        current = InvoiceStatus(invoice.status)
        if new_status not in ALLOWED_TRANSITIONS[current]:
            raise InvalidTransitionError(
                f"Cannot transition invoice from '{current.value}' to '{new_status.value}'"
            )
        invoice.status = new_status.value
        session.flush()
    return invoice


def get_invoice(session: Session, workspace_id: int, invoice_id: int) -> Invoice:
    return _load_invoice(session, workspace_id, invoice_id)


def list_invoices(
    session: Session,
    workspace_id: int,
    vendor_id: int | None = None,
    status: InvoiceStatus | None = None,
    overdue: bool | None = None,
    today: date | None = None,
) -> list[Invoice]:
    query = _invoice_query().where(Invoice.workspace_id == workspace_id).order_by(Invoice.id)
    if vendor_id is not None:
        query = query.where(Invoice.vendor_id == vendor_id)
    if status is not None:
        query = query.where(Invoice.status == status.value)
    invoices = list(session.scalars(query))
    if overdue is not None:
        reference = today or date.today()
        invoices = [
            inv
            for inv in invoices
            if (
                InvoiceStatus(inv.status) in (InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED)
                and inv.due_date < reference
            )
            == overdue
        ]
    return invoices


def get_payables_summary(
    session: Session, workspace_id: int, today: date | None = None
) -> dict:
    reference = today or date.today()
    invoices = list(
        session.scalars(select(Invoice).where(Invoice.workspace_id == workspace_id))
    )
    counts = {status.value: 0 for status in InvoiceStatus}
    amounts_paise = {status.value: 0 for status in InvoiceStatus}

    overdue_paise = 0
    overdue_count = 0
    for invoice in invoices:
        status = InvoiceStatus(invoice.status)
        counts[status.value] += 1
        amounts_paise[status.value] += invoice.amount_paise
        if status in (InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED) and invoice.due_date < reference:
            overdue_paise += invoice.amount_paise
            overdue_count += 1

    payable_statuses = (InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED)
    total_payable_paise = sum(amounts_paise[s.value] for s in payable_statuses)
    total_vendors = (
        session.scalar(
            select(func.count(Vendor.id)).where(Vendor.workspace_id == workspace_id)
        )
        or 0
    )

    return {
        "currency": "INR",
        "as_of": reference,
        "total_vendors": total_vendors,
        "total_invoices": len(invoices),
        "counts_by_status": counts,
        "total_payable_amount": paise_to_amount(total_payable_paise),
        "overdue_amount": paise_to_amount(overdue_paise),
        "overdue_count": overdue_count,
        "paid_amount": paise_to_amount(amounts_paise[InvoiceStatus.PAID.value]),
        "amounts_by_status": {k: paise_to_amount(v) for k, v in amounts_paise.items()},
    }
