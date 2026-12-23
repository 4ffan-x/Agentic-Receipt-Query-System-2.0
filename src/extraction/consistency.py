"""Deterministic receipt consistency checks."""

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any
from typing import Literal

from pydantic import BaseModel, Field

from src.extraction.receipt_schema import NormalizedAmount
from src.extraction.receipt_schema import (
    DEFAULT_CURRENCY,
    normalize_receipt_amounts,
)

CheckStatus = Literal["pass", "fail", "not_verifiable"]
ReceiptDecision = Literal["accepted", "needs_review", "not_verifiable"]
ToleranceMode = Literal["rounding", "exact", "relative_0.5%", "relative_1%"]


class ConsistencyConfig(BaseModel):
    rounding_tolerance_by_currency: dict[str, Decimal] = Field(
        default_factory=lambda: {
            "IDR": Decimal("1"),
            "JPY": Decimal("1"),
            "INR": Decimal("0.01"),
            "USD": Decimal("0.01"),
        }
    )
    minimum_date: date = date(2000, 1, 1)

    def tolerance_for(
        self,
        expected: Decimal,
        currency: str,
        mode: ToleranceMode,
    ) -> Decimal:
        if mode == "exact":
            return Decimal("0")
        if mode == "relative_0.5%":
            return abs(expected) * Decimal("0.005")
        if mode == "relative_1%":
            return abs(expected) * Decimal("0.01")
        try:
            tolerance = self.rounding_tolerance_by_currency[currency]
        except KeyError as exc:
            raise ValueError(f"no rounding tolerance configured for {currency}") from exc
        if tolerance < 0:
            raise ValueError("rounding tolerances must be non-negative")
        return tolerance


class ConsistencyCheck(BaseModel):
    name: str
    status: CheckStatus
    reason_code: str
    actual: Decimal | str | None = None
    expected: Decimal | str | None = None
    tolerance: Decimal | None = None


class ReceiptConsistencyReport(BaseModel):
    receipt_id: str
    decision: ReceiptDecision
    checks: list[ConsistencyCheck]
    total_review_flags: list[str] = Field(default_factory=list)


class ParsedReceiptValidation(BaseModel):
    decision: ReceiptDecision
    report: ReceiptConsistencyReport
    currency: str | None
    normalized_values: dict[str, dict[str, Any]]


def _check(
    name: str,
    status: CheckStatus,
    reason_code: str,
    actual: Decimal | str | None = None,
    expected: Decimal | str | None = None,
    tolerance: Decimal | None = None,
) -> ConsistencyCheck:
    return ConsistencyCheck(
        name=name,
        status=status,
        reason_code=reason_code,
        actual=actual,
        expected=expected,
        tolerance=tolerance,
    )


def _amount_check(
    name: str,
    actual: Decimal,
    expected: Decimal,
    currency: str,
    config: ConsistencyConfig,
    tolerance_mode: ToleranceMode,
    mismatch_reason: str,
) -> ConsistencyCheck:
    tolerance = config.tolerance_for(expected, currency, tolerance_mode)
    if abs(actual - expected) <= tolerance:
        return _check(name, "pass", "CHECK_PASSED", actual, expected, tolerance)
    return _check(name, "fail", mismatch_reason, actual, expected, tolerance)


def check_total_positive(total: NormalizedAmount | None) -> ConsistencyCheck:
    if total is None:
        return _check("total_positive", "fail", "TOTAL_MISSING")
    if total.amount is None:
        reason = total.review_flags[0] if total.review_flags else "TOTAL_UNVERIFIABLE"
        return _check("total_positive", "not_verifiable", reason, total.raw)
    if total.amount <= 0:
        return _check(
            "total_positive",
            "fail",
            "TOTAL_NOT_POSITIVE",
            total.amount,
            Decimal("0"),
        )
    return _check(
        "total_positive",
        "pass",
        "TOTAL_POSITIVE",
        total.amount,
        Decimal("0"),
    )


