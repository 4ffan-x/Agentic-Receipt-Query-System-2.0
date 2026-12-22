"""Audit Phase 7 consistency checks over the labeled receipt corpus."""

import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.extraction.consistency import (
    ConsistencyCheck,
    ConsistencyConfig,
    ReceiptConsistencyReport,
    ToleranceMode,
    evaluate_receipt,
)
from src.extraction.receipt_schema import (
    DEFAULT_CURRENCY,
    NormalizedAmount,
    normalize_receipt_amounts,
)

ROOT = Path(__file__).resolve().parents[1]
LABELS_PATH = ROOT / "data" / "labels_test.json"


def _walk_amount_fields(
    value: Any,
    path: tuple[str, ...] = (),
) -> dict[str, str]:
    amounts: dict[str, str] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key).casefold()
            child_path = path + (str(key),)
            is_amount_field = (
                isinstance(child, str)
                and child.strip()
                and (
                    "price" in key_text
                    or key_text == "itemsubtotal"
                    or any(
                        marker in key_text
                        for marker in (
                            "discount",
                            "voucher",
                            "coupon",
                            "rebate",
                            "promo",
                        )
                    )
                )
            )
            if is_amount_field:
                field_path = ".".join(child_path)
                amounts[field_path] = child
            amounts.update(_walk_amount_fields(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            amounts.update(_walk_amount_fields(child, path + (str(index),)))
    return amounts


def _quantity_multiplier(value: Any) -> Decimal | None:
    if value is None or value == "":
        return Decimal("1")
    if not isinstance(value, str):
        value = str(value)
    match = re.fullmatch(r"\s*[xX]?\s*(\d+(?:[.,]\d+)?)\s*[xX]?\s*", value)
    if match is None:
        return None
    return Decimal(match.group(1).replace(",", "."))


def _line_item_paths(
    menu: Any,
    normalized: dict[str, NormalizedAmount],
) -> list[NormalizedAmount]:
    output: list[NormalizedAmount] = []

    def visit(item: Any, item_path: str) -> None:
        if not isinstance(item, dict):
            return
        price_path = f"{item_path}.price"
        unit_path = f"{item_path}.unitprice"
        if price_path in normalized:
            output.append(normalized[price_path])
        elif unit_path in normalized:
            unit_amount = normalized[unit_path]
            multiplier = _quantity_multiplier(item.get("cnt"))
            if unit_amount.amount is None or multiplier is None:
                output.append(
                    NormalizedAmount(
                        raw=unit_amount.raw,
                        amount=None,
                        currency=unit_amount.currency,
                        review_flags=unit_amount.review_flags,
                    )
                )
            else:
                output.append(
                    NormalizedAmount(
                        raw=unit_amount.raw,
                        amount=unit_amount.amount * multiplier,
                        currency=unit_amount.currency,
                        review_flags=unit_amount.review_flags,
                    )
                )

        nested = item.get("sub")
        if isinstance(nested, dict):
            visit(nested, f"{item_path}.sub")
        elif isinstance(nested, list):
            for index, child in enumerate(nested):
                visit(child, f"{item_path}.sub.{index}")

    if isinstance(menu, dict):
        visit(menu, "gt_parse.menu")
    elif isinstance(menu, list):
        for index, item in enumerate(menu):
            visit(item, f"gt_parse.menu.{index}")
    return output


def _menu_discount_amount(
    menu: Any,
    normalized: dict[str, NormalizedAmount],
) -> NormalizedAmount | None:
    discounts: list[NormalizedAmount] = []
    discount_markers = ("discount", "voucher", "coupon", "rebate", "promo")

    def visit(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}"
                key_text = str(key).casefold()
                if any(marker in key_text for marker in discount_markers):
                    amount = normalized.get(child_path)
                    if amount is not None:
                        discounts.append(amount)
                visit(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}.{index}")

    visit(menu, "gt_parse.menu")
    if not discounts:
        return None
    if any(item.amount is None or item.requires_review for item in discounts):
        flags = list(
            dict.fromkeys(flag for item in discounts for flag in item.review_flags)
        )
        return NormalizedAmount(
            raw="; ".join(item.raw for item in discounts),
            amount=None,
            currency=discounts[0].currency,
            review_flags=flags,
        )
    return NormalizedAmount(
        raw="; ".join(item.raw for item in discounts),
        amount=sum(
            (abs(item.amount) for item in discounts if item.amount is not None),
            Decimal("0"),
        ),
        currency=discounts[0].currency,
    )


def _find_field_path(fields: dict[str, str], section: str, keys: set[str]) -> str | None:
    section_prefix = f"gt_parse.{section}."
    for path, _ in fields.items():
        if path.startswith(section_prefix) and path.rsplit(".", 1)[-1].casefold() in keys:
            return path
    return None


def _header_text(payload: dict[str, Any]) -> str:
    texts: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("text"), str):
                texts.append(value["text"])
            else:
                for child in value.values():
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload.get("valid_line"))
    return " ".join(texts)


