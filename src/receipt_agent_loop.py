import gc
import json
import time
from datetime import datetime, timezone
from typing import List, Dict, Any

import requests
from qdrant_client import QdrantClient
from pydantic import ValidationError
from src.tracing import append_trace

from src.skills.schema import (
    DirectAnswerOutcome,
    SearchReceiptsToolCall,
    parse_router_outcome,
    search_receipts_tool_definition,
)

MODEL_NAME = "qwen2.5:3b"
OLLAMA_URL = "http://localhost:11434/api/chat"
QDRANT_CLIENT = None


def search_receipts(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Search Qdrant for relevant receipt data using semantic vector similarity."""
    global QDRANT_CLIENT
    if QDRANT_CLIENT is None:
        QDRANT_CLIENT = QdrantClient(host="localhost", port=6333)

    print("[SEARCH] Loading BGE-M3 to encode the query...", flush=True)
    import torch
    from FlagEmbedding import BGEM3FlagModel

    torch.set_num_threads(1)
    embed_model = BGEM3FlagModel("BAAI/bge-m3")
    print("[SEARCH] Encoding query...", flush=True)
    try:
        vector = embed_model.encode([query])['dense_vecs'][0]
    finally:
        del embed_model
        gc.collect()

    results = QDRANT_CLIENT.query_points(
        collection_name="receipts",
        query=vector.tolist(),
        limit=limit,
    )

    matches = []
    for hit in results.points:
        payload = hit.payload or {}
        receipt_id = payload.get("receipt_id")
        if not receipt_id:
            raise ValueError(f"Receipt point {hit.id} is missing receipt_id")
        matches.append({
            "receipt_id": receipt_id,
            "score": float(hit.score),
            "payload": payload,
        })
    return matches


def call_ollama(messages: List[Dict[str, str]], tools: List[Dict[str, Any]] = None):
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "keep_alive": 0,
        "options": {"num_thread": 2, "num_ctx": 2048},
    }
    if tools:
        payload["tools"] = tools

    print("[OLLAMA] Waiting for model response...", flush=True)
    response = requests.post(OLLAMA_URL, json=payload, timeout=180)
    response.raise_for_status()
    return response.json()


RECEIPT_SEARCH_TOOL = [search_receipts_tool_definition()]


def run_agent(question: str) -> str:
    started = time.perf_counter()
    routing_ms = 0.0
    retrieval_ms = 0.0
    generation_ms = 0.0
    skill = "direct_answer"
    arguments = {}
    retrieved_receipt_ids = []
    answer = ""
    errors = []
    tool_calls = []

    messages = [
        {
            "role": "system",
            "content": (
                "Answer general questions directly. For questions about the user's "
                "own purchases, receipts, merchants, or spending, call the "
                "search_receipts tool before answering. After receiving tool results, "
                "answer only from those results; do not invent purchase details. "
                "For receipt-based answers, cite the supporting receipt_id values "
                "exactly. If no result supports the answer, say no saved receipt "
                "supports it."
            )
        },
        {"role": "user", "content": question},
    ]
    try:
        routing_started = time.perf_counter()
        response = call_ollama(messages, tools=RECEIPT_SEARCH_TOOL)
        routing_ms = (time.perf_counter() - routing_started) * 1000
        tool_calls = response.get("message", {}).get("tool_calls", [])
        router_outcome = parse_router_outcome(tool_calls)

        if isinstance(router_outcome, DirectAnswerOutcome):
            answer = response.get("message", {}).get(
                "content",
                "I could not generate an answer.",
            )
            print(f"\n[ANSWER] {answer}")
            return answer

        if not isinstance(router_outcome, SearchReceiptsToolCall):
            raise ValueError("Unsupported router outcome")

        skill = "search_receipts"
        arguments = {"query": router_outcome.arguments.query}
        query = router_outcome.arguments.query
        print(f"[TOOL] Qwen chose receipt search: {query}", flush=True)

        retrieval_started = time.perf_counter()
        results = search_receipts(query, limit=5)
        retrieval_ms = (time.perf_counter() - retrieval_started) * 1000
        retrieved_receipt_ids = [
            result["receipt_id"] for result in results
        ]
        receipt_ids = ", ".join(retrieved_receipt_ids) or "none"
        print(
            f"[TOOL] Retrieved {len(results)} result(s); receipt IDs: {receipt_ids}",
            flush=True,
        )

        messages.append(response["message"])
        messages.append({
            "role": "tool",
            "content": json.dumps(results, ensure_ascii=False),
        })
        generation_started = time.perf_counter()
        final_response = call_ollama(messages)
        generation_ms = (time.perf_counter() - generation_started) * 1000
        answer = final_response.get("message", {}).get(
            "content",
            "I could not answer from the retrieved receipts.",
        )
        print(f"\n[ANSWER] {answer}")
        return answer
    except (ValidationError, ValueError, json.JSONDecodeError) as error:
        errors.append(str(error))
        if tool_calls:
            function = tool_calls[0].get("function", {})
            if isinstance(function, dict) and function.get("name"):
                skill = function["name"]
        raise
    except Exception as error:
        errors.append(str(error))
        raise
    finally:
        append_trace({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "question": question,
            "skill": skill,
            "arguments": arguments,
            "latency_ms": {
                "routing": round(routing_ms, 3),
                "retrieval": round(retrieval_ms, 3),
                "generation": round(generation_ms, 3),
            },
            "retrieved_receipt_ids": retrieved_receipt_ids,
            "answer": answer,
            "errors": errors,
        })


if __name__ == "__main__":
    print("Receipt assistant ready. Type 'exit' to quit.")
    while True:
        question = input("\nAsk your query: ").strip()
        if question.lower() in {"exit", "quit"}:
            break
        if question:
            run_agent(question)