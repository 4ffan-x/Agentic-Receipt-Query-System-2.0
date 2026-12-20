import argparse

from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance

client = QdrantClient(host="localhost", port=6333)


def setup_collection(recreate: bool = False) -> None:
    collection_exists = client.collection_exists("receipts")
    if collection_exists and not recreate:
        raise RuntimeError(
            "The receipts collection already exists. Use --recreate to replace it."
        )
    if collection_exists:
        client.delete_collection("receipts")

    client.create_collection(
        collection_name="receipts",
        vectors_config=VectorParams(size=1024, distance=Distance.COSINE),
    )
    print("Created receipts collection with 1024-dimensional Cosine vectors.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create the Qdrant receipts collection.")
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete the existing receipts collection and recreate it.",
    )
    args = parser.parse_args()
    setup_collection(recreate=args.recreate)