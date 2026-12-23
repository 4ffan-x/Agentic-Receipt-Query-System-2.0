from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.extraction.receipt_schema import (
    CURRENCY_MARKER_MAP,
    DEFAULT_CURRENCY,
    ReceiptLineItem,
    ReceiptSchema,
    detect_receipt_currency,
    normalize_amount,
    normalize_receipt_amounts,
)


@pytest.mark.parametrize(
    ("raw", "default_currency", "expected_currency", "expected_amount"),
    [
        ("1,944,000", "IDR", "IDR", "1944000"),
        ("1,23,456", "INR", "INR", "123456"),
        ("-3,200", "IDR", "IDR", "-3200"),
        ("60.000", "IDR", "IDR", "60000"),
        ("-60.000", "IDR", "IDR", "-60000"),
        ("45,000.00", "IDR", "IDR", "45000.00"),
        ("9.500,00", "IDR", "IDR", "9500.00"),
        ("91000", "IDR", "IDR", "91000"),
        ("12.34", "USD", "USD", "12.34"),
        ("12,34", "INR", "INR", "12.34"),
        ("Rp. 35.000", "IDR", "IDR", "35000"),
        ("₹ 1,234.50", "IDR", "INR", "1234.50"),
        ("1.234.567", "IDR", "IDR", "1234567"),
        ("1,234,567", "IDR", "IDR", "1234567"),
    ],
)
def test_normalizes_audited_amount_patterns(
    raw, default_currency, expected_currency, expected_amount
):
    result = normalize_amount(raw, default_currency=default_currency)

    assert result.raw == raw
    assert result.currency == expected_currency
    assert result.amount == Decimal(expected_amount)
    assert result.review_flags == []


@pytest.mark.parametrize(
    ("raw", "default_currency", "expected_reason"),
    [
        ("1.234", "USD", "AMBIGUOUS_SEPARATOR"),
        ("1,234", "INR", "AMBIGUOUS_SEPARATOR"),
        ("@120,000", "IDR", "MALFORMED"),
        ("[145,900]", "IDR", "MALFORMED"),
        ("@ 12.000", "IDR", "MALFORMED"),
        ("@11000", "IDR", "MALFORMED"),
        ("*46000", "IDR", "MALFORMED"),
        ("(0)", "IDR", "MALFORMED"),
        ("-2 600", "IDR", "MALFORMED"),
        ("0%", "IDR", "MALFORMED"),
        ("-", "IDR", "MALFORMED"),
        ("1,23,45", "IDR", "MALFORMED"),
        ("1.2345", "USD", "MALFORMED"),
        ("€100", "IDR", "UNRECOGNIZED_CURRENCY"),
        ("CAD 100", "IDR", "UNRECOGNIZED_CURRENCY"),
        ("$100", "IDR", "AMBIGUOUS_CURRENCY"),
    ],
)
def test_preserves_reviewable_raw_values_and_reason_codes(
    raw, default_currency, expected_reason
):
    result = normalize_amount(raw, default_currency=default_currency)

    assert result.raw == raw
    assert result.amount is None
    assert result.requires_review
    assert result.review_flags == [expected_reason]


@pytest.mark.parametrize(
    ("raw", "default_currency", "expected_currency", "expected_amount"),
    [
        ("Rs. 100", "IDR", "INR", "100"),
        ("$100", "USD", "USD", "100"),
        ("35.00", "IDR", "IDR", "35.00"),
    ],
)
def test_currency_configuration_resolves_supported_amounts(
    raw, default_currency, expected_currency, expected_amount
):
    result = normalize_amount(raw, default_currency=default_currency)

    assert result.currency == expected_currency
    assert result.amount == Decimal(expected_amount)
    assert not result.requires_review


def test_default_currency_is_idr_and_invalid_configuration_is_rejected():
    assert DEFAULT_CURRENCY == "IDR"

    with pytest.raises(ValueError, match="unsupported default currency"):
        normalize_amount("100", default_currency="CAD")


@pytest.mark.parametrize(
    ("marker", "expected_currency", "default_currency"),
    [
        ("₹", "INR", "IDR"),
        ("Rs", "INR", "IDR"),
        ("Rs.", "INR", "IDR"),
        ("INR", "INR", "IDR"),
        ("Rp", "IDR", "USD"),
        ("Rp.", "IDR", "USD"),
        ("IDR", "IDR", "USD"),
        ("$", "USD", "USD"),
        ("USD", "USD", "IDR"),
        ("JPY", "JPY", "IDR"),
    ],
)
def test_currency_marker_table_applies_header_currency_to_all_amounts(
    marker, expected_currency, default_currency
):
    result = normalize_receipt_amounts(
        {"menu.price": "100", "total": "200"},
        header_text=f"Receipt {marker}",
        default_currency=default_currency,
    )

    assert result.currency == expected_currency
    assert result.review_flags == []
    assert all(
        amount.currency == expected_currency
        and amount.amount is not None
        and not amount.requires_review
        for amount in result.amounts.values()
    )


