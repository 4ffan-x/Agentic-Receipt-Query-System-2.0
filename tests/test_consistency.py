from datetime import date
from decimal import Decimal

import pytest

from src.extraction.consistency import (
    ConsistencyConfig,
    check_date_plausible,
    check_items_match_subtotal,
    check_summary_matches_total,
    check_total_positive,
    evaluate_receipt,
)
from src.extraction.receipt_schema import (
    NormalizedAmount,
    normalize_amount,
    normalize_receipt_amounts,
)
from scripts.audit_consistency import (
    _line_item_paths,
    _menu_discount_amount,
)


def amount(raw, currency="IDR"):
    return normalize_amount(raw, default_currency=currency)


@pytest.mark.parametrize(
    ("total", "status", "reason"),
    [
        (None, "fail", "TOTAL_MISSING"),
        (amount("0"), "fail", "TOTAL_NOT_POSITIVE"),
        (amount("-1"), "fail", "TOTAL_NOT_POSITIVE"),
        (amount("1"), "pass", "TOTAL_POSITIVE"),
        (
            NormalizedAmount(
                raw="*100",
                amount=None,
                currency="IDR",
                review_flags=["MALFORMED"],
            ),
            "not_verifiable",
            "MALFORMED",
        ),
    ],
)
def test_total_presence_positivity_and_normalization_flags(total, status, reason):
    result = check_total_positive(total)

    assert result.status == status
    assert result.reason_code == reason


def test_items_match_subtotal_with_rounding_tolerance_and_exact_mismatch():
    items = [amount("100"), amount("200")]
    subtotal = amount("301")

    rounded = check_items_match_subtotal(items, subtotal, "IDR")
    exact = check_items_match_subtotal(
        items, subtotal, "IDR", tolerance_mode="exact"
    )

    assert rounded.status == "pass"
    assert rounded.tolerance == Decimal("1")
    assert exact.status == "fail"
    assert exact.reason_code == "ITEMS_SUM_MISMATCH"


def test_missing_or_unparseable_items_are_not_verifiable():
    subtotal = amount("100")

    missing = check_items_match_subtotal(None, subtotal, "IDR")
    flagged = check_items_match_subtotal(
        [amount("@100")], subtotal, "IDR"
    )
    no_subtotal = check_items_match_subtotal([amount("100")], None, "IDR")

    assert [missing.status, flagged.status, no_subtotal.status] == [
        "not_verifiable",
        "not_verifiable",
        "not_verifiable",
    ]
    assert all(
        result.reason_code == "ITEMS_UNVERIFIABLE"
        for result in (missing, flagged, no_subtotal)
    )


def test_recorded_discount_can_reconcile_items_to_subtotal():
    result = check_items_match_subtotal(
        [amount("85500"), amount("85500")],
        amount("85500"),
        "IDR",
        discount=amount("-85500"),
    )

    assert result.status == "pass"
    assert result.actual == Decimal("85500")


def test_items_equal_subtotal_pass_even_when_discount_is_recorded():
    result = check_items_match_subtotal(
        [amount("100"), amount("200")],
        amount("300"),
        "IDR",
        discount=amount("50"),
    )

    assert result.status == "pass"
    assert result.actual == Decimal("300")


def test_items_over_subtotal_without_discount_are_not_verifiable():
    result = check_items_match_subtotal(
        [amount("100"), amount("200")],
        amount("250"),
        "IDR",
    )

    assert result.status == "not_verifiable"
    assert result.reason_code == "POSSIBLE_UNRECORDED_DISCOUNT"


def test_items_below_subtotal_without_discount_still_fail():
    result = check_items_match_subtotal(
        [amount("100"), amount("200")],
        amount("350"),
        "IDR",
    )

    assert result.status == "fail"
    assert result.reason_code == "ITEMS_SUM_MISMATCH"


def test_discount_that_does_not_reconcile_still_fails():
    result = check_items_match_subtotal(
        [amount("100"), amount("200")],
        amount("250"),
        "IDR",
        discount=amount("-25"),
    )

    assert result.status == "fail"
    assert result.reason_code == "ITEMS_SUM_MISMATCH"


def test_unparseable_discount_makes_item_comparison_not_verifiable():
    result = check_items_match_subtotal(
        [amount("100"), amount("200")],
        amount("250"),
        "IDR",
        discount=amount("-2 600"),
    )

    assert result.status == "not_verifiable"
    assert result.reason_code == "MALFORMED"


def test_menu_level_discount_fields_reconcile_with_subtotal():
    menu = [
        {"price": "85,500"},
        {"price": "85,500", "discountprice": "-85,500"},
    ]
    fields = {
        "gt_parse.menu.0.price": "85,500",
        "gt_parse.menu.1.price": "85,500",
        "gt_parse.menu.1.discountprice": "-85,500",
    }
    normalized = normalize_receipt_amounts(fields).amounts
    items = _line_item_paths(menu, normalized)
    discount = _menu_discount_amount(menu, normalized)

    result = check_items_match_subtotal(
        items,
        amount("85,500"),
        "IDR",
        discount=discount,
    )

    assert discount is not None
    assert discount.amount == Decimal("85500")
    assert result.status == "pass"