def _find_receipt_date(value: Any) -> Any:
    date_keys = {"date", "datetime", "receipt_date", "transaction_date"}
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).casefold() in date_keys:
                return child
            found = _find_receipt_date(child)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_receipt_date(child)
            if found is not None:
                return found
    return None


def _receipt_inputs(
    filename: str,
    payload: dict[str, Any],
    tolerance_mode: ToleranceMode = "rounding",
    config: ConsistencyConfig | None = None,
) -> tuple[ReceiptConsistencyReport, dict[str, NormalizedAmount]]:
    parsed = payload.get("gt_parse", {})
    fields = _walk_amount_fields(parsed, ("gt_parse",))
    result = normalize_receipt_amounts(
        fields,
        header_text=_header_text(payload),
        default_currency=DEFAULT_CURRENCY,
    )
    normalized = result.amounts
    currency = result.currency or DEFAULT_CURRENCY

    def amount_for(section: str, field_key: str) -> NormalizedAmount | None:
        path = _find_field_path(fields, section, {field_key})
        return normalized.get(path) if path else None

    total = amount_for("total", "total_price")
    subtotal = amount_for("sub_total", "subtotal_price")
    tax = amount_for("sub_total", "tax_price")
    service = amount_for("sub_total", "service_price")
    discount = amount_for("sub_total", "discount_price")
    item_discount = (
        discount
        if discount is not None
        else _menu_discount_amount(parsed.get("menu"), normalized)
    )
    items = _line_item_paths(parsed.get("menu"), normalized)

    date_value = _find_receipt_date(parsed)
    report = evaluate_receipt(
        receipt_id=filename,
        total=total,
        items=items,
        subtotal=subtotal,
        tax=tax,
        service_charge=service,
        discount=discount,
        item_discount=item_discount,
        receipt_date=date_value,
        currency=currency,
        config=config,
        tolerance_mode=tolerance_mode,
    )
    return report, normalized


