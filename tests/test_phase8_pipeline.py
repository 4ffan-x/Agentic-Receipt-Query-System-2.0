from src import pipeline


def test_store_parsed_payload_preserves_fields_and_adds_decision():
    class FakeEmbed:
        def encode(self, texts):
            return {"dense_vecs": [[0.1, 0.2, 0.3]]}

    class FakeQdrant:
        def __init__(self):
            self.payload = None
            self.collection_name = None

        def upsert(self, collection_name, points):
            self.collection_name = collection_name
            self.payload = points[0].payload

    qdrant = FakeQdrant()
    payload = {
        "menu": [{"nm": "item", "price": "100"}],
        "total": {"total_price": "100"},
        "receipt_id": "receipt-test",
        "validation_decision": "accepted",
    }

    pipeline.store_parsed_payload(
        qdrant,
        FakeEmbed(),
        "receipt-test",
        payload,
        collection_name="receipts_test",
    )

    assert qdrant.collection_name == "receipts_test"
    assert qdrant.payload["menu"] == [{"nm": "item", "price": "100"}]
    assert qdrant.payload["total"] == {"total_price": "100"}
    assert qdrant.payload["receipt_id"] == "receipt-test"
    assert qdrant.payload["validation_decision"] == "accepted"

