# Phase 0: Repo Audit

## Audit date

- 2026-12-20
- Read-only audit; no application code was changed.

## Repository structure

```text
src/
  pipeline.py
  receipt_agent_loop.py
  receipt_to_text.py
  __init__.py
scripts/
  setup_collection.py
  run_pipeline_test.py
  retrieve_test.py
  store_receipt.py
  store_firstpoint.py
  test_connection.py
  test_embedding.py
  ollama_api_test.py
  __init__.py
notebooks/
  agentic__receipt_query_system.ipynb
assets/
  receipt_example.jpg
  receipt_example_2.png
  receipt_example_3.png
  receipt_example_4.png
qdrant_storage/
  Qdrant collection and segment files
agent_logs/
  20-12-2026.md
.github/
  copilot-instructions.md
```

## How the system runs

1. Start Docker and Qdrant on ports `6333` and `6334`.
2. Create the Qdrant collection:
   `python -m scripts.setup_collection`
3. Ingest the sample receipt:
   `python -m scripts.run_pipeline_test`
4. Start the interactive answer agent:
   `python -m src.receipt_agent_loop`
5. Ask receipt or general questions. Type `exit` or `quit` to stop.

The ingestion script:

- Opens `assets/receipt_example.jpg`.
- Calls `src.pipeline.store_receipt(...)`.
- Loads Donut and BGE-M3 in [src/pipeline.py](/C:/Users/Affan/Desktop/Agentic-Receipt-Query-System-2.0/src/pipeline.py).
- Converts the parsed receipt to embedding text.
- Upserts the vector and parsed payload into Qdrant collection `receipts`.

The question-answer loop:

- Sends a question to Ollama model `qwen2.5:3b`.
- Gives Qwen one Ollama tool: `search_receipts`.
- If Qwen chooses it, [src/receipt_agent_loop.py](/C:/Users/Affan/Desktop/Agentic-Receipt-Query-System-2.0/src/receipt_agent_loop.py) embeds the chosen query with BGE-M3.
- Qdrant returns up to five semantic matches.
- The payloads are sent back to Qwen for a final answer.
- General questions can be answered without Qdrant search.

## Existing skills

The only implemented router skill/tool is `search_receipts`.

There is currently no separate skill registry or Pydantic schema. It is not possible to validate routing JSON against a contract yet. This is a planned Phase 1 implementation, not a current mismatch in behavior.

## Receipt storage

- Receipt vectors and payload JSON are stored in Qdrant collection `receipts`.
- Local persistent data is under `qdrant_storage/`.
- The collection is configured for 1024-dimensional Cosine vectors.
- No SQLite database or structured receipt table exists yet.
- No review queue, extraction schema, or SQL aggregation store exists yet.
- The current Qdrant hit payload does not expose a consistent receipt ID contract, and the agent currently does not require receipt-ID citations.

## Dependencies and environment

Confirmed installed versions:

- `torch==2.7.0`
- `Pillow==11.2.1`
- `requests==2.32.3`
- `pydantic==2.12.4`

Package metadata was not found for:

- `transformers`
- `qdrant-client`
- `FlagEmbedding`
- `pytest`

This means the audit did not confirm that these dependencies are installed in the active environment.

Ollama has these local tags:

- `qwen2.5:3b`
- `qwen2.5:7b`
- `phi3:mini`

Docker Desktop was not reachable during the audit, so the running status of the Qdrant container was not confirmed.

The repository does not currently contain the ignored `model/` directory required by the Donut path.

## Mismatches with PROJECT.md

- `src/skills/schema.py` does not exist yet; it is a Phase 1 target.
- `eval/golden.jsonl` and `eval/run_eval.py` do not exist yet.
- `logs/traces.jsonl` and trace logging do not exist yet.
- `src/extraction/receipt_schema.py` and the SQLite receipt store do not exist yet.
- No SQL aggregation skill exists yet.
- No CI workflow exists yet; `.github/` only contains Copilot instructions.
- No MCP server exists yet.
- No baseline metrics or benchmark scripts exist yet.
- The README correctly describes the prototype, but the project plan's future Phase 1-18 infrastructure is mostly not implemented.

## Confirmation

Confirmed during the learning walkthrough:

- The top-level folder organization matches the project understanding.
- The end-to-end ingestion script is a flow the user has used.
- Qdrant is understood as the location for vectors and receipt payloads.
- The existing `search_receipts`-only routing behavior matches the implementation.

## Phase 0 status

Repository structure, entry points, routing behavior, storage, dependencies, and project mismatches are documented.

