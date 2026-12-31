from decimal import Decimal

import pytest

from app.money import AmountError, paise_to_amount, parse_amount_to_paise


@pytest.mark.parametrize(
    ("amount", "paise"),
    [
        ("0.00", 0),
        ("0.01", 1),
        ("0.10", 10),
        ("19.99", 1999),
        ("100", 10000),
        ("25000.00", 2500000),
        ("25000.5", 2500050),
        ("9999999999.99", 999999999999),
    ],
)
def test_parse_amount_to_paise(amount, paise):
    assert parse_amount_to_paise(amount) == paise


@pytest.mark.parametrize(
    ("paise", "amount"),
    [
        (0, "0.00"),
        (1, "0.01"),
        (10, "0.10"),
        (1999, "19.99"),
        (2500000, "25000.00"),
        (999999999999, "9999999999.99"),
    ],
)
def test_paise_to_amount(paise, amount):
    assert paise_to_amount(paise) == amount


def test_round_trip_precision():
    for raw in ["0.01", "0.10", "1.00", "123456.78", "9999999999.99"]:
        paise = parse_amount_to_paise(raw)
        assert paise_to_amount(paise) == f"{Decimal(raw):.2f}"
        assert parse_amount_to_paise(paise_to_amount(paise)) == paise


@pytest.mark.parametrize(
    "bad",
    ["-1.00", "-0.01", "1.999", "0.001", "1.", ".50", "abc", "", "1e2", "+5.00", "1,000.00", "10.000"],
)
def test_rejects_invalid_amounts(bad):
    with pytest.raises(AmountError):
        parse_amount_to_paise(bad)


def test_rejects_non_string_amount():
    with pytest.raises(AmountError):
        parse_amount_to_paise(100)  # type: ignore[arg-type]
    with pytest.raises(AmountError):
        parse_amount_to_paise(10.5)  # type: ignore[arg-type]


def test_no_float_artifacts():
    assert parse_amount_to_paise("19.99") == 1999
    assert paise_to_amount(parse_amount_to_paise("19.99")) == "19.99"
    assert paise_to_amount(parse_amount_to_paise("0.29")) == "0.29"
