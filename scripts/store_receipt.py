import json

from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from FlagEmbedding import BGEM3FlagModel
from src.receipt_ids import receipt_id_from_bytes
from src.receipt_to_text import receipt_to_text

client = QdrantClient(host="localhost", port=6333)
model = BGEM3FlagModel('BAAI/bge-m3')


def store_receipt(parsed_json, source_bytes: bytes) -> str:
    receipt_id = receipt_id_from_bytes(source_bytes)
    text = receipt_to_text(parsed_json)
    embedding = model.encode([text])['dense_vecs'][0]
    payload = dict(parsed_json)
    payload["receipt_id"] = receipt_id

    client.upsert(
        collection_name="receipts",
        points=[
            PointStruct(
                id=receipt_id,
                vector=embedding.tolist(),
                payload=payload,
            )
        ]
    )
    print(f"Stored receipt {receipt_id}: {text}")
    return receipt_id


if __name__ == "__main__":
    sample_json = {
        "menu": [
            {"nm": "BBQ Chicken", "cnt": "1", "price": "41,000"}
        ],
        "total": {"total_price": "41,000"}
    }
    sample_source_bytes = json.dumps(sample_json, sort_keys=True).encode("utf-8")
    store_receipt(sample_json, source_bytes=sample_source_bytes)