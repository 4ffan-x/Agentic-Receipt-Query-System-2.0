import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GOLDEN_FILE = ROOT / "eval" / "golden.jsonl"
VERIFICATION_FILE = ROOT / "eval" / "manual_verification.json"


def load_golden():
    return [
        json.loads(line)
        for line in GOLDEN_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_golden_set_has_71_unique_questions():
    rows = load_golden()

    assert len(rows) == 71
    assert len({row["id"] for row in rows}) == 71


def test_golden_set_has_required_skill_mix():
    rows = load_golden()
    skill_counts = {
        skill: sum(row["expected_skill"] == skill for row in rows)
        for skill in ("search_receipts", "spending_summary", "direct_answer")
    }

    assert skill_counts["search_receipts"] == 45
    assert skill_counts["spending_summary"] == 10
    assert skill_counts["direct_answer"] == 16


def test_golden_set_has_required_question_types():
    rows = load_golden()

    assert sum(row["id"].startswith("item-") for row in rows) == 20
    assert sum(row["id"].startswith("total-") for row in rows) == 15
    assert sum(row["id"].startswith("average-") for row in rows) == 10
    assert sum(row["id"].startswith(("category-total-", "category-average-")) for row in rows) == 0
    assert sum(row["id"].startswith("category-") for row in rows) == 1
    assert sum(row["id"].startswith("month-") for row in rows) == 6
    assert sum(row["id"].startswith("nonexistent-") for row in rows) == 10
    generic_unanswerable = sum(
        row["id"].startswith(
            ("vendor-", "date-", "future-", "preference-", "privacy-", "memory-", "activity-")
        )
        for row in rows
    )
    category_unanswerable = sum(row["id"] == "category-001" for row in rows)
    assert generic_unanswerable + category_unanswerable == 10


def test_manual_verification_contains_every_draft_question():
    rows = load_golden()
    verification = json.loads(VERIFICATION_FILE.read_text(encoding="utf-8"))

    assert len(verification) == len(rows)
    assert {row["id"] for row in verification} == {row["id"] for row in rows}


def test_nonexistent_items_expect_search_no_match_without_receipt_ids():
    rows = [row for row in load_golden() if row["id"].startswith("nonexistent-")]
    verification = json.loads(VERIFICATION_FILE.read_text(encoding="utf-8"))
    manual_rows = {
        row["id"]: row
        for row in verification
        if row["id"].startswith("nonexistent-")
    }

    assert len(rows) == 10
    for row in rows:
        quoted_term = row["question"].split("'")
        assert len(quoted_term) == 3
        assert row["expected_skill"] == "search_receipts"
        assert row["expected_arguments"] == {"query": quoted_term[1]}
        assert row["expected_answer_value"] == "no matching receipt"
        assert row["expected_receipt_ids"] == []
        assert manual_rows[row["id"]] == row
