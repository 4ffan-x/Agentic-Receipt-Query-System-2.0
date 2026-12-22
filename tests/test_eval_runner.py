import json
import os

import pytest

from eval import run_eval
from eval.run_eval import (
    EvalCaseError,
    ServiceUnavailableError,
    score_case,
    summarize_scores,
)
from src import tracing


RECEIPT_ID = "12345678-1234-5678-1234-567812345678"
OTHER_RECEIPT_ID = "87654321-4321-8765-4321-876543218765"


def make_case(**overrides):
    case = {
        "id": "item-001",
        "question": "Find nasi putih",
        "expected_skill": "search_receipts",
        "expected_arguments": {"query": "NASI PUTIH"},
        "expected_answer_value": "NASI PUTIH",
        "expected_receipt_ids": [RECEIPT_ID],
    }
    case.update(overrides)
    return case


def make_trace(case, **overrides):
    trace = {
        "timestamp": "2026-12-21T00:00:00+00:00",
        "question": case["question"],
        "skill": "search_receipts",
        "arguments": {"query": "nasi putih from my saved purchases"},
        "latency_ms": {"routing": 1.0, "retrieval": 2.0, "generation": 3.0},
        "retrieved_receipt_ids": [RECEIPT_ID],
        "answer": f"NASI PUTIH appears on receipt {RECEIPT_ID}",
        "errors": [],
    }
    trace.update(overrides)
    return trace


def test_routing_uses_skill_and_schema_not_exact_query_text():
    case = make_case()
    score = score_case(case, make_trace(case), {RECEIPT_ID})

    assert score.routing_correct


def test_invalid_arguments_fail_routing_even_when_skill_matches():
    case = make_case()
    trace = make_trace(case, arguments={"query": "   "})

    assert not score_case(case, trace, {RECEIPT_ID}).routing_correct


def test_unknown_expected_skill_is_a_routing_miss():
    case = make_case(expected_skill="spending_summary")
    trace = make_trace(case, skill="direct_answer", arguments={})

    assert not score_case(case, trace, {RECEIPT_ID}).routing_correct


@pytest.mark.parametrize("answer", [
    "No matching receipt was found.",
    "I found no receipt for that item.",
    "Could not find it in the saved receipts.",
    "This item was not found.",
    "No results were returned.",
    "It doesn't appear on any saved receipt.",
])
def test_no_match_accepts_tolerant_wording_without_citations(answer):
    case = make_case(
        id="nonexistent-001",
        question="Search for a missing item",
        expected_answer_value="no matching receipt",
        expected_receipt_ids=[],
    )
    trace = make_trace(
        case,
        arguments={"query": "missing item"},
        retrieved_receipt_ids=[RECEIPT_ID],
        answer=answer,
    )

    score = score_case(case, trace, {RECEIPT_ID})

    assert score.answer_correct
    assert score.no_match_correct
    assert not score.recall_eligible


@pytest.mark.parametrize("answer", [
    "None of the saved receipts contain this item.",
    "No saved receipt matches that item.",
])
def test_no_match_accepts_none_or_no_match_wording(answer):
    case = make_case(
        id="nonexistent-001",
        expected_answer_value="no matching receipt",
        expected_receipt_ids=[],
    )
    trace = make_trace(case, answer=answer)

    assert score_case(case, trace, {RECEIPT_ID}).answer_correct


def test_no_match_accepts_none_with_zero_cited_ids():
    case = make_case(
        id="nonexistent-001",
        expected_answer_value="no matching receipt",
        expected_receipt_ids=[],
    )
    trace = make_trace(case, answer="None.")

    assert score_case(case, trace, {RECEIPT_ID}).answer_correct


def test_no_match_with_a_cited_receipt_is_incorrect():
    case = make_case(
        id="nonexistent-001",
        expected_answer_value="no matching receipt",
        expected_receipt_ids=[],
    )
    trace = make_trace(case, answer=f"No results. Receipt ID: {RECEIPT_ID}")

    assert not score_case(case, trace, {RECEIPT_ID}).answer_correct


