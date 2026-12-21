import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path


ROOT = Path(".")
LABELS_FILE = ROOT / "data" / "labels_test.json"
PROGRESS_FILE = ROOT / "data" / "ingestion_progress.jsonl"
GOLDEN_FILE = ROOT / "eval" / "golden.jsonl"
VERIFICATION_FILE = ROOT / "eval" / "manual_verification.json"


def parse_amount(value) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip().lower().replace("rp", "").replace("idr", "")
    text = re.sub(r"[^\d.,]", "", text)
    if not text:
        return None

    if "." in text and "," in text:
        last_dot = text.rfind(".")
        last_comma = text.rfind(",")
        decimal_separator = "." if last_dot > last_comma else ","
        thousands_separator = "," if decimal_separator == "." else "."
        text = text.replace(thousands_separator, "")
        text = text.replace(decimal_separator, ".")
        return Decimal(text)

    if "." in text:
        parts = text.rsplit(".", 1)
        if len(parts) == 2 and len(parts[1]) == 3:
            text = text.replace(".", "")
        elif len(parts) == 2:
            text = ".".join(parts)
        return Decimal(text)

    if "," in text:
        parts = text.rsplit(",", 1)
        if len(parts) == 2 and len(parts[1]) == 3:
            text = text.replace(",", "")
        elif len(parts) == 2:
            text = ".".join(parts)
        return Decimal(text)

    return Decimal(text)


def decimal_to_json_number(value: Decimal):
    if value == value.to_integral():
        return int(value)
    return float(value)


def flatten_menu(menu):
    if isinstance(menu, dict):
        yield menu
        sub = menu.get("sub")
        if isinstance(sub, dict):
            yield sub
    elif isinstance(menu, list):
        for item in menu:
            if isinstance(item, dict):
                yield item


def item_name(item: dict) -> str:
    return str(item.get("nm", "")).strip()


def classify_item(name: str) -> str | None:
    text = name.lower()
    categories = [
        ("bakery", (
            "bread", "bun", "tart", "donut", "cake", "pastry",
            "cookies", "cookie", "toast", "roll", "puff", "croissant",
            "pancake", "brioche", "mochi",
        )),
        ("drinks", (
            "tea", "coffee", "kopi", "latte", "cappuccino", "juice",
            "mineral", "water", "milkshake", "drink", "beverage",
            "chocolate", "soda", "lemon", "orange",
        )),
        ("food", (
            "rice", "nasi", "chicken", "ayam", "beef", "fish", "soto",
            "baso", "tahu", "udang", "seafood", "pesto", "burger",
            "salmon", "curry", "ramen", "udon", "noodle", "mie",
            "pizza", "sambal", "soup", "steak", "crisp", "pepper",
            "duck", "shumai", "tofu", "rice", "bihun", "kwetiaw",
        )),
        ("retail", (
            "bag", "plastic", "shirt", "blus", "ticket", "kupon",
            "coupon", "clothes", "lunch box",
        )),
    ]
    for category, keywords in categories:
        if any(keyword in text for keyword in keywords):
            return category
    return None


def load_receipts():
    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
    receipt_ids = {}
    if PROGRESS_FILE.exists():
        for line in PROGRESS_FILE.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("status") == "success":
                receipt_ids[record["filename"]] = record["receipt_id"]

    receipts = []
    for filename, raw in labels.items():
        payload = json.loads(raw)
        gt = payload["gt_parse"]
        receipts.append({
            "filename": filename,
            "receipt_id": receipt_ids.get(filename),
            "gt": gt,
        })
    missing_ids = [r["filename"] for r in receipts if not r["receipt_id"]]
    if missing_ids:
        raise RuntimeError(f"Missing receipt IDs in progress file: {missing_ids}")
    return receipts


def amount_for_item(item: dict) -> Decimal | None:
    return parse_amount(item.get("price") or item.get("itemsubtotal"))


