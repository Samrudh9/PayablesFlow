from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import services
from app.auth import SessionPrincipal, get_current_user
from app.db import get_db
from app.models import InvoiceStatus
from app.schemas import (
    InvoiceCreate,
    InvoiceOut,
    InvoiceStatusUpdate,
    InvoiceUpdate,
    PayablesSummary,
    VendorCreate,
    VendorOut,
)

health_router = APIRouter()
router = APIRouter(prefix="/api")


def _handle_service_error(exc: services.ServiceError) -> HTTPException:
    if isinstance(exc, services.NotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, services.DuplicateError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, services.InvalidTransitionError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, services.BusinessRuleError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _health(request: Request) -> dict[str, str]:
    database = request.app.state.database
    try:
        with database.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "unavailable", "database": "error"},
        ) from exc
    return {"status": "ok", "database": "ok"}


@health_router.get("/health")
def health(request: Request) -> dict[str, str]:
    return _health(request)


@health_router.get("/api/health")
def health_api(request: Request) -> dict[str, str]:
    return _health(request)


@router.post("/vendors", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
def create_vendor(
    payload: VendorCreate,
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VendorOut:
    try:
        vendor = services.create_vendor(db, principal.workspace_id, payload)
    except services.ServiceError as exc:
        raise _handle_service_error(exc) from exc
    return VendorOut.from_model(vendor)


@router.get("/vendors", response_model=list[VendorOut])
def list_vendors(
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VendorOut]:
    return [
        VendorOut.from_model(v)
        for v in services.list_vendors(db, principal.workspace_id)
    ]


@router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreate,
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    try:
        invoice = services.create_invoice(db, principal.workspace_id, payload)
    except services.ServiceError as exc:
        raise _handle_service_error(exc) from exc
    return InvoiceOut.from_model(invoice)


@router.get("/invoices", response_model=list[InvoiceOut])
def list_invoices(
    vendor_id: int | None = Query(default=None),
    invoice_status: InvoiceStatus | None = Query(default=None, alias="status"),
    overdue: bool | None = Query(default=None),
    today: date | None = Query(default=None, include_in_schema=False),
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InvoiceOut]:
    invoices = services.list_invoices(
        db,
        principal.workspace_id,
        vendor_id=vendor_id,
        status=invoice_status,
        overdue=overdue,
        today=today,
    )
    reference = today or date.today()
    return [InvoiceOut.from_model(inv, today=reference) for inv in invoices]


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(
    invoice_id: int,
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    try:
        invoice = services.get_invoice(db, principal.workspace_id, invoice_id)
    except services.ServiceError as exc:
        raise _handle_service_error(exc) from exc
    return InvoiceOut.from_model(invoice)


@router.patch("/invoices/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: int,
    payload: InvoiceUpdate,
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    try:
        invoice = services.update_invoice(db, principal.workspace_id, invoice_id, payload)
    except services.ServiceError as exc:
        raise _handle_service_error(exc) from exc
    return InvoiceOut.from_model(invoice)


@router.patch("/invoices/{invoice_id}/status", response_model=InvoiceOut)
def update_invoice_status(
    invoice_id: int,
    payload: InvoiceStatusUpdate,
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    try:
        invoice = services.update_invoice_status(
            db, principal.workspace_id, invoice_id, payload.status
        )
    except services.ServiceError as exc:
        raise _handle_service_error(exc) from exc
    return InvoiceOut.from_model(invoice)


@router.get("/summary", response_model=PayablesSummary)
def payables_summary(
    today: date | None = Query(default=None, include_in_schema=False),
    principal: SessionPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PayablesSummary:
    return PayablesSummary(
        **services.get_payables_summary(db, principal.workspace_id, today=today)
    )