# Phase 0A: Environment Check

## Environment checked

- Python executable: `C:\Users\Affan\Desktop\Agentic-Receipt-Query-System\venv\Scripts\python.exe`
- Python version: `3.10.11`
- This is the explicitly requested venv; it is in the similarly named `Agentic-Receipt-Query-System` folder, not this `Agentic-Receipt-Query-System-2.0` repository.
- CUDA availability: `False`; checks used CPU and did not run inference.

## Installed package versions

| Package | Version | Check |
| --- | --- | --- |
| transformers | 5.17.0 | Imported; Donut processor and config loaded |
| qdrant-client | 1.19.1 | Imported; queried Qdrant |
| FlagEmbedding | 1.4.2 | Imported |
| pytest | 9.2.0 | Imported |
| pydantic | 2.13.5 | Imported |
| torch | 2.14.0 | Imported; CUDA unavailable |
| Pillow | 12.3.0 | Installed in supplied venv |
| requests | 2.34.2 | Installed in supplied venv |

Created [requirements.txt](/C:/Users/Affan/Desktop/Agentic-Receipt-Query-System-2.0/requirements.txt) with these exact versions. No packages were installed.

## Service and model checks

- Qdrant API at `http://localhost:6333` responded; the `receipts` collection status was `green`.
- Docker reports the Qdrant container `elegant_agnesi` is running and publishing ports `6333` and `6334`.
- Exact Qdrant count is **7 points**. The user confirmed 7 is the expected count; the earlier value of 8 was a guess. No Qdrant writes were issued.
- Ollama API at `http://localhost:11434` responded and listed `qwen2.5:3b`.
- Donut checkpoint files exist at `model/extracted/donut_cord_final_v2` in this repository. `DonutProcessor` and `VisionEncoderDecoderConfig` loaded with `local_files_only=True`. The model weights were not deserialized and no inference was run.
- The same checkpoint path also exists under the supplied venv's parent project directory.

## Checklist result

- [x] Correct venv and Python version confirmed.
- [x] Required packages imported and versions recorded.
- [x] Qdrant reachable and collection status checked.
- [x] Qdrant count confirmed as the expected 7 points.
- [x] Ollama reachable and `qwen2.5:3b` available.
- [x] Donut checkpoint files and local processor/config reachable.
- [x] Pinned requirements recorded without installing packages.

All Phase 0A environment checks are complete. No application code or receipt payloads were intentionally changed.

- Dependency consistency check: `python -m pip check` returned `No broken requirements found.`
- User confirmation: Qdrant's 7 points are expected; Phase 0A is complete. Phase 0B has not been started.

# Phase 0B: Stable Receipt IDs

## ID design

- The image ingestion path computes SHA-256 over the exact original image bytes, then derives a deterministic UUIDv5 from that digest.
- That UUID is used both as the Qdrant point ID and as `receipt_id` in the payload. Re-ingesting the same exact image therefore upserts the same point.
- The two legacy sample writers also include `receipt_id`; since they have no source image, their demo IDs are derived from their source text or serialized sample JSON instead.

## Collection and search flow

- At the user's direction, `python -m scripts.setup_collection --recreate` deleted the 7 dummy points and recreated `receipts` using the existing 1024-dimensional Cosine configuration.
- `scripts/setup_collection.py` now requires explicit `--recreate` to delete an existing collection; the default refuses to overwrite one.
- `scripts/run_pipeline_test.py` reads the sample image bytes and no longer supplies a hardcoded point ID.
- The search function includes `receipt_id` in each result and raises an explicit error if a point is missing the field. The tool-result JSON passes the ID to Ollama, and the system prompt instructs Qwen to cite supporting IDs.

## Verification

- The sample receipt was ingested twice. Both runs returned `4742c5f7-b134-5516-aa37-3635c35eb4cd`; the exact Qdrant count remained **1**.
- Semantic search returned that same `receipt_id`.
- A local Qwen answer cited `receipt_id: 4742c5f7-b134-5516-aa37-3635c35eb4cd`.
- `python -m pytest -q tests` passed: **5 passed**.
- `python -m compileall -q src scripts tests` completed successfully.
- `git diff --check` completed successfully.
- The first full assistant check exposed a non-string tool-call query and failed with `AttributeError`; explicit argument validation was added, and the final full assistant check succeeded.
- The first run fetched BGE-M3 model files from Hugging Face Hub. Model inference and Qwen answering ran locally; subsequent BGE search verification used `HF_HUB_OFFLINE=1`.

Phase 0B is complete. Phase 0C has not been started.