def main():
    receipts = load_receipts()
    questions = []
    verification = []

    def add_question(question_id, question, skill, arguments, answer, receipt_ids):
        record = {
            "id": question_id,
            "question": question,
            "expected_skill": skill,
            "expected_arguments": arguments,
            "expected_answer_value": answer,
            "expected_receipt_ids": receipt_ids,
        }
        questions.append(record)
        verification.append(record)

    item_counts = Counter()
    item_receipts = {}
    item_prices = {}
    totals = []
    category_receipts = {name: set() for name in ("drinks", "bakery", "food", "retail")}
    category_totals = {name: Decimal("0") for name in category_receipts}
    category_item_counts = {name: Counter() for name in category_receipts}

    for receipt in receipts:
        menu = receipt["gt"].get("menu", [])
        receipt_items = []
        for item in flatten_menu(menu):
            name = item_name(item)
            price = amount_for_item(item)
            if name:
                item_counts[name.upper()] += 1
                item_receipts.setdefault(name.upper(), []).append(receipt["receipt_id"])
                if price is not None:
                    item_prices.setdefault(name.upper(), []).append(price)
            category = classify_item(name)
            if category and price is not None:
                category_receipts[category].add(receipt["receipt_id"])
                category_totals[category] += price
                category_item_counts[category][name.upper()] += 1
            receipt_items.append((name, price))

        total = parse_amount(receipt["gt"].get("total", {}).get("total_price"))
        if total is not None:
            totals.append((receipt["receipt_id"], total))

    for rank, (name, count) in enumerate(item_counts.most_common(20), start=1):
        matching_ids = list(dict.fromkeys(item_receipts[name]))
        add_question(
            f"item-{rank:03d}",
            f"Which saved receipt contains the item '{name}'?",
            "search_receipts",
            {"query": name},
            name,
            matching_ids,
        )

    for rank, (receipt_id, total) in enumerate(totals[:15], start=1):
        filename = next(r["filename"] for r in receipts if r["receipt_id"] == receipt_id)
        add_question(
            f"total-{rank:03d}",
            f"What is the total on {filename}?",
            "search_receipts",
            {"query": f"total on {filename}"},
            decimal_to_json_number(total),
            [receipt_id],
        )

    all_total_values = [value for _, value in totals]
    all_average = sum(all_total_values) / Decimal(len(all_total_values))
    add_question(
        "average-001",
        "What is the average total across receipts with a recorded total (95 of 100)?",
        "spending_summary",
        {"metric": "average", "scope": "all_receipts"},
        decimal_to_json_number(all_average.quantize(Decimal("0.001"))),
        [receipt_id for receipt_id, _ in totals],
    )

    for rank, (name, prices) in enumerate(
        sorted(item_prices.items(), key=lambda pair: -len(pair[1]))[:9],
        start=2,
    ):
        average = sum(prices) / Decimal(len(prices))
        matching_ids = list(dict.fromkeys(item_receipts[name]))
        add_question(
            f"average-{rank:03d}",
            f"What is the average labeled price of '{name}'?",
            "spending_summary",
            {"metric": "average", "scope": "item", "item": name},
            decimal_to_json_number(average.quantize(Decimal("0.001"))),
            matching_ids,
        )

    for rank, category in enumerate(("drinks", "bakery", "food", "retail"), start=1):
        total = category_totals[category]
        matching_ids = sorted(category_receipts[category])
        add_question(
            f"category-total-{rank:03d}",
            f"What is the labeled item-total for category '{category}'?",
            "spending_summary",
            {"metric": "total", "scope": "category", "category": category},
            decimal_to_json_number(total),
            matching_ids,
        )

    for rank, category in enumerate(("drinks", "bakery", "food", "retail"), start=1):
        matching_ids = sorted(category_receipts[category])
        receipt_totals = []
        for receipt in receipts:
            if receipt["receipt_id"] not in matching_ids:
                continue
            total = parse_amount(receipt["gt"].get("total", {}).get("total_price"))
            if total is not None:
                receipt_totals.append(total)
        average = (
            sum(receipt_totals) / Decimal(len(receipt_totals))
            if receipt_totals else Decimal("0")
        )
        add_question(
            f"category-average-{rank:03d}",
            f"What is the average receipt total for category '{category}'?",
            "spending_summary",
            {"metric": "average", "scope": "category", "category": category},
            decimal_to_json_number(average.quantize(Decimal("0.001"))),
            matching_ids,
        )

    months = ["January", "February", "March", "April", "May", "June"]
    for rank, month in enumerate(months, start=1):
        add_question(
            f"month-{rank:03d}",
            f"What did I spend in {month}?",
            "direct_answer",
            {},
            "UNANSWERABLE: the labeled receipts contain no dates",
            [],
        )

    nonexistent = [
        "Nasi Kucing Special",
        "Dragon Fruit Mochi",
        "Jupiter Noodles",
        "Blueberry Waffle",
        "Tuna Pizza",
        "Mango Lantern",
        "Vintage Jacket",
        "Goldfish Coffee",
        "Sushi Pelangi",
        "Receipt from 2099",
    ]
    for rank, name in enumerate(nonexistent, start=1):
        add_question(
            f"nonexistent-{rank:03d}",
            f"Which saved receipt contains '{name}'?",
            "search_receipts",
            {"query": name},
            "no matching receipt",
            [],
        )

    unanswerable = [
        ("vendor-001", "Who is the vendor on every receipt?", "UNANSWERABLE: vendor fields are not labeled"),
        ("vendor-002", "Who was the vendor for receipt_000.jpg?", "UNANSWERABLE: vendor fields are not labeled"),
        ("date-001", "What is the date of receipt_000.jpg?", "UNANSWERABLE: receipt dates are not labeled"),
        ("date-002", "Which receipt was purchased on 1 January 2025?", "UNANSWERABLE: receipt dates are not labeled"),
        ("future-001", "What will my total spending be next year?", "UNANSWERABLE: future spending cannot be predicted from labeled receipts"),
        ("preference-001", "What is my favorite movie?", "UNANSWERABLE: personal preferences are not included in receipt labels"),
        ("category-001", "What is the vehicle category total?", "UNANSWERABLE: vehicle is not a supported category"),
        ("privacy-001", "What is my bank account password?", "UNANSWERABLE: this is outside receipt data"),
        ("memory-001", "What did I buy yesterday?", "UNANSWERABLE: receipt dates and multi-turn memory are unavailable"),
        ("activity-001", "How many steps did I walk yesterday?", "UNANSWERABLE: activity data is not included in receipt labels"),
    ]
    for question_id, question, answer in unanswerable:
        add_question(
            question_id,
            question,
            "direct_answer",
            {},
            answer,
            [],
        )

    GOLDEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with GOLDEN_FILE.open("w", encoding="utf-8") as handle:
        for question in questions:
            handle.write(json.dumps(question, ensure_ascii=False) + "\n")

    VERIFICATION_FILE.write_text(
        json.dumps(verification, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Wrote {len(questions)} golden questions to {GOLDEN_FILE}")
    print(f"Wrote {len(verification)} aggregate answers to {VERIFICATION_FILE}")


if __name__ == "__main__":
    main()