def check_date_plausible(
    receipt_date: date | datetime | str | None,
    today: date | None = None,
    config: ConsistencyConfig | None = None,
) -> ConsistencyCheck:
    config = config or ConsistencyConfig()
    if receipt_date is None or receipt_date == "":
        return _check("date_plausible", "not_verifiable", "DATE_MISSING")

    parsed_date: date
    if isinstance(receipt_date, datetime):
        parsed_date = receipt_date.date()
    elif isinstance(receipt_date, date):
        parsed_date = receipt_date
    elif isinstance(receipt_date, str):
        try:
            parsed_date = date.fromisoformat(receipt_date)
        except ValueError:
            return _check(
                "date_plausible", "fail", "DATE_IMPLAUSIBLE", receipt_date
            )
    else:
        return _check(
            "date_plausible",
            "fail",
            "DATE_IMPLAUSIBLE",
            str(receipt_date),
        )

    current_date = today or date.today()
    if parsed_date < config.minimum_date or parsed_date > current_date:
        return _check(
            "date_plausible",
            "fail",
            "DATE_IMPLAUSIBLE",
            parsed_date.isoformat(),
            f"{config.minimum_date.isoformat()}..{current_date.isoformat()}",
        )
    return _check(
        "date_plausible",
        "pass",
        "DATE_PLAUSIBLE",
        parsed_date.isoformat(),
    )


def check_items_match_subtotal(
    items: list[NormalizedAmount] | None,
    subtotal: NormalizedAmount | None,
    currency: str,
    config: ConsistencyConfig | None = None,
    tolerance_mode: ToleranceMode = "rounding",
    discount: NormalizedAmount | None = None,
) -> ConsistencyCheck:
    config = config or ConsistencyConfig()
    if subtotal is None or not items:
        return _check("items_vs_subtotal", "not_verifiable", "ITEMS_UNVERIFIABLE")
    if subtotal.amount is None or subtotal.requires_review:
        return _check(
            "items_vs_subtotal",
            "not_verifiable",
            subtotal.review_flags[0] if subtotal.review_flags else "ITEMS_UNVERIFIABLE",
        )
    if any(item.amount is None or item.requires_review for item in items):
        return _check("items_vs_subtotal", "not_verifiable", "ITEMS_UNVERIFIABLE")
    if discount is not None and (discount.amount is None or discount.requires_review):
        reason = discount.review_flags[0] if discount.review_flags else "ITEMS_UNVERIFIABLE"
        return _check("items_vs_subtotal", "not_verifiable", reason)

    items_sum = sum((item.amount for item in items if item.amount is not None), Decimal(0))
    tolerance = config.tolerance_for(subtotal.amount, currency, tolerance_mode)
    if abs(items_sum - subtotal.amount) <= tolerance:
        return _check(
            "items_vs_subtotal",
            "pass",
            "CHECK_PASSED",
            items_sum,
            subtotal.amount,
            tolerance,
        )
    if discount is not None:
        discounted_sum = items_sum - abs(discount.amount)
        if abs(discounted_sum - subtotal.amount) <= tolerance:
            return _check(
                "items_vs_subtotal",
                "pass",
                "CHECK_PASSED",
                discounted_sum,
                subtotal.amount,
                tolerance,
            )
        return _check(
            "items_vs_subtotal",
            "fail",
            "ITEMS_SUM_MISMATCH",
            discounted_sum,
            subtotal.amount,
            tolerance,
        )
    if items_sum > subtotal.amount:
        return _check(
            "items_vs_subtotal",
            "not_verifiable",
            "POSSIBLE_UNRECORDED_DISCOUNT",
            items_sum,
            subtotal.amount,
            tolerance,
        )
    return _check(
        "items_vs_subtotal",
        "fail",
        "ITEMS_SUM_MISMATCH",
        items_sum,
        subtotal.amount,
        tolerance,
    )