# Phase 0C: Receipt Corpus Ingestion - First 5

## Corpus

- Source: `data/receipts/`
- JPG count: 100
- Scope: first 5 only (`receipt_000.jpg` through `receipt_004.jpg`)
- Qdrant collection: `receipts`
- Qdrant count before first batch: 1 (existing sample receipt)
- Qdrant count after first batch: 6

## Batch runner

- Added `scripts/ingest_receipts.py`.
- Default run processes 5 receipts.
- `--limit N` processes at most N receipts.
- `--all` is reserved for the full 100-image run.
- Progress is appended to `data/ingestion_progress.jsonl`.
- Successful, duplicate, and failed states are recorded; failed images are retried on later runs.
- Hashing happens before model loading and Donut inference.

## Five-receipt timing

| Filename | Status | Time |
| --- | --- | --- |
| `receipt_000.jpg` | success | 63.561 s |
| `receipt_001.jpg` | success | 22.119 s |
| `receipt_002.jpg` | success | 23.424 s |
| `receipt_003.jpg` | success | 28.960 s |
| `receipt_004.jpg` | success | 17.798 s |

Summary: 5 processed, 5 success, 0 skipped duplicate, 0 failed.

## Receipt IDs

- `receipt_000.jpg`: `9e1b83e0-3207-544c-ba44-fb04605116ec`
- `receipt_001.jpg`: `53279f19-7586-5363-9baa-bbf8616e96ad`
- `receipt_002.jpg`: `e7c1078f-0668-5482-bc5a-ecefc3a3cf68`
- `receipt_003.jpg`: `82cffbd2-868d-534c-b87d-6be88142d505`
- `receipt_004.jpg`: `6b2dcf08-3dd9-5cd3-a001-a6cce91e5368`

## Verification

- `python -m pytest -q tests/test_ingest_receipts.py tests/test_receipt_ids.py`: 4 passed.
- Exact Qdrant count: 6.
- No duplicate or failed receipt occurred in the first batch.
- The full 100-image run is pending user approval.

# Phase 0C: Receipt Corpus Ingestion - Complete

## Final result

- Source: `data/receipts/`
- Corpus JPG files: 100
- First batch: 5 success, 0 failed, 0 skipped duplicates
- Full batch: 95 new success, 5 skipped duplicates, 0 failed
- Exact Qdrant count: 101
  - 100 unique corpus receipts
  - 1 existing sample receipt
- Progress file: `data/ingestion_progress.jsonl`

The five first-batch receipts were not ingested twice. The resumable full run reported them as skipped duplicates and left their existing points unchanged.

## Full-batch timing

Timing for the 95 newly ingested `receipt_005.jpg` through `receipt_099.jpg` images:

- Median: 27.178 seconds
- P95: 45.737 seconds
- Average: 28.904 seconds
- Fastest: 18.397 seconds
- Slowest: 53.848 seconds

No failure timing or retry records were present.

## Verification

- Exact Qdrant count after ingestion: 101.
- Unique successful receipt IDs: 100.
- Progress statuses: 100 success records across initial and full runs, 5 duplicate-skip records, 0 failed records.
- The full corpus is now represented in Qdrant; no manual point-ID values were added.

Phase 0C is complete. Phase 1 has not been started.

# Phase 1: Skill Schema Contract

## Implementation

- Added `src/skills/schema.py` as the single skill/argument contract.
- Added Pydantic models for `SearchReceiptsArguments`, `SearchReceiptsToolCall`, and `DirectAnswerOutcome`.
- Modeled no-tool-called as valid `DirectAnswerOutcome(skill="direct_answer")`.
- Added `parse_router_outcome()` to validate native Ollama tool calls.
- The `search_receipts` tool definition is generated from `SearchReceiptsArguments.model_json_schema()`.
- Wired `src/receipt_agent_loop.py` to Pydantic validation.
- Invalid or unknown tool calls now raise a clear `Invalid router output` or unknown-tool error.
- Existing behavior is unchanged: direct answers bypass Qdrant; search calls use `search_receipts(query, limit=5)`.

## Validation

- `python -m pytest -q tests`: 16 passed.
- `python -m compileall -q src scripts tests`: passed.
- `git diff --check`: passed.
- Direct-answer manual check: “What is 2 plus 2?” returned “2 plus 2 is 4” with no tool call.
- Search manual check: a receipt question called `search_receipts` with query `sample receipt`, retrieved 5 results, and returned a cited receipt ID.
- Pydantic validation package: 2.13.5.

Phase 1 is complete. Phase 2 has not been started.

# Phase 2: Trace Logging

