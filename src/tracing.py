import json
import os
from pathlib import Path
from typing import Any


TRACE_FILE = Path("logs/traces.jsonl")


def trace_logging_enabled() -> bool:
    return os.getenv("TRACE_LOGGING", "0").strip().lower() in {"1", "true", "yes", "on"}


def append_trace(record: dict[str, Any]) -> None:
    if not trace_logging_enabled():
        return
    TRACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with TRACE_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
