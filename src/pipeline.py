from io import BytesIO

from transformers import DonutProcessor, VisionEncoderDecoderModel
import torch
from PIL import Image
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from FlagEmbedding import BGEM3FlagModel
from src.receipt_ids import receipt_id_from_bytes
from src.receipt_to_text import receipt_to_text

processor = None
donut_model = None
qdrant_client = None
embed_model = None


def get_models():
    global processor, donut_model, qdrant_client, embed_model
    if processor is None:
        processor = DonutProcessor.from_pretrained("./model/extracted/donut_cord_final_v2")
        donut_model = VisionEncoderDecoderModel.from_pretrained("./model/extracted/donut_cord_final_v2")
        qdrant_client = QdrantClient(host="localhost", port=6333)
        embed_model = BGEM3FlagModel("BAAI/bge-m3")
    return processor, donut_model, qdrant_client, embed_model

def extract_receipt(image):
    processor, donut_model, _, _ = get_models()
    pixel_values = processor(image, return_tensors="pt").pixel_values
    outputs = donut_model.generate(
        pixel_values,
        decoder_input_ids=torch.tensor([[donut_model.config.decoder_start_token_id]]),
        max_length=512,
        early_stopping=True,
        pad_token_id=processor.tokenizer.pad_token_id,
        eos_token_id=processor.tokenizer.eos_token_id,
    )
    result = processor.batch_decode(outputs)[0]
    cleaned = result.replace(processor.tokenizer.eos_token, "").replace(processor.tokenizer.pad_token, "")
    return processor.token2json(cleaned)

def store_receipt(image_bytes: bytes) -> str:
    """Full pipeline: image -> Donut -> embed -> Qdrant."""

    _, _, qdrant_client, embed_model = get_models()
    receipt_id = receipt_id_from_bytes(image_bytes)
    with Image.open(BytesIO(image_bytes)) as image:
        parsed_json = extract_receipt(image)
    text = receipt_to_text(parsed_json)
    embedding = embed_model.encode([text])['dense_vecs'][0]
    payload = dict(parsed_json)
    payload["receipt_id"] = receipt_id

    qdrant_client.upsert(
        collection_name="receipts",
        points=[
            PointStruct(
                id=receipt_id,
                vector=embedding.tolist(),
                payload=payload,
            )
        ],
    )
    print(f"Stored receipt {receipt_id}: {text}")
    return receipt_id