## Implementation

- Added `src/tracing.py` for optional JSONL trace writing.
- Trace logging is enabled only when `TRACE_LOGGING=1`, `true`, `yes`, or `on`; default is disabled.
- Each request appends one JSON object to `logs/traces.jsonl` with:
  - `timestamp`
  - `question`
  - `skill`
  - `arguments`
  - `latency_ms.routing`
  - `latency_ms.retrieval`
  - `latency_ms.generation`
  - `retrieved_receipt_ids`
  - `answer`
  - `errors`
- Wired tracing into `run_agent()` using high-resolution Python timing.
- Direct-answer routing calls report routing latency; retrieval and generation remain 0 because no separate stages run.
- Search calls report routing, retrieval, and final-generation latency.
- Added `/logs/` to `.gitignore` because traces contain private questions and answers.

## Verification

- `python -m pytest -q tests`: 19 passed.
- `python -m compileall -q src scripts tests`: passed.
- `git diff --check`: passed.
- With logging enabled, three live direct-answer questions produced exactly 3 JSONL lines.
- All 3 lines contained the required fields and valid latency keys.
- All 3 live records had an empty `errors` list.
- Logging unit tests verify default-off behavior, enabled JSONL output, and error recording.

Phase 2 is complete. Phase 3 has not been started.

# Phase 3: Golden Question Set - Draft

## Draft result

- Source labels: `data/labels_test.json`
- Receipt images: 100
- Draft questions: 71
- Golden file: `eval/golden.jsonl`
- Full hand-verification file: `eval/manual_verification.json`
- Draft generator: `scripts/draft_golden.py`
- Status: Phase 3 complete as a draft; not frozen (freezing is Phase 5).

## Coverage

- 20 item/vendor-style search questions
- 15 receipt-total questions
- 10 average questions
- 6 by-month refusals
- 10 nonexistent-receipt questions
- 10 unanswerable questions

The labels contain no vendor or receipt-date fields. Vendor searches are represented as item searches, and month/date questions are explicit refusals that explain the missing date ground truth.

The 8 category total/average questions were dropped because the item-to-category assignments are subjective and the keyword classifier produced false matches. No category spending questions remain in the golden set.

## Verification status

- The user verified all 15 receipt totals and all 20 item-search cases, including `GOBLIN'S MACE` on `receipt_017.jpg`. `receipt_001.jpg`'s `J.STB PROMO` looked odd but was confirmed correct. The poor-quality `receipt_000.jpg` ticket line was removed because it is not a menu item. See `eval/verify_checklist.md`.
- All 10 expected average values match independent SQLite aggregations over `data/labels_test.json`.
- The date-field audit scanned 100 receipt labels and found zero date/date-time fields, supporting all six month-refusal cases.
- The script audit found no exact or token-boundary item-name match for any of the 10 nonexistent-item cases.
- The 10 nonexistent-item cases expect `search_receipts` with the item as `query`, a `no matching receipt` answer, and no receipt IDs.
- The 10 unanswerable cases include three replacements: a future spending prediction, a personal preference, and activity data unavailable in receipts.

The complete 71-case expected answer and receipt-ID list is available in `eval/manual_verification.json`.

## Requested ground-truth audit (2026-12-21)

- SQL audit of `data/labels_test.json`: 95 of 100 receipts have a labeled total. Their sum is 11,217,109; SQL `AVG` is 118074.83157894737 and `ROUND(AVG(total), 3)` is 118074.832. The overall-average question excludes the five receipts without recorded totals: `receipt_009.jpg`, `receipt_037.jpg`, `receipt_039.jpg`, `receipt_057.jpg`, and `receipt_076.jpg`.
- The discarded keyword category calculation produced a 9,512,410 item-price sum, 1,704,699 below the receipt-total sum. These were diagnostic values only; all 8 category cases were removed because the assignments are subjective and the classifier gave false matches.
- The rejected ordered-substring mapping and examples of false matches are preserved in `eval/category_mapping.md` for audit; they are not approved ground truth.
- The audit checks all 10 nonexistent-item questions against 255 distinct item names found by recursive traversal of the label menus. All 10 have no exact or token-boundary phrase match. The draft's one-level flatten helper sees 232 unique names; the nested-only rows have no nonzero parsed prices, so they add no category amount.
- Python calculations in `scripts/draft_golden.py` generate evaluation ground-truth values. The SQL-only rule applies to runtime answers; `scripts/audit_golden_labels.py` remains an independent SQLite cross-check for the overall average.
- Date-field check: recursively inspected the 100 label payloads; zero keys named `date` or `datetime` were found.
- All 10 expected average values were independently compared with SQLite averages over the labels; all matched after rounding to three decimals.
- `eval/verify_items.md` now has 20 checked item-search cases.
- The user requested removal of all 8 category total/average records from both eval JSON files; the remaining draft contains 71 cases.

