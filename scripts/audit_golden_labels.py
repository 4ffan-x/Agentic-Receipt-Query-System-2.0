import json
import re
import sqlite3
from pathlib import Path

from scripts.draft_golden import amount_for_item, classify_item, flatten_menu, item_name, parse_amount


ROOT = Path(__file__).resolve().parents[1]
LABELS_FILE = ROOT / "data" / "labels_test.json"
GOLDEN_FILE = ROOT / "eval" / "golden.jsonl"
CATEGORIES = ("bakery", "drinks", "food", "retail")


def normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def has_phrase_overlap(candidate: str, item_name: str) -> bool:
    padded_candidate = f" {candidate} "
    padded_item_name = f" {item_name} "
    return padded_candidate in padded_item_name or padded_item_name in padded_candidate


def iter_items(value):
    if isinstance(value, dict):
        name = item_name(value)
        if name:
            price = amount_for_item(value)
            yield (
                name.upper(),
                classify_item(name),
                None if price is None else str(price),
            )
        for child in value.values():
            yield from iter_items(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_items(child)


def main() -> int:
    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
    golden = [
        json.loads(line)
        for line in GOLDEN_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    nonexistent = [case for case in golden if case["id"].startswith("nonexistent-")]

    connection = sqlite3.connect(":memory:")
    connection.executescript(
        """
        CREATE TABLE receipts (filename TEXT PRIMARY KEY, total NUMERIC);
        CREATE TABLE line_items (
            filename TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT,
            amount NUMERIC
        );
        CREATE TABLE all_label_items (
            filename TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT,
            amount NUMERIC
        );
        CREATE TABLE nonexistent_cases (case_id TEXT, item_name TEXT);
        """
    )

    for filename, raw_label in labels.items():
        ground_truth = json.loads(raw_label)["gt_parse"]
        total = parse_amount(ground_truth.get("total", {}).get("total_price"))
        connection.execute(
            "INSERT INTO receipts (filename, total) VALUES (?, ?)",
            (filename, None if total is None else str(total)),
        )
        connection.executemany(
            """
            INSERT INTO all_label_items (filename, name, category, amount)
            VALUES (?, ?, ?, ?)
            """,
            [
                (filename, name, category, amount)
                for name, category, amount in iter_items(ground_truth.get("menu", []))
            ],
        )

        for item in flatten_menu(ground_truth.get("menu", [])):
            name = item_name(item)
            if not name:
                continue
            price = amount_for_item(item)
            connection.execute(
                """
                INSERT INTO line_items (filename, name, category, amount)
                VALUES (?, ?, ?, ?)
                """,
                (
                    filename,
                    name.upper(),
                    classify_item(name),
                    None if price is None else str(price),
                ),
            )

    for case in nonexistent:
        match = re.search(r"contains '([^']+)'", case["question"])
        if match is None:
            raise ValueError(f"Could not read item name from {case['id']}: {case['question']}")
        connection.execute(
            "INSERT INTO nonexistent_cases (case_id, item_name) VALUES (?, ?)",
            (case["id"], match.group(1)),
        )
    connection.commit()

    receipt_count, total_count, total_sum, average, rounded_average = connection.execute(
        """
        SELECT COUNT(*), COUNT(total), SUM(total), AVG(total), ROUND(AVG(total), 3)
        FROM receipts
        """
    ).fetchone()
    missing_totals = connection.execute(
        "SELECT filename FROM receipts WHERE total IS NULL ORDER BY filename"
    ).fetchall()
    print(
        f"Receipt totals: {total_count}/{receipt_count} present; "
        f"SQL sum={total_sum}; SQL average={average}; "
        f"SQL average rounded to 3 decimals={rounded_average}"
    )
    print("Receipts without a labeled total: " + ", ".join(row[0] for row in missing_totals))

    category_rows = connection.execute(
        """
        SELECT category, COUNT(DISTINCT name), SUM(amount)
        FROM line_items
        WHERE category IS NOT NULL
        GROUP BY category
        ORDER BY category
        """
    ).fetchall()
    category_sum, total_sum_minus_categories = connection.execute(
        """
        SELECT
            (SELECT SUM(amount) FROM line_items WHERE category IS NOT NULL),
            (SELECT SUM(total) FROM receipts)
              - (SELECT SUM(amount) FROM line_items WHERE category IS NOT NULL)
        """
    ).fetchone()
    known_category_sum, missing_total_category_sum, known_unclassified_sum = connection.execute(
        """
        SELECT
            SUM(CASE WHEN r.total IS NOT NULL AND i.category IS NOT NULL THEN i.amount ELSE 0 END),
            SUM(CASE WHEN r.total IS NULL AND i.category IS NOT NULL THEN i.amount ELSE 0 END),
            SUM(CASE WHEN r.total IS NOT NULL AND i.category IS NULL THEN i.amount ELSE 0 END)
        FROM line_items i
        JOIN receipts r USING (filename)
        """
    ).fetchone()
    known_line_sum, known_total_sum, total_minus_line_sum, line_total_mismatches = (
        connection.execute(
            """
            SELECT
                (SELECT SUM(i.amount)
                 FROM line_items i JOIN receipts r USING (filename)
                 WHERE r.total IS NOT NULL),
                (SELECT SUM(total) FROM receipts),
                (SELECT SUM(total) FROM receipts)
                  - (SELECT SUM(i.amount)
                     FROM line_items i JOIN receipts r USING (filename)
                     WHERE r.total IS NOT NULL),
                (SELECT COUNT(*)
                 FROM (
                     SELECT r.filename
                     FROM receipts r
                     LEFT JOIN line_items i USING (filename)
                     WHERE r.total IS NOT NULL
                     GROUP BY r.filename, r.total
                     HAVING COALESCE(SUM(i.amount), 0) != r.total
                 ))
            """
        ).fetchone()
    )
    print(
        "Category totals (SQL; distinct item names, amount): "
        + "; ".join(f"{name}={item_count} names/{amount}" for name, item_count, amount in category_rows)
    )
    print(
        f"Category item-price sum across all labeled receipts={category_sum}; "
        f"receipt-total sum minus category sum={total_sum_minus_categories}"
    )
    print(
        f"Category prices in receipts with totals={known_category_sum}; "
        f"category prices in receipts missing totals={missing_total_category_sum}; "
        f"unclassified item prices in receipts with totals={known_unclassified_sum}"
    )
    print(
        f"All parsed item prices in receipts with totals={known_line_sum}; "
        f"receipt-total sum={known_total_sum}; "
        f"receipt totals minus parsed item prices={total_minus_line_sum}; "
        f"receipts where parsed item prices differ from total={line_total_mismatches}/{total_count}"
    )
    recursive_count, flattened_count, nested_item_count, nested_priced_count, nested_category_sum = (
        connection.execute(
            """
            SELECT
                (SELECT COUNT(DISTINCT name) FROM all_label_items),
                (SELECT COUNT(DISTINCT name) FROM line_items),
                COUNT(DISTINCT a.name),
                SUM(CASE WHEN a.amount IS NOT NULL AND a.amount != 0 THEN 1 ELSE 0 END),
                SUM(CASE WHEN a.category IS NOT NULL THEN a.amount ELSE 0 END)
            FROM all_label_items a
            WHERE NOT EXISTS (
                SELECT 1
                FROM line_items l
                WHERE l.filename = a.filename AND l.name = a.name
            )
            """
        ).fetchone()
    )
    print(
        f"Traversal check: recursive labels={recursive_count} unique names; "
        f"draft helper={flattened_count}; names omitted only by helper={nested_item_count}; "
        f"nested nonzero-priced rows={nested_priced_count}; "
        f"nested categorized amount omitted={nested_category_sum or 0}"
    )

    print("Item-to-category mapping (distinct label names, first matching category):")
    for category in CATEGORIES:
        names = connection.execute(
            """
            SELECT DISTINCT name
            FROM line_items
            WHERE category = ?
            ORDER BY name
            """,
            (category,),
        ).fetchall()
        print(f"  {category}: " + "; ".join(row[0] for row in names))

    item_names = [
        row[0]
        for row in connection.execute("SELECT DISTINCT name FROM all_label_items").fetchall()
    ]
    normalized_items = [(name, normalize_name(name)) for name in item_names]
    distinct_item_count = connection.execute(
        "SELECT COUNT(DISTINCT name) FROM all_label_items"
    ).fetchone()[0]
    nonexistent_count = connection.execute(
        "SELECT COUNT(*) FROM nonexistent_cases"
    ).fetchone()[0]
    print(
        f"Nonexistent-item check: {nonexistent_count} cases checked against "
        f"{distinct_item_count} distinct labeled item names."
    )
    failed = False
    for case_id, candidate in connection.execute(
        "SELECT case_id, item_name FROM nonexistent_cases ORDER BY case_id"
    ):
        normalized_candidate = normalize_name(candidate)
        matches = [
            name
            for name, normalized_item in normalized_items
            if has_phrase_overlap(normalized_candidate, normalized_item)
        ]
        if matches:
            failed = True
            print(f"FAIL {case_id}: {candidate!r} has item-name overlap: {matches}")
        else:
            print(f"PASS {case_id}: {candidate!r} - no exact or token-boundary phrase match")

    connection.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