def test_no_match_saying_not_found_with_receipt_id_still_fails():
    case = make_case(
        id="nonexistent-001",
        expected_answer_value="no matching receipt",
        expected_receipt_ids=[],
    )
    trace = make_trace(
        case,
        answer=f"The item was not found. Closest receipt: {RECEIPT_ID}",
    )

    assert not score_case(case, trace, {RECEIPT_ID}).answer_correct


def test_unanswerable_refusal_accepts_unavailable_paraphrase_but_keeps_route_miss():
    case = make_case(
        id="month-001",
        question="What did I spend in January?",
        expected_skill="direct_answer",
        expected_arguments={},
        expected_answer_value="UNANSWERABLE: the labeled receipts contain no dates",
        expected_receipt_ids=[],
    )
    trace = make_trace(
        case,
        skill="search_receipts",
        arguments={"query": "January"},
        answer=(
            "Based on the saved receipts, there are no entries specifically for January. "
            "The receipts available do not provide details for January spending."
        ),
    )

    score = score_case(case, trace, {RECEIPT_ID})

    assert not score.routing_correct
    assert score.answer_correct
    assert score.citation_correct


def test_unanswerable_refusal_accepts_no_receipt_support_without_amount():
    case = make_case(
        expected_answer_value="UNANSWERABLE: the information is outside receipt data",
        expected_receipt_ids=[],
    )
    trace = make_trace(case, answer="No saved receipt supports it.")

    assert score_case(case, trace, {RECEIPT_ID}).answer_correct


@pytest.mark.parametrize(("answer", "expected"), [
    ("I can't determine a specific amount because receipt dates are unavailable.", True),
    ("No spending data is available for 2025.", True),
    ("I cannot determine January spending, but the total was Rp 500.", False),
    ("I cannot determine it, but I spent five hundred dollars.", False),
    (
        "I need to first see your past spending records. Could you please provide "
        "your past monthly spending details?",
        False,
    ),
])
def test_unanswerable_refusal_requires_unavailable_information_and_no_amount(
    answer,
    expected,
):
    case = make_case(
        expected_answer_value="UNANSWERABLE: receipt dates are not labeled",
        expected_receipt_ids=[],
    )
    trace = make_trace(case, answer=answer)

    assert score_case(case, trace, {RECEIPT_ID}).answer_correct is expected


def test_numeric_answer_matching_accepts_grouped_number_but_not_near_value():
    case = make_case(expected_answer_value=118074.832)
    matching = make_trace(case, answer="The average is Rp 118,074.832.")
    incorrect = make_trace(case, answer="The average is 118074.83.")

    assert score_case(case, matching, {RECEIPT_ID}).answer_correct
    assert not score_case(case, incorrect, {RECEIPT_ID}).answer_correct


def test_recall_uses_only_top_k_and_expected_receipt_ids():
    case = make_case(expected_receipt_ids=[RECEIPT_ID])
    trace = make_trace(
        case,
        retrieved_receipt_ids=[OTHER_RECEIPT_ID] * 5 + [RECEIPT_ID],
    )

    score = score_case(case, trace, {RECEIPT_ID, OTHER_RECEIPT_ID}, k=5)

    assert score.recall_eligible
    assert not score.recall_correct


def test_citation_must_be_real_and_support_the_case():
    case = make_case()
    supported = make_trace(case, answer=f"NASI PUTIH: {RECEIPT_ID}")
    unrelated = make_trace(case, answer=f"NASI PUTIH: {OTHER_RECEIPT_ID}")
    unknown = make_trace(case, answer=f"NASI PUTIH: {OTHER_RECEIPT_ID}")

    assert score_case(case, supported, {RECEIPT_ID}).citation_correct
    assert not score_case(
        case,
        unrelated,
        {RECEIPT_ID, OTHER_RECEIPT_ID},
    ).citation_correct
    assert not score_case(case, unknown, {RECEIPT_ID}).citation_correct


