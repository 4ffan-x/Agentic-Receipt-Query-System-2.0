import json

from scripts.review_queue import (
    approve_receipt,
    known_receipt_ids,
    queue_receipt,
    reject_receipt,
    show_receipt,
)


class FakeQdrant:
    def __init__(self):
        self.points = []

    def upsert(self, collection_name, points):
        self.points.append((collection_name, points))


class FakeEmbed:
    def encode(self, texts):
        return {"dense_vecs": [[0.1, 0.2, 0.3]]}


def test_queue_resolved_entries_and_cli_data(tmp_path):
    queue_path = tmp_path / "review_queue.jsonl"
    entry = queue_receipt(
        "receipt-test",
        "data/receipts/receipt_test.jpg",
        {"menu": [], "total": {"total_price": "100"}},
        {"total": {"raw": "100", "amount": "100", "currency": "IDR"}},
        ["TOTAL_MISSING"],
        {"whole_output_mean_token_probability": 0.9},
        queue_path,
    )

    assert entry["status"] == "pending"
    assert "receipt-test" in known_receipt_ids(queue_path)

    rejected = reject_receipt("receipt-test", queue_path)
    assert rejected["status"] == "rejected"
    assert show_receipt("receipt-test", queue_path)["status"] == "rejected"


def test_approve_stores_payload_and_resolves_queue(tmp_path):
    queue_path = tmp_path / "review_queue.jsonl"
    queue_receipt(
        "receipt-approved",
        "data/receipts/receipt_test.jpg",
        {"menu": [], "total": {"total_price": "100"}},
        {},
        ["TOTAL_MISSING"],
        None,
        queue_path,
    )
    client = FakeQdrant()

    resolved = approve_receipt(
        "receipt-approved",
        queue_path=queue_path,
        collection_name="receipts_test",
        qdrant_client=client,
        embed_model=FakeEmbed(),
    )

    assert resolved["status"] == "approved"
    assert len(client.points) == 1
    collection_name, points = client.points[0]
    assert collection_name == "receipts_test"
    payload = points[0].payload
    assert payload["receipt_id"] == "receipt-approved"
    assert payload["validation_decision"] == "accepted"


def test_queue_does_not_replace_existing_pending_or_resolved_entry(tmp_path):
    queue_path = tmp_path / "review_queue.jsonl"
    first = queue_receipt(
        "receipt-same",
        "first.jpg",
        {"menu": []},
        {},
        ["TOTAL_MISSING"],
        None,
        queue_path,
    )
    reject_receipt("receipt-same", queue_path)
    second = queue_receipt(
        "receipt-same",
        "second.jpg",
        {"menu": ["changed"]},
        {},
        ["DATE_IMPLAUSIBLE"],
        None,
        queue_path,
    )

    assert second["image_path"] == "first.jpg"
    assert second["status"] == "rejected"
    assert len([line for line in queue_path.read_text().splitlines() if line]) == 2
