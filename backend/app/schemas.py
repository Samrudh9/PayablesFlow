from datetime import date, datetime

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Invoice, InvoiceStatus, Vendor
from app.money import AmountError, paise_to_amount, parse_amount_to_paise


def _validate_amount(value: str) -> str:
    try:
        parse_amount_to_paise(value)
    except AmountError as exc:
        raise ValueError(str(exc)) from exc
    return value.strip()


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email")
    @classmethod
    def strip_email(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Email cannot be blank")
        return stripped


class AuthUser(BaseModel):
    email: str


def validate_password_strength(password: str) -> str:
    if (
        len(password) < 8
        or not any(char.islower() for char in password)
        or not any(char.isupper() for char in password)
        or not any(char.isdigit() for char in password)
    ):
        raise ValueError(
            "Password must be at least 8 characters and include uppercase, lowercase, and a number"
        )
    return password


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    email: str = Field(min_length=3, max_length=254)
    business_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name", "business_name")
    @classmethod
    def strip_required_text(cls, value: str, info) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            label = "Full name" if info.field_name == "full_name" else "Business name"
            raise ValueError(f"{label} must be at least 2 characters")
        return stripped

    @field_validator("email")
    @classmethod
    def validate_and_normalize_email(cls, value: str) -> str:
        try:
            validated = validate_email(
                value.strip(),
                check_deliverability=False,
                test_environment=True,
            )
        except EmailNotValidError as exc:
            raise ValueError("Enter a valid email address") from exc
        return validated.normalized.lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_strength(value)


class VendorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Vendor name cannot be blank")
        return stripped


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str | None
    phone: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, vendor: Vendor) -> "VendorOut":
        return cls.model_validate(vendor)


class InvoiceCreate(BaseModel):
    vendor_id: int = Field(gt=0)
    invoice_number: str = Field(min_length=1, max_length=100)
    amount: str
    issue_date: date
    due_date: date
    description: str | None = None

    @field_validator("invoice_number")
    @classmethod
    def strip_invoice_number(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Invoice number cannot be blank")
        return stripped

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: str) -> str:
        return _validate_amount(value)


class InvoiceUpdate(BaseModel):
    invoice_number: str | None = Field(default=None, min_length=1, max_length=100)
    amount: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    description: str | None = None

    @field_validator("invoice_number")
    @classmethod
    def strip_invoice_number(cls, value: str | None) -> str | None:
        if value is None:
            return value
        stripped = value.strip()
        if not stripped:
            raise ValueError("Invoice number cannot be blank")
        return stripped

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _validate_amount(value)


class InvoiceStatusUpdate(BaseModel):
    status: InvoiceStatus


class InvoiceOut(BaseModel):
    id: int
    vendor_id: int
    vendor_name: str
    invoice_number: str
    amount: str
    currency: str
    issue_date: date
    due_date: date
    description: str | None
    status: InvoiceStatus
    is_overdue: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, invoice: Invoice, today: date | None = None) -> "InvoiceOut":
        reference = today or date.today()
        status = InvoiceStatus(invoice.status)
        is_overdue = status in (InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.APPROVED) and invoice.due_date < reference
        return cls(
            id=invoice.id,
            vendor_id=invoice.vendor_id,
            vendor_name=invoice.vendor.name,
            invoice_number=invoice.invoice_number,
            amount=paise_to_amount(invoice.amount_paise),
            currency=invoice.currency,
            issue_date=invoice.issue_date,
            due_date=invoice.due_date,
            description=invoice.description,
            status=status,
            is_overdue=is_overdue,
            created_at=invoice.created_at,
            updated_at=invoice.updated_at,
        )


class PayablesSummary(BaseModel):
    currency: str = "INR"
    as_of: date
    total_vendors: int
    total_invoices: int
    counts_by_status: dict[str, int]
    total_payable_amount: str
    overdue_amount: str
    overdue_count: int
    paid_amount: str
    amounts_by_status: dict[str, str]