## Validation

- `python -m pytest -q tests`: 23 passed.
- Golden-set count: 71.
- Unique question IDs: 71.
- Skill mix: 45 `search_receipts`, 10 `spending_summary`, 16 `direct_answer`.
- `python -m compileall -q src scripts tests`: passed.
- `git diff --check`: passed.

Phase 3 is complete as a draft. `eval/golden.jsonl` remains unfrozen; freezing is reserved for Phase 5. The Phase 5 baseline has not been started.

# Phase 4: Eval Runner

## Runner implementation

- Added `eval/run_eval.py`, a plain-Python CLI with deterministic checks and no LLM judges.
- Routing checks the expected skill and validates actual arguments against the Pydantic schema in `src/skills/schema.py`; it does not require the exact expected query text.
- Answer correctness covers expected values, tolerant no-match wording with zero cited IDs, and a shared refusal rule for date/unanswerable cases: the answer indicates unavailable or indeterminable information and provides no specific spending amount.
- Recall@5 is scored only for cases with expected receipt IDs. Citation correctness requires cited IDs to exist in the ingested corpus and support that case.
- Each run uses its own trace file in the OS temp directory by default. `--trace-file` can select a different new path; `logs/traces.jsonl` is rejected.
- Qdrant and Ollama preflight checks run before any case. Three consecutive service-connectivity errors abort the run.
- Results are atomically checkpointed after every case. `--resume` skips completed cases and refuses to merge if the golden-file SHA-256, scorer SHA-256, selected case IDs, or order differs. An in-flight case without a completed checkpoint is retried.

## Scorer freeze

- Scorer version: **1.2** (approved and frozen).
- Scorer SHA-256: `ebb314eb1d4b242427d2c2441762bdc8afc7fe74c128c62d18b40f9bf7f2b4ec`.
- Golden SHA-256 at verification: `79ae517ccbfca4d24dba96793179baefd1b5e92c8dba03d1dc480cbbac415b80`.
- For expected no-match answers, accept a general none/no-match statement only when the answer cites zero receipt IDs. A cited ID fails even when the text also says the item was not found.
- For expected refusals, accept a general statement that the information is absent, unavailable, not found, or cannot be determined, provided no specific spending amount is stated. Asking the user to supply data is not a refusal.
- Scorer version 1.2 supersedes 1.1. Any later scorer change requires explicit user approval and a rerun of the full 71-case evaluation.

## Smoke evaluations (not the Phase 5 baseline)

- Five-case command: `& 'C:\Users\Affan\Desktop\Agentic-Receipt-Query-System\venv\Scripts\python.exe' -m eval.run_eval --label phase4-smoke-5 --case-id item-001 --case-id nonexistent-001 --case-id future-001 --case-id average-001 --case-id month-001`.
- Preflight passed. The run took 501.455 seconds: `item-001` 183.943 s; `nonexistent-001` 124.561 s; `future-001` 29.609 s; `average-001` 30.718 s; `month-001` 132.624 s.
- Smoke metrics: routing 2/5; answer correctness 2/5; recall@5 1/2; citation correctness 3/5; no-match 1/1; eval errors 0; system errors 2 (`future-001`, `average-001`, both malformed router arguments).
- Report: `eval/results/2026-12-21_phase4-smoke-5.json`.
- A month-only live recheck was run after scorer changes. It produced a system error (invalid nested query argument) and an empty answer; report: `eval/results/2026-12-21_phase4-month-001-recheck.json`. The prior actual month answer was separately checked using scorer 1.1 and passed answer scoring.
- The user ran the complete eval. It was rescored offline from the saved report and isolated traces using scorer 1.2; the comparison is in `eval/results/2026-12-21_phase4-full-rescored-v1.2-final.json`. No model was rerun. The confirmed Phase 5 baseline is recorded below.

## Validation and pending work

- `& 'C:\Users\Affan\Desktop\Agentic-Receipt-Query-System\venv\Scripts\python.exe' -m pytest -q tests`: 52 passed.
- `& 'C:\Users\Affan\Desktop\Agentic-Receipt-Query-System\venv\Scripts\python.exe' -m compileall -q eval/run_eval.py tests/test_eval_runner.py`: passed.
- Resume tests cover per-case checkpointing, interruption recovery, and refusal on golden/scorer hash changes.
- The full 71-case evaluation was run by the user and rescored offline; the confirmed Phase 5 baseline is recorded below.
- Full-run command for the user's terminal: `& 'C:\Users\Affan\Desktop\Agentic-Receipt-Query-System\venv\Scripts\python.exe' -m eval.run_eval --label phase4-full`. To resume an interrupted run with the same case selection: add `--resume`.