def check_summary_matches_total(
    subtotal: NormalizedAmount | None,
    tax: NormalizedAmount | None,
    service_charge: NormalizedAmount | None,
    discount: NormalizedAmount | None,
    total: NormalizedAmount | None,
    currency: str,
    config: ConsistencyConfig | None = None,
    tolerance_mode: ToleranceMode = "rounding",
) -> ConsistencyCheck:
    config = config or ConsistencyConfig()
    components = (subtotal, tax, service_charge, discount, total)
    if any(component is None for component in components):
        return _check("summary_vs_total", "not_verifiable", "SUMMARY_UNVERIFIABLE")
    if any(
        component.amount is None or component.requires_review
        for component in components
        if component is not None
    ):
        return _check("summary_vs_total", "not_verifiable", "SUMMARY_UNVERIFIABLE")

    assert subtotal is not None and subtotal.amount is not None
    assert tax is not None and tax.amount is not None
    assert service_charge is not None and service_charge.amount is not None
    assert discount is not None and discount.amount is not None
    assert total is not None and total.amount is not None
    expected_total = (
        subtotal.amount
        + tax.amount
        + service_charge.amount
        - abs(discount.amount)
    )
    return _amount_check(
        "summary_vs_total",
        total.amount,
        expected_total,
        currency,
        config,
        tolerance_mode,
        "SUMMARY_MISMATCH",
    )


def evaluate_receipt(
    receipt_id: str,
    total: NormalizedAmount | None,
    items: list[NormalizedAmount] | None = None,
    subtotal: NormalizedAmount | None = None,
    tax: NormalizedAmount | None = None,
    service_charge: NormalizedAmount | None = None,
    discount: NormalizedAmount | None = None,
    item_discount: NormalizedAmount | None = None,
    receipt_date: date | datetime | str | None = None,
    currency: str = "IDR",
    config: ConsistencyConfig | None = None,
    today: date | None = None,
    tolerance_mode: ToleranceMode = "rounding",
) -> ReceiptConsistencyReport:
    config = config or ConsistencyConfig()
    checks = [
        check_total_positive(total),
        check_items_match_subtotal(
            items, subtotal, currency, config, tolerance_mode, item_discount
        ),
        check_summary_matches_total(
            subtotal,
            tax,
            service_charge,
            discount,
            total,
            currency,
            config,
            tolerance_mode,
        ),
        check_date_plausible(receipt_date, today, config),
    ]
    total_flags = total.review_flags if total is not None else []

    if any(check.status == "fail" for check in checks) or total_flags:
        decision: ReceiptDecision = "needs_review"
    elif any(
        check.status == "pass"
        for check in checks
        if check.name != "total_positive"
    ):
        decision = "accepted"
    else:
        decision = "not_verifiable"

    return ReceiptConsistencyReport(
        receipt_id=receipt_id,
        decision=decision,
        checks=checks,
        total_review_flags=total_flags,
    )


