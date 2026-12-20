from uuid import UUID

from src.receipt_ids import receipt_id_from_bytes


def test_same_source_bytes_produce_same_uuid():
    receipt_id = receipt_id_from_bytes(b"same receipt image")

    assert receipt_id_from_bytes(b"same receipt image") == receipt_id
    assert UUID(receipt_id).version == 5


def test_different_source_bytes_produce_different_uuids():
    first_id = receipt_id_from_bytes(b"receipt image one")
    second_id = receipt_id_from_bytes(b"receipt image two")

    assert first_id != second_id
