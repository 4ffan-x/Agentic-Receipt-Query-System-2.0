import hashlib
import uuid


def receipt_id_from_bytes(source_bytes: bytes) -> str:
    """Derive a stable UUID from source bytes; receipt ingestion passes the original image bytes."""
    digest = hashlib.sha256(source_bytes).hexdigest()
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"receipt-sha256:{digest}"))
