"""Validated receipt fields and deterministic amount normalization."""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import date as Date
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field

CurrencyCode = Literal["IDR", "INR", "JPY", "USD"]
ReviewReason = Literal[
    "AMBIGUOUS_CURRENCY",
    "AMBIGUOUS_SEPARATOR",
    "CONFLICTING_CURRENCY",
    "MALFORMED",
    "UNRECOGNIZED_CURRENCY",
]

DEFAULT_CURRENCY: CurrencyCode = "IDR"
CURRENCY_MARKER_MAP: dict[str, CurrencyCode] = {
    "₹": "INR",
    "Rs.": "INR",
    "Rs": "INR",
    "INR": "INR",
    "Rp.": "IDR",
    "Rp": "IDR",
    "IDR": "IDR",
    "$": "USD",
    "USD": "USD",
    "JPY": "JPY",
}
_SUPPORTED_CURRENCIES = frozenset({"IDR", "INR", "JPY", "USD"})
_ZERO_DECIMAL_CURRENCIES = frozenset({"IDR", "JPY"})


class NormalizedAmount(BaseModel):
    raw: str
    amount: Decimal | None
    currency: str | None
    review_flags: list[ReviewReason] = Field(default_factory=list)

    @property
    def requires_review(self) -> bool:
        return bool(self.review_flags)


class ReceiptLineItem(BaseModel):
    name: str
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    total: Decimal | None = None


class ReceiptSchema(BaseModel):
    vendor: str | None = None
    date: Date | None = None
    currency: CurrencyCode | None = None
    total: Decimal | None = None
    line_items: list[ReceiptLineItem] = Field(default_factory=list)
    tax: Decimal | None = None


class ReceiptCurrencyDetection(BaseModel):
    currency: CurrencyCode | None
    detected_markers: list[str] = Field(default_factory=list)
    detected_currencies: list[CurrencyCode] = Field(default_factory=list)
    review_flags: list[ReviewReason] = Field(default_factory=list)


class NormalizedReceiptAmounts(BaseModel):
    currency: CurrencyCode | None
    amounts: dict[str, NormalizedAmount]
    review_flags: list[ReviewReason] = Field(default_factory=list)


def _invalid(
    raw: str,
    currency: str | None,
    reason: ReviewReason | list[ReviewReason],
) -> NormalizedAmount:
    flags = [reason] if isinstance(reason, str) else reason
    return NormalizedAmount(
        raw=raw,
        amount=None,
        currency=currency,
        review_flags=flags,
    )


def _validate_currency_settings(
    default_currency: str,
    currency_markers: Mapping[str, CurrencyCode],
) -> str:
    if not isinstance(default_currency, str):
        raise TypeError("default currency must be a string")

    normalized_default = default_currency.upper()
    if normalized_default not in _SUPPORTED_CURRENCIES:
        raise ValueError(f"unsupported default currency: {normalized_default}")
    if any(
        not marker or currency not in _SUPPORTED_CURRENCIES
        for marker, currency in currency_markers.items()
    ):
        raise ValueError("currency marker map contains an unsupported entry")
    return normalized_default


def _marker_pattern(marker: str) -> re.Pattern[str]:
    escaped = re.escape(marker)
    if marker[0].isalpha():
        return re.compile(rf"(?<![A-Za-z]){escaped}(?![A-Za-z])", re.IGNORECASE)
    return re.compile(escaped)


def _find_currency_markers(
    text: str,
    currency_markers: Mapping[str, CurrencyCode],
) -> tuple[list[tuple[str, CurrencyCode]], str]:
    found: list[tuple[str, CurrencyCode]] = []
    remaining = text
    for marker in sorted(currency_markers, key=len, reverse=True):
        pattern = _marker_pattern(marker)
        matches = list(pattern.finditer(remaining))
        if matches:
            found.extend([(marker, currency_markers[marker])] * len(matches))
            remaining = pattern.sub(" ", remaining)
    return found, remaining


def _resolve_currency(
    detected: list[tuple[str, CurrencyCode]],
    default_currency: str,
) -> tuple[str | None, list[ReviewReason]]:
    currencies = {currency for _, currency in detected}
    flags: list[ReviewReason] = []
    if len(currencies) > 1:
        flags.append("CONFLICTING_CURRENCY")
    if any(marker == "$" for marker, _ in detected) and default_currency != "USD":
        flags.append("AMBIGUOUS_CURRENCY")
    if flags:
        return None, flags
    if currencies:
        return currencies.pop(), []
    return default_currency, []


def detect_receipt_currency(
    amounts: Mapping[str, str] | Iterable[str],
    header_text: str = "",
    default_currency: str = DEFAULT_CURRENCY,
    currency_markers: Mapping[str, CurrencyCode] = CURRENCY_MARKER_MAP,
) -> ReceiptCurrencyDetection:
    """Choose one currency for a receipt from all amount fields and its header."""
    normalized_default = _validate_currency_settings(default_currency, currency_markers)
    if isinstance(amounts, Mapping):
        allowed_field_names = {
            "total",
            "total_price",
            "subtotal",
            "subtotal_price",
            "price",
            "unitprice",
        }
        raw_amounts = [
            raw
            for path, raw in amounts.items()
            if str(path).casefold().rsplit(".", 1)[-1] in allowed_field_names
        ]
    else:
        raw_amounts = list(amounts)
    if any(not isinstance(raw, str) for raw in raw_amounts):
        raise TypeError("receipt amount fields must be strings")
    if not isinstance(header_text, str):
        raise TypeError("header text must be a string")

    detected: list[tuple[str, CurrencyCode]] = []
    for text in [*raw_amounts, header_text]:
        markers, _ = _find_currency_markers(text, currency_markers)
        detected.extend(markers)

    currency, flags = _resolve_currency(detected, normalized_default)
    return ReceiptCurrencyDetection(
        currency=currency,
        detected_markers=list(dict.fromkeys(marker for marker, _ in detected)),
        detected_currencies=sorted({code for _, code in detected}),
        review_flags=flags,
    )


