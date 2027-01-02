import argparse
import json
from datetime import date, timedelta

from sqlalchemy import select

from app import services
from app.config import Settings, get_settings
from app.db import configure_database
from app.models import Invoice, InvoiceStatus, Vendor, Workspace, WorkspaceMembership
from app.schemas import InvoiceCreate, VendorCreate

DEMO_VENDORS = [
    ("Sunrise Supplies", "billing@sunrisesupplies.example", "+91 98765 43210"),
    ("Metro Logistics", "accounts@metrologistics.example", "+91 91234 56789"),
    ("Bluewave Office Services", "hello@bluewave.example", "+91 99887 76655"),
]

DEMO_INVOICES = [
    {
        "vendor": "Sunrise Supplies",
        "invoice_number": "DEMO-1001",
        "amount": "12500.50",
        "issue_offset": -2,
        "due_offset": 28,
        "description": "Office stationery and pantry supplies",
        "status": InvoiceStatus.DRAFT,
    },
    {
        "vendor": "Metro Logistics",
        "invoice_number": "DEMO-1002",
        "amount": "48000.00",
        "issue_offset": -10,
        "due_offset": 10,
        "description": "Monthly freight charges",
        "status": InvoiceStatus.PENDING_APPROVAL,
    },
    {
        "vendor": "Metro Logistics",
        "invoice_number": "DEMO-1003",
        "amount": "18999.50",
        "issue_offset": -40,
        "due_offset": -5,
        "description": "Warehouse rent",
        "status": InvoiceStatus.PENDING_APPROVAL,
    },
    {
        "vendor": "Bluewave Office Services",
        "invoice_number": "DEMO-1004",
        "amount": "72500.00",
        "issue_offset": -15,
        "due_offset": 15,
        "description": "Quarterly IT maintenance",
        "status": InvoiceStatus.APPROVED,
    },
    {
        "vendor": "Sunrise Supplies",
        "invoice_number": "DEMO-1005",
        "amount": "3200.00",
        "issue_offset": -20,
        "due_offset": 5,
        "description": "Duplicate billing",
        "status": InvoiceStatus.REJECTED,
    },
    {
        "vendor": "Bluewave Office Services",
        "invoice_number": "DEMO-1006",
        "amount": "56000.00",
        "issue_offset": -30,
        "due_offset": -10,
        "description": "Annual insurance premium",
        "status": InvoiceStatus.PAID,
    },
]

TRANSITIONS = {
    InvoiceStatus.DRAFT: [],
    InvoiceStatus.PENDING_APPROVAL: [InvoiceStatus.PENDING_APPROVAL],
    InvoiceStatus.APPROVED: [InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED],
    InvoiceStatus.REJECTED: [InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.REJECTED],
    InvoiceStatus.PAID: [InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED, InvoiceStatus.PAID],
}


def init_db(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    database = configure_database(settings)
    database.migrate()


def seed_demo(settings: Settings | None = None, today: date | None = None) -> dict[str, int]:
    settings = settings or get_settings()
    database = configure_database(settings)
    database.migrate()
    reference = today or date.today()
    result = {
        "vendors_created": 0,
        "vendors_existing": 0,
        "invoices_created": 0,
        "invoices_existing": 0,
    }

    with database.session_scope() as session:
        workspace = services.get_or_create_demo_workspace(session)
        existing_names = set(
            session.scalars(
                select(Vendor.name).where(Vendor.workspace_id == workspace.id)
            )
        )
        for name, email, phone in DEMO_VENDORS:
            if name in existing_names:
                result["vendors_existing"] += 1
                continue
            services.create_vendor(
                session,
                workspace.id,
                VendorCreate(name=name, email=email, phone=phone),
            )
            result["vendors_created"] += 1

        vendor_ids = {
            v.name: v.id
            for v in session.scalars(
                select(Vendor).where(Vendor.workspace_id == workspace.id)
            )
        }

        for spec in DEMO_INVOICES:
            vendor_id = vendor_ids[spec["vendor"]]
            duplicate = session.scalar(
                select(Invoice.id).where(
                    Invoice.workspace_id == workspace.id,
                    Invoice.vendor_id == vendor_id,
                    Invoice.invoice_number == spec["invoice_number"],
                )
            )
            if duplicate is not None:
                result["invoices_existing"] += 1
                continue

            invoice = services.create_invoice(
                session,
                workspace.id,
                InvoiceCreate(
                    vendor_id=vendor_id,
                    invoice_number=spec["invoice_number"],
                    amount=spec["amount"],
                    issue_date=reference + timedelta(days=spec["issue_offset"]),
                    due_date=reference + timedelta(days=spec["due_offset"]),
                    description=spec["description"],
                ),
            )
            target_status: InvoiceStatus = spec["status"]
            for next_status in TRANSITIONS[target_status]:
                services.update_invoice_status(session, workspace.id, invoice.id, next_status)
            result["invoices_created"] += 1

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PayablesFlow database maintenance commands")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init-db", help="Create database tables if they do not exist")
    subparsers.add_parser(
        "seed-demo",
        help="Insert demo vendors and invoices idempotently (existing records are kept)",
    )
    args = parser.parse_args(argv)

    if args.command == "init-db":
        init_db()
        print(json.dumps({"status": "ok", "action": "init-db"}))
        return 0

    if args.command == "seed-demo":
        result = seed_demo()
        print(json.dumps({"status": "ok", "action": "seed-demo", **result}))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