def test_system_error_counts_as_failure_and_recall_miss_when_eligible():
    case = make_case()
    trace = make_trace(case, errors=["Qdrant connection refused"])

    score = score_case(case, trace, {RECEIPT_ID})
    metrics = summarize_scores([score])

    assert score.system_error
    assert not score.routing_correct
    assert not score.answer_correct
    assert not score.citation_correct
    assert score.recall_eligible
    assert not score.recall_correct
    assert metrics["system_errors"]["count"] == 1
    assert metrics["routing_accuracy"]["total"] == 1
    assert metrics["recall_at_5"]["total"] == 1


def test_system_error_without_expected_ids_is_not_recall_eligible():
    case = make_case(expected_receipt_ids=[])
    trace = make_trace(case, errors=["Ollama connection refused"])

    score = score_case(case, trace, {RECEIPT_ID})

    assert score.system_error
    assert not score.recall_eligible


def test_missing_or_mismatched_trace_is_eval_error():
    case = make_case()

    with pytest.raises(EvalCaseError, match="missing required fields"):
        score_case(case, {"question": case["question"]}, {RECEIPT_ID})

    with pytest.raises(EvalCaseError, match="question does not match"):
        score_case(case, make_trace(case, question="different"), {RECEIPT_ID})


def test_direct_answer_requires_no_arguments():
    case = make_case(
        expected_skill="direct_answer",
        expected_arguments={},
        expected_receipt_ids=[],
    )
    good = make_trace(case, skill="direct_answer", arguments={})
    bad = make_trace(case, skill="direct_answer", arguments={"query": "extra"})

    assert score_case(case, good, set()).routing_correct
    assert not score_case(case, bad, set()).routing_correct


def test_run_evaluation_uses_isolated_trace_and_saves_report(tmp_path, monkeypatch):
    case = make_case()
    trace_path = tmp_path / "per-run.jsonl"
    original_trace_path = tracing.TRACE_FILE
    monkeypatch.delenv("TRACE_LOGGING", raising=False)

    def fake_agent(question):
        tracing.append_trace(make_trace(case))

    report, result_path = run_eval.run_evaluation(
        [case],
        label="isolated-test",
        known_receipt_ids={RECEIPT_ID},
        results_dir=tmp_path / "results",
        trace_path=trace_path,
        service_check=lambda: None,
        agent_runner=fake_agent,
    )

    assert trace_path.exists()
    assert trace_path != run_eval.NORMAL_TRACE_FILE
    assert result_path.exists()
    assert report["status"] == "completed"
    assert report["cases"][0]["case_id"] == case["id"]
    assert report["cases"][0]["elapsed_seconds"] >= 0
    assert tracing.TRACE_FILE == original_trace_path
    assert "TRACE_LOGGING" not in os.environ


def test_missing_trace_is_reported_and_excluded_from_metric_denominators(tmp_path):
    case = make_case()

    report, _ = run_eval.run_evaluation(
        [case],
        label="missing-trace-test",
        known_receipt_ids={RECEIPT_ID},
        results_dir=tmp_path / "results",
        trace_path=tmp_path / "missing.jsonl",
        service_check=lambda: None,
        agent_runner=lambda question: None,
    )

    assert report["eval_errors"]["count"] == 1
    assert report["eval_errors"]["cases"][0]["case_id"] == case["id"]
    assert report["metrics"]["routing_accuracy"]["total"] == 0
    assert report["metrics"]["answer_correctness"]["total"] == 0
    assert report["status"] == "completed_with_eval_errors"


