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
