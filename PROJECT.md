# PROJECT.md: Agentic Receipt Query System (Hardening)

## 1. Goal
Make the existing receipt system measurable, reliable and production-style. This is NOT a rebuild. The system already extracts receipts with a fine-tuned Donut model, stores embeddings in Qdrant (BAAI/bge-m3), and answers questions with a local Qwen LLM (Ollama) that picks a skill.

Success means I can state these five results, with numbers from real runs:
1. Routing accuracy on the golden question set
2. Answer correctness on the golden set, before and after adding SQL aggregation
3. Median and P95 latency per stage, plus peak RAM, on my laptop
4. Extraction accuracy before and after validation, and the share of receipts sent to human review
5. CI passing on an eval subset

## 2. Constraints
- No GPU, 8 GB RAM laptop. Inference runs locally on CPU.
- Training or fine-tuning happens only on Kaggle/Colab, run by me.
- Free and open-source packages only. No paid APIs, no cloud services.
- Do not swap or retrain Donut, bge-m3 or the Qwen model. Quantization levels (for example Q4 vs Q8) may be compared.

## 3. Rules that apply to every phase
- One phase at a time. Stop after each phase and wait for my confirmation.
- Baseline first: no improvement phase (Phase 6 onward) starts until the baseline in Phase 5 is recorded.
- Every metric must come from a real run with the command shown. No estimates.
- The golden set is frozen after Phase 5.
- Receipt images, qdrant_storage/ and model/ must stay out of git and out of any cloud service.

## 4. Contracts (do not change without asking)
- **Skills and their JSON argument schemas** live in `src/skills/schema.py`. The router, the eval set and the MCP server all depend on them.
- **Receipt schema** (added in Phase 6) lives in `src/extraction/receipt_schema.py`.
- **Trace log format** (added in Phase 2) is one JSON object per line in `logs/traces.jsonl`.
- Anything involving math (sums, averages, counts, grouping) goes through SQL, never the LLM.
- Every answer cites the receipt IDs it used. If no receipt supports the answer, it says so.

## 5. Out of scope
- Cloud deployment, Kubernetes, authentication
- Multi-agent frameworks or a LangGraph rewrite
- New models, retraining Donut, new embedding models
- Hindi/Kannada receipts, multi-turn memory, a polished UI
- Anything not listed in a phase below

## 6. Metrics definitions
- **Routing accuracy:** share of golden questions where the router chose the expected skill AND valid arguments.
- **Answer correctness:** the final answer contains the expected value (exact match for numbers and dates, checked by code, not by an LLM).
- **Retrieval recall@k:** share of questions where an expected receipt ID appears in the top k results.
- **Citation correctness:** every cited receipt ID is a real receipt that supports the answer.
- **Extraction accuracy:** per-field exact match against my hand-labeled receipts (vendor, date, total, and line items if labeled).
- **Latency:** median and P95 per stage (routing, retrieval, extraction, generation) and end to end.

---

# PHASES

## Phase 0: Repo audit (read-only)
**Goal:** Understand what exists. Change nothing.
**Do:**
- List the repo structure, entry points, and how to run the system.
- Describe how the router picks a skill and what skills exist today.
- Describe how receipts are stored and where Qdrant data lives.
- List dependencies and their installed versions.
- List anything in this file that does not match the real repo.
**Done when:** a written summary is in PROGRESS.md and I have confirmed it.

## Phase 0A: Environment check
**Goal:** Confirm the project runs in one known environment.
**Do:**
- Report the Python version, the environment used, and the installed versions of transformers, qdrant-client, FlagEmbedding, pytest, pydantic, torch.
- Confirm Docker/Qdrant, Ollama (qwen2.5:3b) and the Donut weights in model/ are reachable. Report the Qdrant points_count.
- Create or update requirements.txt with pinned versions (ask me before installing anything).
**Done when:** one scripted command (or a short checklist) confirms every dependency works.