# Phase 5: Baseline Run and Golden Set Freeze

## Confirmed baseline

- User confirmed the baseline on 2026-12-22.
- Full eval run date: **2026-12-21**.
- Exact command used for the full run: `python -m eval.run_eval --label phase4-full`.
- Scoring command: `python -m eval.rescore_saved --output eval\results\2026-12-21_phase4-full-rescored-v1.2-final.json` (offline rescore only; no model rerun).
- Scorer: frozen version **1.2**, SHA-256 `ebb314eb1d4b242427d2c2441762bdc8afc7fe74c128c62d18b40f9bf7f2b4ec`.
- Result file: `eval/results/2026-12-21_phase4-full-rescored-v1.2-final.json`.
- Golden set SHA-256: `79ae517ccbfca4d24dba96793179baefd1b5e92c8dba03d1dc480cbbac415b80`.

| Metric | Baseline |
| --- | ---: |
| Routing accuracy | 40/71 (56.34%) |
| Answer correctness | 30/71 (42.25%) |
| Retrieval recall@5 | 23/45 (51.11%) |
| Citation correctness | 36/71 (50.70%) |
| No-match pass rate | 4/10 (40.00%) |
| System errors | 21 |
| Eval errors | 0 |

### Scorer 1.1 historical note

The original saved report, scored with scorer 1.1 before the approved offline rescoring, recorded routing 40/71, answer correctness 22/71, recall@5 23/45, citation correctness 36/71, no-match 0/10, and 21 system errors. These are retained for comparison and are not the confirmed baseline.

## Freeze and completion

- `eval/golden.jsonl` is frozen at the SHA-256 above. Any modification requires the user's approval; approved changes require rerunning the full evaluation.
- Phase 5 is complete. The baseline is recorded before any improvement phase.

# Phase 6: Receipt Schema and Normalization

## Schema and amount normalization

- Added `src/extraction/receipt_schema.py` using the installed Pydantic 2.13.5. `ReceiptSchema` contains optional vendor, date, currency, total and tax fields, plus a default-empty list of line items. Date values validate as dates and serialize to ISO format.
- Added `normalize_amount`, which preserves the original text and returns a `Decimal` only for unambiguous, supported values. The default currency is configurable and starts at IDR.
- Both-separator amounts use the rightmost separator as decimal; repeated grouping accepts Western and Indian group sizes. A single separator followed by three digits is grouping for IDR/JPY and flagged as `AMBIGUOUS_SEPARATOR` for USD/INR. Zero-decimal currencies allow only zero-valued fractional digits.
- Currency is detected once per receipt from all amount fields and any available header text, then applied to every amount on that receipt. The configurable `CURRENCY_MARKER_MAP` maps `₹`/`Rs`/`Rs.`/`INR` to INR, `Rp`/`Rp.`/`IDR` to IDR, and `$`/`USD` to USD; the existing `JPY` code is retained. Bare `$` is flagged `AMBIGUOUS_CURRENCY` unless the configured default is USD. Receipts with different detected currencies receive `CONFLICTING_CURRENCY`; all their amounts are held for review. Invalid formats and unknown currencies retain their raw text with `MALFORMED` or `UNRECOGNIZED_CURRENCY` flags.
- No extraction/runtime code was connected or changed. `src/skills/schema.py`, the frozen scorer and golden set, Qdrant, Docker and databases were untouched.

## Corpus audit and validation

- A read-only pass over `data/labels_test.json` processed 100 labels and 703 monetary-field occurrences. The normalizer flagged 24 for review, all as `MALFORMED`.
- Of 95 recorded receipt `total_price` fields, **0 were flagged**. Of 333 menu `price`/`unitprice` fields (including nested menu structures), **15 were flagged**, all `MALFORMED`; examples include `receipt_003.jpg` `@11000`, `receipt_012.jpg` `@120,000`, and `receipt_076.jpg` `*46000`. Raw strings were not cleaned or rewritten.
- The receipt-level audit produced the same counts as the earlier pass: 24/703 overall, 0/95 receipt totals, and 15/333 item prices flagged. No currency conflicts or ambiguous-dollar markers were found in the labels. The labels contain no header-text fields, so header detection was covered by tests instead.
- All 15 user-verified receipt totals normalized to their verified values with no review flags after receipt-level currency detection.
- Tests cover each configured marker, receipt-level currency sharing and conflicts, all audited punctuation patterns, residual formats, and the 15 verified totals.
- `python -m pytest -q tests`: 124 passed.
- `python -m compileall -q src\extraction tests\test_receipt_schema.py`: passed.
- `git --no-pager diff --check`: passed.
- The frozen golden set still has SHA-256 `79ae517ccbfca4d24dba96793179baefd1b5e92c8dba03d1dc480cbbac415b80`.