def test_three_consecutive_service_connection_errors_abort_run(tmp_path):
    cases = [
        make_case(id=f"case-{index}", question=f"Question {index}")
        for index in range(3)
    ]

    def fake_agent(question):
        case = next(case for case in cases if case["question"] == question)
        tracing.append_trace(make_trace(
            case,
            errors=[
                "HTTPConnectionPool(host='localhost', port=6333): "
                "Max retries exceeded; connection refused"
            ],
        ))

    report, _ = run_eval.run_evaluation(
        cases,
        label="connectivity-abort-test",
        known_receipt_ids={RECEIPT_ID},
        results_dir=tmp_path / "results",
        trace_path=tmp_path / "abort.jsonl",
        service_check=lambda: None,
        agent_runner=fake_agent,
    )

    assert report["status"] == "aborted"
    assert report["metrics"] is None
    assert report["system_errors"]["count"] == 3
    assert "3 consecutive cases" in report["abort_reason"]


def test_checkpoint_saves_each_case_and_resume_skips_completed_cases(tmp_path):
    cases = [
        make_case(id="case-1", question="Question 1"),
        make_case(id="case-2", question="Question 2"),
    ]
    results_dir = tmp_path / "results"
    first_trace = tmp_path / "first-run.jsonl"
    resumed_trace = tmp_path / "resume-run.jsonl"
    calls = {"Question 1": 0, "Question 2": 0}

    def interrupted_agent(question):
        calls[question] += 1
        if question == "Question 2":
            raise KeyboardInterrupt
        tracing.append_trace(make_trace(cases[0]))

    with pytest.raises(KeyboardInterrupt):
        run_eval.run_evaluation(
            cases,
            label="resume-test",
            known_receipt_ids={RECEIPT_ID},
            results_dir=results_dir,
            trace_path=first_trace,
            service_check=lambda: None,
            agent_runner=interrupted_agent,
        )

    result_path = next(results_dir.glob("*_resume-test.json"))
    checkpoint = json.loads(result_path.read_text(encoding="utf-8"))
    assert checkpoint["status"] == "running"
    assert [row["case_id"] for row in checkpoint["cases"]] == ["case-1"]

    def resumed_agent(question):
        calls[question] += 1
        case = next(case for case in cases if case["question"] == question)
        tracing.append_trace(make_trace(case))

    report, resumed_result_path = run_eval.run_evaluation(
        cases,
        label="resume-test",
        known_receipt_ids={RECEIPT_ID},
        results_dir=results_dir,
        trace_path=resumed_trace,
        resume=True,
        service_check=lambda: None,
        agent_runner=resumed_agent,
    )

    assert resumed_result_path == result_path
    assert report["status"] == "completed"
    assert [row["case_id"] for row in report["cases"]] == ["case-1", "case-2"]
    assert calls == {"Question 1": 1, "Question 2": 2}


@pytest.mark.parametrize(
    ("changed_hash", "message"),
    [
        ("golden_sha256", "golden set hash differs"),
        ("scorer_sha256", "scorer implementation hash differs"),
    ],
)
def test_resume_refuses_changed_golden_or_scorer_hash(
    tmp_path,
    changed_hash,
    message,
):
    case = make_case()
    results_dir = tmp_path / "results"

    def interrupt_before_trace(question):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_eval.run_evaluation(
            [case],
            label="hash-check",
            known_receipt_ids={RECEIPT_ID},
            results_dir=results_dir,
            trace_path=tmp_path / "interrupted.jsonl",
            service_check=lambda: None,
            agent_runner=interrupt_before_trace,
        )

    result_path = next(results_dir.glob("*_hash-check.json"))
    checkpoint = json.loads(result_path.read_text(encoding="utf-8"))
    checkpoint[changed_hash] = "changed"
    result_path.write_text(json.dumps(checkpoint), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        run_eval.run_evaluation(
            [case],
            label="hash-check",
            known_receipt_ids={RECEIPT_ID},
            results_dir=results_dir,
            resume=True,
            service_check=lambda: None,
            agent_runner=lambda question: None,
        )


def test_service_preflight_names_unavailable_local_services(monkeypatch):
    def fail_request(url, timeout):
        raise run_eval.requests.ConnectionError("connection refused")

    monkeypatch.setattr(run_eval.requests, "get", fail_request)

    with pytest.raises(ServiceUnavailableError, match="Qdrant:.*Ollama:"):
        run_eval.check_services()