def _collect_amount_fields(
    value: Any,
    path: tuple[str, ...] = (),
) -> dict[str, str]:
    amounts: dict[str, str] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key).casefold()
            child_path = path + (str(key),)
            if (
                isinstance(child, str)
                and child.strip()
                and (
                    "price" in key_text
                    or key_text == "itemsubtotal"
                    or any(
                        marker in key_text
                        for marker in ("discount", "voucher", "coupon", "rebate", "promo")
                    )
                )
            ):
                amounts[".".join(child_path)] = child
            amounts.update(_collect_amount_fields(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            amounts.update(_collect_amount_fields(child, path + (str(index),)))
    return amounts


def _find_amount(
    fields: dict[str, NormalizedAmount],
    section: str,
    field_key: str,
) -> NormalizedAmount | None:
    prefix = f"{section}."
    for path, amount in fields.items():
        if path.startswith(prefix) and path.rsplit(".", 1)[-1].casefold() == field_key:
            return amount
    return None


def _quantity_multiplier(value: Any) -> Decimal | None:
    if value is None or value == "":
        return Decimal("1")
    if not isinstance(value, str):
        value = str(value)
    match = re.fullmatch(r"\s*[xX]?\s*(\d+(?:[.,]\d+)?)\s*[xX]?\s*", value)
    if match is None:
        return None
    return Decimal(match.group(1).replace(",", "."))


def _line_items(
    menu: Any,
    normalized: dict[str, NormalizedAmount],
) -> list[NormalizedAmount]:
    output: list[NormalizedAmount] = []

    def visit(item: Any, path: str) -> None:
        if not isinstance(item, dict):
            return
        price = normalized.get(f"{path}.price")
        unit = normalized.get(f"{path}.unitprice")
        if price is not None:
            output.append(price)
        elif unit is not None:
            multiplier = _quantity_multiplier(item.get("cnt"))
            if unit.amount is None or multiplier is None:
                output.append(unit)
            else:
                output.append(
                    NormalizedAmount(
                        raw=unit.raw,
                        amount=unit.amount * multiplier,
                        currency=unit.currency,
                        review_flags=unit.review_flags,
                    )
                )
        nested = item.get("sub")
        if isinstance(nested, dict):
            visit(nested, f"{path}.sub")
        elif isinstance(nested, list):
            for index, child in enumerate(nested):
                visit(child, f"{path}.sub.{index}")

    if isinstance(menu, dict):
        visit(menu, "menu")
    elif isinstance(menu, list):
        for index, item in enumerate(menu):
            visit(item, f"menu.{index}")
    return output


def _menu_discount(
    menu: Any,
    normalized: dict[str, NormalizedAmount],
) -> NormalizedAmount | None:
    discounts: list[NormalizedAmount] = []

    def visit(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}"
                if any(
                    marker in str(key).casefold()
                    for marker in ("discount", "voucher", "coupon", "rebate", "promo")
                ):
                    amount = normalized.get(child_path)
                    if amount is not None:
                        discounts.append(amount)
                visit(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}.{index}")

    visit(menu, "menu")
    if not discounts:
        return None
    if any(discount.amount is None or discount.requires_review for discount in discounts):
        flags = list(dict.fromkeys(
            flag for discount in discounts for flag in discount.review_flags
        ))
        return NormalizedAmount(
            raw="; ".join(discount.raw for discount in discounts),
            amount=None,
            currency=discounts[0].currency,
            review_flags=flags,
        )
    return NormalizedAmount(
        raw="; ".join(discount.raw for discount in discounts),
        amount=sum(
            (abs(discount.amount) for discount in discounts if discount.amount is not None),
            Decimal("0"),
        ),
        currency=discounts[0].currency,
    )


def validate_parsed_receipt(
    receipt_id: str,
    parsed_json: dict[str, Any],
    header_text: str = "",
    today: date | None = None,
    config: ConsistencyConfig | None = None,
) -> ParsedReceiptValidation:
    amount_fields = _collect_amount_fields(parsed_json)
    normalized_receipt = normalize_receipt_amounts(
        amount_fields,
        header_text=header_text,
        default_currency=DEFAULT_CURRENCY,
    )
    normalized: dict[str, NormalizedAmount] = normalized_receipt.amounts

    total = _find_amount(normalized, "total", "total_price")
    subtotal = _find_amount(normalized, "sub_total", "subtotal_price")
    tax = _find_amount(normalized, "sub_total", "tax_price")
    service = _find_amount(normalized, "sub_total", "service_price")
    discount = _find_amount(normalized, "sub_total", "discount_price")
    item_discount = discount or _menu_discount(parsed_json.get("menu"), normalized)
    items = _line_items(parsed_json.get("menu"), normalized)

    report = evaluate_receipt(
        receipt_id=receipt_id,
        total=total,
        items=items,
        subtotal=subtotal,
        tax=tax,
        service_charge=service,
        discount=discount,
        item_discount=item_discount,
        receipt_date=None,
        currency=normalized_receipt.currency or DEFAULT_CURRENCY,
        config=config,
        today=today,
    )
    return ParsedReceiptValidation(
        decision=report.decision,
        report=report,
        currency=normalized_receipt.currency,
        normalized_values={
            path: amount.model_dump(mode="json")
            for path, amount in normalized.items()
        },
    )