Phase 6, including the approved receipt-level currency follow-up, was confirmed complete by the user on 2026-12-22.

# Phase 7: Consistency Checks and Confidence

## Consistency rules

- Added deterministic checks with `pass`, `fail`, and `not_verifiable` states and reason codes. A missing or non-positive total fails; a date before 2000 or after the audit date fails; a missing date is not verifiable.
- Item amounts are compared only with a recorded subtotal, never directly with total. If a recorded discount exists, the check passes when item sum equals subtotal or item sum minus the discount magnitude equals subtotal. If items exceed subtotal without a recorded discount, the check is not verifiable with `POSSIBLE_UNRECORDED_DISCOUNT`; if items are below subtotal, it fails. A unit price without an extended line price is multiplied by its recorded quantity.
- When all summary components exist, the check is `subtotal + tax + service_charge - discount magnitude == total`, within the selected tolerance. Missing inputs or Phase 6-invalid amounts are not verifiable.
- The default rounding tolerance is 1 unit for IDR/JPY and 0.01 for INR/USD. Exact, 0.5%, and 1% modes are supported independently for reporting; they did not change the default.
- A receipt needs review if any check fails or its total carries a Phase 6 review flag. It is not verifiable if no consistency check beyond total positivity can be verified; otherwise it is accepted. `not_verifiable` does not send a receipt to review.

## Corrected audit of the 100 labeled receipts

- Command: `python -m scripts.audit_consistency`.
- Decisions: **60 accepted, 5 needs_review, 35 not_verifiable** after excluding stray non-currency symbols.
- Reason-code outcomes:
  - `TOTAL_POSITIVE`: 95 pass; `TOTAL_MISSING`: 5 fail.
  - Item/subtotal checks: 61 pass, 36 `ITEMS_UNVERIFIABLE`, 2 `MALFORMED`, and 1 `POSSIBLE_UNRECORDED_DISCOUNT`. No item/subtotal mismatch remains.
  - `SUMMARY_UNVERIFIABLE`: 99; one summary check passed. No summary mismatch was observed.
  - `DATE_MISSING`: 100 not verifiable. No date was present in the labels.
  - There were no non-positive total, implausible-date, or Phase 6 total-field currency failures.
  - Currency detection uses evidence only from total/subtotal and item `price`/`unitprice` fields plus explicit header text. `receipt_000.jpg` contains a stray `$` in OCR near `TOTAL DISC $ -60.000`; it is ignored because that text is not a currency-bearing amount field.
- The four original item/subtotal failures were resolved as follows:
  - `receipt_026.jpg`: now passes at 138000 vs subtotal 138000. Its 4000 unit price with quantity 2 is counted as 8000 because no extended line price was recorded for that item.
  - `receipt_031.jpg`: now passes at 171000 minus the recorded discount magnitude 85500 = subtotal 85500.
  - `receipt_033.jpg`: now passes at 184500 minus the recorded discount magnitude 67000 = subtotal 117500.
  - `receipt_061.jpg`: now not verifiable, not failed. One discount remains raw and carries Phase 6 `MALFORMED` (`-2 600`); no cleanup or guessed value was applied.
- One other over-subtotal receipt without a recorded discount is not verifiable with `POSSIBLE_UNRECORDED_DISCOUNT`.
- Informational tolerance sweep: **61/61** receipts with verifiable amount checks passed at exact tolerance, **61/61** at 0.5%, and **61/61** at 1%. The tolerance policy was not tuned to these results.

## Donut generation confidence