## Phase 0B: Stable receipt IDs
**Goal:** Every receipt has a unique, permanent ID.
**Do:**
- Add a receipt_id to each Qdrant payload and return it in search results. Offer me 2-3 ways to generate it with trade-offs, and let me choose.
- Update the search flow so the ID reaches the final answer step.
**Done when:** a search shows receipt IDs in its results, and re-ingesting the same receipt does not create a duplicate.

## Phase 0C: Receipt corpus ingestion
**Goal:** All my receipts are in the system.
**Do:**
- Write a batch script that ingests every image in data/receipts/ and reports successes, failures and skipped duplicates.
**Done when:** the Qdrant points_count matches the number of ingested receipts.

## Phase 1: Skill schema contract
**Goal:** One file defines every skill and its arguments.
**Do:**
- Create `src/skills/schema.py` with Pydantic models for the arguments of `search_receipts`.
- The router uses Ollama native tool calling, not free-text JSON. Validate the tool-call arguments against these models.
- Model "no tool called, answer directly" as a valid outcome in the schema.
**No behavior change.**
**Done when:** valid tool calls pass, invalid arguments produce a clear error, and a few manual questions still work.

## Phase 2: Trace logging
**Goal:** Every request leaves a record.
**Do:**
- Log one JSON line per request to `logs/traces.jsonl`: question, skill chosen, arguments, per-stage latency in ms, retrieved receipt IDs, answer, errors.
- Keep logging optional via a config flag.
**No behavior change.**
**Done when:** running 3 questions produces 3 correct lines.

## Phase 3: Golden question set (draft)
**Goal:** A fixed set of questions with known answers.
**Do:**
- Create `eval/golden.jsonl` with 60 to 100 questions. Each has: id, question, expected skill (or none for a direct answer), expected arguments, expected answer value, expected receipt IDs.
- Cover: search by vendor, search by date, spending totals, averages, by-category and by-month questions, receipts that don't exist, and unanswerable questions that should be refused.
- Draft the questions and tell me exactly which ground-truth answers I must verify by hand against my real receipts.
**Done when:** I have verified every expected answer and said "verified".

## Phase 4: Eval runner
**Goal:** One command runs the golden set and prints metrics.
**Do:**
- Create `eval/run_eval.py` using plain Python and pytest. No LLM judges.
- Compute routing accuracy, answer correctness, recall@k and citation correctness from Section 6.
- Save results to `eval/results/<date>_<label>.json`.
**Done when:** the command runs end to end on the current system and saves a results file.

## Phase 5: Baseline run (freeze)
**Goal:** Record the "before" numbers.
**Do:**
- Run the eval on the unchanged system.
- Record the exact command, date and results in PROGRESS.md.
- Freeze `eval/golden.jsonl`. New cases go in a separate file only with my approval.
**Done when:** baseline numbers are in PROGRESS.md. Failures are expected, and they are the point.

## Phase 6: Receipt schema and normalization
**Goal:** Extracted data has one clean format.
**Do:**
- Create `src/extraction/receipt_schema.py` (Pydantic): vendor, date, currency, total, line items, tax if present.
- Add normalization: dates to ISO format, amounts to numbers, currency symbols handled.
**Done when:** a set of sample Donut outputs, good and bad, pass or fail validation as expected.

## Phase 7: Consistency checks and confidence
**Goal:** Catch extractions that look wrong.
**Do:**
- Check that line items sum to the total (with a small tolerance), the date is plausible, and the total is positive.
- Add a confidence score. Check the Donut docs for what is available, and tell me if the model gives no usable confidence.
**Done when:** deliberately broken sample extractions are flagged.

## Phase 8: Human review queue
**Goal:** Bad extractions never enter the database silently.
**Do:**
- Failed or low-confidence extractions go to a review queue (a simple file or table). Valid ones continue.
- Add a small command to list the queue and approve or reject an item.
**Done when:** a test batch splits correctly between accepted and queued.