def test_unit_price_without_line_price_is_multiplied_by_quantity():
    menu = [
        {"price": "65,000", "cnt": "1"},
        {"unitprice": "4,000", "cnt": "2"},
        {"price": "65,000", "cnt": "1"},
    ]
    normalized = {
        "gt_parse.menu.0.price": amount("65,000"),
        "gt_parse.menu.1.unitprice": amount("4,000"),
        "gt_parse.menu.2.price": amount("65,000"),
    }

    items = _line_item_paths(menu, normalized)

    assert sum((item.amount for item in items), Decimal("0")) == Decimal("138000")


def test_two_decimal_currency_uses_one_cent_rounding_tolerance():
    result = check_items_match_subtotal(
        [amount("1.00", "USD")],
        amount("1.01", "USD"),
        "USD",
    )

    assert result.status == "pass"
    assert result.tolerance == Decimal("0.01")


@pytest.mark.parametrize(
    ("currency", "items_total", "subtotal_value", "mode", "status"),
    [
        ("IDR", "1000", "1005", "relative_0.5%", "pass"),
        ("IDR", "1000", "1010", "relative_1%", "pass"),
        ("IDR", "1000", "1005", "exact", "fail"),
        ("USD", "100.00", "100.40", "relative_0.5%", "pass"),
    ],
)
def test_informational_tolerance_modes(
    currency, items_total, subtotal_value, mode, status
):
    result = check_items_match_subtotal(
        [amount(items_total, currency)],
        amount(subtotal_value, currency),
        currency,
        tolerance_mode=mode,
    )

    assert result.status == status


def test_summary_formula_includes_tax_service_and_discount():
    result = check_summary_matches_total(
        subtotal=amount("1000"),
        tax=amount("100"),
        service_charge=amount("50"),
        discount=amount("25"),
        total=amount("1125"),
        currency="IDR",
    )

    assert result.status == "pass"
    assert result.expected == Decimal("1125")


def test_summary_discount_is_subtracted_by_its_magnitude():
    result = check_summary_matches_total(
        subtotal=amount("1000"),
        tax=amount("100"),
        service_charge=amount("50"),
        discount=amount("-25"),
        total=amount("1125"),
        currency="IDR",
    )

    assert result.status == "pass"
    assert result.expected == Decimal("1125")


def test_missing_summary_component_is_not_verifiable():
    result = check_summary_matches_total(
        subtotal=amount("1000"),
        tax=amount("100"),
        service_charge=None,
        discount=amount("25"),
        total=amount("1075"),
        currency="IDR",
    )

    assert result.status == "not_verifiable"
    assert result.reason_code == "SUMMARY_UNVERIFIABLE"


def test_summary_mismatch_fails():
    result = check_summary_matches_total(
        subtotal=amount("1000"),
        tax=amount("100"),
        service_charge=amount("50"),
        discount=amount("25"),
        total=amount("1200"),
        currency="IDR",
        tolerance_mode="exact",
    )

    assert result.status == "fail"
    assert result.reason_code == "SUMMARY_MISMATCH"


@pytest.mark.parametrize(
    ("raw_date", "status", "reason"),
    [
        (None, "not_verifiable", "DATE_MISSING"),
        ("not-a-date", "fail", "DATE_IMPLAUSIBLE"),
        ("1999-12-31", "fail", "DATE_IMPLAUSIBLE"),
        ("2027-01-01", "fail", "DATE_IMPLAUSIBLE"),
        ("2026-01-01", "pass", "DATE_PLAUSIBLE"),
    ],
)
def test_date_plausibility(raw_date, status, reason):
    result = check_date_plausible(raw_date, today=date(2026, 12, 31))

    assert result.status == status
    assert result.reason_code == reason


def test_total_flag_causes_review_but_unverifiable_checks_do_not():
    flagged_total = NormalizedAmount(
        raw="*100",
        amount=None,
        currency="IDR",
        review_flags=["MALFORMED"],
    )
    result = evaluate_receipt("flagged", total=flagged_total)
    unverifiable_only = evaluate_receipt("unverifiable", total=amount("100"))

    assert result.decision == "needs_review"
    assert unverifiable_only.decision == "not_verifiable"


def test_possible_unrecorded_discount_does_not_send_receipt_to_review():
    result = evaluate_receipt(
        "unknown-discount",
        total=amount("250"),
        items=[amount("100"), amount("200")],
        subtotal=amount("250"),
    )

    items_check = next(check for check in result.checks if check.name == "items_vs_subtotal")
    assert items_check.status == "not_verifiable"
    assert items_check.reason_code == "POSSIBLE_UNRECORDED_DISCOUNT"
    assert result.decision == "not_verifiable"


def test_valid_receipt_with_checkable_items_is_accepted():
    result = evaluate_receipt(
        "valid",
        total=amount("300"),
        items=[amount("100"), amount("200")],
        subtotal=amount("300"),
    )

    assert result.decision == "accepted"
