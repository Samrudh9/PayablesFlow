import re
from decimal import Decimal

PAISE_PER_RUPEE = Decimal("100")
QUANTUM = Decimal("0.01")
_AMOUNT_PATTERN = re.compile(r"^\d+(\.\d{1,2})?$")


class AmountError(ValueError):
    pass


def parse_amount_to_paise(value: str) -> int:
    if not isinstance(value, str):
        raise AmountError("Amount must be provided as a decimal string, e.g. '25000.00'")
    text = value.strip()
    if not _AMOUNT_PATTERN.match(text):
        raise AmountError(
            "Amount must be a non-negative decimal string with at most two decimal places"
        )
    decimal_value = Decimal(text)
    if not decimal_value.is_finite():
        raise AmountError("Amount must be a finite number")
    if decimal_value < 0:
        raise AmountError("Amount cannot be negative")
    paise = decimal_value * PAISE_PER_RUPEE
    if paise != paise.to_integral_value():
        raise AmountError("Amount cannot have more than two decimal places")
    return int(paise)


def paise_to_amount(paise: int) -> str:
    if not isinstance(paise, int):
        raise AmountError("Paise must be an integer")
    value = (Decimal(paise) / PAISE_PER_RUPEE).quantize(QUANTUM)
    return f"{value:.2f}"