## Phase 9: Structured receipt store
**Goal:** A SQL table of validated receipts.
**Do:**
- Create a SQLite database with a receipts table (and line items if labeled).
- Store only validated receipts, linked by the same receipt ID used in Qdrant.
- Add a script to backfill existing receipts through validation, reporting how many pass and how many go to review.
**Done when:** the backfill report matches the counts and IDs line up with Qdrant.

## Phase 10: SQL aggregation skill
**Goal:** Correct answers to math questions.
**Do:**
- Add a `spending_summary` skill: total, average and count, filtered by date range, vendor or category, grouped by month or category.
- Use fixed parameterized queries chosen by the router's arguments. The LLM never writes raw SQL.
- Register it in `src/skills/schema.py` (ask me before changing existing skill schemas).
**Done when:** manual questions return correct totals and cite the receipts used.

## Phase 11: Metadata filters in search
**Goal:** Hybrid retrieval.
**Do:**
- Store date, vendor and amount as Qdrant payload fields.
- Let the search skill pass filters along with the semantic query.
**Done when:** "receipts from vendor X in March" returns only those receipts.

## Phase 12: Router robustness
**Goal:** Fail safely.
**Do:**
- If the model returns missing or invalid tool-call arguments, retry once, then fall back to a clear message.
- Add a refusal path for unanswerable questions, with the reason given.
- Log every failure type in the trace.
**Done when:** malformed outputs and out-of-scope questions are handled without crashing.

## Phase 13: Re-run eval and compare
**Goal:** Show the improvement.
**Do:**
- Run the same frozen golden set. Save results with a new label.
- Add a script that prints a before/after table.
- Record the table in PROGRESS.md and note any case that got worse.
**Done when:** the comparison is recorded with real numbers.

## Phase 14: Latency and memory benchmarks
**Goal:** Real performance numbers.
**Do:**
- Write `bench/run_bench.py`: median and P95 latency per stage over a fixed set of questions, plus peak RAM.
- Compare the Qwen model at two quantization levels (for example Q4 vs Q8) if both are available through Ollama.
- Measure Donut inference time per receipt.
**Done when:** results are saved and recorded with the exact commands.

## Phase 15: Extraction accuracy
**Goal:** Prove validation helps.
**Do:**
- I will hand-label a set of receipts (at least 30) in `eval/extraction_labels.jsonl`. Tell me the format you need.
- Measure per-field accuracy of raw Donut output, then accuracy of accepted receipts after validation, plus the share sent to review.
**Done when:** the before/after extraction numbers are recorded.

## Phase 16: Continuous integration
**Goal:** Automated regression checks.
**Do:**
- Add a GitHub Actions workflow that runs on each push.
- GitHub runners will not have Ollama, Donut weights or my receipts. So CI tests only deterministic parts: schema validation, normalization, consistency checks, SQL skill on a small fixture database, and router-output parsing using canned LLM outputs.
- Keep the full model-based eval as a local command.
**Done when:** the workflow passes on a push, and a deliberately broken test makes it fail.

## Phase 17: MCP server
**Goal:** Expose the skills through the Model Context Protocol.
**Do:**
- Use the official Python MCP SDK. Check the docs and tell me the version.
- Expose three tools: `search_receipts`, `spending_summary`, `extract_receipt`, reusing existing code and the schemas from `src/skills/schema.py`.
- Add a short guide on connecting a client to it.
**Done when:** a client lists the tools and gets correct results from each.

## Phase 18: Write-up
**Goal:** Turn the work into evidence.
**Do:**
- Update the README: architecture diagram, how to run, the five results from Section 1 in a table, known limitations.
- Draft 5 resume bullets using only numbers recorded in PROGRESS.md.
**Done when:** every number in the README and bullets matches PROGRESS.md.

---

## Done checklist
- [ ] Routing accuracy recorded
- [ ] Answer correctness before and after SQL recorded
- [ ] Latency per stage and RAM recorded
- [ ] Extraction accuracy before and after validation recorded, with review rate
- [ ] CI passing
- [ ] MCP server working
- [ ] README and resume bullets match recorded numbers