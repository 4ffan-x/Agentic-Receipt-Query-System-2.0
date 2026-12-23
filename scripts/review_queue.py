"""Persistent human review queue and CLI."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
QUEUE_PATH = ROOT / "data" / "review_queue.jsonl"


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_entries(queue_path: Path = QUEUE_PATH) -> list[dict[str, Any]]:
    if not queue_path.exists():
        return []
    entries: list[dict[str, Any]] = []
    with queue_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                entries.append(json.loads(line))
    return entries


def latest_entry_by_receipt(queue_path: Path = QUEUE_PATH) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for entry in read_entries(queue_path):
        receipt_id = entry.get("receipt_id")
        if receipt_id:
            latest[receipt_id] = entry
    return latest


def known_receipt_ids(queue_path: Path = QUEUE_PATH) -> set[str]:
    return set(latest_entry_by_receipt(queue_path))


def pending_receipt_ids(queue_path: Path = QUEUE_PATH) -> set[str]:
    return {
        receipt_id
        for receipt_id, entry in latest_entry_by_receipt(queue_path).items()
        if entry.get("status") == "pending"
    }


def resolved_receipt_ids(queue_path: Path = QUEUE_PATH) -> set[str]:
    return {
        receipt_id
        for receipt_id, entry in latest_entry_by_receipt(queue_path).items()
        if entry.get("status") in {"approved", "rejected"}
    }


def append_entry(entry: dict[str, Any], queue_path: Path = QUEUE_PATH) -> None:
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    with queue_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def queue_receipt(
    receipt_id: str,
    image_path: str,
    parsed_output: dict[str, Any],
    normalized_values: dict[str, dict[str, Any]],
    reason_codes: list[str],
    donut_confidence: dict[str, Any] | None,
    queue_path: Path = QUEUE_PATH,
) -> dict[str, Any]:
    if receipt_id in known_receipt_ids(queue_path):
        return latest_entry_by_receipt(queue_path)[receipt_id]
    entry = {
        "receipt_id": receipt_id,
        "image_path": image_path,
        "parsed_output": parsed_output,
        "normalized_values": normalized_values,
        "reason_codes": reason_codes,
        "donut_confidence": donut_confidence,
        "status": "pending",
        "created_at": utc_timestamp(),
        "resolved_at": None,
    }
    append_entry(entry, queue_path)
    return entry


def list_queue(queue_path: Path = QUEUE_PATH) -> list[dict[str, Any]]:
    return list(latest_entry_by_receipt(queue_path).values())


def show_receipt(receipt_id: str, queue_path: Path = QUEUE_PATH) -> dict[str, Any] | None:
    return latest_entry_by_receipt(queue_path).get(receipt_id)


def resolve_receipt(
    receipt_id: str,
    status: str,
    queue_path: Path = QUEUE_PATH,
) -> dict[str, Any]:
    if status not in {"approved", "rejected"}:
        raise ValueError("status must be approved or rejected")
    entry = latest_entry_by_receipt(queue_path).get(receipt_id)
    if entry is None:
        raise KeyError(f"receipt_id not found: {receipt_id}")
    if entry["status"] != "pending":
        raise ValueError(f"receipt is already {entry['status']}")

    resolved = dict(entry)
    resolved["status"] = status
    resolved["resolved_at"] = utc_timestamp()
    append_entry(resolved, queue_path)
    return resolved


def approve_receipt(
    receipt_id: str,
    queue_path: Path = QUEUE_PATH,
    collection_name: str = "receipts",
    qdrant_client: Any = None,
    embed_model: Any = None,
) -> dict[str, Any]:
    entry = show_receipt(receipt_id, queue_path)
    if entry is None:
        raise KeyError(f"receipt_id not found: {receipt_id}")
    if entry["status"] != "pending":
        raise ValueError(f"receipt is already {entry['status']}")

    if qdrant_client is None or embed_model is None:
        from src.pipeline import get_models
        _, _, qdrant_client, embed_model = get_models()

    from src.pipeline import store_parsed_payload
    payload = dict(entry["parsed_output"])
    payload["receipt_id"] = receipt_id
    payload["validation_decision"] = "accepted"
    store_parsed_payload(
        qdrant_client,
        embed_model,
        receipt_id,
        payload,
        collection_name=collection_name,
    )
    return resolve_receipt(receipt_id, "approved", queue_path)


def reject_receipt(
    receipt_id: str,
    queue_path: Path = QUEUE_PATH,
) -> dict[str, Any]:
    return resolve_receipt(receipt_id, "rejected", queue_path)


def print_entry(entry: dict[str, Any]) -> None:
    print(json.dumps(entry, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage the receipt review queue.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("list")
    show = subcommands.add_parser("show")
    show.add_argument("receipt_id")
    approve = subcommands.add_parser("approve")
    approve.add_argument("receipt_id")
    reject = subcommands.add_parser("reject")
    reject.add_argument("receipt_id")
    args = parser.parse_args()

    if args.command == "list":
        for entry in list_queue():
            print(
                f"{entry['receipt_id']} "
                f"{entry['status']} "
                f"{','.join(entry['reason_codes']) or 'none'}"
            )
    elif args.command == "show":
        entry = show_receipt(args.receipt_id)
        if entry is None:
            raise KeyError(f"receipt_id not found: {args.receipt_id}")
        print_entry(entry)
    elif args.command == "approve":
        print_entry(approve_receipt(args.receipt_id))
    elif args.command == "reject":
        print_entry(reject_receipt(args.receipt_id))


if __name__ == "__main__":
    main()
