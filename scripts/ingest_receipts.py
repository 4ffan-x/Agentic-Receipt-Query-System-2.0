import argparse
import json
import time
from pathlib import Path

from qdrant_client import QdrantClient

from src.receipt_ids import receipt_id_from_bytes


RECEIPT_DIR = Path("data/receipts")
PROGRESS_FILE = Path("data/ingestion_progress.jsonl")


def load_successful_ids(progress_file: Path) -> set[str]:
    successful = set()
    if not progress_file.exists():
        return successful

    with progress_file.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("status") == "success":
                receipt_id = record.get("receipt_id")
                if receipt_id:
                    successful.add(receipt_id)
    return successful


def append_progress(progress_file: Path, record: dict) -> None:
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    with progress_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def receipt_exists_in_qdrant(client: QdrantClient, receipt_id: str) -> bool:
    points = client.retrieve(
        collection_name="receipts",
        ids=[receipt_id],
        with_payload=False,
        with_vectors=False,
    )
    return bool(points)


def ingest_receipts(limit: int | None = None) -> dict:
    images = sorted(
        path
        for path in RECEIPT_DIR.glob("*.jpg")
        if path.is_file()
    )
    if limit is not None:
        images = images[:limit]

    successful_ids = load_successful_ids(PROGRESS_FILE)
    qdrant = QdrantClient(host="localhost", port=6333)
    counts = {
        "success": 0,
        "skipped_duplicate": 0,
        "failed": 0,
    }
    timing = []
    failed = []

    for image_path in images:
        started = time.perf_counter()
        image_bytes = image_path.read_bytes()
        receipt_id = receipt_id_from_bytes(image_bytes)

        if receipt_id in successful_ids or receipt_exists_in_qdrant(qdrant, receipt_id):
            elapsed = time.perf_counter() - started
            counts["skipped_duplicate"] += 1
            timing.append({
                "filename": image_path.name,
                "status": "skipped_duplicate",
                "seconds": round(elapsed, 3),
            })
            append_progress(PROGRESS_FILE, {
                "filename": image_path.name,
                "receipt_id": receipt_id,
                "status": "skipped_duplicate",
                "elapsed_seconds": round(elapsed, 3),
            })
            continue

        try:
            from src.pipeline import store_receipt

            store_receipt(image_bytes)
            elapsed = time.perf_counter() - started
            counts["success"] += 1
            successful_ids.add(receipt_id)
            timing.append({
                "filename": image_path.name,
                "status": "success",
                "seconds": round(elapsed, 3),
            })
            append_progress(PROGRESS_FILE, {
                "filename": image_path.name,
                "receipt_id": receipt_id,
                "status": "success",
                "elapsed_seconds": round(elapsed, 3),
            })
        except Exception as error:
            elapsed = time.perf_counter() - started
            counts["failed"] += 1
            failed.append({
                "filename": image_path.name,
                "receipt_id": receipt_id,
                "error": str(error),
            })
            timing.append({
                "filename": image_path.name,
                "status": "failed",
                "seconds": round(elapsed, 3),
            })
            append_progress(PROGRESS_FILE, {
                "filename": image_path.name,
                "receipt_id": receipt_id,
                "status": "failed",
                "error": str(error),
                "elapsed_seconds": round(elapsed, 3),
            })

    return {
        "processed": len(images),
        "counts": counts,
        "timing": timing,
        "failed": failed,
    }


def print_report(report: dict) -> None:
    print("Receipt ingestion timing:")
    for item in report["timing"]:
        print(
            f"- {item['filename']}: {item['status']} "
            f"in {item['seconds']:.3f} seconds"
        )

    counts = report["counts"]
    print(
        "\nSummary: "
        f"{report['processed']} processed, "
        f"{counts['success']} success, "
        f"{counts['skipped_duplicate']} skipped duplicate, "
        f"{counts['failed']} failed"
    )
    if report["failed"]:
        print("Failures:")
        for item in report["failed"]:
            print(f"- {item['filename']}: {item['error']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest JPG receipt images.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--limit", type=int, help="Process at most this many images.")
    group.add_argument(
        "--all",
        action="store_true",
        help="Process all JPG images in data/receipts.",
    )
    args = parser.parse_args()

    if args.all:
        selected_limit = None
    elif args.limit is not None:
        selected_limit = args.limit
    else:
        selected_limit = 5

    report = ingest_receipts(limit=selected_limit)
    print_report(report)
