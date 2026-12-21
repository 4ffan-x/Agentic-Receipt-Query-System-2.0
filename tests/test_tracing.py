import json

from src import tracing


def test_logging_is_disabled_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("TRACE_LOGGING", raising=False)
    trace_file = tmp_path / "traces.jsonl"
    monkeypatch.setattr(tracing, "TRACE_FILE", trace_file)

    tracing.append_trace({"question": "private question"})

    assert not trace_file.exists()


def test_enabled_logging_appends_one_json_line(monkeypatch, tmp_path):
    monkeypatch.setenv("TRACE_LOGGING", "1")
    trace_file = tmp_path / "traces.jsonl"
    monkeypatch.setattr(tracing, "TRACE_FILE", trace_file)

    tracing.append_trace({
        "timestamp": "2026-12-21T00:00:00+00:00",
        "question": "What is my total?",
        "skill": "search_receipts",
        "arguments": {"query": "total"},
        "latency_ms": {"routing": 10.0, "retrieval": 20.0, "generation": 30.0},
        "retrieved_receipt_ids": ["receipt-1"],
        "answer": "The total is 10.",
        "errors": [],
    })

    records = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    assert records[0]["skill"] == "search_receipts"
    assert records[0]["retrieved_receipt_ids"] == ["receipt-1"]
