import json

import pytest

from src import receipt_agent_loop


def test_receipt_id_reaches_final_answer_call(monkeypatch):
    receipt_id = "4742c5f7-b134-5516-aa37-3635c35eb4cd"
    calls = []
    traces = []
    monkeypatch.setattr(receipt_agent_loop, "append_trace", traces.append)

    def fake_call_ollama(messages, tools=None):
        calls.append(messages)
        if tools:
            return {
                "message": {
                    "tool_calls": [{
                        "function": {
                            "name": "search_receipts",
                            "arguments": {"query": "receipt total"},
                        }
                    }]
                }
            }
        return {"message": {"content": f"Total: 1,591,600. Receipt ID: {receipt_id}"}}

    monkeypatch.setattr(receipt_agent_loop, "call_ollama", fake_call_ollama)
    monkeypatch.setattr(
        receipt_agent_loop,
        "search_receipts",
        lambda query, limit: [{
            "receipt_id": receipt_id,
            "score": 0.9,
            "payload": {"receipt_id": receipt_id, "total": "1,591,600"},
        }],
    )

    answer = receipt_agent_loop.run_agent("What was my receipt total?")

    tool_results = json.loads(calls[1][-1]["content"])
    assert tool_results[0]["receipt_id"] == receipt_id
    assert receipt_id in answer
    assert traces[0]["skill"] == "search_receipts"
    assert traces[0]["arguments"] == {"query": "receipt total"}
    assert traces[0]["retrieved_receipt_ids"] == [receipt_id]
    assert traces[0]["latency_ms"]["routing"] >= 0
    assert traces[0]["latency_ms"]["retrieval"] >= 0
    assert traces[0]["latency_ms"]["generation"] >= 0


def test_non_string_tool_query_fails_clearly(monkeypatch):
    monkeypatch.setattr(
        receipt_agent_loop,
        "call_ollama",
        lambda messages, tools=None: {
            "message": {
                "tool_calls": [{
                    "function": {
                        "name": "search_receipts",
                        "arguments": {"query": {"nested": "value"}},
                    }
                }]
            }
        },
    )

    with pytest.raises(ValueError, match="valid string"):
        receipt_agent_loop.run_agent("Find my receipt")


def test_error_is_recorded_by_run_agent(monkeypatch):
    traces = []
    monkeypatch.setattr(receipt_agent_loop, "append_trace", traces.append)
    monkeypatch.setattr(
        receipt_agent_loop,
        "call_ollama",
        lambda messages, tools=None: {
            "message": {
                "tool_calls": [{
                    "function": {
                        "name": "unknown_skill",
                        "arguments": {},
                    }
                }]
            }
        },
    )

    with pytest.raises(ValueError, match="Unknown tool requested"):
        receipt_agent_loop.run_agent("Find something")

    assert len(traces) == 1
    assert traces[0]["skill"] == "unknown_skill"
    assert traces[0]["errors"]
