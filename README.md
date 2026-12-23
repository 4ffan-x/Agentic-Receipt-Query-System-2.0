# Agentic Receipt Query System

A local prototype for extracting structured receipt data, searching receipts, and answering purchase questions.

## Architecture

- **Extraction:** fine-tuned Donut reads receipt images and produces structured fields.
- **Indexing and retrieval:** BGE-M3 from FlagEmbedding embeds receipt summaries; Qdrant stores vectors and receipt payloads and returns semantic matches.
- **Question answering:** a local Qwen 2.5 3B model runs through Ollama. A tool-calling router validates `search_receipts` arguments and uses the search tool for receipt questions.
- **Evaluation and hardening:** a deterministic golden-set runner measures routing, answers, retrieval, and citations. Receipt schema, amount normalization, and consistency checks are implemented as standalone components; they are not yet wired into runtime ingestion.

## Run locally

Prerequisites: Python 3.10, the pinned dependencies, Docker with Qdrant, Ollama with `qwen2.5:3b`, and the separately supplied Donut checkpoint. Model weights and receipt data are not included in the repository.

Create and activate a virtual environment, then install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
```

Start Qdrant from the repository directory:

```powershell
docker run --name qdrant -p 6333:6333 -p 6334:6334 -v receipt-qdrant-data:/qdrant/storage qdrant/qdrant
```

Create the collection once, ingest receipts, and start the interactive agent:

```powershell
python -m scripts.setup_collection
python -m scripts.ingest_receipts --all
python -m src.receipt_agent_loop
```

The collection setup refuses to replace an existing collection unless explicitly instructed. The ingestion command is resumable and skips already stored receipts.

Run the golden-set evaluation with Qdrant and Ollama available:

```powershell
python -m eval.run_eval --label phase4-full
```

## Completed phases

| Phase | Result |
| --- | --- |
| 0 — Repository audit | Documented the existing ingestion, retrieval, storage, and answering flow. |
| 0A — Environment | Confirmed Python 3.10.11, CPU-only inference, pinned dependencies, and local services; Qdrant had 7 points at this check. |
| 0B — Stable IDs | Uses a SHA-256-derived UUIDv5 for each image; re-ingestion preserves the same point ID. |
| 0C — Corpus ingestion | Ingested 100 unique corpus receipts; Qdrant contained 101 points including the existing sample, with no failed receipts. |
| 1 — Skill contract | Pydantic validates native tool calls for `search_receipts`; direct answers are a valid no-tool outcome. |
| 2 — Trace logging | Optional JSONL request tracing is implemented; the trace directory is git-ignored. |
| 3 — Golden set | Drafted 71 questions, with user-verified expected totals and item cases; the set was frozen in Phase 5. |
| 4 — Eval runner | Deterministic runner reports routing, answer correctness, recall@5, and citation correctness; supports atomic checkpoints and guarded resume. |
| 5 — Baseline | Recorded the confirmed scorer 1.2 baseline below and froze the golden set by SHA-256. |
| 6 — Receipt schema | Added optional receipt fields, date/amount normalization, configurable receipt-level currency detection, and reason-coded review flags. All 15 verified totals normalized correctly. |

## Frozen baseline (scorer 1.2)

Full run: `python -m eval.run_eval --label phase4-full` (2026-12-21).

| Metric | Baseline |
| --- | ---: |
| Routing accuracy | 40/71 (56.34%) |
| Answer correctness | 30/71 (42.25%) |
| Retrieval recall@5 | 23/45 (51.11%) |
| Citation correctness | 36/71 (50.70%) |
| No-match pass rate | 4/10 (40.00%) |
| System errors | 21 |

## Phase 7 — complete

Consistency checks and the five-receipt CPU confidence audit are complete. The corrected 100-label audit reports **59 accepted, 6 needs review, and 35 not verifiable**. The verifiable amount checks passed **60/60** at exact, 0.5%, and 1% tolerances. Donut returned per-token generation scores; these are not calibrated correctness probabilities.

## Phase 8 — human review queue

Needs-review receipts are held in `data/review_queue.jsonl` instead of being stored. The queue CLI supports list, show, approve, and reject operations. Approval stores the approved payload in Qdrant with the same receipt ID and a `validation_decision` of `accepted`; rejection leaves it out of Qdrant. Batch ingestion reports accepted, not-verifiable, queued, duplicate, and failed counts.

## Known weak points

- The baseline had 21 system errors; routing passed 40/71 and answer correctness passed 30/71.
- Search is semantic top-five retrieval, not a full-database accounting query. SQL aggregation and broad spending summaries remain planned work.
- The label set has no vendor or date fields, which limits metadata questions and date validation.
- Phase 7 found total fields missing from five labels, one total with an ambiguous currency marker, and 35 receipts whose consistency could not be verified from available fields.
- The confidence check covered five receipts only; token probabilities should not be read as calibrated extraction accuracy.

## Roadmap

- **Phase 7:** complete.
- **Phase 8:** complete.
- **Planned, not done:** Phase 9 structured SQL receipt store; Phase 10 SQL aggregation skill; Phase 11 metadata search filters; Phase 12 router robustness; Phase 13 post-change evaluation; Phase 14 latency and memory benchmarks; Phase 15 labeled extraction-accuracy evaluation; Phase 16 CI; Phase 17 MCP server; Phase 18 final project write-up.