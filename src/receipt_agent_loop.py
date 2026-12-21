import gc
import json
from typing import List, Dict, Any

import requests
from qdrant_client import QdrantClient
from pydantic import ValidationError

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
    response = call_ollama(messages, tools=RECEIPT_SEARCH_TOOL)
    tool_calls = response.get("message", {}).get("tool_calls", [])

    try:
        router_outcome = parse_router_outcome(tool_calls)
    except (ValidationError, ValueError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid router output: {error}") from error

    if isinstance(router_outcome, DirectAnswerOutcome):
        answer = response.get("message", {}).get("content", "I could not generate an answer.")
        print(f"\n[ANSWER] {answer}")
        return answer

    if not isinstance(router_outcome, SearchReceiptsToolCall):
        raise ValueError("Unsupported router outcome")
    query = router_outcome.arguments.query
    print(f"[TOOL] Qwen chose receipt search: {query}", flush=True)
    results = search_receipts(query, limit=5)
    receipt_ids = ", ".join(result["receipt_id"] for result in results) or "none"
    print(
        f"[TOOL] Retrieved {len(results)} result(s); receipt IDs: {receipt_ids}",
        flush=True,
    )

    messages.append(response["message"])
    messages.append({
        "role": "tool",
        "content": json.dumps(results, ensure_ascii=False),
    })
    final_response = call_ollama(messages)
    answer = final_response.get("message", {}).get("content", "I could not answer from the retrieved receipts.")
    print(f"\n[ANSWER] {answer}")
    return answer


if __name__ == "__main__":
    print("Receipt assistant ready. Type 'exit' to quit.")
    while True:
        question = input("\nAsk your query: ").strip()
        if question.lower() in {"exit", "quit"}:
            break
        if question:
            run_agent(question)