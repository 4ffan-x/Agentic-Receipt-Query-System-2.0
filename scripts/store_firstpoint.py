from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from FlagEmbedding import BGEM3FlagModel
from src.receipt_ids import receipt_id_from_bytes

client = QdrantClient(host="localhost", port=6333)
model = BGEM3FlagModel('BAAI/bge-m3')

receipt_text = "REAL GANACHE, EGG TART, PIZZA TOAST, total 45500"
receipt_id = receipt_id_from_bytes(receipt_text.encode("utf-8"))
embedding = model.encode([receipt_text])['dense_vecs'][0]

client.upsert(
    collection_name="receipts",
    points=[
        PointStruct(
            id=receipt_id,
            vector=embedding.tolist(),
            payload={
                "items": ["REAL GANACHE", "EGG TART", "PIZZA TOAST"],
                "total": "45,500",
                "vendor": "example_vendor",
                "receipt_id": receipt_id,
            }
        )
    ]
)

print("Stored successfully")
print(client.get_collection("receipts"))