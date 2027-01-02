from datetime import date
from hmac import compare_digest
from typing import Any

from pydantic import ValidationError
from starlette.types import ASGIApp, Receive, Scope, Send

from app import services
from app.db import get_database
from app.models import InvoiceStatus
from app.schemas import (
    InvoiceCreate,
    InvoiceOut,
    InvoiceUpdate,
    PayablesSummary,
    VendorCreate,
    VendorOut,
)


class MCPPathNormalizationMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            if scope.get("raw_path") == b"/mcp":
                scope["raw_path"] = b"/mcp/"
        await self.app(scope, receive, send)


class BearerAuthMiddleware:
    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        authorization = ""
        for key, value in scope.get("headers", []):
            if key.lower() == b"authorization":
                authorization = value.decode("latin-1")
                break

        scheme, _, credentials = authorization.partition(" ")
        if scheme.lower() != "bearer" or not compare_digest(
            credentials.encode("utf-8"), self.token.encode("utf-8")
        ):
            body = b'{"detail":"Invalid or missing bearer token"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"www-authenticate", b"Bearer"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)


def _parse_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be an ISO date (YYYY-MM-DD)") from exc


def _parse_status(value: str) -> InvoiceStatus:
    try:
        return InvoiceStatus(value)
    except ValueError as exc:
        allowed = ", ".join(s.value for s in InvoiceStatus)
        raise ValueError(f"Invalid status '{value}'. Allowed values: {allowed}") from exc


def build_mcp_server(workspace_slug: str = "demo"):
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    mcp = MCPServer(
        name="PayablesFlow",
        instructions=(
            "Manage vendor invoices and payment obligations in PayablesFlow. "
            "All amounts are INR decimal strings such as '25000.00'. "
            "Invoice statuses flow strictly: draft -> pending_approval -> approved -> paid, "
            "or pending_approval -> rejected. Invoices start as draft and only drafts can be edited."
        ),
    )

    def _workspace_id(session) -> int:
        if workspace_slug == services.DEMO_WORKSPACE_SLUG:
            return services.get_or_create_demo_workspace(session).id
        workspace = services.get_workspace_by_slug(session, workspace_slug)
        if workspace is None:
            raise ToolError(f"MCP workspace '{workspace_slug}' does not exist")
        return workspace.id

    def _translate(exc: Exception) -> ToolError:
        if isinstance(exc, ValidationError):
            messages = "; ".join(
                f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
            )
            return ToolError(f"Validation error: {messages}")
        return ToolError(str(exc))

    @mcp.tool()
    def create_vendor(
        name: str, email: str | None = None, phone: str | None = None
    ) -> dict[str, Any]:
        """Create a vendor. Returns the created vendor with its id."""
        try:
            payload = VendorCreate(name=name, email=email, phone=phone)
            with get_database().session_scope() as session:
                vendor = services.create_vendor(session, _workspace_id(session), payload)
                return VendorOut.from_model(vendor).model_dump(mode="json")
        except (ValidationError, services.ServiceError) as exc:
            raise _translate(exc) from exc

    @mcp.tool()
    def list_vendors() -> list[dict[str, Any]]:
        """List all vendors."""
        try:
            with get_database().session_scope() as session:
                return [
                    VendorOut.from_model(v).model_dump(mode="json")
                    for v in services.list_vendors(session, _workspace_id(session))
                ]
        except services.ServiceError as exc:
            raise _translate(exc) from exc

    @mcp.tool()
    def create_invoice(
        vendor_id: int,
        invoice_number: str,
        amount: str,
        issue_date: str,
        due_date: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Create a draft invoice for an existing vendor.

        amount: INR decimal string with up to 2 decimal places, e.g. "25000.00".
        issue_date / due_date: ISO dates (YYYY-MM-DD); due_date cannot precede issue_date.
        invoice_number must be unique per vendor.
        """
        try:
            payload = InvoiceCreate(
                vendor_id=vendor_id,
                invoice_number=invoice_number,
                amount=amount,
                issue_date=_parse_date(issue_date, "issue_date"),
                due_date=_parse_date(due_date, "due_date"),
                description=description,
            )
            with get_database().session_scope() as session:
                invoice = services.create_invoice(
                    session, _workspace_id(session), payload
                )
                return InvoiceOut.from_model(invoice).model_dump(mode="json")
        except (ValidationError, ValueError, services.ServiceError) as exc:
            raise _translate(exc) from exc

    @mcp.tool()
    def list_invoices(
        vendor_id: int | None = None,
        status: str | None = None,
        overdue: bool | None = None,
    ) -> list[dict[str, Any]]:
        """List invoices, optionally filtered by vendor, status, or overdue flag."""
        try:
            parsed_status = _parse_status(status) if status is not None else None
            with get_database().session_scope() as session:
                invoices = services.list_invoices(
                    session,
                    _workspace_id(session),
                    vendor_id=vendor_id,
                    status=parsed_status,
                    overdue=overdue,
                )
                return [InvoiceOut.from_model(inv).model_dump(mode="json") for inv in invoices]
        except (ValueError, services.ServiceError) as exc:
            raise _translate(exc) from exc

    @mcp.tool()
    def update_invoice(
        invoice_id: int,
        invoice_number: str | None = None,
        amount: str | None = None,
        issue_date: str | None = None,
        due_date: str | None = None,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Edit financial details of a draft invoice. Non-draft invoices cannot be edited."""
        try:
            update_fields: dict[str, Any] = {}
            if invoice_number is not None:
                update_fields["invoice_number"] = invoice_number
            if amount is not None:
                update_fields["amount"] = amount
            if issue_date is not None:
                update_fields["issue_date"] = _parse_date(issue_date, "issue_date")
            if due_date is not None:
                update_fields["due_date"] = _parse_date(due_date, "due_date")
            if description is not None:
                update_fields["description"] = description
            payload = InvoiceUpdate(**update_fields)
            with get_database().session_scope() as session:
                invoice = services.update_invoice(
                    session, _workspace_id(session), invoice_id, payload
                )
                return InvoiceOut.from_model(invoice).model_dump(mode="json")
        except (ValidationError, ValueError, services.ServiceError) as exc:
            raise _translate(exc) from exc

    @mcp.tool()
    def update_invoice_status(invoice_id: int, status: str) -> dict[str, Any]:
        """Transition an invoice status.

        Allowed: draft -> pending_approval; pending_approval -> approved or rejected;
        approved -> paid. Rejected and paid are terminal.
        """
        try:
            new_status = _parse_status(status)
            with get_database().session_scope() as session:
                invoice = services.update_invoice_status(
                    session, _workspace_id(session), invoice_id, new_status
                )
                return InvoiceOut.from_model(invoice).model_dump(mode="json")
        except (ValidationError, ValueError, services.ServiceError) as exc:
            raise _translate(exc) from exc

    @mcp.tool()
    def get_payables_summary() -> dict[str, Any]:
        """Return financial summary: counts and amounts by status, total payable, overdue, paid."""
        try:
            with get_database().session_scope() as session:
                return PayablesSummary(
                    **services.get_payables_summary(session, _workspace_id(session))
                ).model_dump(mode="json")
        except services.ServiceError as exc:
            raise _translate(exc) from exc

    return mcp


def build_mcp_app(mcp, allowed_hosts: list[str], allowed_origins: list[str]):
    from mcp.server.transport_security import TransportSecuritySettings

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(allowed_hosts),
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )
    return mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=security,
    )