def audit_labels(labels_path: Path = LABELS_PATH) -> dict[str, Any]:
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    reports: list[ReceiptConsistencyReport] = []
    field_map: dict[str, dict[str, NormalizedAmount]] = {}
    for filename, raw_payload in labels.items():
        payload = json.loads(raw_payload) if isinstance(raw_payload, str) else raw_payload
        report, normalized = _receipt_inputs(filename, payload)
        reports.append(report)
        field_map[filename] = normalized

    decision_counts = Counter(report.decision for report in reports)
    reason_counts: dict[str, Counter[str]] = defaultdict(Counter)
    failures: dict[str, list[str]] = defaultdict(list)
    failure_details: dict[str, list[dict[str, Any]]] = defaultdict(list)
    total_flag_counts: Counter[str] = Counter()
    total_flagged_receipts: list[str] = []
    tolerance_results: dict[str, dict[str, Any]] = {}
    for report in reports:
        total_flag_counts.update(report.total_review_flags)
        if report.total_review_flags:
            total_flagged_receipts.append(report.receipt_id)
        for check in report.checks:
            reason_counts[check.reason_code][check.status] += 1
            if check.status == "fail":
                failures[check.reason_code].append(report.receipt_id)
                failure_details[check.reason_code].append(
                    {
                        "receipt_id": report.receipt_id,
                        "check": check.name,
                        "actual": str(check.actual) if check.actual is not None else None,
                        "expected": (
                            str(check.expected) if check.expected is not None else None
                        ),
                        "tolerance": (
                            str(check.tolerance) if check.tolerance is not None else None
                        ),
                    }
                )

    for mode in ("exact", "relative_0.5%", "relative_1%"):
        eligible = 0
        passed = 0
        per_label = []
        for filename, raw_payload in labels.items():
            payload = json.loads(raw_payload) if isinstance(raw_payload, str) else raw_payload
            report, _ = _receipt_inputs(filename, payload, tolerance_mode=mode)
            checks = [
                check
                for check in report.checks
                if check.name in {"items_vs_subtotal", "summary_vs_total"}
                and check.status != "not_verifiable"
            ]
            if not checks:
                continue
            eligible += 1
            label_passes = all(check.status == "pass" for check in checks)
            passed += label_passes
            if label_passes:
                per_label.append(filename)
        tolerance_results[mode] = {
            "passed": passed,
            "eligible": eligible,
            "passing_receipts": per_label,
        }

    return {
        "label_count": len(labels),
        "decision_counts": dict(decision_counts),
        "reason_counts": {
            reason: dict(counts) for reason, counts in sorted(reason_counts.items())
        },
        "failures": {
            reason: sorted(set(receipt_ids))
            for reason, receipt_ids in sorted(failures.items())
        },
        "failure_details": {
            reason: sorted(
                details,
                key=lambda detail: detail["receipt_id"],
            )
            for reason, details in sorted(failure_details.items())
        },
        "total_review_flag_counts": dict(total_flag_counts),
        "total_flagged_receipts": total_flagged_receipts,
        "tolerance_results": tolerance_results,
        "reports": reports,
        "field_map": field_map,
    }


def print_audit(result: dict[str, Any]) -> None:
    print(f"Receipts audited: {result['label_count']}")
    decisions = result["decision_counts"]
    print(
        "Decisions: "
        f"accepted={decisions.get('accepted', 0)}, "
        f"needs_review={decisions.get('needs_review', 0)}, "
        f"not_verifiable={decisions.get('not_verifiable', 0)}"
    )
    print("Check outcomes by reason code:")
    for reason, counts in result["reason_counts"].items():
        print(
            f"  {reason}: pass={counts.get('pass', 0)}, "
            f"fail={counts.get('fail', 0)}, "
            f"not_verifiable={counts.get('not_verifiable', 0)}"
        )
    print(f"Phase 6 total-field flags: {result['total_review_flag_counts'] or 'none'}")
    if result["total_flagged_receipts"]:
        print(
            "Total-field flagged receipts: "
            + ", ".join(result["total_flagged_receipts"])
        )
    print("Tolerance sweep (receipt passes when all verifiable amount checks pass):")
    for mode, counts in result["tolerance_results"].items():
        print(f"  {mode}: {counts['passed']}/{counts['eligible']}")
    print("Failure examples (up to three receipts per failure type):")
    for reason, details in result["failure_details"].items():
        examples = "; ".join(
            f"{item['receipt_id']} actual={item['actual']} "
            f"expected={item['expected']} tolerance={item['tolerance']}"
            for item in details[:3]
        )
        print(f"  {reason}: {examples}")


if __name__ == "__main__":
    print_audit(audit_labels())
