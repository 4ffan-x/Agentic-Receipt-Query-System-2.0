import json

import pytest

from src import receipt_agent_loop


def test_receipt_id_reaches_final_answer_call(monkeypatch):
    receipt_id = "4742c5f7-b134-5516-aa37-3635c35eb4cd"
    calls = []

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

    with pytest.raises(ValueError, match="query.*must be a string"):
        receipt_agent_loop.run_agent("Find my receipt")
