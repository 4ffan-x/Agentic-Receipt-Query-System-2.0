import json
from pathlib import Path

import scripts.ingest_receipts as ingest_module


def test_progress_success_marks_duplicate(tmp_path):
    progress_file = tmp_path / "ingestion_progress.jsonl"
    progress_file.write_text(
        json.dumps({
            "filename": "receipt_000.jpg",
            "receipt_id": "existing-id",
            "status": "success",
        }) + "\n",
        encoding="utf-8",
    )

    successful = ingest_module.load_successful_ids(progress_file)

    assert "existing-id" in successful


def test_failed_progress_is_not_marked_successful(tmp_path):
    progress_file = tmp_path / "ingestion_progress.jsonl"
    progress_file.write_text(
        json.dumps({
            "filename": "receipt_001.jpg",
            "receipt_id": "failed-id",
            "status": "failed",
            "error": "bad image",
        }) + "\n",
        encoding="utf-8",
    )

    successful = ingest_module.load_successful_ids(progress_file)

    assert "failed-id" not in successful


def test_queue_batch_counts_and_no_requeue(tmp_path, monkeypatch):
    receipt_dir = tmp_path / "receipts"
    receipt_dir.mkdir()
    image = receipt_dir / "receipt_001.jpg"
    image.write_bytes(b"one")
    queue_path = tmp_path / "review_queue.jsonl"
    progress_path = tmp_path / "ingestion_progress.jsonl"

    class FakeClient:
        def retrieve(self, collection_name, ids, with_payload, with_vectors):
            return []

    monkeypatch.setattr(ingest_module, "RECEIPT_DIR", receipt_dir)
    monkeypatch.setattr(ingest_module, "PROGRESS_FILE", progress_path)

    def fake_store(image_bytes, image_path, collection_name, queue_path):
        from scripts.review_queue import queue_receipt
        from src.receipt_ids import receipt_id_from_bytes
        receipt_id = receipt_id_from_bytes(image_bytes)
        queue_receipt(
            receipt_id,
            image_path,
            {"menu": []},
            {},
            ["TOTAL_MISSING"],
            None,
            queue_path,
        )
        return {"receipt_id": receipt_id, "decision": "needs_review"}

    report = ingest_module.ingest_receipts(
        limit=1,
        qdrant_client=FakeClient(),
        store_receipt_fn=fake_store,
        queue_path=queue_path,
    )

    assert report["counts"]["queued"] == 1
    assert report["counts"]["accepted"] == 0
    assert report["counts"]["skipped_duplicate"] == 0

    report_again = ingest_module.ingest_receipts(
        limit=1,
        qdrant_client=FakeClient(),
        store_receipt_fn=fake_store,
        queue_path=queue_path,
    )
    assert report_again["counts"]["skipped_duplicate"] == 1
    assert report_again["counts"]["queued"] == 0