def test_currency_is_detected_from_an_amount_field_and_applied_to_other_fields():
    result = normalize_receipt_amounts(
        {"menu.price": "Rp 35.000", "total": "40000"},
        default_currency="USD",
    )

    assert result.currency == "IDR"
    assert result.amounts["menu.price"].amount == Decimal("35000")
    assert result.amounts["total"].amount == Decimal("40000")
    assert result.amounts["total"].currency == "IDR"


def test_receipt_currency_conflicts_flag_every_amount():
    result = normalize_receipt_amounts(
        {"menu.price": "₹ 100", "total": "Rp 200"},
    )

    assert result.currency is None
    assert result.review_flags == ["CONFLICTING_CURRENCY"]
    for name, amount in result.amounts.items():
        assert amount.raw == {"menu.price": "₹ 100", "total": "Rp 200"}[name]
        assert amount.amount is None
        assert amount.review_flags == ["CONFLICTING_CURRENCY"]


def test_bare_dollar_marks_the_receipt_ambiguous_unless_default_is_usd():
    ambiguous = detect_receipt_currency({"total": "$100"}, default_currency="IDR")
    resolved = detect_receipt_currency({"total": "$100"}, default_currency="USD")

    assert ambiguous.currency is None
    assert ambiguous.review_flags == ["AMBIGUOUS_CURRENCY"]
    assert resolved.currency == "USD"
    assert resolved.review_flags == []


def test_dollar_in_discount_field_is_not_currency_evidence():
    result = detect_receipt_currency(
        {
            "gt_parse.menu.price": "60.000",
            "gt_parse.sub_total.discount_price": "-60.000 $",
            "gt_parse.total.total_price": "60.000",
        },
        header_text="",
        default_currency="IDR",
    )

    assert result.currency == "IDR"
    assert result.review_flags == []
    assert "$" not in result.detected_markers


def test_bare_dollar_in_item_or_total_price_field_stays_ambiguous():
    item_result = detect_receipt_currency(
        {"gt_parse.menu.0.price": "$100"},
        default_currency="IDR",
    )
    total_result = detect_receipt_currency(
        {"gt_parse.total.total_price": "$100"},
        default_currency="IDR",
    )

    assert item_result.review_flags == ["AMBIGUOUS_CURRENCY"]
    assert total_result.review_flags == ["AMBIGUOUS_CURRENCY"]


def test_currency_marker_table_can_be_extended_by_configuration():
    markers = {**CURRENCY_MARKER_MAP, "LOCAL": "INR"}
    result = normalize_receipt_amounts(
        {"total": "100"},
        header_text="LOCAL",
        currency_markers=markers,
    )

    assert result.currency == "INR"
    assert result.amounts["total"].amount == Decimal("100")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("60.000", 60000),
        ("91000", 91000),
        ("28,000", 28000),
        ("11,000", 11000),
        ("174,600", 174600),
        ("31.000", 31000),
        ("46,000", 46000),
        ("111,000", 111000),
        ("50,000", 50000),
        ("17,000", 17000),
        ("230,000", 230000),
        ("120,000", 120000),
        ("51.300", 51300),
        ("281,435", 281435),
        ("63.000", 63000),
    ],
)
def test_all_15_user_verified_receipt_totals(raw, expected):
    result = normalize_amount(raw)

    assert result.amount == Decimal(expected)
    assert result.review_flags == []


def test_receipt_schema_allows_missing_optional_metadata_and_serializes_iso_date():
    receipt = ReceiptSchema(
        date="2026-12-21",
        total=Decimal("174600"),
        line_items=[
            ReceiptLineItem(name="coffee", quantity=Decimal("2"), unit_price=Decimal("82000"))
        ],
    )

    assert receipt.vendor is None
    assert receipt.currency is None
    assert receipt.date == date(2026, 12, 21)
    assert receipt.model_dump(mode="json")["date"] == "2026-12-21"


def test_receipt_schema_rejects_invalid_date():
    with pytest.raises(ValidationError):
        ReceiptSchema(date="not-a-date")
