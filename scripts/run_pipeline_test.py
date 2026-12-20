from pathlib import Path

from src.pipeline import store_receipt

image_bytes = Path("assets/receipt_example.jpg").read_bytes()
receipt_id = store_receipt(image_bytes)
print(f"Receipt ID: {receipt_id}")
# docker run -p 6333:6333 -p 6334:6334 -v ./qdrant_storage:/qdrant/storage qdrant/qdrant