def _is_valid_grouping(value: str, separator: str) -> bool:
    if separator not in value:
        return value.isdigit()

    escaped = re.escape(separator)
    western = re.fullmatch(rf"\d{{1,3}}(?:{escaped}\d{{3}})+", value)
    indian = re.fullmatch(rf"\d{{1,2}}(?:{escaped}\d{{2}})+{escaped}\d{{3}}", value)
    return western is not None or indian is not None


def _amount_has_valid_precision(fraction: str, currency: str) -> bool:
    if currency in _ZERO_DECIMAL_CURRENCIES:
        return all(digit == "0" for digit in fraction)
    return 1 <= len(fraction) <= 2


def _normalize_amount_with_currency(
    raw: str,
    working: str,
    currency: str,
) -> NormalizedAmount:
    if re.search(r"[A-Za-z]", working) or any(
        unicodedata.category(character) == "Sc" for character in working
    ):
        return _invalid(raw, None, "UNRECOGNIZED_CURRENCY")
    working = working.strip()
    if not re.fullmatch(r"[+-]?\d+(?:[,.]\d+)*", working):
        return _invalid(raw, currency, "MALFORMED")

    sign = ""
    unsigned = working
    if unsigned[0] in "+-":
        sign, unsigned = unsigned[0], unsigned[1:]

    comma_count = unsigned.count(",")
    dot_count = unsigned.count(".")

    if comma_count and dot_count:
        decimal_separator = "," if unsigned.rfind(",") > unsigned.rfind(".") else "."
        grouping_separator = "." if decimal_separator == "," else ","
        integer_part, fraction = unsigned.rsplit(decimal_separator, 1)
        if not _is_valid_grouping(integer_part, grouping_separator):
            return _invalid(raw, currency, "MALFORMED")
        if not _amount_has_valid_precision(fraction, currency):
            return _invalid(raw, currency, "MALFORMED")
        normalized = f"{sign}{integer_part.replace(grouping_separator, '')}.{fraction}"
    elif comma_count or dot_count:
        separator = "," if comma_count else "."
        parts = unsigned.split(separator)

        if len(parts) > 2:
            if not _is_valid_grouping(unsigned, separator):
                return _invalid(raw, currency, "MALFORMED")
            normalized = sign + "".join(parts)
        else:
            integer_part, trailing = parts
            if len(trailing) == 3:
                if currency not in _ZERO_DECIMAL_CURRENCIES:
                    return _invalid(raw, currency, "AMBIGUOUS_SEPARATOR")
                if not _is_valid_grouping(unsigned, separator):
                    return _invalid(raw, currency, "MALFORMED")
                normalized = sign + integer_part + trailing
            else:
                if not _amount_has_valid_precision(trailing, currency):
                    return _invalid(raw, currency, "MALFORMED")
                normalized = f"{sign}{integer_part}.{trailing}"
    else:
        normalized = working

    try:
        amount = Decimal(normalized)
    except InvalidOperation:
        return _invalid(raw, currency, "MALFORMED")

    return NormalizedAmount(
        raw=raw,
        amount=amount,
        currency=currency,
    )


def normalize_amount(
    raw: str,
    default_currency: str = DEFAULT_CURRENCY,
    currency_markers: Mapping[str, CurrencyCode] = CURRENCY_MARKER_MAP,
) -> NormalizedAmount:
    """Normalize one amount while preserving its source and any review flags."""
    if not isinstance(raw, str):
        raise TypeError("raw amount must be a string")

    normalized_default = _validate_currency_settings(default_currency, currency_markers)
    detected, working = _find_currency_markers(raw, currency_markers)
    currency, flags = _resolve_currency(detected, normalized_default)
    if flags:
        return _invalid(raw, None, flags)
    return _normalize_amount_with_currency(raw, working, currency)


def normalize_receipt_amounts(
    amounts: Mapping[str, str],
    header_text: str = "",
    default_currency: str = DEFAULT_CURRENCY,
    currency_markers: Mapping[str, CurrencyCode] = CURRENCY_MARKER_MAP,
) -> NormalizedReceiptAmounts:
    """Detect currency once, then normalize every amount on the receipt with it."""
    detection = detect_receipt_currency(
        amounts,
        header_text=header_text,
        default_currency=default_currency,
        currency_markers=currency_markers,
    )
    if detection.review_flags:
        flagged = {
            name: _invalid(raw, None, detection.review_flags)
            for name, raw in amounts.items()
        }
        return NormalizedReceiptAmounts(
            currency=None,
            amounts=flagged,
            review_flags=detection.review_flags,
        )

    receipt_currency = detection.currency
    if receipt_currency is None:
        raise RuntimeError("currency detection returned no currency or review flag")

    normalized = {
        name: _normalize_amount_with_currency(
            raw,
            _find_currency_markers(raw, currency_markers)[1],
            receipt_currency,
        )
        for name, raw in amounts.items()
    }
    flags = list(
        dict.fromkeys(
            flag
            for result in normalized.values()
            for flag in result.review_flags
        )
    )
    return NormalizedReceiptAmounts(
        currency=receipt_currency,
        amounts=normalized,
        review_flags=flags,
    )
