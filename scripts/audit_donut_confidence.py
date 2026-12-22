"""Measure local Donut generation scores for five receipts without Qdrant."""

import time
from pathlib import Path

import torch
from PIL import Image
from transformers import DonutProcessor, VisionEncoderDecoderModel

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "model" / "extracted" / "donut_cord_final_v2"
RECEIPT_PATHS = [
    ROOT / "data" / "receipts" / f"receipt_{index:03d}.jpg"
    for index in range(5)
]


def _find_token_span(sequence: list[int], target: list[int]) -> tuple[int, int] | None:
    if not target:
        return None
    matches = [
        start
        for start in range(len(sequence) - len(target) + 1)
        if sequence[start : start + len(target)] == target
    ]
    if not matches:
        return None
    start = matches[-1]
    return start, start + len(target)


def _probabilities_for_selected_tokens(
    sequence: list[int],
    scores: tuple[torch.Tensor, ...],
    decoder_prompt_length: int,
) -> list[float]:
    if not scores:
        return []
    generated_ids = sequence[
        decoder_prompt_length : decoder_prompt_length + len(scores)
    ]
    if len(generated_ids) != len(scores):
        return []
    return [
        torch.softmax(step_scores[0].float(), dim=-1)[token_id].item()
        for token_id, step_scores in zip(generated_ids, scores)
    ]


def main() -> None:
    device = torch.device("cpu")
    processor = DonutProcessor.from_pretrained(
        str(MODEL_PATH),
        local_files_only=True,
    )
    model = VisionEncoderDecoderModel.from_pretrained(
        str(MODEL_PATH),
        local_files_only=True,
    ).to(device)
    model.eval()

    for image_path in RECEIPT_PATHS:
        with Image.open(image_path) as image:
            pixel_values = processor(image.convert("RGB"), return_tensors="pt").pixel_values

        decoder_input_ids = torch.tensor(
            [[model.config.decoder_start_token_id]],
            dtype=torch.long,
            device=device,
        )
        started = time.perf_counter()
        with torch.inference_mode():
            generated = model.generate(
                pixel_values.to(device),
                decoder_input_ids=decoder_input_ids,
                max_length=512,
                early_stopping=True,
                pad_token_id=processor.tokenizer.pad_token_id,
                eos_token_id=processor.tokenizer.eos_token_id,
                output_scores=True,
                return_dict_in_generate=True,
            )
        elapsed = time.perf_counter() - started

        sequence = generated.sequences[0].tolist()
        decoded = processor.batch_decode(generated.sequences)[0]
        cleaned = decoded.replace(processor.tokenizer.eos_token, "").replace(
            processor.tokenizer.pad_token, ""
        )
        parsed = processor.token2json(cleaned)
        total = parsed.get("total", {}).get("total_price")
        probabilities = _probabilities_for_selected_tokens(
            sequence,
            generated.scores or (),
            decoder_input_ids.shape[1],
        )

        print(f"{image_path.name}: generation_seconds={elapsed:.3f}")
        if not probabilities:
            print("  confidence_unavailable: generation scores were not returned/aligned")
            continue
        print(
            "  whole_output_mean_token_probability="
            f"{sum(probabilities) / len(probabilities):.8f}"
        )
        if total is None:
            print("  total_field_confidence_unavailable: parsed total field is missing")
            continue

        target_ids = processor.tokenizer.encode(
            str(total),
            add_special_tokens=False,
        )
        span = _find_token_span(sequence, target_ids)
        if span is None:
            print(
                "  total_field_confidence_unavailable: parsed total token span "
                "could not be aligned to generated tokens"
            )
            continue

        start, end = span
        score_start = start - decoder_input_ids.shape[1]
        score_end = end - decoder_input_ids.shape[1]
        field_probabilities = probabilities[score_start:score_end]
        if not field_probabilities:
            print("  total_field_confidence_unavailable: total has no generated tokens")
            continue
        print(
            f"  total={total!r} total_token_probability_min="
            f"{min(field_probabilities):.8f} "
            f"total_token_probability_mean="
            f"{sum(field_probabilities) / len(field_probabilities):.8f}"
        )
        print(
            f"  scored_tokens={len(probabilities)} "
            f"total_field_tokens={len(field_probabilities)}"
        )


if __name__ == "__main__":
    main()