- Installed versions: Transformers **5.17.0**, Torch **2.14.0+cpu**. Versioned [Transformers generation docs](https://huggingface.co/docs/transformers/v5.17.0/en/main_classes/text_generation) document `output_scores`, `output_logits`, and `return_dict_in_generate`. The five local runs returned per-step `scores`; the audit softmaxed each selected token's processed generation score. These are model token probabilities under the active generation processing, not calibrated correctness probabilities.
- Command: `python -m scripts.audit_donut_confidence` (CPU; five receipts only). Generation time excludes image preprocessing/model loading:

| Receipt | Generation seconds | Total text | Total token probability min / mean | Whole-output mean |
| --- | ---: | --- | ---: | ---: |
| `receipt_000.jpg` | 16.654 | `60.000` | 0.99908304 / 0.99949801 | 0.90899508 |
| `receipt_001.jpg` | 15.067 | `91000` | 0.99302411 / 0.99644113 | 0.98021412 |
| `receipt_002.jpg` | 12.956 | `28,000` | 0.51676649 / 0.75838247 | 0.97006861 |
| `receipt_003.jpg` | 13.572 | `11,000` | 0.99973792 / 0.99986485 | 0.99003142 |
| `receipt_004.jpg` | 13.458 | `174,600` | 0.98508322 / 0.99331266 | 0.94123747 |

- Mean generation time was **14.341 seconds per receipt**. Transformers warned that the pipeline's existing `early_stopping` argument is ignored for single-beam generation; Phase 7 did not change runtime behavior.
- `scripts/audit_donut_confidence.py` uses only the local model and receipt files; it does not initialize Qdrant or alter the runtime flow.

## Tests and scope

- Added focused tests for missing and invalid fields, total positivity, date bounds, IDR and two-decimal rounding, exact/percentage tolerances, summary tax/service/discount combinations, and overall decisions.
- Added regression tests for signed discounts, menu-level discounts, unit-price quantity multiplication, unrecorded discounts, and preserving malformed discount text.
- `python -m pytest -q tests`: **156 passed**.
- `python -m compileall -q src\extraction scripts\audit_consistency.py scripts\audit_donut_confidence.py tests\test_consistency.py`: passed.
- `git --no-pager diff --check`: passed.
- `eval/golden.jsonl` remains unchanged at SHA-256 `79ae517ccbfca4d24dba96793179baefd1b5e92c8dba03d1dc480cbbac415b80`.
- No runtime flow, Qdrant, Docker, `src/skills/schema.py`, frozen scorer, or golden-set content was changed. Phase 8 review-queue wiring is not included.

Phase 7, including the approved discount-rule correction, was confirmed complete by the user on 2026-12-22.

# Phase 8: Human Review Queue

## Implementation

- Added `scripts/review_queue.py` for persistent JSONL queue entries with `receipt_id`, image path, parsed output, normalized values, reason codes, Donut confidence scores, status, and timestamps.
- Added the `list | show <receipt_id> | approve <receipt_id> | reject <receipt_id>` CLI. Approval stores the reviewed payload in Qdrant under the same receipt ID and adds `validation_decision=accepted`; rejection marks the entry rejected.
- Updated `src/pipeline.py` so extraction follows Donut parse -> Phase 6 normalization -> Phase 7 consistency checks. `accepted` and `not_verifiable` receipts are stored; `needs_review` receipts are appended to the queue and are not stored.
- Updated `scripts/ingest_receipts.py` to report accepted, not-verifiable, queued, skipped-duplicate, and failed counts. Pending or resolved queue entries prevent re-queueing.
- No changes were made to skill schemas, the question-answering flow, the golden set, or the frozen scorer.

## Phase 7 needs-review receipts

The corrected 100-label audit has five needs-review receipts:

- `receipt_009.jpg`: `TOTAL_MISSING`
- `receipt_037.jpg`: `TOTAL_MISSING`
- `receipt_039.jpg`: `TOTAL_MISSING`
- `receipt_057.jpg`: `TOTAL_MISSING`
- `receipt_076.jpg`: `TOTAL_MISSING`

Rule-fix verdict changes:

- `receipt_026.jpg`: old `needs_review` -> new `accepted`
- `receipt_031.jpg`: old `needs_review` -> new `accepted`
- `receipt_033.jpg`: old `needs_review` -> new `accepted`
- `receipt_061.jpg`: old `needs_review` -> new `not_verifiable`

## Validation

- Focused queue, ingest, and payload tests: 7 passed.
- Full suite: **163 passed** after the restricted-currency regression tests.
- `python -m compileall -q src scripts tests`: passed.
- `git --no-pager diff --check`: passed.
- Live Qdrant check: temporary `receipts_test` collection reached 3 points, was deleted, and did not exist afterward.
- Real `receipts` collection remained at **101 points** before and after the live check.
- Queue CLI smoke check: `python -m scripts.review_queue list` passed.
- Review queue file: `data/review_queue.jsonl`; `data/` remains ignored.

Phase 8 is complete.