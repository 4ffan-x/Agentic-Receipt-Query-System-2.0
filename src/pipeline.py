from io import BytesIO

from transformers import DonutProcessor, VisionEncoderDecoderModel
import torch
from PIL import Image
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from FlagEmbedding import BGEM3FlagModel
from src.receipt_ids import receipt_id_from_bytes
from src.receipt_to_text import receipt_to_text
from src.extraction.consistency import validate_parsed_receipt
from scripts.review_queue import QUEUE_PATH, queue_receipt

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


def extract_receipt_with_confidence(image):
    """Extract parsed JSON and, when usable, Donut's generation probabilities."""
    processor, donut_model, _, _ = get_models()
    pixel_values = processor(image, return_tensors="pt").pixel_values
    generated = donut_model.generate(
        pixel_values,
        decoder_input_ids=torch.tensor([[donut_model.config.decoder_start_token_id]]),
        max_length=512,
        early_stopping=True,
        pad_token_id=processor.tokenizer.pad_token_id,
        eos_token_id=processor.tokenizer.eos_token_id,
        output_scores=True,
        return_dict_in_generate=True,
    )
    result = processor.batch_decode(generated.sequences)[0]
    cleaned = result.replace(processor.tokenizer.eos_token, "").replace(processor.tokenizer.pad_token, "")
    parsed = processor.token2json(cleaned)
    scores = getattr(generated, "scores", None) or ()
    sequence = generated.sequences[0].tolist()
    prompt_length = 1
    probabilities = []
    for token_id, step_scores in zip(sequence[prompt_length:], scores):
        probabilities.append(
            torch.softmax(step_scores[0].float(), dim=-1)[token_id].item()
        )

    confidence = None
    if probabilities:
        confidence = {
            "whole_output_mean_token_probability": sum(probabilities) / len(probabilities),
            "total_field_token_probability_min": None,
            "total_field_token_probability_mean": None,
            "scored_tokens": len(probabilities),
            "total_field_tokens": None,
        }
        total = parsed.get("total", {}).get("total_price")
        if total is not None:
            target_ids = processor.tokenizer.encode(str(total), add_special_tokens=False)
            span_start = None
            span_end = None
            for start in range(len(sequence) - len(target_ids) + 1):
                if sequence[start:start + len(target_ids)] == target_ids:
                    span_start = start
                    span_end = start + len(target_ids)
            if span_start is not None:
                field_probs = probabilities[
                    max(0, span_start - prompt_length):
                    max(0, span_end - prompt_length)
                ]
                if field_probs:
                    confidence["total_field_token_probability_min"] = min(field_probs)
                    confidence["total_field_token_probability_mean"] = (
                        sum(field_probs) / len(field_probs)
                    )
                    confidence["total_field_tokens"] = len(field_probs)
    return parsed, confidence


def store_parsed_payload(
    qdrant_client,
    embed_model,
    receipt_id: str,
    payload: dict,
    collection_name: str = "receipts",
) -> str:
    text = receipt_to_text(payload)
    embedding = embed_model.encode([text])["dense_vecs"][0]
    if hasattr(embedding, "tolist"):
        vector = embedding.tolist()
    else:
        vector = list(embedding)
    if "receipt_id" not in payload:
        payload["receipt_id"] = receipt_id
    qdrant_client.upsert(
        collection_name=collection_name,
        points=[
            PointStruct(
                id=receipt_id,
                vector=vector,
                payload=payload,
            )
        ],
    )
    return text

def store_receipt(
    image_bytes: bytes,
    image_path: str | None = None,
    collection_name: str = "receipts",
    queue_path=None,
) -> dict:
    """Full extraction pipeline: parse -> normalize -> validate -> store or queue."""

    _, _, qdrant_client, embed_model = get_models()
    receipt_id = receipt_id_from_bytes(image_bytes)
    with Image.open(BytesIO(image_bytes)) as image:
        parsed_json, confidence = extract_receipt_with_confidence(image)

    validation = validate_parsed_receipt(receipt_id, parsed_json)
    payload = dict(parsed_json)
    payload["receipt_id"] = receipt_id

    if validation.decision == "needs_review":
        reason_codes = [
            check.reason_code
            for check in validation.report.checks
            if check.status == "fail"
        ]
        reason_codes.extend(validation.report.total_review_flags)
        reason_codes = list(dict.fromkeys(reason_codes))
        queue_receipt(
            receipt_id=receipt_id,
            image_path=image_path or "",
            parsed_output=payload,
            normalized_values=validation.normalized_values,
            reason_codes=reason_codes,
            donut_confidence=confidence,
            queue_path=queue_path or QUEUE_PATH,
        )
        print(f"Queued receipt {receipt_id} for review: {', '.join(reason_codes)}")
        return {
            "receipt_id": receipt_id,
            "decision": "needs_review",
            "reason_codes": reason_codes,
        }

    payload["validation_decision"] = validation.decision
    text = store_parsed_payload(
        qdrant_client,
        embed_model,
        receipt_id,
        payload,
        collection_name=collection_name,
    )
    print(f"Stored receipt {receipt_id}: {text}")
    return {
        "receipt_id": receipt_id,
        "decision": validation.decision,
        "reason_codes": [],
    }